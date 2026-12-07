"""Explicit user-initiated WhatsApp voice calls and one-shot spoken alerts."""
from contextlib import contextmanager, ExitStack
import json
import os
import subprocess
import time

from . import keys, tts, whatsapp
from .messages import FAMILY_ALIASES, _load_saved, _LOOKUP, _parse_hits
from .mac import osascript
from .routines import focus_active


def _control(action, contact):
    from .wa_access import call_control
    poster = keys.ensure_poster(require_helper=True)
    if poster == "python":
        return call_control(action, contact)
    if poster == "helper":
        return keys.ask("wa-call " + json.dumps([action, contact]))
    return "unavailable"


# Input name in WhatsApp, output name used by Core Audio.
_ALERT_ROUTES = (("SokujiVirtualAudio", "SokujiVirtualAudio Output"),
                 ("BlackHole 2ch", "BlackHole 2ch"))


def _alert_devices():
    import sounddevice as sd

    outputs = {device["name"] for device in sd.query_devices() if device["max_output_channels"]}
    return [route for route in _ALERT_ROUTES if route[1] in outputs]


@contextmanager
def _keep_awake():
    """Keep the desktop accessible while an explicit spoken alert is in progress."""
    guard = subprocess.Popen(["/usr/bin/caffeinate", "-di", "-w", str(os.getpid())])
    try:
        yield
    finally:
        guard.terminate()
        guard.wait()


def place(contact, announcement=""):
    if focus_active():
        return "WhatsApp is paused in focus mode."
    saved = _load_saved()
    alias = contact.casefold()
    family = FAMILY_ALIASES.get(alias, ())
    name = saved.get(alias) or next((saved[key] for key in family if key in saved), contact)
    if any(ch.isdigit() for ch in name) and name != contact:
        name = contact
    if announcement:
        routes = _alert_devices()
        if not routes:
            return "Install the Sokuji virtual microphone driver and reopen WhatsApp to enable spoken alerts."
    with ExitStack() as resources:
        # Model loading runs in the voice subprocess during chat and device lookup.
        first_output = routes[0][1] if announcement else None
        voice = resources.enter_context(tts.kokoro_output(first_output)) if announcement else None
        name, error = _prepare_chat(contact, name, family)
        if error:
            return error
        if announcement:
            return _place_alert(name, announcement, routes, first_output, voice, resources)
        if _control("dial", name) != "pressed":
            return f"I couldn't verify the voice-call control for {name}."
        return f"Requested a WhatsApp voice call to {name}."


def _prepare_chat(contact, name, family):
    ready = whatsapp._named_chat(name, "", for_call=True)
    if ready.startswith("ready "):
        name = ready[len("ready "):]
        ready = "ready"
    use_contact = ready == "missing" or (ready == "ambiguous chat" and family)
    if use_contact:
        # A literal WhatsApp name can also have an exact Contacts entry.
        # Resolve only that name, never a longer or fuzzy contact match.
        saved_target = _load_saved().get(contact.casefold(), "")
        if len(whatsapp._phone_digits(saved_target)) >= 8 and not any(ch.isalpha() for ch in saved_target):
            exact = [{"name": name, "phones": [saved_target]}]
        else:
            # The chat search has already run. One exact address-book lookup is
            # enough here, without probing My Card and multiple spelling variants.
            ok, rows = osascript(_LOOKUP, args=[name], timeout=4, language="JavaScript")
            if not ok:
                return None, "Contacts did not respond. Open the WhatsApp chat and try again."
            exact = [person for person in _parse_hits(rows) if person["name"].casefold() == name.casefold()]
        if len(exact) == 1:
            ready = whatsapp._send_to(name, "", person=exact[0], search_first=False)
    if ready != "ready":
        if ready in {"missing", "ambiguous chat"}:
            return None, f"I need a unique WhatsApp chat named {name} to call."
        return None, ready
    return name, ""


def _place_alert(name, announcement, routes, first_output, voice, resources):
    for mic, output in routes:
        route = _control("route", mic)
        if route.startswith("device "):
            break
    else:
        return "WhatsApp cannot select the alert microphone. Install the Sokuji virtual audio driver, then reopen WhatsApp."
    try:
        for _ in range(8):
            if _control("microphone", mic) == "selected":
                break
            time.sleep(0.15)
        else:
            return "I couldn't confirm the alert microphone."
        if output != first_output:
            voice = resources.enter_context(tts.kokoro_output(output))
        with _keep_awake():
            if not voice.ready.wait(15) or voice.failed:
                return "Kokoro couldn't open the virtual audio output for this alert."
            if _control("dial", name) != "pressed":
                return f"I couldn't verify the voice-call control for {name}."
            return _announce(name, announcement, mic, voice, output=output)
    finally:
        _control("restore", [mic, route[len("device "):]])


def _listen_reply(name, mic, output):
    """Record only incoming audio after silencing the outgoing loopback."""
    import sounddevice as sd
    from .config import SAMPLE_RATE

    deadline = time.monotonic() + 5
    previous = ""
    try:
        for _ in range(5):
            state = _control("mute", name)
            if state == "ready":
                break
            if state != "requested":
                return None
            time.sleep(0.15)
        else:
            return None

        route = _control("speaker_route", output)
        if not route.startswith("device "):
            return None
        previous = route[len("device "):]
        for _ in range(4):
            if _control("speaker_selected", output) == "selected":
                break
            time.sleep(0.1)
        else:
            return None
        rate = int(sd.query_devices(mic, "input")["default_samplerate"])
        with sd.InputStream(device=mic, samplerate=rate, channels=1, dtype="int16") as stream:
            frames = max(0, int((deadline - time.monotonic()) * rate))
            if not frames:
                return None
            audio, _ = stream.read(frames)
        samples = audio[:, 0]
        if rate == SAMPLE_RATE:
            return samples
        import numpy as np

        positions = np.arange(0, len(samples), rate / SAMPLE_RATE)
        return np.interp(positions, np.arange(len(samples)), samples).astype(np.int16)
    except (OSError, ValueError, sd.PortAudioError):
        return None
    finally:
        time.sleep(max(0, deadline - time.monotonic()))
        if previous:
            _control("speaker_restore", [output, previous])


def _announce(name, announcement, mic, voice, *, output):
    deadline = time.monotonic() + 45
    saw_window = saw_ringing = False
    absent_polls = 0
    previous_status = None
    while time.monotonic() < deadline:
        status = _control("connected", name)
        if status != previous_status:
            print(f"WhatsApp alert call state: {status}", flush=True)
            previous_status = status
        saw_window |= status in {"waiting", "unknown", "connected", "ended"}
        saw_ringing |= status == "waiting"
        absent_polls = absent_polls + 1 if status == "unavailable" else 0
        if status == "ended" or (saw_ringing and absent_polls >= 3):
            return f"The call to {name} ended before I could speak the alert."
        if status == "locked":
            return "Your Mac locked during the call. Unlock it and check WhatsApp. The alert wasn't spoken."
        if status == "connected":
            break
        if not saw_window and absent_polls >= 12:
            return f"WhatsApp did not open a verifiable call window for {name}. The alert wasn't spoken."
        time.sleep(0.75)
    else:
        ended = _control("end", name)
        if ended == "ended":
            return f"I ended the call to {name} after waiting for WhatsApp to show it was connected. The alert wasn't spoken."
        return f"WhatsApp didn't show a verified connection to {name}. The alert wasn't spoken."
    try:
        if _control("microphone", mic) != "selected":
            return "The call microphone changed. The alert wasn't spoken."
        for _ in range(8):
            mic_state = _control("unmute", name)
            if mic_state == "ready":
                break
            if mic_state != "requested":
                return "I couldn't enable WhatsApp's call microphone. The alert wasn't spoken."
            time.sleep(0.25)
        else:
            return "WhatsApp still shows the microphone muted. The alert wasn't spoken."
        next_check = 0.0
        call_ended = False
        missed_checks = 0

        def disconnected():
            nonlocal next_check, call_ended, missed_checks
            now = time.monotonic()
            if now >= next_check:
                next_check = now + 0.3
                status = _control("connected", name)
                missed_checks = 0 if status == "connected" else missed_checks + 1
                call_ended = status == "locked" or missed_checks >= 3
            return call_ended

        spoken = voice.say(tts.clean_text("This is Jarvis. " + announcement), should_stop=disconnected)
        if call_ended:
            return "The call ended before I could confirm the full alert."
        if not spoken:
            return "The call connected, but Kokoro couldn't finish playing the alert."
        reply_audio = _listen_reply(name, mic, output)
    finally:
        _control("end", name)
    if reply_audio is None:
        return f"I played your alert to {name}, but couldn't capture the reply audio."
    from .stt import transcribe
    try:
        reply = transcribe(reply_audio, reply=True)
    except Exception:
        return f"I played your alert to {name}, but couldn't transcribe the reply."
    if reply:
        return f'{name} replied, “{reply}”'
    return f"I played your alert to {name} and didn't hear a clear reply in five seconds."

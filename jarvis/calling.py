"""Explicit user-initiated WhatsApp voice calls and one-shot spoken alerts."""
from contextlib import contextmanager, ExitStack
import json
import os
from pathlib import Path
import subprocess
import tempfile
import time
import wave

from . import keys, tts, whatsapp
from .messages import FAMILY_ALIASES, _load_saved, _LOOKUP, _parse_hits
from .mac import osascript, run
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
        if not announcement:
            if _control("dial", name) != "pressed":
                return f"I couldn't verify the voice-call control for {name}."
            return f"Requested a WhatsApp voice call to {name}."
        result = _place_alert(name, announcement, routes, first_output, voice, resources)
    if result is not None:
        return result
    return _message_unanswered_alert(name, announcement)


def _message_unanswered_alert(name, announcement):
    if focus_active():
        return f"The call to {name} went unanswered. WhatsApp is paused in focus mode, so I didn't send the alert."
    result = whatsapp._named_chat(name, announcement, direct_only=True)
    if result.startswith("WhatsApp message sent to "):
        return f"{name} didn't answer, so I sent your alert on WhatsApp."
    if result in {"missing", "ambiguous chat", "number not registered", "ready"}:
        return f"The call to {name} went unanswered. I couldn't verify the same WhatsApp chat, so I didn't send the alert."
    return f"The call to {name} went unanswered. {result}"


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


_REPLY_PATH = Path.home() / "Library" / "Application Support" / "Jarvis" / "last-alert-reply.wav"


def _save_reply(frames, rate):
    _REPLY_PATH.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=_REPLY_PATH.parent, delete=False) as recording:
        temporary = Path(recording.name)
        try:
            with wave.open(recording, "wb") as wav:
                wav.setparams((1, 2, rate, 0, "NONE", "not compressed"))
                wav.writeframes(frames)
            recording.flush()
            temporary.replace(_REPLY_PATH)
        finally:
            temporary.unlink(missing_ok=True)


def _play_reply():
    try:
        played = run(["/usr/bin/afplay", str(_REPLY_PATH)], timeout=10).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        played = False
    return played


def replay_reply():
    if not _REPLY_PATH.is_file():
        return "There is no saved alert reply yet."
    if _play_reply():
        return "That was the latest recorded alert reply."
    return "I couldn't play the saved alert reply."


def _transcribe_reply(frames, rate):
    import numpy as np
    from .config import SAMPLE_RATE
    from .stt import transcribe

    samples = np.frombuffer(frames, dtype="<i2")
    if rate != SAMPLE_RATE:
        positions = np.arange(0, len(samples), rate / SAMPLE_RATE)
        samples = np.interp(positions, np.arange(len(samples)), samples).astype(np.int16)
    return transcribe(samples, reply=True)


def _listen_reply(name, mic, output):
    """Keep the original PCM, including any audio captured before a disconnect."""
    import sounddevice as sd

    deadline = time.monotonic() + 5
    previous = ""
    chunks = []
    rate = None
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
        with sd.RawInputStream(device=mic, samplerate=rate, channels=1, dtype="int16",
                               callback=lambda data, *_: chunks.append(bytes(data))):
            time.sleep(5)
    except (OSError, ValueError, sd.PortAudioError):
        pass
    finally:
        time.sleep(max(0, deadline - time.monotonic()))
        if previous:
            _control("speaker_restore", [output, previous])
    frames = b"".join(chunks)
    return (frames, rate) if frames.strip(b"\x00") else None


def _announce(name, announcement, mic, voice, *, output):
    """Return None only when a verified call went unanswered."""
    deadline = time.monotonic() + 45
    saw_window = saw_ringing = False
    absent_polls = 0
    previous_status = None
    while True:
        status = _control("connected", name)
        if status != previous_status:
            print(f"WhatsApp alert call state: {status}", flush=True)
            previous_status = status
        saw_window |= status in {"waiting", "unknown", "interrupted", "connected", "ended", "unanswered", "failed"}
        if status == "interrupted":
            saw_ringing = False
        elif status == "waiting":
            saw_ringing = True
        absent_polls = absent_polls + 1 if status == "unavailable" else 0
        if status == "unanswered" or (saw_ringing and (status == "ended" or absent_polls >= 3)):
            return None
        if status in {"ended", "failed"}:
            return f"The call to {name} ended before I could speak the alert."
        if status == "locked":
            return "Your Mac locked during the call. Unlock it and check WhatsApp. The alert wasn't spoken."
        if status == "connected":
            break
        if not saw_window and absent_polls >= 12:
            return f"WhatsApp did not open a verifiable call window for {name}. The alert wasn't spoken."
        # Check the most recent state before ending the call. It may have
        # connected during the final polling interval.
        if time.monotonic() >= deadline:
            ended = _control("end", name)
            if ended == "ended" and status == "waiting":
                return None
            if ended == "ended":
                return f"I ended the call to {name} after waiting for WhatsApp to show it was connected. The alert wasn't spoken."
            return f"WhatsApp didn't show a verified connection to {name}. The alert wasn't spoken."
        time.sleep(0.75)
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
    frames, rate = reply_audio
    try:
        _save_reply(frames, rate)
        saved = True
    except OSError:
        saved = False
    try:
        reply = _transcribe_reply(frames, rate)
    except Exception:
        reply = ""
    if reply:
        return f'{name} replied, “{reply}”'
    if saved and _play_reply():
        return f"I played your alert to {name}. I couldn't make out the reply, so I played the recording."
    if saved:
        return f"I played your alert to {name}. I saved the unclear reply, but couldn't play it back."
    return f"I played your alert to {name}, but couldn't transcribe or save the reply."

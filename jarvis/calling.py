"""Explicit user-initiated WhatsApp voice calls and one-shot spoken alerts."""
import json
import re
import subprocess
import time

from . import keys, whatsapp
from .messages import _load_saved
from .routines import focus_active


def _control(action, contact):
    from .wa_access import call_control
    poster = keys.ensure_poster(require_helper=True)
    if poster == "python":
        return call_control(action, contact)
    if poster == "helper":
        return keys.ask("wa-call " + json.dumps([action, contact]))
    return "unavailable"


# Input name in WhatsApp, output name used by macOS speech.
_ALERT_ROUTES = (("SokujiVirtualAudio", "SokujiVirtualAudio Output"),
                 ("BlackHole 2ch", "BlackHole 2ch"))


def _alert_devices():
    result = subprocess.run(["/usr/bin/say", "-a", "?"], capture_output=True,
                            text=True, timeout=5)
    outputs = {match[1] for match in re.finditer(r"^[ \t]*\d+[ \t]+(.+?)\s*$",
                                                result.stdout, re.M)}
    return [route for route in _ALERT_ROUTES if route[1] in outputs]


def place(contact, announcement=""):
    if focus_active():
        return "WhatsApp is paused in focus mode."
    name = _load_saved().get(contact.casefold(), contact)
    if any(ch.isdigit() for ch in name) and name != contact:
        name = contact
    if announcement:
        routes = _alert_devices()
        if not routes:
            return "Install the Sokuji virtual microphone driver and reopen WhatsApp to enable spoken alerts."
    ready = whatsapp._named_chat(name, "")
    if ready == "missing" and name.casefold() not in whatsapp._EXACT_CHATS:
        people, _ = whatsapp._resolve(contact)
        exact = [person for person in people if person["name"].casefold() == name.casefold()]
        if len(exact) == 1:
            ready = whatsapp._send_to(name, "", person=exact[0], search_first=False)
    if ready != "ready":
        if ready in {"missing", "ambiguous chat"}:
            return f"I need a unique WhatsApp chat named {name} to call."
        return ready
    if not announcement:
        if _control("dial", name) != "pressed":
            return f"I couldn't verify the voice-call control for {name}."
        return f"Requested a WhatsApp voice call to {name}."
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
        if _control("dial", name) != "pressed":
            return f"I couldn't verify the voice-call control for {name}."
        return _announce(name, announcement, mic, output)
    finally:
        _control("restore", [mic, route[len("device "):]])


def _announce(name, announcement, mic, output):
    deadline = time.monotonic() + 45
    while time.monotonic() < deadline:
        if _control("connected", name) == "connected":
            break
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
        with subprocess.Popen(["/usr/bin/say", "-a", output, "--",
                               "This is Jarvis. " + announcement]) as speech:
            while speech.poll() is None:
                if _control("connected", name) != "connected":
                    speech.terminate()
                    return "The call ended before I could confirm the full alert."
                time.sleep(0.3)
            if speech.returncode:
                return "The call connected, but voice playback failed."
        return f"Played your alert into the call with {name}."
    finally:
        _control("end", name)

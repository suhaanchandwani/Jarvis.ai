"""Explicit user-initiated WhatsApp voice calls and one-shot spoken alerts."""
import json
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


def _alert_device():
    # An explicit audio output keeps the alert off the Mac speakers.
    import sounddevice as sd
    for device in sd.query_devices():
        if device["name"] == "BlackHole 2ch" and device["max_output_channels"] >= 1:
            return device["name"]
    return ""


def place(contact, announcement=""):
    if focus_active():
        return "WhatsApp is paused in focus mode."
    name = _load_saved().get(contact.casefold(), contact)
    if any(ch.isdigit() for ch in name) and name != contact:
        name = contact
    if announcement:
        if not _alert_device():
            return "Spoken alerts need BlackHole 2ch on this Mac. Install the virtual audio driver to enable them."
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
    route = _control("route", name)
    if not route.startswith("device "):
        return "WhatsApp couldn't select the virtual microphone for the alert."
    try:
        if _control("microphone", name) != "selected":
            return "I couldn't confirm the alert microphone."
        if _control("dial", name) != "pressed":
            return f"I couldn't verify the voice-call control for {name}."
        return _announce(name, announcement)
    finally:
        _control("restore", route[len("device "):])


def _announce(name, announcement):
    deadline = time.monotonic() + 45
    while time.monotonic() < deadline:
        if _control("connected", name) == "connected":
            break
        time.sleep(0.75)
    else:
        _control("end", name)
        return f"I couldn't confirm that {name} answered. The alert wasn't spoken."
    try:
        if _control("microphone", name) != "selected":
            return "The call microphone changed. The alert wasn't spoken."
        with subprocess.Popen(["/usr/bin/say", "-a", "BlackHole 2ch", "--",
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

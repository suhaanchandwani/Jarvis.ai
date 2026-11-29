"""Everyday Mac controls: volume, screen, clipboard, calendar, trash."""
import os
import re
import subprocess
from datetime import datetime

import psutil

from .mac import osascript, run as mac_run

_emit = None
_phrase = ""

_RISKY = {
    "lockdown": r"lock\s*down|lockdown",
    "shutdown": r"shut\s*down|shutdown|power off",
    "restart": r"restart|reboot",
    "lock": r"\block\b",
    "sleep_display": r"screen off|displaysleep|sleep the (?:display|screen)",
    "screen_off": r"screen off|displaysleep|sleep the (?:display|screen)",
    "trash": r"empty (?:the |my )?trash",
}


def attach(emit=None):
    global _emit
    _emit = emit


def note(text: str):
    """Remember the user's words so a guessed tool call cannot lock the Mac."""
    global _phrase
    _phrase = text or ""


def _user_asked(action: str) -> bool:
    pat = _RISKY.get(action)
    if not pat:
        return True
    return bool(re.search(pat, _phrase or "", re.I))

_CALENDAR = r'''
tell application "Calendar"
    set startOfDay to current date
    set hours of startOfDay to 0
    set minutes of startOfDay to 0
    set seconds of startOfDay to 0
    set endOfDay to startOfDay + (1 * days)
    set linesOut to {}
    repeat with c in calendars
        try
            set evs to (every event of c whose start date ≥ startOfDay and start date < endOfDay)
            repeat with e in evs
                set end of linesOut to (summary of e as string) & " at " & (time string of (start date of e))
            end repeat
        end try
    end repeat
    set AppleScript's text item delimiters to linefeed
    return linesOut as string
end tell
'''


def _volume() -> tuple:
    ok, text = osascript("get volume settings", timeout=6)
    if not ok:
        return None
    volume = re.search(r"output volume:(\d+)", text or "")
    muted = re.search(r"output muted:(true|false)", text or "")
    if not volume:
        return None
    return int(volume.group(1)), (muted.group(1) == "true" if muted else False)


def _set_volume(level: int) -> str:
    level = max(0, min(100, int(level)))
    ok, text = osascript(f"set volume output volume {level} without output muted", timeout=6)
    if not ok:
        return f"I couldn't change the volume. {text}"
    actual = _volume()
    return f"Volume is {actual[0]}." if actual else "I changed the volume but couldn’t verify the level."


def _clipboard() -> str:
    try:
        text = subprocess.check_output(["pbpaste"], text=True, timeout=4)
    except Exception:
        return "I couldn't read the clipboard."
    text = (text or "").strip()
    if not text:
        return "The clipboard is empty."
    if re.search(r"-----BEGIN |PRIVATE KEY|AKIA[0-9A-Z]{16}", text):
        return "There's private text on the clipboard. I won't read it out."
    if len(text) > 400 or text.count("\n") > 8:
        return "The clipboard is a long note. I won't read all of it."
    spoken = re.sub(r"\s+", " ", text)
    if len(spoken) > 180:
        spoken = spoken[:180].rsplit(" ", 1)[0] + "…"
    return f"The clipboard says {spoken}."


def _calendar() -> str:
    ok, text = osascript(_CALENDAR, timeout=18)
    if not ok:
        return "I couldn't read Calendar. Allow Jarvis to control Calendar in Privacy and Security."
    lines = [ln.strip() for ln in (text or "").splitlines() if ln.strip()]
    if not lines:
        return "Nothing on the calendar today."
    if len(lines) == 1:
        return f"Today you have {lines[0]}."
    head = lines[:5]
    extra = len(lines) - len(head)
    spoken = ". ".join(head)
    if extra:
        spoken += f". And {extra} more."
    return f"Today you have {spoken}."


def _screenshot() -> str:
    stamp = datetime.now().strftime("%Y-%m-%d %H-%M-%S")
    path = os.path.expanduser(f"~/Desktop/Jarvis {stamp}.png")
    proc = mac_run(["screencapture", "-x", path], capture_output=True, text=True)
    if proc.returncode != 0 or not os.path.isfile(path):
        return "I couldn't take a screenshot. Allow Jarvis to record the screen."
    return "Screenshot saved on the Desktop."


def desk(action: str, amount: str = "") -> str:
    """Run one Mac control. Music's own volume slider is never touched."""
    action = (action or "").strip().lower().replace(" ", "_")
    if action in _RISKY and not _user_asked(action):
        return "Say that again if you want it. I won't lock or shut down from a guess."
    if action in ("volume_up", "louder"):
        current = _volume()
        if not current:
            return "I couldn't read the volume."
        return _set_volume(current[0] + 12)
    if action in ("volume_down", "quieter"):
        current = _volume()
        if not current:
            return "I couldn't read the volume."
        return _set_volume(current[0] - 12)
    if action in ("volume_set",):
        digits = re.search(r"\d+", amount or "")
        if not digits:
            return "Tell me a volume from 0 to 100."
        return _set_volume(int(digits.group(0)))
    if action in ("volume_mute", "mute"):
        ok, text = osascript("set volume with output muted", timeout=6)
        return "Muted." if ok else f"I couldn't mute. {text}"
    if action in ("volume_unmute", "unmute"):
        ok, text = osascript("set volume without output muted", timeout=6)
        return "Unmuted." if ok else f"I couldn't unmute. {text}"
    if action in ("volume", "volume_status"):
        current = _volume()
        if not current:
            return "I couldn't read the volume."
        level, muted = current
        if muted:
            return f"The volume is muted. The level is {level}."
        return f"The volume is {level}."
    if action == "battery":
        battery = psutil.sensors_battery()
        if battery is None:
            return "This Mac has no battery."
        state = "charging" if battery.power_plugged else "on battery"
        return f"Battery is {battery.percent:.0f} percent, {state}."
    if action == "clipboard":
        return _clipboard()
    if action == "calendar":
        return _calendar()
    if action == "screenshot":
        return _screenshot()
    if action == "lock":
        mac_run(
            ["osascript", "-e", 'tell application "System Events" to keystroke "q" using {control down, command down}'],
            capture_output=True,
        )
        return "Locking the screen."
    if action in ("sleep_display", "screen_off"):
        mac_run(["pmset", "displaysleepnow"], capture_output=True)
        return "Turning the screen off."
    if action == "trash":
        ok, text = osascript('tell application "Finder" to empty trash', timeout=20)
        return "Trash emptied." if ok else f"I couldn't empty the trash. {text}"
    if action == "lockdown":
        if _emit:
            _emit(type="lockdown")
        return "Lockdown."
    if action == "shutdown":
        ok, text = osascript('tell application "System Events" to shut down', timeout=12)
        return "Shutting down." if ok else f"I couldn't shut down. {text}"
    if action == "restart":
        ok, text = osascript('tell application "System Events" to restart', timeout=12)
        return "Restarting." if ok else f"I couldn't restart. {text}"
    return "I don't know that control."

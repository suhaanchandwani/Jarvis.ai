"""Countdown timers. Local fire is the source of truth; Clock is opened when we can."""
import re
import threading
import time
from dataclasses import dataclass, field

from .mac import osascript, run

_emit = None
_lock = threading.Lock()
_items = []  # type: list[_Item]

_WORDS = {
    "a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
    "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10, "eleven": 11,
    "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15, "sixteen": 16,
    "seventeen": 17, "eighteen": 18, "nineteen": 19, "twenty": 20, "thirty": 30,
    "forty": 40, "forty-five": 45, "fifty": 50, "sixty": 60, "ninety": 90,
}

_NUM = r"\d+(?:\.\d+)?|" + "|".join(sorted((_WORDS), key=len, reverse=True))


def attach(emit=None):
    global _emit
    _emit = emit


@dataclass
class _Item:
    seconds: int
    label: str
    ends: float
    timer: threading.Timer = field(repr=False)


def _to_num(token: str) -> float:
    token = (token or "").strip().lower()
    if token in _WORDS:
        return float(_WORDS[token])
    return float(token)


def _unit_seconds(unit: str) -> int:
    u = unit.lower().rstrip("s")
    if u in {"hour", "hr", "h"}:
        return 3600
    if u in {"minute", "min", "m"}:
        return 60
    return 1


def parse_duration(text: str):
    """Return seconds, or None if no duration is in the phrase."""
    t = (text or "").strip().lower()
    # Only the last revision counts. Keep compound units within that revision.
    if re.search(r"\b(?:timer|count[ -]?down)\b", t):
        parts = re.split(r"\b(?:actually|i meant|make that|no instead)\b", t)
        if len(parts) > 1:
            t = "timer " + parts[-1]
    if re.search(r"\bhalf an hour\b|\bhalf hour\b", t):
        return 1800
    if re.search(r"\bquarter of an hour\b|\bquarter hour\b", t):
        return 900
    if re.search(r"\b(an?|one)\s+hour and a half\b", t):
        return 5400

    total = 0.0
    found = False
    patterns = (
        rf"(?P<n>{_NUM})\s+(?P<u>hours?|hrs?|minutes?|mins?|min|seconds?|secs?|sec)\b",
        r"(?P<n>\d+(?:\.\d+)?)(?P<u>hours?|hrs?|minutes?|mins?|seconds?|secs?|h|m|s)\b",
    )
    used = []
    for pat in patterns:
        for m in re.finditer(pat, t, re.I):
            span = m.span()
            if any(span[0] < b and a < span[1] for a, b in used):
                continue
            total += _to_num(m.group("n")) * _unit_seconds(m.group("u"))
            found = True
            used.append(span)
    if found and total >= 1:
        return int(round(total))

    if re.search(r"\b(timer|countdown|count down)\b", t):
        m = re.search(
            r"\b(\d+|one|two|three|four|five|six|seven|eight|nine|ten|"
            r"fifteen|twenty|thirty|forty|forty-five|sixty)\b",
            t,
        )
        if m:
            return int(round(_to_num(m.group(1)) * 60))
    return None


def parse_timer_revision(text: str):
    """Require a duration alone so unrelated follow-ups cannot reset a timer."""
    unit = r"(?:hours?|hrs?|minutes?|mins?|seconds?|secs?|h|m|s)"
    part = rf"(?:{_NUM})\s*{unit}"
    if re.fullmatch(rf"(?:{part}(?: (?:and )?{part})*|half an hour|an hour and a half)(?: instead)?", text, re.I):
        return parse_duration(text)
    return None


def spoken_duration(seconds: int) -> str:
    seconds = int(seconds)
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    parts = []
    if h:
        parts.append(f"{h} hour" + ("s" if h != 1 else ""))
    if m:
        parts.append(f"{m} minute" + ("s" if m != 1 else ""))
    if s and not h:
        parts.append(f"{s} second" + ("s" if s != 1 else ""))
    if not parts:
        parts.append("a moment")
    return " ".join(parts)


def remaining():
    now = time.time()
    with _lock:
        live = [it for it in _items if it.ends > now]
        if not live:
            return None
        it = min(live, key=lambda x: x.ends)
        return {"seconds": max(1, int(round(it.ends - now))), "ends": it.ends,
                "label": it.label, "duration": it.seconds}


def push_state():
    snap = remaining()
    if snap:
        _notify_ui(**snap)
    else:
        _notify_ui(0, "Timer", ends=0)


def _notify_ui(seconds: int, label: str, ends: float = 0.0, duration: int = 0):
    if _emit is None:
        return
    try:
        _emit(
            type="timer",
            seconds=max(0, int(seconds)),
            ends=float(ends) if ends else 0.0,
            label=label or "Timer",
            duration=duration,
        )
    except Exception:
        pass


def _fire(item: _Item):
    with _lock:
        if item not in _items:
            return
        _items.remove(item)
    label = item.label
    push_state()
    osascript(
        'display notification "Time\'s up." with title "Jarvis" sound name "Submarine"'
    )
    if _emit is not None:
        try:
            _emit(type="show", focus=True)
            _emit(type="user", text=label or "Timer")
            _emit(type="reply", text="Time's up.", final=True, timer_finished=True)
            _emit(type="state", value="speaking")
        except Exception:
            pass
    try:
        run(["say", "-v", "Daniel", "-r", "220", "Time's up."], timeout=8)
    except Exception:
        pass
    if _emit is not None:
        try:
            _emit(type="state", value="idle")
            _emit(type="done", source="timer")
        except Exception:
            pass


def set_timer(seconds: int = 0, label: str = "", *, replace_latest=False) -> str:
    try:
        seconds = int(float(seconds))
    except (TypeError, ValueError, OverflowError):
        seconds = 0
    if seconds < 1:
        return "How long should I set it for?"
    if seconds > 24 * 3600:
        return "That's longer than a day. Give me a shorter time."
    label = (label or "Timer").strip() or "Timer"
    item = _Item(seconds=seconds, label=label, ends=time.time() + seconds, timer=None)
    item.timer = threading.Timer(seconds, _fire, args=(item,))
    item.timer.daemon = True
    with _lock:
        if replace_latest:
            previous = next((it for it in reversed(_items) if it.ends > time.time()), None)
            if previous is None:
                return "No timer is running."
            previous.timer.cancel()
            _items.remove(previous)
            item.label = previous.label
        _items.append(item)
        item.timer.start()
        n = len(_items)
    push_state()
    spoken = spoken_duration(seconds)
    if replace_latest:
        return f"Timer updated to {spoken}."
    if n > 1:
        return f"Another timer, {spoken}. Starting now."
    return f"Timer set for {spoken}."


def cancel_timer() -> str:
    with _lock:
        if not _items:
            return "No timer is running."
        for it in _items:
            it.timer.cancel()
        _items.clear()
    _notify_ui(0, "Timer", ends=0)
    return "Timer cancelled."


def timer_status() -> str:
    now = time.time()
    with _lock:
        live = [it for it in _items if it.ends > now]
        if not live:
            return "No timer is running."
        bits = [f"{spoken_duration(max(1, int(it.ends - now)))} left" for it in live]
    if len(bits) == 1:
        return bits[0].capitalize() + "."
    return "Timers: " + "; ".join(bits) + "."


def timer(action: str = "set", seconds: int = 0, label: str = "") -> str:
    act = (action or "set").strip().lower()
    if act in {"cancel", "stop", "clear"}:
        return cancel_timer()
    if act in {"status", "remaining", "left"}:
        return timer_status()
    return set_timer(seconds=seconds, label=label, replace_latest=act == "update")

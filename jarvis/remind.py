"""Create items in Reminders.app and Calendar.app via AppleScript."""
import re
from datetime import datetime, timedelta

from .mac import osascript
from .timer import parse_duration

_WEEK = {
    "monday": 0, "tuesday": 1, "wednesday": 2, "thursday": 3,
    "friday": 4, "saturday": 5, "sunday": 6,
}
_MONTH = (
    "January", "February", "March", "April", "May", "June",
    "July", "August", "September", "October", "November", "December",
)
_AMPM = r"(?:a\.?m\.?|p\.?m\.?)"


def _as_date_script(dt: datetime) -> str:
    # Month must be an AppleScript month constant, not an integer (11 ≠ November).
    secs = dt.hour * 3600 + dt.minute * 60 + dt.second
    return (
        f"set d to (current date)\n"
        f"set time of d to 0\n"
        f"set year of d to {dt.year}\n"
        f"set month of d to {_MONTH[dt.month - 1]}\n"
        f"set day of d to {dt.day}\n"
        f"set time of d to {secs}\n"
    )


def _ampm_hour(hour: int, ampm: str) -> int:
    if ampm.startswith("p") and hour < 12:
        return hour + 12
    if ampm.startswith("a") and hour == 12:
        return 0
    return hour


def _clock(hour: int, minute: int, ampm: str, now: datetime, day: datetime, pinned: bool):
    minute = min(59, max(0, minute))
    if hour >= 24:
        hour = 23
    if ampm:
        hour = _ampm_hour(hour, ampm)
    elif hour <= 12:
        # Bare "at 5" → next future 5am/5pm. "today" still prefers later today.
        h12 = 0 if hour == 12 else hour
        cands = [h12, h12 + 12] if hour != 0 else [0]
        picked = None
        for h in cands:
            trial = day.replace(hour=h, minute=minute, second=0, microsecond=0)
            if trial > now - timedelta(minutes=1):
                picked = h
                break
        hour = picked if picked is not None else cands[-1]
    hour = min(23, hour)
    out = day.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if out <= now - timedelta(minutes=1) and not pinned:
        out += timedelta(days=1)
    return out


def parse_when(text: str, now: datetime = None):
    """Best-effort due/start time, or None."""
    now = now or datetime.now()
    t = (text or "").strip().lower()
    if not t:
        return None

    if re.search(r"\b(in|after)\b", t):
        secs = parse_duration(t)
        if secs:
            return now + timedelta(seconds=secs)

    day = now
    pinned = False
    if re.search(r"\btoday\b", t):
        pinned = True
    elif re.search(r"\btomorrow\b", t):
        day = (now + timedelta(days=1)).replace(hour=9, minute=0, second=0, microsecond=0)
        pinned = True
    elif re.search(r"\btonight\b", t):
        day = now.replace(hour=20, minute=0, second=0, microsecond=0)
        if day <= now:
            day += timedelta(days=1)
        pinned = True
    elif re.search(r"\bthis evening\b", t):
        day = now.replace(hour=19, minute=0, second=0, microsecond=0)
        if day <= now:
            day += timedelta(days=1)
        pinned = True
    else:
        m = re.search(
            r"\b(next\s+)?(monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b",
            t,
        )
        if m:
            target = _WEEK[m.group(2)]
            delta = (target - now.weekday()) % 7
            if delta == 0:
                delta = 7 if m.group(1) or now.hour >= 18 else 0
            if m.group(1) and delta == 0:
                delta = 7
            day = (now + timedelta(days=delta)).replace(hour=9, minute=0, second=0, microsecond=0)
            pinned = True

    hour = None
    minute = 0
    ampm = ""
    # 5:30pm, 5.30 pm, 5-30p.m. — must beat a greedy "30pm" match.
    hm = re.search(
        rf"\b(?:at\s+)?(\d{{1,2}})[:.\-](\d{{2}})\s*({_AMPM})?\b",
        t,
    )
    if hm:
        hour, minute = int(hm.group(1)), int(hm.group(2))
        ampm = (hm.group(3) or "").lower()
    else:
        hm = re.search(rf"\b(?:at\s+)?(\d{{1,2}})\s*({_AMPM})\b", t)
        if hm:
            hour = int(hm.group(1))
            ampm = hm.group(2).lower()
        else:
            hm = re.search(r"\bat\s+(\d{1,2})\b", t)
            if hm:
                hour = int(hm.group(1))

    if hour is not None:
        return _clock(hour, minute, ampm, now, day, pinned)

    if pinned and re.search(
        r"\btomorrow\b|\btonight\b|\bevening\b|\bmonday\b|\btuesday\b|"
        r"\bwednesday\b|\bthursday\b|\bfriday\b|\bsaturday\b|\bsunday\b",
        t,
    ):
        return day
    return None


def parse_title(text: str) -> str:
    t = (text or "").strip()
    t = re.sub(
        r"^(hey |ok |okay |hi )?jarvis[,.]?\s*",
        "",
        t,
        flags=re.I,
    )
    t = re.sub(
        r"^(please\s+)?(can you |could you |would you )?(please\s+)?",
        "",
        t,
        flags=re.I,
    )
    t = re.sub(
        r"^(set |add |create |make |put )?(a |an )?(new )?"
        r"(reminder|event|appointment|meeting|calendar event)(\s+for)?\s+",
        "",
        t,
        flags=re.I,
    )
    t = re.sub(r"^(put|add|create|make|set)\s+", "", t, flags=re.I)
    t = re.sub(r"^remind me to\s+", "", t, flags=re.I)
    t = re.sub(r"^remind me\s+", "", t, flags=re.I)
    t = re.sub(r"^(to |that i (need to |have to |should ))", "", t, flags=re.I)
    t = re.sub(
        r"(?:\s+|^)(?:in|after|at|on|tomorrow|tonight|this evening|today|next)(?:\s+\d|\s+\w+).*$",
        "",
        t,
        flags=re.I,
    )
    t = re.sub(r"\s+\b(today|tonight|tomorrow)\s*$", "", t, flags=re.I)
    t = re.sub(
        r"\s+(on )?(my )?(calendar|reminders app|reminders|the calendar)\s*$",
        "",
        t,
        flags=re.I,
    )
    t = t.strip(" .,:;-")
    if not t or t.lower() in {"tomorrow", "tonight", "today", "this"}:
        return "Reminder"
    return t


def _apple_date_ok(kind: str, script: str) -> tuple:
    return osascript(script, timeout=20)


def add_reminder(title: str, when: datetime = None) -> str:
    title = (title or "Reminder").replace('"', '\\"')[:200]
    body = _as_date_script(when) if when else ""
    due = (
        "set due date of r to d\n"
        "try\n"
        "    set remind me date of r to d\n"
        "end try"
        if when else ""
    )
    ok, text = osascript(f'''
tell application "Reminders"
    {body}
    set r to make new reminder with properties {{name:"{title}"}}
    {due}
end tell
''')
    if not ok:
        return (
            f"Couldn't add that to Reminders: {text}. "
            "Allow Terminal to control Reminders in Privacy & Security > Automation."
        )
    if when:
        return f"Reminder set: {title}, {when.strftime('%-I:%M %p on %-d %b')}."
    return f"Reminder set: {title}."


def add_event(title: str, when: datetime, minutes: int = 60) -> str:
    title = (title or "Event").replace('"', '\\"')[:200]
    end = when + timedelta(minutes=max(15, int(minutes or 60)))
    ok, text = osascript(f'''
{_as_date_script(when)}
set startDate to d
set endDate to startDate + {max(15, int(minutes or 60)) * 60}
tell application "Calendar"
    set cal to first calendar
    tell cal
        make new event with properties {{summary:"{title}", start date:startDate, end date:endDate}}
    end tell
end tell
''')
    if not ok:
        return (
            f"Couldn't add that to Calendar: {text}. "
            "Allow Terminal to control Calendar in Privacy & Security > Automation."
        )
    return f"On your calendar: {title}, {when.strftime('%-I:%M %p on %-d %b')}."


def schedule(kind: str = "reminder", title: str = "", when: str = "", minutes: int = 60) -> str:
    kind = (kind or "reminder").strip().lower()
    title = (title or "").strip() or "Reminder"
    when_dt = None
    if isinstance(when, datetime):
        when_dt = when
    elif when:
        try:
            when_dt = datetime.fromisoformat(when)
        except ValueError:
            when_dt = parse_when(when)
    if kind in {"event", "calendar", "appointment", "meeting"}:
        if when_dt is None:
            return "When should I put that on the calendar?"
        return add_event(title, when_dt, minutes=minutes)
    return add_reminder(title, when_dt)


def looks_like_schedule(text: str) -> bool:
    t = (text or "").lower()
    if re.search(r"\b(calendar|appointment|on my calendar)\b", t):
        return True
    if re.search(r"\b(add|create|make|put)\b.+\b(event|meeting)\b", t):
        return True
    if re.search(r"\b(set |add |create |make )?(a |an )?reminder\b", t):
        return True
    if re.search(r"\bremind me to\b", t):
        return True
    return False


overlay_source = ""
_PAGE = r"""
function run(argv) {
    ObjC.import('AppKit')
    let id = ObjC.unwrap($.NSWorkspace.sharedWorkspace.frontmostApplication.bundleIdentifier)
    if (id.startsWith('com.rupesh.jarvis')) id = argv[0]
    if (!id || id.startsWith('com.rupesh.jarvis')) return ''
    const app = Application(id)
    if (!app.running()) return ''
    let title = '', url = ''
    if (id === 'com.apple.Safari') {
        const tab = app.windows[0].currentTab
        title = tab.name(); url = tab.url()
    } else if (['com.google.Chrome','com.brave.Browser','com.microsoft.edgemac','company.thebrowser.Browser'].includes(id)) {
        const tab = app.windows[0].activeTab
        title = tab.title(); url = tab.url()
    } else if (id === 'com.apple.Preview') {
        const doc = app.documents[0]
        title = doc.name()
        try { url = doc.path().toString() } catch (_) {}
    } else {
        const process = Application('System Events').applicationProcesses.whose({bundleIdentifier:id})()[0]
        title = process.windows[0].name()
    }
    return JSON.stringify([title, url])
}
"""


def save_page(request):
    import json
    from pathlib import Path
    after_dinner = "after dinner" in request.lower()
    when = parse_when(request.lower().replace("after dinner", "at 8 pm") if after_dinner else request)
    tail = re.search(r"(?:finish|read|revisit) this(?: page)?\s+(.+)", request, re.I)
    if tail and not when and tail[1].casefold() != "later":
        return "What time should I remind you to revisit this page?"
    ok, result = osascript(_PAGE, [overlay_source], language="JavaScript", timeout=6)
    try:
        title, url = json.loads(result) if ok else ("", "")
    except (TypeError, ValueError):
        return "I couldn't identify the open page."
    if not title:
        return "I couldn't identify the open page."
    if url.startswith("/"):
        url = Path(url).as_uri()
    if not url.startswith(("https://", "http://", "file://")):
        url = ""
    args = ["Revisit " + title[:160], url, when.isoformat() if when else ""]
    ok, _ = osascript("""
function run(argv) {
    const app = Application('Reminders')
    const props = {name:argv[0], body:argv[1]}
    if (argv[2]) props.remindMeDate = props.dueDate = new Date(argv[2])
    app.defaultList.reminders.push(app.Reminder(props))
    return 'saved'
}
""", args, language="JavaScript")
    if not ok:
        return "I couldn't save the page to Reminders."
    timing = when.strftime(" for %-I:%M %p on %-d %b") if when else ""
    return f"Saved {title[:70]}{timing}" + (" with its link." if url else ".")

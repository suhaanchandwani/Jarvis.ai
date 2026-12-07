"""Correct names Whisper usually mangles."""
import difflib
import re
from . import config
from .intent import is_track_navigation
from .mac import osascript

_NAME_CACHE = None
_STOP = {
    "message", "text", "imessage", "sms", "send", "play", "pause", "that", "saying",
    "please", "tell", "the", "my", "to", "a", "on", "and", "hi", "hello", "hey",
    "jarvis", "apple", "music", "whats", "what's", "time", "song", "track",
}

_PHONETIC = [
    (re.compile(r"\b(?:what\s*sap+|what'?s\s*app|whats\s*app|what's up app)\b", re.I), "WhatsApp"),
    (re.compile(r"\b(?:mom|mumma|ma'am|mam)\b", re.I), "Mum"),
    (re.compile(r"\b(?:pops|papa)\b", re.I), "Pops"),
    (re.compile(r"\bi\s*message\b", re.I), "iMessage"),
    (re.compile(r"\bpassion\s*fruits?\b", re.I), "Passionfruit"),
    (re.compile(r"\b(?:solar|sola|so were|solemn)\s+(?:eclipse|eclipses|clips|clipse)\b", re.I), "Solar Eclipse"),
    (re.compile(r"\bdie\s+tryin[g']?\b", re.I), "Die Trying"),
    (re.compile(r"\bgymat\b", re.I), "gym at"),
    (re.compile(r"\bgimat\b", re.I), "gym at"),
]

_CONTACT_NAMES = r'''
function run() {
  const Contacts = Application("Contacts");
  return Contacts.people.name().filter(Boolean).join("\n");
}
'''


def contact_names():
    global _NAME_CACHE
    if _NAME_CACHE is not None:
        return _NAME_CACHE
    names = {"Mum"}
    try:
        from .messages import _load_saved
        saved = _load_saved()
        names.update(saved.keys())
        for v in saved.values():
            names.add(v)
            names.add(v.split()[0])
    except Exception:
        pass
    try:
        ok, text = osascript(_CONTACT_NAMES, timeout=40, language="JavaScript")
        if ok and text:
            for n in text.splitlines():
                n = n.strip()
                if n:
                    names.add(n)
                    names.add(n.split()[0])
    except Exception:
        pass
    _NAME_CACHE = sorted({n for n in names if n}, key=len, reverse=True)
    return _NAME_CACHE


def whisper_prompt():
    return f"{config.WHISPER_PROMPT} {config.LOCAL.get('speech_hint', '')}".strip()


def correct(text: str) -> str:
    if not text:
        return text
    if is_track_navigation(text):
        return text
    out = text
    for pattern, name in config.LOCAL.get("speech_replacements", []):
        out = re.sub(pattern, name, out, flags=re.I)
    for rx, name in _PHONETIC:
        out = rx.sub(name, out)
    if re.match(r"^(?:(?:hey )?jarvis[, ]+)?(?:(?:could|can|would) you )?(?:please )?(?:play|put on|queue)\b", out, re.I):
        return _collapse_play(out)
    firsts = []
    fulls = []
    for n in contact_names():
        parts = n.split()
        if len(parts) >= 2:
            fulls.append(n)
        if parts and len(parts[0]) >= 4:
            firsts.append(parts[0])
    words = out.split()
    rebuilt = []
    i = 0
    while i < len(words):
        matched = None
        consumed = 1
        for width in (2, 1):
            if i + width > len(words):
                continue
            parts = words[i:i + width]
            if any(p.lower().strip(".,!?") in _STOP for p in parts):
                continue
            span = " ".join(parts)
            if len(span) < 5:
                continue
            pool = fulls if width >= 2 else firsts
            hit = difflib.get_close_matches(span, pool, n=1, cutoff=0.82)
            if hit:
                matched = hit[0] if width >= 2 else hit[0]
                consumed = width
                break
        rebuilt.append(matched if matched else words[i])
        i += consumed if matched else 1
    return _correct_song(" ".join(rebuilt))


def _collapse_play(text: str) -> str:
    """Keep the last 'play …' clause so a garbled prefix cannot steal the title."""
    bits = [b.strip() for b in re.split(r"[.!?]+\s*", text or "") if b.strip()]
    plays = [b for b in bits if re.match(r"^(play|put on)\b", b, re.I)]
    if len(plays) >= 2:
        return plays[-1]
    if len(plays) == 1 and len(bits) > 1:
        return plays[-1]
    return text


def _correct_song(text: str) -> str:
    text = _collapse_play(text)
    if is_track_navigation(text):
        return text
    m = re.match(r"^(play|put on)\s+(?:the song\s+)?(.+)$", text or "", re.I)
    if not m:
        return text
    rest = re.sub(r"\s+on apple music$", "", m.group(2), flags=re.I).strip()
    if re.fullmatch(
        r"(?:my )?(?:favourite|favorite)s?(?: songs)?|music|a song|something",
        rest,
        re.I,
    ):
        return text
    try:
        from .music import closest_title
        hit = closest_title(rest)
    except Exception:
        hit = None
    if not hit:
        return text
    return f"{m.group(1)} {hit}"

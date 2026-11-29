"""Human spoken lines — never tool dumps or player-state jargon."""
import re


def flavor(text: str) -> str:
    if not text:
        return "Ok."
    raw = "\n".join(
        ln for ln in text.strip().splitlines()
        if "MallocStackLogging" not in ln and "no_footprint" not in ln
    ).strip()
    if not raw:
        return "Ok."
    agreed = bool(re.match(
        r"^(?:yes[,.]?\s*)?(?:of course|sure|absolutely|right away|certainly)\b",
        raw,
        re.I,
    ))
    raw = re.sub(
        r"^(?:yes[,.]?\s*)?(?:of course|sure|absolutely|right away|certainly)[,.]?\s*",
        "",
        raw,
        flags=re.I,
    ).strip()
    if agreed and not raw:
        return "I didn't catch that."
    if not raw:
        return "Ok."
    low = raw.lower()
    if re.search(r"\[intent\]|check_whatsapp\s*\(|send_message\s*\(|body\s*=", raw):
        return "Ok."
    if any(w in low for w in ("couldn't", "error", "allow ", "grant ", "failed", "refused")):
        return raw
    if low.startswith("whatsapp photo sent"):
        return "Ok."
    if low.startswith("deleted the picture for everyone"):
        return "Ok."
    if low.startswith("whatsapp message sent"):
        if re.search(r"\b(picture|photo|image|pic)\b", low):
            return raw
        if "couldn't" in low or "did not send" in low:
            return raw
        return "Ok."
    if re.match(r"(imessage |sms |message |text )sent to ", low):
        return "Ok."
    m = re.match(
        r"(?:playing\s+)?(.+?)\s+by\s+(.+?)(?:\s+from\s+.+?)?(?:\.?\s*state:\s*\w+)?\.?\s*$",
        raw,
        re.I,
    )
    if m and "state:" in low:
        return f"Playing {m.group(1).strip()} by {m.group(2).strip()}."
    if re.match(r"playing song by artist\.?$", low):
        return ""
    if low.startswith("playing "):
        raw = re.sub(r"\s*state:\s*\w+\.?", "", raw, flags=re.I)
        # Drop a trailing "from <album>" after the artist. Do not cut a title that contains "from".
        raw = re.sub(r"(\sby\s+.+?)\s+from\s+[^.]+$", r"\1", raw, flags=re.I)
        return raw.rstrip(".") + "."
    if "dark mode is off" in low:
        return "Light mode is on."
    if "dark mode is on" in low:
        return "Dark mode is on."
    if low.startswith("it's ") and "m." in low:
        return raw.rstrip(".") + "."
    raw = re.sub(r"\s*state:\s*\w+\.?", "", raw, flags=re.I).strip()
    if raw.endswith("."):
        return raw
    return raw

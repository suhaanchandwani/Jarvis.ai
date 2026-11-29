"""Local writing-style summaries derived from outgoing WhatsApp messages."""
import argparse
from collections import Counter
import json
from pathlib import Path
import re
import statistics
from tempfile import NamedTemporaryFile

PROFILE = Path.home() / "Library/Application Support/Jarvis/whatsapp-style.json"
_EMOJI = re.compile(
    r"[\U0001F1E6-\U0001F1FF]{2}|[#*0-9]\ufe0f?\u20e3|"
    r"[\U0001F300-\U0001FAFF\u2600-\u27BF]\ufe0f?"
    r"[\U0001F3FB-\U0001F3FF]?(?:\u200d[\U0001F300-\U0001FAFF\u2600-\u27BF]\ufe0f?"
    r"[\U0001F3FB-\U0001F3FF]?)*"
)
_EXPORT = re.compile(
    r"^\[?\d{1,4}[./-]\d{1,2}[./-]\d{1,4},?\s+"
    r"\d{1,2}:\d{2}(?::\d{2})?(?:\s*[AP]M)?(?:\]\s+|\s+-\s+)(.*)$",
    re.I,
)


def export_messages(text, sender):
    """Read only the selected author's messages from a WhatsApp text export."""
    prefix = sender.strip() + ": "
    active = None
    for line in text.splitlines():
        line = line.lstrip("\ufeff\u200e\u200f")
        match = _EXPORT.match(line)
        if match:
            if active:
                yield "\n".join(active)
            payload = match[1]
            active = [payload[len(prefix):]] if payload.startswith(prefix) else None
        elif active is not None:
            active.append(line)
    if active:
        yield "\n".join(active)


def learn(messages):
    samples = [
        message.strip() for message in messages
        if message.strip() and not message.strip().startswith("<")
        and message.strip().lower() not in {"media omitted", "this message was deleted"}
    ][-150:]
    if len(samples) < 3:
        return len(samples)
    emojis = [_EMOJI.findall(message) for message in samples]
    letters = [match[0] for message in samples if (match := re.search(r"[^\W\d_]", message))]
    total = len(samples)
    summary = {
        "sample_count": total,
        "typical_words": statistics.median(len(message.split()) for message in samples),
        "lowercase_openings_percent": round(100 * sum(c.islower() for c in letters) / max(1, len(letters))),
        "ends_with_period_percent": round(100 * sum(message.endswith(".") for message in samples) / total),
        "messages_with_emoji_percent": round(100 * sum(bool(items) for items in emojis) / total),
        "frequent_emojis": [emoji for emoji, _ in Counter(e for items in emojis for e in items).most_common(8)],
    }
    PROFILE.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(mode="w", encoding="utf-8", dir=PROFILE.parent, delete=False) as file:
        json.dump(summary, file, ensure_ascii=False)
    Path(file.name).replace(PROFILE)
    return total


def learn_reply(body):
    """Keep style signals from answers the owner actually typed."""
    summary = profile()
    lengths = summary.get("recent_reply_lengths", [])
    lengths = (lengths + [len(body.split())])[-24:]
    summary["recent_reply_lengths"] = lengths
    summary["typical_words"] = statistics.median(lengths)
    if re.fullmatch(r"(?:ok(?:ay)?|kk|alright|cool|got it|sounds good)[.! ]*", body, re.I):
        summary["acknowledgement"] = body
    PROFILE.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(mode="w", dir=PROFILE.parent, delete=False) as file:
        json.dump(summary, file)
    Path(file.name).replace(PROFILE)


def plain_reply(text):
    """Generated chat should never introduce an unsolicited emoji."""
    text = _EMOJI.sub("", text)
    text = re.sub(r"[\u2300-\u23ff\u2b00-\u2bff\u2194-\u21ff\ufe0f\u200d]", "", text)
    return re.sub(r"[ \t]+", " ", text).strip()


def profile():
    try:
        return json.loads(PROFILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("export", type=Path)
    parser.add_argument("--sender", required=True, help="Your exact author name in the export")
    args = parser.parse_args()
    count = learn(export_messages(args.export.read_text(encoding="utf-8-sig"), args.sender))
    print(f"Learned from {count} outgoing messages." if count >= 3 else "Found fewer than three outgoing messages for that sender.")

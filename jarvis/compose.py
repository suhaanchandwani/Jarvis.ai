"""Write a WhatsApp-ready explanation when the user asks Jarvis to explain something to someone."""
import json
import re
import requests

from . import chat_style, config

_SYSTEM = (
    "You are Jarvis writing a WhatsApp message for the user to send. "
    "Explain the topic in two or three short paragraphs of plain text. "
    "Be concrete and useful. Write as the sender in natural chat language. "
    "No markdown, no bullet lists, no numbered lists, no headings, no URLs. "
    "Use emojis when the sender asks for them or when they fit their style and the context. "
    "If the topic is how to build something like Jarvis, stick to this real stack only: "
    "Python on a Mac, a wake word or Option-Space push-to-talk, Whisper large-v3-turbo for "
    "speech-to-text, Qwen 2.5 7B through Ollama for thinking, Kokoro for speech, "
    "and AppleScript or Accessibility to drive Music, WhatsApp, and Contacts. "
    "Do not invent cloud APIs, Claude, ChatGPT, or Google speech services for that topic. "
    "Keep it roughly 120 to 220 words."
)

_QUESTION = (
    "Turn a reported question into one casual WhatsApp question from the sender to the recipient. "
    "Use everyday words and direct phrasing, with normal grammar and natural contractions. "
    "Preserve the original tense, time, people, and meaning. A yes/no question must stay yes/no. "
    "Use 'you' or 'your' for the recipient, even if the sender referred to them as he or she. Use those words only for the "
    "recipient. Keep pronouns referring to other people intact. Do not add a greeting, emoji, "
    "explanation, or any detail. Output only the question, without quotes. "
    "Examples: 'if he was called by the tutor' becomes 'Did the tutor call you?' "
    "'when he got home' becomes 'When did you get home?' "
    "'when he is coming back' becomes 'When are you coming back?' "
    "'what he thinks of it' becomes 'What do you think of it?' "
    "'what happened with Jordan' becomes 'What happened with Jordan?' "
    "'if Jordan told him why she quit' becomes 'Did Jordan tell you why she quit?'"
)

_PAST_VERBS = {
    "came": "come", "got": "get", "went": "go", "left": "leave",
    "said": "say", "saw": "see", "sent": "send", "called": "call",
    "arrived": "arrive", "received": "receive", "finished": "finish",
}


def _simple_question(topic: str) -> str:
    lead = re.match(r"^(if|whether|why|how|what|when|where|who)\s+(.+)$", topic, re.I)
    if not lead:
        return ""
    word, clause = lead.groups()
    prefix = "" if word.lower() in {"if", "whether"} else word.lower() + " "
    passive = re.fullmatch(r"(?:he|she) was called by (.+)", clause, re.I)
    if passive and not prefix:
        return f"Did {passive[1]} call you?"
    statement = re.fullmatch(r"(he|she|they|you|(?:his|her|their|your) [\w-]+) ([\w]+)(?: (.+))?", clause, re.I)
    if not statement:
        return ""
    subject, verb, rest = statement.groups()
    subject = "your " + subject.split(" ", 1)[1] if " " in subject else "you"
    verb = verb.lower()
    auxiliary = {
        "is": "are", "was": "were", "has": "have", "does": "do",
    }.get(verb, verb) if subject == "you" else verb
    if verb in {"am", "are", "is", "was", "were", "can", "could", "will", "would", "should"}:
        if not rest and not (prefix and verb in {"am", "are", "is", "was", "were"}):
            return ""
    elif verb in {"has", "have", "had"}:
        if not rest or not re.match(
            r"(?:(?:already|just|ever|never|still) )*(?:\w+(?:ed|en)|been|gone|got|left|come|done|seen|sent|said)\b",
            rest, re.I,
        ):
            return ""
    elif verb in {"want", "wants"} and rest:
        auxiliary = "do" if subject == "you" else "does"
        rest = "want " + rest
    elif verb in _PAST_VERBS:
        auxiliary = "did"
        rest = " ".join(part for part in (_PAST_VERBS[verb], rest) if part)
    else:
        return ""
    draft = prefix + " ".join(part for part in (auxiliary, subject, rest) if part) + "?"
    return draft[0].upper() + draft[1:]


def write_message(topic: str, *, short: bool = False) -> str:
    topic = re.sub(r"\s+", " ", (topic or "").strip())
    if not topic:
        return ""
    profile = chat_style.profile()
    if short and (direct := _simple_question(topic)):
        return direct[0].lower() + direct[1:] if profile.get("lowercase_openings_percent", 0) > 50 else direct
    system = _QUESTION if short else _SYSTEM
    if profile:
        system += " Match capitalization and brevity naturally. A low emoji percentage means most messages have none. Keep names, tense and intent intact."
        system += " Use this aggregate writing-style profile: " + json.dumps(profile, ensure_ascii=False)
    try:
        r = requests.post(
            f"{config.OLLAMA_URL}/api/chat",
            json={
                "model": config.LLM_MODEL,
                "stream": False,
                "keep_alive": config.OLLAMA_KEEP_ALIVE,
                "options": {
                    "temperature": 0 if short else 0.4,
                    "num_ctx": 4096,
                    "num_predict": 60 if short else 420,
                    "num_gpu": 99,
                },
                "messages": [
                    {"role": "system", "content": system},
                    {
                        "role": "user",
                        "content": topic,
                    },
                ],
            },
            timeout=12 if short else 90,
        )
        r.raise_for_status()
        raw = ((r.json().get("message") or {}).get("content") or "").strip()
    except Exception:
        return ""
    if not re.search(r"\b(?:use|include|add|with)\b.{0,18}\bemoji", topic, re.I):
        raw = chat_style.plain_reply(raw)
    raw = re.sub(r"[*_`#>]+", "", raw)
    raw = re.sub(r"^\s*[-•]\s*", "", raw, flags=re.M)
    raw = re.sub(r"\n{3,}", "\n\n", raw).strip()
    if not raw:
        return ""
    if short:
        if re.match(r"^(?:if|whether)\b", topic, re.I) and re.match(
            r"^(?:who|what|when|where|why|how|which)\b", raw, re.I
        ):
            return ""
        if (not raw.endswith("?") or raw.count("?") != 1 or "\n" in raw
                or re.search(r"[.!]\s+|[“”\"]|^(?:if|whether|ask|hey|hi|hello|"
                             r"do you know (?:if|whether)|could you (?:please )?tell me)\b", raw, re.I)
                or len(raw) > len(topic) + 30):
            return ""
        if profile.get("lowercase_openings_percent", 0) > 50 and re.match(
            r"(?:am|are|can|could|did|do|does|has|have|how|is|was|were|what|when|where|which|who|why|will|would)\b",
            raw, re.I
        ):
            raw = raw[0].lower() + raw[1:]
        return raw
    words = raw.split()
    if len(words) > 280:
        raw = " ".join(words[:280]).rstrip(",;:") + "."
    return raw

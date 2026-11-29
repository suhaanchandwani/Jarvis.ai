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
    "Python on a Mac, a wake word or Option-Space push-to-talk, Whisper Small for "
    "speech-to-text, Qwen 2.5 7B through Ollama for thinking, Kokoro for speech, "
    "and AppleScript or Accessibility to drive Music, WhatsApp, and Contacts. "
    "Do not invent cloud APIs, Claude, ChatGPT, or Google speech services for that topic. "
    "Keep it roughly 120 to 220 words."
)


def write_message(topic: str, *, short: bool = False) -> str:
    topic = re.sub(r"\s+", " ", (topic or "").strip())
    if not topic:
        return ""
    profile = chat_style.profile()
    if short and not profile:
        return topic
    system = (
        "Polish an already written WhatsApp question in the sender's voice. Keep the original "
        "meaning, names and details. Return one direct question only, with no quotes or greeting. "
        "Use emoji only if it suits the context and matches the style profile."
        if short else _SYSTEM
    )
    if profile:
        system += " Match capitalization and brevity naturally. A low emoji percentage means most messages have none. Keep names, tense and intent intact."
        system += " Use this aggregate writing-style profile: " + json.dumps(profile, ensure_ascii=False)
    try:
        r = requests.post(
            f"{config.OLLAMA_URL}/api/chat",
            json={
                "model": config.LLM_MODEL,
                "stream": False,
                "options": {
                    "temperature": 0.4,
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
        return topic if short else ""
    if not re.search(r"\b(?:use|include|add|with)\b.{0,18}\bemoji", topic, re.I):
        raw = chat_style.plain_reply(raw)
    raw = re.sub(r"[*_`#>]+", "", raw)
    raw = re.sub(r"^\s*[-•]\s*", "", raw, flags=re.M)
    raw = re.sub(r"\n{3,}", "\n\n", raw).strip()
    if not raw:
        return ""
    if short:
        return raw if raw.count("?") == 1 and "\n" not in raw and len(raw) <= len(topic) + 30 else topic
    words = raw.split()
    if len(words) > 280:
        raw = " ".join(words[:280]).rstrip(",;:") + "."
    return raw

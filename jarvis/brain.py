import json
import os
import re
import time
import requests
from . import config, intent
from .maths import calculate
from .tools import TOOL_SCHEMAS, call_tool
from .wit import flavor

_MESSAGE_TOOLS = {
    "check_whatsapp", "send_message", "find_contact", "save_contact",
}

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_LEGACY_MEM = os.path.join(_ROOT, "data", "chat.json")
_MEM = os.path.expanduser("~/Library/Application Support/Jarvis/chat.json")
_KEEP = 36

# Only real questions. A relative clause ("a robot who learns") is not one.
_QVERB = r"is|are|was|were|did|does|do|won|has|have|had|will|can|could"
_FACT = re.compile(
    rf"(?:"
    rf"^(?:who|what|when|where|why|how|which|can|could|should|does|do|is|are|will)\b|"
    rf"\b(?:who|what|when|where|which)\s+(?:{_QVERB})\b|"
    rf"\b(?:why|how)\s+(?:{_QVERB}|many|much|old|long|far|tall)\b|"
    rf"\b(?:look up|look it up|search(?: for)?|google|wikipedia|latest|"
    rf"news|right now|score|standings|weather|price of|stock price|"
    rf"population|president of|prime minister|capital of|happened|"
    rf"is it possible|does it work|can i use|compatible|compatibility|"
    rf"system requirements|supported|sidecar|touchscreen|"
    rf"second(?:ary)? (?:monitor|display|screen))\b|"
    rf"\bcurrent(?:ly)?\b"
    rf")",
    re.I,
)
_WORLD = re.compile(
    r"\b(ipad|iphone|macbook|macos|ios|ipados|sidecar|airplay|"
    r"universal control|apple pencil|touchscreen|monitor|display|"
    r"compatible|requirements|firmware|driver|work with|used as)\b",
    re.I,
)
_CREATIVE = re.compile(
    r"\b(story|joke|poem|lyrics|write|compose|draft|imagine|pretend|roleplay|"
    r"make up|fiction)\b",
    re.I,
)
_SMALLTALK = re.compile(
    r"^(how are you|how'?s it going|what'?s up|who are you|what are you|"
    r"what can you do|how do you work|who (created|made|built) you|"
    r"who'?s your creator|what is love|hello world|meaning of life)\b",
    re.I,
)
_NO_WEB = re.compile(
    r"\b(message|text|whatsapp|imessage|sms|play|pause|skip|music|"
    r"dark mode|what time|open |launch |remind|timer|countdown|"
    r"calendar|appointment|meeting|gmail|e-?mail|inbox)\b",
    re.I,
)
_MATH = re.compile(
    r"(?:"
    r"\d+\s*[\+\-×x*/÷^%]\s*\d+|"
    r"\b(calculate|compute|maths?|algebra|geometry|trigonometry|calculus|"
    r"equation|derivative|integral|fraction|percentage|percent of|"
    r"square root|times table|pythagoras|quadratic|simultaneous|"
    r"divided by|multipl(?:y|ied)|plus|minus|"
    r"solve\b|work out\b)|"
    r"\bwhat(?:'s| is) \d|"
    r"\bhow (?:do|does|would|can) (?:i|you|we) (?:solve|calculate|simplify|work)"
    r")",
    re.I,
)
_FOLLOW = re.compile(
    r"^(?:and|also|why|how|explain|what about|then|so|ok so|wait|"
    r"the next|again|simpler|in simple|break (?:it|that) down|"
    r"what if|same but|that|this one|those|it|okay but)\b",
    re.I,
)
_ANSWER_SYSTEM = (
    "Answer from the notes as Jarvis: dry, precise, British. "
    "For a yes-or-no or how-to question, lead with the answer, then the useful catch "
    "in up to four spoken sentences, 90 words. "
    "Prefer Apple Support over blogs if they disagree. "
    "If a newer OS is required, say which. "
    "No markdown, no lists, no URLs, no page titles. "
    "Never say 'according to', 'search results', 'Wikipedia', or 'notes'. "
    "If the notes do not contain the answer, say you could not find that."
)
_SCREEN_SYSTEM = (
    "You can see the user's Mac. The notes are the screen, top to bottom, with the app "
    "and window named first. Answer only from that. Quote exact errors, titles, names, "
    "and numbers. If they ask what is on screen, say the app and the main content in "
    "two or three spoken sentences. For code, forms, or messages, say what they are "
    "looking at and the important bit. No markdown, no lists, no URLs. "
    "Sound like Jarvis: dry, precise, British. Never mention OCR or screen capture."
)
_MATH_SYSTEM = (
    "You are Jarvis tutoring maths aloud. Be exact. "
    "Give the answer first, then explain why in a few short spoken steps: first, then, so. "
    "No markdown, no bullet lists, no LaTeX, no symbols like \\frac. "
    "Say 'squared' not '^2', 'over' not '/'. "
    "If Exact result is given, that number is correct — use it. "
    "If this is a follow-up, continue from the last problem. "
    "Sound like Jarvis: dry, precise, British."
)

_OLLAMA_OPTS = {
    "temperature": 0,
    "num_ctx": 8192,
    "num_predict": 180,
    "num_gpu": 99,
}


def _needs_web(text: str) -> bool:
    """True only for a factual question. Relative 'who'/'what'/'how' does not count."""
    text = (text or "").strip()
    if not text:
        return False
    if intent.messaging_lock(text) or intent.is_stop(text) or intent.parse(text) is not None:
        return False
    if _is_math(text):
        return False
    if _CREATIVE.search(text) or _SMALLTALK.search(text) or _NO_WEB.search(text):
        return False
    if _FACT.search(text) or _WORLD.search(text):
        return True
    return bool(re.search(r"\?", text) and len(text.split()) >= 6)


def _is_math(text: str) -> bool:
    t = (text or "").strip()
    if not t:
        return False
    if intent.messaging_lock(t) or intent.parse(t) is not None:
        return False
    return bool(_MATH.search(t))


def _is_followup(text: str) -> bool:
    t = (text or "").strip()
    if not t or intent.parse(t) is not None:
        return False
    if len(t.split()) <= 12 and _FOLLOW.search(t):
        return True
    return bool(re.match(r"^(why|how|and \w+|what about .+)$", t, re.I))


def _spoken(raw: str, sentences: int = 2, words: int = 45) -> str:
    """Keep a few sentences. The model must not recite a page."""
    raw = re.sub(r"https?://\S+|www\.\S+", "", raw or "")
    raw = re.sub(r"[*_`#>]+", "", raw)
    raw = re.sub(r"\s+", " ", raw).strip()
    parts = re.split(r"(?<=[.!?])\s+", raw)
    kept, n = [], 0
    for part in parts:
        part = part.strip()
        if not part:
            continue
        kept.append(part)
        n += len(part.split())
        if len(kept) >= sentences or n >= words:
            break
    out = " ".join(kept).strip()
    if out and out[-1] not in ".!?":
        out += "."
    return out


def _notes(digest: str, limit: int = 1800) -> str:
    text = re.sub(r"https?://\S+", "", digest or "")
    text = re.sub(r"[ \t]+\n", "\n", text)
    return text.strip()[:limit]


class Brain:
    def __init__(self):
        self.history = [{"role": "system", "content": config.SYSTEM_PROMPT}]
        self._last_kind = ""
        self.screen = ""
        self.screen_at = 0.0
        self._load()

    def warmup(self):
        try:
            requests.post(
                f"{config.OLLAMA_URL}/api/chat",
                timeout=30,
                json={
                    "model": config.LLM_MODEL,
                    "messages": [{"role": "user", "content": "ok"}],
                    "stream": False,
                    "keep_alive": "30m",
                    "options": {**_OLLAMA_OPTS, "num_predict": 1},
                },
            )
        except Exception:
            pass

    def _tools_for(self, text: str):
        if intent.messaging_lock(text):
            if intent.wants_apple_messages(text):
                return [t for t in TOOL_SCHEMAS if t["function"]["name"] in _MESSAGE_TOOLS]
            return [t for t in TOOL_SCHEMAS if t["function"]["name"] in (
                "check_whatsapp", "find_contact", "save_contact",
            )]
        return TOOL_SCHEMAS

    def _chat(self, tools, messages=None, predict=None, temperature=None):
        opts = {**_OLLAMA_OPTS, "num_predict": predict or _OLLAMA_OPTS["num_predict"]}
        if temperature is not None:
            opts["temperature"] = temperature
        body = {
            "model": config.LLM_MODEL,
            "messages": self.history if messages is None else messages,
            "stream": False,
            "keep_alive": "30m",
            "options": opts,
        }
        if tools:
            body["tools"] = tools
        r = requests.post(f"{config.OLLAMA_URL}/api/chat", timeout=90, json=body)
        r.raise_for_status()
        return r.json()["message"]

    def _recent(self, n=10):
        out = []
        for m in self.history:
            if m.get("role") in ("user", "assistant") and isinstance(m.get("content"), str) and m["content"]:
                out.append({"role": m["role"], "content": m["content"][:900]})
        return out[-n:]

    def _trim(self):
        self.history = self.history[:1] + self.history[1:][-_KEEP:]

    def _remember(self, user: str, assistant: str, kind: str = ""):
        self.history.append({"role": "user", "content": user})
        self.history.append({"role": "assistant", "content": assistant})
        if kind:
            self._last_kind = kind
        self._trim()
        self._save()

    def _load(self):
        try:
            with open(_MEM if os.path.isfile(_MEM) else _LEGACY_MEM, encoding="utf-8") as f:
                turns = json.load(f)
        except Exception:
            return
        if not isinstance(turns, list):
            return
        for m in turns[-24:]:
            if isinstance(m, dict) and m.get("role") in ("user", "assistant") and m.get("content"):
                self.history.append({"role": m["role"], "content": str(m["content"])[:900]})

    def _save(self):
        try:
            os.makedirs(os.path.dirname(_MEM), exist_ok=True)
            turns = [
                {"role": m["role"], "content": m["content"]}
                for m in self.history
                if m.get("role") in ("user", "assistant") and isinstance(m.get("content"), str) and m["content"]
            ]
            with open(_MEM, "w", encoding="utf-8") as f:
                json.dump(turns[-24:], f)
        except Exception:
            pass

    def _phrase(self, text: str) -> str:
        """Search, then one or two sentences. The notes are never spoken."""
        digest = call_tool("search_web", {"query": text})
        notes = _notes(digest, 3500)
        low = notes.lower()
        if not notes or low.startswith("no useful") or low.startswith("tool error"):
            return "I couldn't find that."
        prior = self._recent(6)
        msg = self._chat(
            tools=None,
            predict=180,
            messages=[
                {"role": "system", "content": _ANSWER_SYSTEM},
                *prior,
                {"role": "user", "content": f"Question: {text}\n\nNotes:\n{notes}"},
            ],
        )
        spoken = _spoken(msg.get("content") or "", sentences=4, words=95) or "I couldn't find that."
        spoken = re.sub(
            r"\b(?:in|from|regarding|about)\s+the\s+(?:provided\s+)?notes\b",
            "",
            spoken,
            flags=re.I,
        )
        spoken = re.sub(r"\b(?:the\s+)?provided notes\b", "", spoken, flags=re.I)
        spoken = re.sub(r"\s{2,}", " ", spoken).strip(" ,.")
        if not spoken or re.search(r"\bnotes\b", spoken, re.I):
            return "I couldn't find that."
        if spoken[-1] not in ".!?":
            spoken += "."
        return spoken

    def set_screen(self, text: str):
        self.screen = (text or "").strip()[:12000]
        self.screen_at = time.time()
        self._last_kind = "screen"

    def _from_screen(self, text: str) -> str:
        notes = _notes(self.screen, 7000)
        if not notes:
            spoken = "I haven't seen the screen yet. Press option and shift."
            self._remember(text, spoken, "screen")
            return spoken
        prior = self._recent(6)
        msg = self._chat(
            tools=None,
            predict=200,
            messages=[
                {"role": "system", "content": _SCREEN_SYSTEM},
                *prior,
                {"role": "user", "content": f"Question: {text}\n\nOn screen:\n{notes}"},
            ],
        )
        spoken = _spoken(msg.get("content") or "", sentences=5, words=110) or "I couldn't read that clearly."
        self._remember(text, spoken, "screen")
        return spoken

    def _from_web(self, text: str) -> str:
        spoken = self._phrase(text)
        self._remember(text, spoken, "web")
        return spoken

    def _from_math(self, text: str) -> str:
        exact = calculate(text)
        hint = f"\nExact result: {exact}" if exact else ""
        prior = self._recent(10)
        msg = self._chat(
            tools=None,
            predict=280,
            temperature=0.2,
            messages=[
                {"role": "system", "content": _MATH_SYSTEM},
                *prior,
                {"role": "user", "content": text + hint},
            ],
        )
        spoken = _spoken(msg.get("content") or "", sentences=8, words=140)
        if not spoken:
            spoken = f"The result is {exact}." if exact else "I couldn't work that out."
        self._remember(text, spoken, "math")
        return spoken

    def respond(self, text: str) -> str:
        fast = intent.handle(text)
        if fast is not None:
            self._remember(text, fast, "cmd")
            return fast
        if intent.looks_at_screen(text) or (
            self._last_kind == "screen" and self.screen and _is_followup(text)
        ):
            return self._from_screen(text)
        if _is_math(text) or (self._last_kind == "math" and _is_followup(text)):
            return self._from_math(text)
        recall = len(self.history) > 1 and re.search(
            r"^(?:(?:actually|no)[, ]+)?i meant\b|\b(?:the (?:first|second|third|last) "
            r"(?:one|option)|what did (?:you|i) (?:say|mean)|what was (?:its|their) name again)\b",
            text, re.I,
        )
        if recall and not intent.messaging_lock(text):
            message = self._chat(None, messages=[self.history[0], *self._recent(),
                                                 {"role": "user", "content": text}])
            spoken = flavor(message.get("content") or "Which one did you mean?")
            self._remember(text, spoken, "chat")
            return spoken
        if _needs_web(text) and not _is_followup(text):
            return self._from_web(text)
        tools = self._tools_for(text)
        self.history.append({"role": "user", "content": text})
        msg = {"content": ""}
        music_said = ""
        for _ in range(4):
            msg = self._chat(tools)
            self.history.append(msg)
            calls = msg.get("tool_calls")
            if not calls:
                retry = intent.handle(text)
                if retry is not None:
                    self._last_kind = "cmd"
                    self._trim()
                    self._save()
                    return retry
                self.history.pop()  # Store the final conversational reply once below.
                break
            for c in calls:
                fn = c.get("function") or c
                name = fn.get("name")
                args = fn.get("arguments") or {}
                if name == "show_image":
                    spoken = flavor(call_tool(name, args)) or "Here."
                    self.history.append({"role": "assistant", "content": spoken})
                    self._last_kind = "cmd"
                    self._trim()
                    self._save()
                    return spoken
                if name == "search_web":
                    if self.history and self.history[-1] is msg:
                        self.history.pop()
                    spoken = self._phrase(args.get("query") or text)
                    self.history.append({"role": "assistant", "content": spoken})
                    self._last_kind = "web"
                    self._trim()
                    self._save()
                    return spoken
                if name == "send_message" and not intent.wants_apple_messages(text):
                    name = "check_whatsapp"
                    args = {
                        "action": "send",
                        "contact": args.get("to") or args.get("contact") or "",
                        "body": args.get("body") or "",
                    }
                if intent.messaging_lock(text) and name == "control_music":
                    result = "Not a music request."
                elif name == "control_music" and str(args.get("action", "")).strip().casefold().replace(" ", "_") in {
                    "remove_library", "remove_queue", "unfavourite",
                }:
                    # Explicit removal commands already ran via intent.handle.
                    result = "Ask for the exact song and where to remove it from."
                else:
                    if name == "desk":
                        from . import desk as desk_mod
                        desk_mod.note(text)
                    result = call_tool(name, args)
                if name == "control_music":
                    music_said = result or music_said
                self.history.append({"role": "tool", "content": result, "name": name})
                if name == "check_whatsapp" and args.get("action", "read") in {"send", "message"}:
                    intent.note_send_result(result)
                    spoken = flavor(result) if result else "I couldn't confirm the WhatsApp send."
                    self.history.append({"role": "assistant", "content": spoken})
                    self._last_kind = "cmd"
                    self._trim()
                    self._save()
                    return spoken
            if music_said:
                spoken = flavor(music_said) or "I didn't catch that."
                self.history.append({"role": "assistant", "content": spoken})
                self._last_kind = "cmd"
                self._trim()
                self._save()
                return spoken
        self._trim()
        spoken = flavor((msg.get("content") or "").strip() or "Done.")
        if not spoken or re.match(r"playing song by artist\.?$", spoken, re.I):
            retry = intent.handle(text)
            if retry:
                spoken = retry
        if intent.messaging_lock(text) and re.fullmatch(r"(?:ok(?:ay)?|done|sent)[.!]?", spoken, re.I):
            spoken = "I couldn't confirm the message. Say who to message and what to send."
        rerun = intent.parse(spoken)
        if rerun and rerun[0] in {"check_whatsapp", "send_message"}:
            name, args = rerun
            if name == "send_message" and not intent.wants_apple_messages(text):
                name, args = "check_whatsapp", {
                    "action": "send",
                    "contact": args.get("to") or args.get("contact") or "",
                    "body": args.get("body") or "",
                }
            spoken = flavor(call_tool(name, args))
        elif intent.messaging_lock(text) and not intent.wants_apple_messages(text):
            who, body = intent._extract_who_body(intent._clean(text))
            if who and body:
                spoken = flavor(call_tool("check_whatsapp", {"action": "send", "contact": who, "body": body}))
        self.history.append({"role": "assistant", "content": spoken})
        self._last_kind = "chat"
        self._trim()
        self._save()
        return spoken

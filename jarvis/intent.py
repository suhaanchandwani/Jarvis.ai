"""Deterministic commands. Messaging always beats music. WhatsApp is the default."""
import re
import subprocess
import time
from . import config, eggs
from .remind import looks_like_schedule, parse_title, parse_when, schedule
from .timer import parse_duration, parse_timer_revision
from .tools import call_tool
from .wit import flavor

_SHOW = r"pull up|bring up|show(?: me)?|find(?: me)?|get(?: me)?|display|look up"
_IMG = r"images?|pictures?|photos?|pics?"

_POLITE = re.compile(
    r"^\s*((hey |ok |okay |hi )?jarvis[,.]?\s*)?"
    r"(?:hey[, ]+?(?=(?:could|can|would|will) you))?"
    r"((could|can|would|will) you\s+)?"
    r"(please\s+)?",
    re.I,
)
_PEOPLE = (
    r"mum|mom|mother|mama|dad|papa|pops|daddy"
    + ("|" + config.LOCAL["recipient_pattern"] if config.LOCAL.get("recipient_pattern") else "")
)
_MSG_VERB = r"message|text|imessage|i message|sms|whatsapp|what's app|whats app"
_WA = re.compile(r"whats\s*app|what's app", re.I)
# Do not treat "I message mum" as Apple iMessage — that is just "message mum".
_APPLE_MSG = re.compile(
    r"\b(via|on|using|with)\s+(imessage|i[\s-]message|sms|blue bubble|apple messages?)\b|"
    r"\bimessage\b|"
    r"\bblue bubble\b|"
    r"\bsms\b",
    re.I,
)


def _clean(text: str) -> str:
    t = text.strip().strip("\"'")
    t = _POLITE.sub("", t, count=1).strip()
    t = re.sub(r"^i\s+(?=(message|text)\b)", "", t, flags=re.I)
    t = re.sub(r"\bsum off\b", "some of", t, flags=re.I)
    t = re.sub(r"\bfavorite\b", "favourite", t, flags=re.I)
    t = re.sub(
        rf"\b(?:let|inform|notify)\s+(?:my\s+)?({_PEOPLE}|[A-Za-z][\w.'-]+)\s+know\s+(?:that\s+)?",
        r"message \1 saying ",
        t,
        flags=re.I,
    )
    t = re.sub(
        r"\b(?:ping|shoot|drop|dm|whatsapp|what's app|whats app|text)(?!\s+edit)\s+",
        "message ",
        t,
        flags=re.I,
    )
    t = re.sub(r"\b(throw on|stick on|chuck on|put something on)\b", "play", t, flags=re.I)
    t = re.sub(r"\b(give me|start|set up|make)\s+(?:a |an )?(timer|countdown)\b", r"\2", t, flags=re.I)
    return re.sub(r"\s+", " ", t).strip(" .?!")


_NEXT_TRACK = re.compile(
    r"(?:(?:(?:play|put on|go to|skip to) )?(?:the )?next (?:song|track)"
    r"|next|skip(?: (?:this |the )?(?:song|track))?)"
    r"(?: on (?:apple )?music)?",
    re.I,
)


_PREVIOUS_TRACK = re.compile(
    r"(?:(?:play|go to) (?:the )?)?(?:previous|last|go back)(?: song| track)?"
    r"(?: on (?:apple )?music)?", re.I,
)


def is_track_navigation(text: str) -> bool:
    command = _clean(text)
    return bool(_NEXT_TRACK.fullmatch(command) or _PREVIOUS_TRACK.fullmatch(command))


_STOP = re.compile(
    r"^(?:hey[, ]+)?(?:jarvis[, ]+)?"
    r"(?:please[, ]+)?"
    r"(?:stop(?: talking| it| please)?|shut up|be quiet|quiet|enough|cancel|never mind)"
    r"[.!?]*$",
    re.I,
)


def is_stop(text: str) -> bool:
    """A barge-in. The whole utterance is the command, not a sentence that mentions stopping."""
    t = re.sub(r"\s+", " ", (text or "").strip())
    return bool(t) and bool(_STOP.match(t))


def ends_conversation(text: str) -> bool:
    words = text.casefold().replace("’", "'").strip(" .,!?")
    return is_stop(text) or words in {
        "no thanks", "no, thanks", "no thank you", "nothing else",
        "that's it", "that's all", "all good", "bye", "goodbye", "thanks", "thank you",
    }


def wants_apple_messages(text: str) -> bool:
    t = _clean(text)
    if not t or _WA.search(t):
        return False
    return bool(_APPLE_MSG.search(t))


def _is_messaging(t: str) -> bool:
    low = t.lower()
    if re.match(r"ask (?:if|whether) [\w.'-]+ got\b", low):
        return True
    if _WA.search(low):
        return True
    if re.match(r"tell\s+(?!me\b).+?\s+(?:that|saying|to)\s+", low):
        return True
    if re.search(rf"\b({_MSG_VERB})\b", low):
        return True
    if re.search(r"\bask\s+(?:my\s+)?(?!what\b|why\b|how\b|when\b|where\b|if\b)[a-z]", low):
        return True
    if re.search(rf"\b({_PEOPLE})\b.{{0,60}}\b(saying|says|that)\b", low):
        return True
    if re.match(rf"^(send|tell)\s+(?:my )?({_PEOPLE})\b", low):
        return True
    if re.search(
        r"\bexplain\s+to\b|\bexplaining\b|\bfew\s+paragraphs\b|\bwrite(?:\s+up)?\s+to\b|"
        r"\btell\s+(?:my\s+)?\w+.+\bhow\s+(?:exactly\s+)?to\b",
        low,
    ):
        return True
    if _extract_photo_send(t)[0]:
        return True
    return False


def _trim_compose_topic(topic: str) -> str:
    topic = topic or ""
    topic = re.sub(
        r"\s+(?:and\s+)?(?:have|give)\s+(?:him|her|them|my\s+\w+)\s+"
        r"(?:a\s+)?(?:few\s+)?paragraphs?\b.*$",
        "",
        topic,
        flags=re.I,
    )
    topic = re.sub(
        r"\s+(?:in|as|with)\s+(?:a\s+)?(?:few\s+)?paragraphs?\s*$",
        "",
        topic,
        flags=re.I,
    )
    topic = re.sub(
        r"\s+on\s+(?:whatsapp|i[\s-]?message|imessage|sms)\s*$",
        "",
        topic,
        flags=re.I,
    )
    return topic.strip(" .,!?:;")


def _extract_compose_send(t: str):
    """'explain to Alex how to build Jarvis' → (who, topic) to write, then send."""
    patterns = [
        rf"explain\s+to\s+(?:my\s+)?(?P<who>.+?)\s+(?P<topic>.+)",
        rf"(?:{_MSG_VERB}|whatsapp)\s+(?:my\s+)?(?P<who>.+?)\s+explaining\s+(?P<topic>.+)",
        rf"(?:send|write|draft|compose)\s+(?:to\s+)?(?:my\s+)?(?P<who>.+?)\s+"
        rf"(?:a\s+)?(?:few\s+)?(?:paragraphs?|explanation|write-?up|guide)\s+"
        rf"(?:about|on|of|explaining|for)?\s*(?P<topic>.+)",
        rf"(?:have|give)\s+(?:my\s+)?(?P<who>{_PEOPLE}|[A-Za-z][\w.'-]*)\s+"
        rf"(?:a\s+)?few\s+paragraphs?\s+(?:about|on|explaining|of|for)?\s*(?P<topic>.+)",
        rf"tell\s+(?:my\s+)?(?P<who>.+?)\s+"
        rf"(?P<topic>how\s+(?:exactly\s+)?(?:to|one|you|i|we)\b.+)",
        rf"tell\s+(?:my\s+)?(?P<who>.+?)\s+"
        rf"(?P<topic>how\s+[\w'-]+\s+works\b.+)",
        rf"tell\s+(?:my\s+)?(?P<who>.+?)\s+"
        rf"(?P<topic>what\s+.+\bis\b.+)",
    ]
    for pat in patterns:
        m = re.search(pat, t, re.I | re.S)
        if not m:
            continue
        who = _clean_who(m.group("who"))
        topic = _trim_compose_topic(m.group("topic"))
        if who.lower() in {"me", "him", "her", "them", "someone", "somebody"}:
            # "have him a few paragraphs about X" — who must come from earlier in the sentence
            prior = re.search(
                rf"\b(?:to|tell|message|text)\s+(?:my\s+)?({_PEOPLE}|[A-Za-z][\w.'-]*)\b",
                t[: m.start()],
                re.I,
            )
            if prior:
                who = _clean_who(prior.group(1))
            else:
                continue
        if who and topic and len(topic.split()) >= 3 and who.lower() not in _NOT_A_PERSON:
            if re.search(r"^(?:that|saying|says)\b", topic, re.I):
                continue
            return who, topic
    # Combined: tell WHO how to … have him a few paragraphs
    m = re.search(
        rf"tell\s+(?:my\s+)?(?P<who>{_PEOPLE}|[A-Za-z][\w.'-]*(?:\s+[A-Za-z][\w.'-]*)?)\s+"
        rf"(?P<topic>how\b.+?)(?:\s+have\s+(?:him|her|them)\b.*)?$",
        t,
        re.I | re.S,
    )
    if m:
        who = _clean_who(m.group("who"))
        topic = _trim_compose_topic(m.group("topic"))
        if who and topic and len(topic.split()) >= 3:
            return who, topic
    return None, None


def _is_summary(t: str) -> bool:
    if re.search(rf"\b({_MSG_VERB})\b.{{0,40}}\b(saying|says|that|to say)\b", t, re.I):
        return False
    return bool(re.search(
        r"\b(summar(y|ise|ize)|recap|catch me up|rundown|"
        r"read .{0,24}(chats?|messages?)|all (my )?(whatsapp )?(chats?|messages?)|"
        r"what('?s| is| are) (been )?(said|on|people|everyone|they)|"
        r"what did|latest (on |from )?|"
        r"going on|happening|what'?s up|unread|"
        r"what('?s| is| are).{0,40}saying|"
        r"(people|everyone|they) (are |'re )?saying)\b",
        t,
        re.I,
    ))


_NOT_A_PERSON = {
    "whatsapp", "chat", "chats", "the", "my", "people", "everyone", "anyone",
    "somebody", "someone", "they", "them", "messages", "message", "ppl",
}


def _extract_who(t: str) -> str:
    m = re.search(rf"\b({_PEOPLE})\b", t, re.I)
    if m:
        return m.group(1)
    m = re.search(r"\b(?:with|from|to)\s+(?:my\s+)?([A-Za-z][\w.'-]*)\b", t, re.I)
    if m and m.group(1).lower() not in _NOT_A_PERSON:
        return m.group(1)
    return ""


def _scrub_body(body: str) -> str:
    body = re.sub(
        r"^(on |via |using |with )?(whatsapp|what's app|i[\s-]?message|imessage|sms)\s*[,.]?\s*",
        "",
        body or "",
        flags=re.I,
    )
    body = re.sub(r"^(say|saying|says|and say|to say|asking|ask|to ask)\s+", "", body, flags=re.I)
    body = re.sub(
        r"^(?:if|whether)\s+(?=why\b|how\b|what\b|when\b|where\b|who\b|did\b|do\b|does\b|is\b|are\b)",
        "",
        body,
        flags=re.I,
    )
    return body.strip(" .?!")


_REPORTED_VERBS = {
    "is": "are", "was": "were", "has": "have", "does": "do", "needs": "need",
    "wants": "want", "goes": "go", "comes": "come", "gets": "get", "says": "say",
    "isn't": "aren't", "wasn't": "weren't", "hasn't": "haven't", "doesn't": "don't",
}


def _direct_message(body, connector):
    """Render a relayed statement or instruction for the recipient."""
    if connector == "saying" or body.startswith(('"', "'", "“")):
        return body
    if connector == "that":
        body = re.sub(
            r"^(?:he|she|they)\s+([\w']+)",
            lambda m: "you " + _REPORTED_VERBS.get(m[1].lower(), m[1]),
            body, flags=re.I,
        )
        body = re.sub(r"^(?:his|her|their)\s+", "your ", body, flags=re.I)
    else:
        body = re.sub(r"^(?:him|her|them)\s+(?:to\s+)?", "", body, flags=re.I)
        body = re.sub(r"^((?:tell|ask|call|text|message)\s+)(?:his|her|their)\s+",
                      r"\1your ", body, flags=re.I)
    return body


def _extract_who_body(t: str):
    patterns = [
        r"^ask\s+(?:if|whether)\s+(?P<who>[\w.'-]+)\s+got\s+(?P<body>.+)",
        r"^(?:tell|message|text)\s+(?P<who>.+?)\s+(?:that|saying|to say)\s+(?P<body>.+)",
        r"^(?:message|text)\s+(?P<who>.+?)\s+telling\s+(?:him|her|them)\s+(?:to\s+)?(?P<body>.+)",
        r"^tell\s+(?P<who>.+?)\s+to\s+(?P<body>.+)",
        rf"ask\s+(?:my\s+)?(?P<who>.+?)\s+(?P<body>(?:asking\s+|to\s+ask\s+|if\s+|whether\s+)?(?:why|how|what|when|where|who|to|if|whether|that)\b.+)",
        rf"^(?:message|text|whatsapp|tell|ask)\s+(?:my\s+)?(?P<who>(?:(?!\b(?:saying|says|asking|that|to say|to ask)\b|:).)+?)\s+"
        rf"(?P<body>(?:if|whether)\s+.+)",
        rf"(?:send |tell )?(?:a )?(?:{_MSG_VERB})\s+(?:message )?(?:to )?(?:my )?(?P<who>.+?)\s+"
        rf"(?:that|saying|says|and say|to say|asking|to ask|:)\s+(?P<body>.+)",
        rf"(?:my )?(?P<who>{_PEOPLE})\s+(?:saying|says|that|to say)\s+(?P<body>.+)",
        rf"(?:{_MSG_VERB}|send|tell|ping|drop)\s+(?:to )?(?:my )?(?P<who>{_PEOPLE}|[A-Za-z][\w.'-]*(?:\s+[A-Za-z][\w.'-]*)?)\s+"
        rf"(?:about|regarding|to tell(?: them)?|and tell(?: them)?)\s+(?P<body>.+)",
        rf"(?:message|text|send|tell)\s+(?:to )?(?:my )?(?P<who>{_PEOPLE})\s+(?P<body>.+)",
        rf"(?:send|tell)\s+(?:my )?(?P<who>{_PEOPLE})\s+(?:that\s+)?(?P<body>.+)",
        rf"(?:{_MSG_VERB})\s+(?:to )?(?:my )?(?P<who>[A-Za-z][\w.'-]*(?:\s+[A-Za-z][\w.'-]*)?)\s+"
        rf"(?:that|saying|says|:)\s+(?P<body>.+)",
    ]
    for pat in patterns:
        m = re.search(pat, t, re.I | re.S)
        if not m:
            continue
        who = re.sub(
            r"\b(on |via |using |with )?(whatsapp|i[\s-]?message|imessage|sms)\b",
            "",
            m.group("who"),
            flags=re.I,
        )
        who = who.strip(" .,")
        for name in config.LOCAL.get("preserve_recipient_prefixes", []):
            if who.casefold() in {name.casefold(), name.lower().removeprefix("my ")} and re.search(
                r"\b" + re.escape(name) + r"\b", t, re.I
            ):
                who = name
                break
        raw_body = m.group("body")
        if re.match(r"^ask\s+(?:if|whether)\b", t, re.I):
            raw_body = "if you got " + raw_body
        prefix = t[:m.start("body")]
        quoted = re.search(r"(?:\b(?:saying|says|to say|and say|that)|:)\s*$", prefix, re.I)
        asking = re.match(r"ask\b", t, re.I) or re.search(r"\b(?:asking|to ask)\s*$", prefix, re.I)
        body = _scrub_body(raw_body)
        indirect = re.fullmatch(r"tell\s+.+?\s+(that|to)\s*", prefix, re.I)
        if indirect:
            body = _direct_message(body, indirect[1].lower())
        reported = not quoted and bool(re.match(r"(?:if|whether)\b", raw_body, re.I) or (
            asking and re.match(r"(?:why|how|what|when|where|who)\b", body, re.I)
        ))
        if asking and not quoted:
            body = re.sub(r"^to\s+", "", body, flags=re.I).strip()
        if who and body and who.lower() not in {"me", "him", "her", "them", "someone"}:
            return who, body, reported
    return None, None, False


_CREATOR = re.compile(
    r"(?:who(?:'?s| is| was)? your (?:creator|maker|author|developer|builder|inventor)|"
    r"who (?:created|made|built|developed|designed|programmed|wrote|coded) you\b|"
    r"who(?:'?s| are) you made by|"
    r"(?:who'?s|who is) behind you\b)",
    re.I,
)


def _clean_who(who: str) -> str:
    who = re.sub(
        r"\b(on |via |using |with )?(whatsapp|i[\s-]?message|imessage|sms)\b",
        "",
        who or "",
        flags=re.I,
    )
    return who.strip(" .,")


def _extract_photo_send(t: str):
    """'send mum a picture of a cat' / 'send this photo to mum' → (who, subject)."""
    img = r"(?:image|picture|photo|pic)s?"
    this = (
        r"(?:this|that|the last|last)"
        r"(?:\s+(?:one|image|picture|photo|pic)s?)?"
        r"(?!\s+(?!to\b|on\b|via\b)[A-Za-z])"
    )
    who_re = (
        rf"(?:my\s+)?({_PEOPLE}|"
        rf"(?!me\b|a\b|an\b|the\b|this\b|that\b)[A-Za-z][\w.'-]*"
        rf"(?:\s+(?!a\b|an\b|the\b)[A-Za-z][\w.'-]*)?)"
    )
    verb = r"(?:send|share|forward|pass|attach|message|show)"

    patterns = [
        (rf"{verb}\s+(?:me\s+)?{this}\s+to\s+{who_re}", True),
        (rf"{verb}\s+{who_re}\s+{this}", False),
        (rf"{verb}\s+(?:a |an |the |some )?{img}\s+of\s+(.+?)\s+to\s+{who_re}", True),
        (rf"{verb}\s+{who_re}\s+(?:a |an |the |some )?{img}\s+of\s+(.+)", False),
        (rf"{verb}\s+(?:a |an |the |some )?(.+?)\s+{img}\s+to\s+{who_re}", True),
        (rf"{verb}\s+{who_re}\s+(?:a |an |the |some )?(.+?)\s+{img}\b", False),
    ]
    for pat, who_last in patterns:
        m = re.search(pat, t, re.I | re.S)
        if not m:
            continue
        if m.lastindex == 1:
            who, subject = m.group(1), "this"
        elif who_last:
            subject, who = m.group(1), m.group(2)
        else:
            who, subject = m.group(1), m.group(2)
        who = _clean_who(who)
        subject = re.sub(r"\s+", " ", subject or "").strip(" .")
        subject = re.sub(r"^(?:a|an|the|some)\s+", "", subject, flags=re.I).strip()
        if who.lower() in _NOT_A_PERSON or who.lower() in {"me", "him", "her", "them", "someone"}:
            continue
        if not who:
            continue
        if re.search(r"\b(saying|said|that|looks|look|because|coming|come|tell|about)\b", subject or "", re.I):
            continue
        if re.fullmatch(r"this|that|the last|last|this one|that one", subject, re.I):
            # "message Alex that to come gym" is a sentence, not the last picture.
            tail = t[m.end():].strip(" .")
            if tail and not re.fullmatch(
                r"(?:to|on|via)\s+(?:my\s+)?[A-Za-z][\w.'-]*(?:\s+[A-Za-z][\w.'-]*)?",
                tail,
                re.I,
            ):
                continue
            subject = "this"
        if subject:
            return who, subject
    m = re.search(
        rf"{verb}\s+(?:a |an |the |some )?(?:{_IMG})\s+of\s+(.+?)\s+to\s+({who_re})",
        t,
        re.I,
    )
    if m:
        who, subject = _clean_who(m.group(2)), re.sub(
            r"^(?:a|an|the|some)\s+", "", m.group(1).strip(), flags=re.I
        ).strip()
        if who and subject and who.lower() not in _NOT_A_PERSON:
            return who, subject
    m = re.search(
        rf"{verb}\s+(.+?)\s+(?:{_IMG})\s+to\s+({who_re})\b",
        t,
        re.I,
    )
    if m:
        who = _clean_who(m.group(2))
        subject = re.sub(r"^(?:a|an|the|some)\s+", "", m.group(1).strip(), flags=re.I).strip()
        if who and subject and who.lower() not in _NOT_A_PERSON:
            return who, subject
    return "", ""


def _image_subject(t: str):
    """'pull up a cat image' / 'show me a picture of a cat' → the subject."""
    def tidy(raw):
        s = re.sub(r"\s+", " ", raw or "").strip(" .")
        s = re.sub(r"^(?:a|an|the|some)\s+", "", s, flags=re.I).strip()
        return s

    m = re.search(
        rf"(?:{_SHOW})\s+(?:me\s+)?(?:a |an |the |some )?(?:{_IMG})\s+of\s+(.+)",
        t,
        re.I,
    )
    if m and tidy(m.group(1)):
        return tidy(m.group(1))
    m = re.search(
        rf"(?:{_SHOW})\s+(?:me\s+)?(?:a |an |the |some )?(.+?)\s+(?:{_IMG})\b",
        t,
        re.I,
    )
    if m and tidy(m.group(1)):
        return tidy(m.group(1))
    return None


def _is_creator(t: str) -> bool:
    return bool(_CREATOR.search(t))


_ABOUT = re.compile(
    r"^(?:"
    r"tell me (?:a bit |some )?more about yourself|"
    r"tell me about yourself|"
    r"(?:more )?about yourself|"
    r"who are you|what are you|"
    r"introduce yourself|"
    r"what(?:'s| is) your (?:model|stack|setup)|"
    r"what models? do you use|"
    r"how do you work"
    r")$",
    re.I,
)

_ABOUT_LINE = (
    "I am an AI made by Suhaan Chandwani. I run on this Mac. "
    "I hear you with Whisper large-v3-turbo. "
    "I think with Qwen 2.5, the 7 billion parameter model, through Ollama. "
    "I speak with Kokoro, a British voice. "
    "I wake when you say hey Jarvis."
)


def looks_at_screen(text: str) -> bool:
    t = _clean(text)
    return bool(
        re.search(
            r"\b("
            r"on (?:my |the )?screen|"
            r"this (?:screen|page|window|error|code|file)|"
            r"what(?:'s| is) (?:this|that|on here|on screen|on my screen)|"
            r"looking at|"
            r"read (?:this|that|the screen)|"
            r"from the screen|"
            r"what (?:does|do) this (?:say|mean)|"
            r"explain (?:this|that|the screen)|"
            r"summar(?:y|ise|ize) (?:this|the screen|the page)"
            r")\b",
            t,
            re.I,
        )
    )


def _parse_open(low: str):
    """open Safari / open Safari and search up who is the president of the UK."""
    named = re.match(
        r"^(?:search|look up|google)\s+(?P<q>.+?)\s+(?:in|on|with|using)\s+(?P<app>[a-z0-9 .+-]+)$",
        low,
    )
    if named:
        return "open_app", {"app": named.group("app").strip(), "query": named.group("q").strip()}
    m = re.match(r"^(?:open|launch|start)\s+(?:up\s+)?(?:the\s+)?(.+)$", low)
    if not m:
        return None
    rest = m.group(1).strip()
    split = re.match(
        r"^(?P<app>.+?)(?:\s*,\s*|\s+)(?:(?:and|then)\s+)?"
        r"(?:search(?:\s+up|\s+for)?|look\s+up|google)\s+(?P<q>.+)$",
        rest,
    )
    if split:
        app, query = split.group("app"), split.group("q")
    else:
        app, query = rest, ""
    app = re.sub(r"\s+(?:app|application|browser)$", "", app).strip()
    app = re.sub(r"^(?:up|the)\s+", "", app).strip(" .,")
    query = query.strip(" .,")
    if not app or len(app.split()) > 4:
        return None
    if re.search(r"\b(message|saying)\b", app):
        return None
    return "open_app", {"app": app, "query": query}


def _parse_music_controls(text):
    command = re.sub(r"\s+on apple music$", "", text, flags=re.I)
    foreground = re.search(r"\s+with music in (?:the )?(?:front|foreground)$", command, re.I)
    if foreground:
        command = command[:foreground.start()]
    remove = re.fullmatch(
        r"(?:remove|delete|take)\s+(.+?)\s+(?:from|out of|off)\s+(?:my |the )?"
        r"(queue|up next|library|music library|favou?rites?|favou?rite songs)", command, re.I,
    )
    if remove:
        name, destination = remove.groups()
        dest = destination.casefold()
        action = "remove_queue" if dest in {"queue", "up next"} else (
            "remove_library" if dest.endswith("library") else "unfavourite"
        )
        args = {"action": action, "query": name}
        if foreground and action == "remove_queue":
            args["foreground"] = True
        return "control_music", args
    favourite = re.fullmatch(r"add (.+?) to (?:my |the )?favou?rite(?: songs|s)", command, re.I)
    choice = re.fullmatch(r"(favou?rite|unfavou?rite|love|unlove|like|unlike|dislike|suggest less like) (.+)", command, re.I)
    if favourite:
        return "control_music", {"action": "favourite", "query": favourite[1]}
    if choice:
        verb = choice[1].casefold()
        action = "unfavourite" if verb.startswith("un") else (
            "dislike" if verb in {"dislike", "suggest less like"} else "favourite"
        )
        return "control_music", {"action": action, "query": choice[2]}
    settings = {
        r"(?:restart|replay) (?:this |the |current )?(?:song|track)": "restart_track",
        r"(?:repeat|loop) (?:this |the |current )?(?:song|track)|(?:repeat|loop) one": "repeat_one",
        r"(?:repeat|loop) (?:all|(?:the )?queue|(?:the )?playlist)": "repeat_all",
        r"(?:turn|switch) off repeat|repeat off": "repeat_off",
        r"(?:turn|switch) on shuffle|shuffle on": "shuffle_on",
        r"(?:turn|switch) off shuffle|shuffle off|stop shuffling": "shuffle_off",
        r"mute (?:apple )?music": "mute",
        r"unmute (?:apple )?music": "unmute",
    }
    for pattern, action in settings.items():
        if re.fullmatch(pattern, command, re.I):
            return "control_music", {"action": action}
    volume = re.fullmatch(r"(?:set |turn )?(?:the )?(?:apple )?music volume (?:to |at )?(\d{1,3})(?:%| percent)?", command, re.I)
    if volume:
        return "control_music", {"action": "volume", "query": volume[1]}
    seek = re.fullmatch(r"(seek to|jump to|skip forward|fast forward|rewind|go back) (.+)", command, re.I)
    if seek:
        clock = re.fullmatch(r"(\d+):([0-5]\d)", seek[2])
        seconds = int(clock[1]) * 60 + int(clock[2]) if clock else parse_duration(seek[2])
        if seconds is not None:
            move = seek[1].casefold()
            action = "seek" if move.endswith(" to") else "seek_relative"
            if move in {"rewind", "go back"}:
                seconds = -seconds
            return "control_music", {"action": action, "query": str(seconds)}
    return None


def _parse_desk(low: str):
    level = re.search(
        r"(?:set|turn|put|make)?\s*(?:the\s+)?(?:volume|speakers?)\s*(?:to|at)\s*(\d{1,3})",
        low,
    )
    if level:
        return "desk", {"action": "volume_set", "amount": level.group(1)}
    if re.search(r"\b((?:raise|increase) (?:the |my )?volume|(?:turn|put) up (?:the |my )?volume|volume up|turn(?: the)? volume up|louder|speak up|turn it up)\b", low):
        return "desk", {"action": "volume_up"}
    if re.search(r"\b((?:lower|decrease) (?:the |my )?volume|turn down (?:the |my )?volume|volume down|turn(?: the)? volume down|quieter|turn it down)\b", low):
        return "desk", {"action": "volume_down"}
    if re.search(r"\b(unmute|sound on)\b", low):
        return "desk", {"action": "volume_unmute"}
    if re.search(r"\b(mute|silence|sound off)\b", low):
        return "desk", {"action": "volume_mute"}
    if re.search(r"\b(what(?:'s| is) the volume|how loud|volume status)\b", low):
        return "desk", {"action": "volume_status"}
    if re.search(r"\b(battery|how much (?:charge|power)|am i charging)\b", low):
        return "desk", {"action": "battery"}
    if re.search(r"\b(clipboard|what did i copy|what(?:'s| is) copied|read my clipboard)\b", low):
        return "desk", {"action": "clipboard"}
    if re.search(r"\b(what(?:'s| is) on (?:my |the )?calendar|calendar today|what do i have today|my schedule today)\b", low):
        return "desk", {"action": "calendar"}
    if re.search(r"\b(screenshot|screen shot|capture the screen|take a picture of (?:the |my )?screen)\b", low):
        return "desk", {"action": "screenshot"}
    if re.fullmatch(
        r"(?:please |can you |could you )*(?:enter |start |engage |turn on )?(?:lock\s*down|lockdown)(?: mode)?",
        low,
    ):
        return "desk", {"action": "lockdown"}
    if re.fullmatch(r"(?:please )?(?:shut down|shutdown|power off)(?: (?:the|my|this) (?:mac|computer|system))?", low):
        return "desk", {"action": "shutdown"}
    if re.fullmatch(r"(?:please )?(?:restart|reboot)(?: (?:the|my|this) (?:mac|computer|system))?", low):
        return "desk", {"action": "restart"}
    if re.search(r"\b(lock (?:the |my )?(?:screen|mac|computer)|lock it)\b", low):
        return "desk", {"action": "lock"}
    if re.search(r"\b(turn (?:the |my )?screen off|sleep the (?:display|screen)|displaysleep)\b", low):
        return "desk", {"action": "sleep_display"}
    if re.search(r"\bempty (?:the |my )?trash\b", low):
        return "desk", {"action": "trash"}
    return None


def screen_music_reply(text):
    direct = _POLITE.sub("", text.strip(), count=1)
    match = re.fullmatch(
        r"(?:read|summari[sz]e) (?:my|the|this) screen,? (?:and )?"
        r"((?:skip|next) (?:this |the )?(?:track|song)),? (?:and )?"
        r"(?:tell|message|text) (him|her|them) (?:that )?(.+)",
        direct, re.I,
    )
    if match:
        return match[1], match[3]


def reply_to_unread(body):
    from . import auto_reply, whatsapp
    from .routines import focus_active

    if focus_active():
        return "WhatsApp is paused while Focus Mode is on."
    try:
        whatsapp._launch_app()
        unread = auto_reply._unread(None)
    except (ValueError, OSError, RuntimeError, subprocess.SubprocessError):
        return "I couldn't check unread WhatsApp chats. Who should I message?"
    if len(unread) != 1:
        return "Who should I message? I need a name to identify the chat."
    contact, preview = next(iter(unread.items()))
    result = whatsapp._named_chat(contact, body, incoming=preview, direct_only=True)
    if result == f"WhatsApp message sent to {contact}.":
        return f"Sent your message to {contact}."
    if result in {"missing", "ambiguous chat"}:
        return "I couldn't verify the WhatsApp recipient. Who should I message?"
    return result


def parse(text: str):
    """Return (tool_name, args) or None. Messaging wins over music. WhatsApp by default."""
    direct = _POLITE.sub("", text.strip(), count=1).strip(" .?!")
    combined = re.fullmatch(
        r"((?:play|put on|start|resume|unpause|pause) .+?)(?:,)? (?:and(?: then)?|then|while you) "
        r"((?:deal with|handle|check|summarize) (?:my |the )?(?:unread )?(?:whatsapp )?(?:notifications|chats|dms|messages))",
        direct, re.I,
    )
    if combined:
        playback = parse(combined[1])
        followup = parse(combined[2])
        if playback and playback[0] == "control_music" and followup and followup[0] in {"_notifications", "_deal_with_chats"}:
            return "_music_and_notifications", {"music": combined[1], "followup": combined[2]}
    if re.fullmatch(r"(?:deal with|handle|reply to|answer) (?:my |the )?(?:unread )?(?:whatsapp )?notifications", direct, re.I):
        return "_deal_with_chats", {}
    if re.fullmatch(r"(?:check|summarize) (?:my |the )?(?:unread )?(?:whatsapp )?notifications", direct, re.I):
        return "_notifications", {}
    if re.fullmatch(r"(?:resume|unpause) (?:my|the) music", direct, re.I):
        return "control_music", {"action": "resume"}
    if re.fullmatch(r"play my jarvis", direct, re.I):
        return "control_music", {"action": "favourites"}
    from .apps import navigation
    destination = navigation(direct)
    if destination:
        return destination
    if re.fullmatch(
        r"(?:play|replay|play back) (?:me )?(?:the |my )?(?:last |latest )?(?:whatsapp )?alert (?:reply|response|recording)",
        direct, re.I,
    ):
        return "_alert_replay", {}
    alert = re.fullmatch(
        r"alert\s+(.+?)(?:(?:\s+(to|that|saying|and say|and tell|and ask|asking)\s+|:\s*)(.+)"
        r"|\s+((?:where|when|why|what|how|whether|if)\b.+))",
        direct, re.I,
    )
    if alert:
        name, connector, body, question = alert.groups()
        connector = (connector or "saying").lower()
        name = name.strip(" ,")
        if name.casefold() in {"him", "her", "them"}:
            name = _recent_contact()
            if not name:
                return "_say", {"text": "Who should I alert?"}
        body = body or question
        if question or connector in {"and ask", "asking"} or (connector == "to" and re.match(r"ask\b", body, re.I)):
            from .compose import _simple_question

            topic = re.sub(r"^(?:ask\s+)?(?:him|her|them)\s+|^ask\s+", "", body, flags=re.I)
            # Turn a direct third-person question into the clause form used by
            # the question formatter, so the recipient hears "Where are you?"
            topic = re.sub(
                r"^((?:where|when|why|what|how)\s+)(is|was|can|could|will|would|should)\s+(he|she|they|you)\b",
                r"\1\3 \2", topic, flags=re.I,
            )
            announcement = _simple_question(topic) or topic.rstrip(".?") + "?"
        else:
            if connector == "and tell":
                connector = "to"
            announcement = _direct_message(body, connector)
            if connector == "to" and not announcement.casefold().startswith("please "):
                announcement = "Please " + announcement
        return "_call", {"contact": name, "announcement": announcement}
    if re.match(r"^alert(?:\s|$)", direct, re.I):
        return "_say", {"text": "Say who to alert and what I should say, for example: Alert Mum to call me."}
    group_message = re.fullmatch(
        r"(message|text|whatsapp|tell|ask)\s+(.+?\s+group(?: chat)?)(?:\s+(.+))?", direct, re.I,
    )
    if group_message and not wants_apple_messages(direct) and not re.search(
        r"\b(?:if|whether|when|where|why|what|who|how|saying|that)\b", group_message[2], re.I,
    ):
        verb, group, body = group_message.groups()
        if not body:
            return "_say", {"text": f"What should I say in {group}?"}
        if verb.casefold() in {"message", "text", "whatsapp"}:
            attachment = re.fullmatch(rf"(?:a |an |the |some )?(?:{_IMG}) of (.+)", body, re.I)
            if attachment:
                return "check_whatsapp", {"action": "send", "contact": group, "image": attachment[1]}
        if verb.casefold() == "tell" and re.match(r"to\s+", body, re.I):
            body = _direct_message(re.sub(r"^to\s+", "", body, flags=re.I), "to")
        body = re.sub(r"^that\s+", "", _scrub_body(body), flags=re.I)
        if body:
            args = {"action": "send", "contact": group, "body": body}
            if verb.casefold() == "ask":
                if re.match(r"^(?:if|whether|who|what|where|when|why|how)\b", body, re.I):
                    args["style_question"] = True
                else:
                    args["body"] = body.rstrip("?") + "?"
            return "check_whatsapp", args
    dial = re.fullmatch(r"(?:whatsapp\s+)?call\s+(.+?)(?:\s+on whatsapp)?", direct, re.I)
    if dial:
        return "_call", {"contact": dial[1]}
    t = _clean(text)
    if not t:
        return None
    revision = re.fullmatch(
        r"(?:(?:actually|i meant)[, ]+)?(?:make it|make that|set it|change it|"
        r"(?:change|update|reset) (?:my |the |that )?timer)\s+(?:(?:to|for) )?(.+)", t, re.I
    )
    if revision:
        seconds = parse_timer_revision(revision[1])
        if seconds:
            return "timer", {"action": "update", "seconds": seconds}
    if re.fullmatch(r"catch me up(?: on (?:my |the )?(?:whatsapp )?chats)?", t, re.I):
        return "_catch_up", {}
    if re.fullmatch(r"actually[, ]+(?:queue it(?: (?:after this|next))?|play it next)", t, re.I):
        query, timestamp = _last_track
        if query and time.monotonic() - timestamp <= 120:
            return "control_music", {"action": "play_next", "query": query}
        return "_say", {"text": "Which song should I play next?"}
    change = re.fullmatch(r"actually[, ]+say (.+)", direct, re.I)
    if change:
        if not _last_send["contact"] or time.monotonic() - _last_send.get("at", 0) > 120:
            return "_say", {"text": "Who should I send that to?"}
        return "_revise_message", {"body": change[1]}
    if re.fullmatch(r"remember this(?: page)?(?: for later)?|remind me to (?:finish|read|revisit) this(?: page)?(?: .+)?", t, re.I):
        return "_page_reminder", {"request": t}
    follow_recipient = re.fullmatch(r"tell\s+(him|her|them)\s+(?:(to|that|saying)\s+)?(.+)", t, re.I)
    if follow_recipient:
        contact = _recent_contact()
        if not contact:
            return "_say", {"text": "Who should I send that to?"}
        body = _direct_message(follow_recipient[3], (follow_recipient[2] or "to").lower())
        return "check_whatsapp", {"action": "send", "contact": contact, "body": body}
    if re.fullmatch(
        r"(?:yes[, ]+|ok(?:ay)?[, ]+)?(?:please )?(?:do it|do that|send it|send that|go ahead|yes send(?: it)?)",
        t,
        re.I,
    ):
        if not _last_send["body"]:
            return "_say", {"text": "Send what?"}
        if _last_send.get("edited"):
            if time.monotonic() - _last_send["at"] > 120:
                return "_say", {"text": "That draft has expired. Please name the contact again."}
            return "_send_revision", {}
        if _last_send["ok"]:
            return "_say", {"text": f"That already went to {_last_send['contact']}."}
        return "check_whatsapp", {
            "action": "send",
            "contact": _last_send["contact"],
            "body": _last_send["body"],
        }
    if re.fullmatch(
        r"(?:learn my whatsapp (?:writing )?style|(?:learn|analyse|analyze) how i (?:text|reply|respond) on whatsapp)",
        _POLITE.sub("", text.strip(), count=1).strip(" .?!"), re.I,
    ):
        return "check_whatsapp", {"action": "learn_style"}
    if re.fullmatch(
        r"(?:(?:give|read|tell) (?:me|him) |what(?:'s| is) )?(?:my |the )?"
        r"daily briefing(?: (?:please|out loud))?",
        t, re.I,
    ):
        return "_daily_briefing", {}
    if re.fullmatch(r"(?:(?:start|enable|turn on|enter) )?(?:work )?focus mode(?: on)?", t, re.I):
        return "_focus_mode", {"enabled": True}
    if re.fullmatch(r"(?:(?:stop|disable|turn off|exit|end) (?:work )?focus mode|focus mode off)", t, re.I):
        return "_focus_mode", {"enabled": False}
    if re.fullmatch(r"(?:i(?:'m| am) (?:back|online)|stop (?:watching whatsapp|replying))", text.strip(" .!?"), re.I):
        return "_auto_reply", {"enabled": False}
    if re.fullmatch(r"(?:deal with|handle|reply to|answer) (?:my |the )?(?:unread )?(?:whatsapp )?(?:chats|dms|messages)", t, re.I):
        return "_deal_with_chats", {}
    auto_reply = re.fullmatch(
        r"(?:(turn on|turn off|enable|disable|start|stop) )?whatsapp auto[ -]repl(?:y|ies)(?: (on|off))?",
        text.strip().rstrip(".!?"), re.I,
    )
    if auto_reply:
        prefix, suffix = (part.casefold() if part else "" for part in auto_reply.groups())
        return "_auto_reply", {"enabled": prefix not in {"turn off", "disable", "stop"} and suffix != "off"}
    if _ABOUT.match(t):
        return "_say", {"text": _ABOUT_LINE}
    if _is_creator(t):
        return "_say", {"text": "Suhaan Chandwani created me."}
    if re.fullmatch(
        r"(?:your |jarvis )?state|status|"
        r"are you (?:on|off|running|listening|awake|there|up)",
        t,
        re.I,
    ):
        return "_say", {"text": "Jarvis is on."}
    fake = re.search(
        r"(?:check_whatsapp|send_message)\s+(?:to\s+|contact\s*=\s*)?(?P<who>[A-Za-z][\w.'-]*)\s+"
        r"(?:body\s*=\s*)[\"']?(?P<body>.+?)[\"']?\s*$",
        t,
        re.I,
    )
    if fake:
        who, body = fake.group("who").strip(), _scrub_body(fake.group("body").strip(" .\"'"))
        if who and body:
            if wants_apple_messages(t):
                return "send_message", {"to": who, "body": body}
            return "check_whatsapp", {"action": "send", "contact": who, "body": body}
    low = t.lower()

    opened = _parse_open(low)
    if opened:
        return opened
    if re.match(r"^(what('?s| is) the time|what time is it|tell me the time)$", low):
        return "get_info", {"kind": "time"}
    if re.search(
        r"how(?:'s| is) my (?:mac|system|computer)|"
        r"system (?:status|info|stats|health)|"
        r"what(?:'s| is) my (?:chipset|chip|processor|cpu)|"
        r"what chip|"
        r"(?:chip|chipset|processor) do i|"
        r"what chipset|"
        r"how many cores|"
        r"cores do i|"
        r"how much (?:memory|ram)|"
        r"(?:memory|ram) (?:usage|used|pressure)|"
        r"cpu (?:usage|temp|temperature|pressure|load)|"
        r"(?:cpu|chip|processor) temperature|"
        r"thermal pressure|"
        r"tell me about my (?:system|mac|computer)",
        low,
    ):
        return "get_info", {"kind": "system"}
    music_control = _parse_music_controls(t)
    if music_control:
        return music_control
    desk_cmd = _parse_desk(low)
    if desk_cmd:
        return desk_cmd
    if re.search(r"(turn off|disable|switch off)\s+dark mode", low):
        return "set_dark_mode", {"enabled": False}
    if re.search(r"(turn on|enable|switch on)\s+dark mode", low):
        return "set_dark_mode", {"enabled": True}

    if re.search(r"\b(disconnect|sign out|log out)\s+(my )?(gmail|google mail)\b", low):
        return "gmail", {"action": "disconnect"}
    if re.search(
        r"\b(connect|link|sign in|log in|add|set up|setup)\b.{0,24}\b(gmail|google mail|my email)\b",
        low,
    ) or re.search(r"\b(my )?(gmail|email) (is|address is)\b", low):
        m = re.search(r"[\w.+-]+@[\w.-]+\.\w+", t)
        spoken = re.search(
            r"\b((?:[\w.+-]+\s+)+(?:at|@)\s+(?:[\w.-]+\s+)*(?:gmail|googlemail|outlook|icloud|yahoo)\s+dot\s+\w+)\b",
            t,
            re.I,
        )
        addr = (m.group(0) if m else "") or (spoken.group(1) if spoken else "")
        args = {"action": "connect"}
        if addr:
            args["email"] = addr
        return "gmail", args
    if re.search(r"\b(gmail|google mail)\b.{0,20}\b(connected|signed in|which|what address)\b", low) or re.search(
        r"\bwhose gmail\b", low
    ):
        return "gmail", {"action": "status"}
    if re.search(
        r"\b(check|read|open|any|show|what's on|whats on)\b.{0,24}\b(gmail|google mail|(my |the )?(e-?mail|inbox|unread))\b",
        low,
    ) or re.fullmatch(
        r"(any )?(new |unread )?(gmail|e-?mails?|inbox)( for me)?",
        low,
    ):
        unread = not re.search(r"\ball (my )?(gmail|e-?mail|mail)\b", low)
        return "gmail", {"action": "inbox" if unread else "all"}
    em = re.search(
        r"^(?:please )?(?:send |write |draft )?(?:an |a )?(?:e-?mail|gmail) (?:to )(?P<who>.+?) "
        r"(?:saying|that says|that|about|subject)\s+(?P<body>.+)$",
        t,
        re.I,
    )
    if em:
        return "gmail", {
            "action": "send",
            "to": em.group("who").strip(),
            "body": _scrub_body(em.group("body")),
        }

    if re.search(r"\b(delete|unsend|recall|remove|take back)\b", low) and re.search(
        r"\b(picture|photo|image|pic|that|it|last|whatsapp)\b", low
    ):
        for_me = bool(
            re.search(
                r"\b(for me|only for me|just for me|from my (side|phone|chat)|for myself|on my side)\b",
                low,
            )
        )
        who = _extract_who(t)
        if not who:
            m = re.search(
                r"\b(?:to|with|from|on)\s+(?:my\s+)?([A-Za-z][\w.'-]+)",
                t,
                re.I,
            )
            if m and m.group(1).lower() not in _NOT_A_PERSON:
                who = m.group(1)
        args = {"action": "delete", "scope": "me" if for_me else "everyone"}
        if who:
            args["contact"] = who
        return "check_whatsapp", args

    who, photo = ("", "") if re.match(r"^ask\b", t, re.I) else _extract_photo_send(t)
    if who and photo:
        args = {"action": "send", "contact": who, "image": photo}
        return "check_whatsapp", args

    subject = "" if re.match(r"^ask\b", t, re.I) and _extract_who_body(t)[0] else _image_subject(t)
    if subject:
        return "show_image", {"query": subject}

    if _is_summary(t) and (
        _WA.search(t) or re.search(rf"\b({_PEOPLE}|chats?|messages?|people|everyone)\b", t, re.I)
    ):
        who = _extract_who(t)
        return "check_whatsapp", {"action": "summarize", "contact": who}

    who, topic = _extract_compose_send(t)
    if who and topic and not wants_apple_messages(t):
        remember_send(who, topic)
        return "check_whatsapp", {"action": "send", "contact": who, "compose": topic}

    if _is_messaging(t):
        follow = re.search(
            r"[, ]+and\s+(?:(?:please|then)\s+)?(?:keep (?:on )?(?:convincing|asking|messaging|texting)|"
            r"keep (?:on )?(?:talking|chatting) (?:to|with) (?:him|her|them)\b|"
            r"hold the conversation\b|continue the conversation\b|"
            r"persist\b|(?:keep (?:on )?)?(?:reply(?:ing)?|respond(?:ing)?) to (?:his|her|their) (?:replies|messages))\b.*$",
            t, re.I,
        )
        if follow and not re.search(r"\b(?:say exactly|saying|verbatim)\b", t[:follow.start()], re.I):
            t = t[:follow.start()].rstrip(" ,")
        else:
            follow = None
        who, body, reported = _extract_who_body(t)
        apple = wants_apple_messages(t)
        if apple:
            if who and body:
                args = {"to": who, "body": body}
                if reported:
                    args["style_question"] = True
                return "send_message", args
            return None
        # "tell X how to…" without an explicit say/saying body is a write-up, not a quote
        if who and body and re.match(r"how\s+(?:exactly\s+)?to\b", body, re.I):
            if re.search(r"\b(explain|paragraphs?|write-?up|guide)\b", low) or re.search(
                r"\btell\b", low
            ):
                remember_send(who, body)
                return "check_whatsapp", {"action": "send", "contact": who, "compose": body}
        if who and body:
            if reported:
                # Only the finished question is eligible to retry.
                remember_send("", "")
            else:
                punctuation = re.search(r"[?!]+$", t if follow else text.strip())
                wrapper_question = (
                    re.match(r"^(?:could|would|can) you\b", text.strip(), re.I)
                    and re.match(r"^i(?:['’]m| am| will|['’]ll)\b", body, re.I)
                )
                if punctuation and not (wrapper_question and punctuation[0] == "?"):
                    body += punctuation[0]
                remember_send(who, body)
            args = {"action": "send", "contact": who, "body": body}
            if follow or re.match(r"^ask\s", t, re.I):
                args["follow_up"] = True
            if reported:
                args["style_question"] = True
            return "check_whatsapp", args
        if who and re.search(r"\b(send|tell|share|forward|pass|attach)\b", low):
            return None
        if who:
            return "check_whatsapp", {"action": "read", "contact": who}
        if _WA.search(t):
            return "check_whatsapp", {"action": "read"}
        return None

    if looks_like_schedule(t):
        title = parse_title(t)
        when = parse_when(t)
        cal = bool(re.search(r"\b(calendar|appointment|on my calendar)\b", low)) or bool(
            re.search(r"\b(event|meeting)\b", low) and re.search(r"\b(add|create|make|put|schedule)\b", low)
        )
        args = {"kind": "event" if cal else "reminder", "title": title}
        if when:
            args["when"] = when.isoformat(timespec="minutes")
        return "schedule", args

    if re.search(r"\b(timer|countdown|count[\s-]?down)\b", low) or re.search(
        r"\bremind me (in|after)\b", low
    ):
        if re.search(r"\b(cancel|stop|kill|clear|delete)\b", low):
            return "timer", {"action": "cancel"}
        if re.search(r"\b(how long|time left|remaining|status)\b", low):
            return "timer", {"action": "status"}
        secs = parse_duration(t)
        if secs:
            return "timer", {"action": "set", "seconds": secs}

    if re.fullmatch(
        r"(pause|pause (?:my |the )?music|pause (?:my |the )?song|stop the music|stop music|"
        r"stop|stop it|stop talking|shut up|be quiet|quiet)",
        low,
    ):
        return "control_music", {"action": "pause"}
    if re.fullmatch(r"(resume|unpause|continue|play it)( the)?( music| song| track)?", low):
        return "control_music", {"action": "resume"}
    if _NEXT_TRACK.fullmatch(t):
        return "control_music", {"action": "next"}
    if _PREVIOUS_TRACK.fullmatch(t):
        return "control_music", {"action": "previous"}
    if re.fullmatch(
        r"(?:(?:what(?:'s| is) (?:this|playing|the song)|what (?:song|track) is playing)"
        r"(?: (?:on|in) (?:apple )?music)?|now playing)",
        low,
    ):
        return "control_music", {"action": "now_playing"}
    queue_text = re.sub(r"\s+(?:with music in (?:the )?(?:foreground|front))$", "", low)
    queue_options = {"foreground": True} if queue_text != low else {}
    queued = re.match(
        r"^(?:please |can you |could you )?(?:add|put|queue)\s+(?P<song>.+?)\s+"
        r"(?:in|into|on|onto|to|as)\s+(?:my\s+|the\s+)?"
        r"(?P<destination>queue|up next|play next|next (?:songs?|tracks?)(?: queue)?)$",
        queue_text,
    )
    if not queued:
        queued = re.match(r"^(?:please |can you |could you )?queue\s+(?P<song>.+)$", queue_text)
    if queued:
        song = re.sub(r"^(?:the song|the track|song|track)\s+", "", queued["song"].strip(), flags=re.I)
        destination = queued.groupdict().get("destination") or ""
        action = "play_next" if destination.startswith(("next ", "play next")) else "add_to_queue"
        return "control_music", {"action": action, "query": song.strip(" ."), **queue_options}
    play_next = re.match(
        r"^(?:please |can you |could you )?play\s+(.+?)\s+next$",
        queue_text,
    )
    if play_next:
        song = re.sub(r"^(?:the song|the track|song|track)\s+", "", play_next.group(1).strip(), flags=re.I)
        return "control_music", {"action": "play_next", "query": song.strip(" ."), **queue_options}
    if re.fullmatch(
        r"(?:some of |some )?(?:my )?(?:favourite songs|favourites)|"
        r"(?:my )?(?:liked|loved) songs|songs i (?:like|love)",
        low,
    ):
        return "control_music", {"action": "favourites"}
    mood = re.search(
        r"(?:play|put on|start|give (?:me|us)|put on some)(?: some)? "
        r"(.+?)(?: on apple music)?$",
        t,
        re.I,
    )
    if mood:
        wanted = mood.group(1).strip()
        if re.search(
            r"\b(relax(?:ing)?|chill|calm|focus|study|concentration|workout|gym|"
            r"sleep|party|jazz|classical|meditation|ambient|lofi|lo-fi)\b",
            wanted,
            re.I,
        ):
            aliases = [
                (r"\b(relax(?:ing)?|chill|calm)\b", "relaxing chill music"),
                (r"\b(focus|study|concentration)\b", "focus study music"),
                (r"\b(workout|gym)\b", "workout music"),
                (r"\bsleep\b", "sleep music"),
            ]
            query = wanted
            for pattern, replacement in aliases:
                if re.search(pattern, wanted, re.I):
                    query = replacement
                    break
            return "control_music", {"action": "play_mood", "query": query}
    if re.fullmatch(r"(play|start|put on|open)( some)?( apple)? music", low):
        return "control_music", {"action": "favourites"}
    m = re.match(r"^(play|put on|shuffle)(?: some)? (.+)$", t, re.I)
    if m:
        q = re.sub(r"\s+on apple music$", "", m.group(2), flags=re.I).strip()
        q = re.sub(r"^(?:play|put on)\s+", "", q, flags=re.I).strip()
        q = re.sub(r"^(me|us)\s+", "", q, flags=re.I).strip()
        q = re.sub(r"^(the song|the track)\s+", "", q, flags=re.I).strip()
        folded = re.sub(r"\s+", " ", q.lower())
        if re.fullmatch(
            r"(?:some |a little )?(?:of )?(?:my )?(?:favourite|favorite)(?:s| songs)?|"
            r"(?:my )?(?:liked|loved) songs|songs i (?:like|love)",
            folded,
        ):
            return "control_music", {"action": "favourites"}
        if folded in {
            "music", "apple music", "a song", "something", "anything",
            "songs", "some music", "some songs", "my music", "my songs",
        }:
            return "control_music", {"action": "favourites"}
        return "control_music", {"action": "play_search", "query": q}
    return None


_last_send = {"contact": "", "body": "", "ok": False}
_last_track = ("", 0.0)
_recent_recipient = ("", 0.0)


def _recent_contact():
    contact, verified_at = _recent_recipient
    return contact if time.monotonic() - verified_at <= 120 else ""


def remember_send(contact: str, body: str):
    _last_send["followup"] = False
    _last_send["edited"] = False
    _last_send["at"] = time.monotonic()
    _last_send["contact"] = (contact or "").strip()
    _last_send["body"] = (body or "").strip()
    _last_send["ok"] = False


def note_send_result(text: str):
    low = (text or "").lower()
    _last_send["ok"] = low.startswith(("whatsapp message sent", "whatsapp photo sent"))


def messaging_lock(text: str) -> bool:
    return _is_messaging(_clean(text))


def handle(text: str):
    global _recent_recipient, _last_track
    cleaned = _clean(text)
    spec = parse(text)
    if spec is None:
        if not _is_messaging(cleaned):
            hit = eggs.match(cleaned)
            if hit:
                line, fx = hit
                eggs.play(fx)
                return line
        return None
    name, args = spec
    if name == "_music_and_notifications":
        playback = handle(args["music"])
        notifications = handle(args["followup"])
        return f"{playback.rstrip('. ')}. {notifications}"
    if name == "_notifications":
        from .whatsapp import briefing
        return briefing(unread=True)
    if name == "_named_folder":
        from .apps import open_named_folder
        return open_named_folder(**args)
    if name == "_finder":
        from .apps import finder
        return finder(**args)
    if name == "_catch_up":
        from .auto_reply import catch_up
        return catch_up()
    if name == "_page_reminder":
        from .remind import save_page
        return save_page(**args)
    if name == "_revise_message":
        contact = _last_send["contact"]
        verified = _last_send["ok"]
        if not verified and not _last_send.get("followup"):
            from .whatsapp import _named_chat
            status = _named_chat(contact, args["body"], expected_draft=_last_send["body"], edit_only=True)
            if status != "draft revised":
                return "I couldn't verify the pending draft. Please check the chat."
        followup = verified or _last_send.get("followup", False)
        remember_send(contact, args["body"])
        _last_send.update(edited=True, followup=followup)
        prefix = "The original was sent. Send this follow-up" if verified else "Revised draft"
        return f"{prefix} to {contact}: {args['body']}. Say ‘send it’ to send."
    if name == "_send_revision":
        from .whatsapp import _named_chat
        body, contact = _last_send["body"], _last_send["contact"]
        result = _named_chat(contact, body, expected_draft=None if _last_send["followup"] else body)
        note_send_result(result)
        _last_send["edited"] = False
        if _last_send["ok"]:
            _recent_recipient = (contact, time.monotonic())
        else:
            _last_send["body"] = ""
        return flavor(result)
    if name == "_alert_replay":
        from .calling import replay_reply
        return replay_reply()
    if name == "_call":
        from .calling import place
        _recent_recipient = ("", 0.0)
        result = place(**args)
        if result.startswith(("Requested a WhatsApp voice call to ", "I played your alert to ")) or " replied, “" in result:
            _recent_recipient = (args["contact"], time.monotonic())
        return result
    if name == "_deal_with_chats":
        from .auto_reply import deal_with_chats
        return deal_with_chats()
    if name == "_auto_reply":
        from .auto_reply import set_enabled
        return set_enabled(**args)
    if name in {"_daily_briefing", "_focus_mode"}:
        from . import routines
        return routines.daily_briefing() if name == "_daily_briefing" else routines.focus_mode(**args)
    if name == "_say":
        return args.get("text") or "Ok."
    if name == "desk":
        from . import desk as desk_mod
        desk_mod.note(cleaned)
    if name == "send_message" and args.pop("style_question", False):
        from .compose import write_message

        body = write_message(args["body"], short=True)
        if not body:
            return "I couldn't turn that into a clear question. Say exactly what you'd like me to send."
        args["body"] = body
    sending = name == "check_whatsapp" and args.get("action") == "send"
    if sending:
        _recent_recipient = ("", 0.0)
        if args.get("body") and not args.get("style_question"):
            remember_send(args.get("contact", ""), args["body"])
    result = call_tool(name, args)
    if name == "control_music" and args.get("action") in {"play_search", "play_next", "add_to_queue"}:
        _last_track = (args.get("query", ""), time.monotonic())
    if sending:
        note_send_result(result)
        contact = args.get("contact", "")
        sent = re.fullmatch(r"WhatsApp message sent to (.+)\.", result)
        if sent and not re.search(r"[,;]|\band\b|&", sent[1] + " " + contact, re.I):
            _recent_recipient = (sent[1], time.monotonic())
            remember_send(sent[1], args.get("body", ""))
            note_send_result(result)
    return flavor(result)

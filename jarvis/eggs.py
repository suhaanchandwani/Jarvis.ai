"""Small hidden replies and overlay effects. Harmless, on purpose."""
import re

_emit = None


def attach(emit=None):
    global _emit
    _emit = emit


def play(fx: str):
    if not fx or _emit is None:
        return
    try:
        _emit(type="fx", value=fx)
    except Exception:
        pass


_EGGS = (
    (r"\biphonecolddih\b", "Shut up.", None),
    (r"open the pod bay doors", "I'm afraid I can't do that.", None),
    (r"\bwhat is love\b", "Baby don't hurt me.", None),
    (r"do a barrel roll", "Barrel roll.", "roll"),
    (r"\bhello world\b", "Hello, 2000. Jarvis is online.", "glitter"),
    (r"all your base", "All your base are belong to us.", "disco"),
    (r"the cake is a lie", "The cake is a lie. The timer is not.", None),
    (r"follow the white rabbit", "Down the rabbit hole.", "glitter"),
    (r"sudo make me a sandwich", "Ok. Sandwich protocol engaged. You are on your own for the bread.", None),
    (r"make me a sandwich", "Sudo make yourself a sandwich, sir.", None),
    (r"i(?:['’]?m| am) your father", "No. Suhaan Chandwani is.", None),
    (r"to infinity", "And beyond.", "roll"),
    (r"\bred pill\b|\bwhite rabbit\b", "There is no spoon. Only the overlay.", "disco"),
    (r"never gonna give you up", "I'm not going to do that, sir.", None),
    (r"meaning of life|answer to life", "Forty two. Same as it was in 2000.", None),
    (r"who(?:'s| is) suhaan", "The one who built me.", None),
    (r"\by2k\b|year 2000|millennium bug", "Still here. The chrome never left.", "disco"),
    (r"^ping(?: me)?$", "Pong.", None),
    (r"\bthis is fine\b", "The overlay is fine. Everything is fine.", "disco"),
    (r"take me to your (?:leader|creator)", "Suhaan Chandwani. He is already here.", None),
    (r"show me what you got", "Show me what you got.", "glitter"),
)


_COMPILED = [(re.compile(p, re.I), line, fx) for p, line, fx in _EGGS]


def match(text: str):
    t = (text or "").strip()
    if not t:
        return None
    for rx, line, fx in _COMPILED:
        if rx.search(t):
            return line, fx
    return None

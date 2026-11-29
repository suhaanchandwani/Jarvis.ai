"""Open Mac apps, and search inside them when asked."""
import re
from urllib.parse import quote_plus

from .mac import osascript, run as mac_run

_ALIASES = {
    "safari": "Safari",
    "chrome": "Google Chrome",
    "google chrome": "Google Chrome",
    "firefox": "Firefox",
    "arc": "Arc",
    "brave": "Brave Browser",
    "edge": "Microsoft Edge",
    "microsoft edge": "Microsoft Edge",
    "orion": "Orion",
    "notes": "Notes",
    "calendar": "Calendar",
    "mail": "Mail",
    "email": "Mail",
    "messages": "Messages",
    "imessage": "Messages",
    "finder": "Finder",
    "terminal": "Terminal",
    "iterm": "iTerm",
    "settings": "System Settings",
    "system settings": "System Settings",
    "system preferences": "System Settings",
    "photos": "Photos",
    "preview": "Preview",
    "app store": "App Store",
    "maps": "Maps",
    "apple maps": "Maps",
    "facetime": "FaceTime",
    "face time": "FaceTime",
    "reminders": "Reminders",
    "music": "Music",
    "apple music": "Music",
    "whatsapp": "WhatsApp",
    "cursor": "Cursor",
    "xcode": "Xcode",
    "pages": "Pages",
    "numbers": "Numbers",
    "keynote": "Keynote",
    "textedit": "TextEdit",
    "text edit": "TextEdit",
    "calculator": "Calculator",
    "weather": "Weather",
    "podcasts": "Podcasts",
    "news": "News",
    "stocks": "Stocks",
    "shortcuts": "Shortcuts",
    "freeform": "Freeform",
    "voice memos": "Voice Memos",
    "activity monitor": "Activity Monitor",
    "dictionary": "Dictionary",
    "contacts": "Contacts",
    "tv": "TV",
    "apple tv": "TV",
}

_BROWSERS = {
    "Safari", "Google Chrome", "Firefox", "Arc", "Brave Browser",
    "Microsoft Edge", "Orion",
}

_SEARCH_URLS = {
    "Maps": "maps://?q={q}",
    "App Store": "macappstore://search.itunes.apple.com/WebObjects/MZSearch.woa/wa/search?media=software&term={q}",
    "Dictionary": "dict://{q}",
}

_TYPE_SEARCH = r'''
on run argv
    set appName to item 1 of argv
    set q to item 2 of argv
    tell application appName to activate
    delay 0.7
    tell application "System Events"
        tell process appName
            set frontmost to true
            keystroke "f" using command down
            delay 0.25
            keystroke q
            delay 0.1
            key code 36
        end tell
    end tell
end run
'''


def _key(name: str) -> str:
    key = re.sub(r"\s+", " ", (name or "").strip().lower())
    key = re.sub(r"^(?:the|up)\s+", "", key)
    key = re.sub(r"\s+(?:app|application)$", "", key)
    return key.strip()


def _resolve(name: str) -> str:
    key = _key(name)
    if key in _ALIASES:
        return _ALIASES[key]
    return " ".join(part.capitalize() for part in key.split())


def _opened(name: str) -> bool:
    proc = mac_run(["open", "-a", name], capture_output=True, text=True)
    return proc.returncode == 0


def _open_url(name: str, url: str) -> bool:
    proc = mac_run(["open", "-a", name, url], capture_output=True, text=True)
    return proc.returncode == 0


def _search_field(name: str, query: str) -> bool:
    ok, _ = osascript(_TYPE_SEARCH, args=[name, query], timeout=15)
    return ok


def open_app(app: str, query: str = "") -> str:
    """Open a Mac app. A query searches in that app instead of being answered here."""
    name = _resolve(app)
    if name and name.casefold().removesuffix(".app") == "whatsapp":
        from .routines import focus_active
        if focus_active():
            return "WhatsApp is paused in Jarvis. Say turn off focus mode to use it again."
    query = re.sub(r"\s+", " ", (query or "").strip(" ."))
    if not name:
        return "I didn't catch which app to open."
    if query and name in _BROWSERS:
        url = "https://www.google.com/search?q=" + quote_plus(query)
        if not _open_url(name, url):
            return f"I couldn't open {name}."
        return f"Searching {name} for {query}."
    if query and name in _SEARCH_URLS:
        url = _SEARCH_URLS[name].format(q=quote_plus(query))
        if not _open_url(name, url):
            return f"I couldn't open {name}."
        return f"Searching {name} for {query}."
    if not _opened(name):
        return f"I couldn't open {name}."
    if not query:
        return f"{name} is open."
    if _search_field(name, query):
        return f"Searching {name} for {query}."
    return f"{name} is open, but I couldn't type the search."

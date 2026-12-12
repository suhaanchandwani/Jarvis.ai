"""Open Mac apps, and search inside them when asked."""
import re
import time
import subprocess
from pathlib import Path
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



# Only established destinations have an in-site search template.
_SITES = {
    "youtube": ("YouTube", "https://www.youtube.com/", "https://www.youtube.com/results?search_query="),
    "wikipedia": ("Wikipedia", "https://en.wikipedia.org/", "https://en.wikipedia.org/w/index.php?search="),
    "github": ("GitHub", "https://github.com/", "https://github.com/search?q="),
    "google": ("Google", "https://www.google.com/", "https://www.google.com/search?q="),
    "gmail": ("Gmail", "https://mail.google.com/", None),
}
_FOLDERS = {s.casefold(): s for s in ("Downloads", "Desktop", "Documents", "Pictures", "Movies", "Music", "Applications")}
_recent_site = ("", 0.0)
_finder_choices = ("", (), 0.0)


def _site_key(target):
    return {"you tube": "youtube", "git hub": "github", "g mail": "gmail"}.get(target.casefold(), target.casefold())


def _web_address(target):
    if re.fullmatch(r"(?:https?://)?(?:[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?\.)+[A-Za-z]{2,63}(?:[/?#][^\s]*)?", target, re.I):
        return target if "://" in target else "https://" + target
    return ""


def navigation(text):
    """Route explicit destinations before command normalization alters URLs or queries."""
    folder_name, choices, shown = _finder_choices
    if choices and time.monotonic() - shown < 120:
        ordinal = re.fullmatch(r"(?:the |open the |show me the )?(first|second|third)(?: one)?", text, re.I)
        if ordinal:
            index = ("first", "second", "third").index(ordinal[1].lower())
            if index < len(choices):
                return "_finder", {"folder": folder_name, "filename": choices[index]}
        for candidate in choices:
            if text.casefold() == candidate.casefold():
                return "_finder", {"folder": folder_name, "filename": candidate}
    folder = re.fullmatch(r"(?:open|show(?: me)?|take me to|bring up) (?:my |the )?(downloads|desktop|documents|pictures|movies|music|applications)( folder)?(?: in finder)?", text, re.I)
    if folder and (folder[1].lower() != "music" or folder[2] or text.lower().endswith("in finder")):
        return "_finder", {"folder": folder[1].lower()}
    named_folder = re.fullmatch(r"(?:open(?: up)?|show(?: me)?|find|take me to|bring up|go to) (?:my |the )?(.+?) folder(?: in finder)?", text, re.I)
    if named_folder:
        return "_named_folder", {"name": named_folder[1]}
    file = re.fullmatch(r"(?:find|show(?: me)?|reveal) (.+?) in (?:my |the )?(downloads|desktop|documents|pictures|movies|music)(?: folder)?", text, re.I)
    if file:
        return "_finder", {"folder": file[2].lower(), "filename": file[1]}

    follow = re.fullmatch(r"(?:(?:and |now |then )+)?(?:search(?: for)?|look up) (.+?)(?: on (?:there|it)| there)?", text, re.I)
    if follow and _recent_site[0] and time.monotonic() - _recent_site[1] < 120:
        if not re.search(r"\b(?:on|in|using|with)\s+\S+", follow[1], re.I):
            return "open_app", {"app": _recent_site[0], "query": follow[1]}

    search = re.fullmatch(r"(?:search|look up|find) (.+?) on (.+)", text, re.I)
    if search and _site_key(search[2]) in _SITES:
        return "open_app", {"app": search[2], "query": search[1]}
    search = re.fullmatch(r"search (.+?) for (.+)", text, re.I)
    if search and _site_key(search[1]) in _SITES:
        return "open_app", {"app": search[1], "query": search[2]}
    opened = re.fullmatch(r"(?:open(?: up)?|go to|take me to|bring up|pull up|launch|visit) (.+?)(?:[, ]+(?:(?:and|then) )+(?:search(?: for)?|look up) (.+))?", text, re.I)
    if opened:
        target = opened[1]
        if _site_key(target) in _SITES or _web_address(target):
            return "open_app", {"app": target, "query": opened[2] or ""}
        if target.casefold() in _ALIASES:
            return "open_app", {"app": target.lower(), "query": opened[2] or ""}
    return None


def open_named_folder(name):
    # Treat spoken text as a literal Spotlight value, never as query syntax.
    literal = re.sub(r'[\\"*?]', lambda match: "\\" + match[0], name)
    query = f'kMDItemFSName == "{literal}"cd && kMDItemContentTypeTree == "public.folder"'
    try:
        result = mac_run(["mdfind", "-onlyin", str(Path.home()), "-0", query],
                         capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.TimeoutExpired):
        return "I couldn't search for that folder in Spotlight."
    if result.returncode:
        return "I couldn't search for that folder in Spotlight."
    matches = sorted({Path(path) for path in result.stdout.split("\0") if path}, key=str)
    if not matches:
        return f"I couldn't find an indexed folder named {name}."
    if len(matches) > 1:
        locations = ", ".join(str(path.parent) for path in matches[:3])
        return f"I found {len(matches)} folders named {name}, including in {locations}. Which location did you mean?"
    if mac_run(["open", str(matches[0])]).returncode:
        return f"Finder couldn't open {matches[0].name}."
    return f"Opened {matches[0].name}."


def finder(folder, filename=""):
    global _finder_choices
    _finder_choices = ("", (), 0.0)
    root = Path("/Applications") if folder == "applications" else Path.home() / _FOLDERS[folder]
    if not filename:
        return (f"Opened {root.name}." if mac_run(["open", str(root)]).returncode == 0
                else f"I couldn't open {root.name}.")
    try:
        matches = [p for p in root.iterdir() if not p.name.startswith(".") and filename.casefold() in p.name.casefold()]
    except OSError:
        return f"I couldn't read {root.name}."
    exact = [p for p in matches if filename.casefold() == p.name.casefold()]
    exact = exact or [p for p in matches if filename.casefold() == p.stem.casefold()]
    matches = exact or matches
    if len(matches) != 1:
        if not matches:
            return f"I couldn't find that in {root.name}."
        choices = tuple(sorted((p.name for p in matches), key=str.casefold)[:3])
        _finder_choices = (folder, choices, time.monotonic())
        return f"I found {len(matches)} matches in {root.name}. " + ", ".join(choices) + ". Which one?"
    path = matches[0]
    return (f"Selected {path.name} in Finder." if mac_run(["open", "-R", str(path)]).returncode == 0
            else "Finder couldn't reveal that file.")


def open_app(app: str, query: str = "") -> str:
    """Open a Mac app. A query searches in that app instead of being answered here."""
    global _recent_site
    _recent_site = ("", 0.0)
    target = app.strip()
    key = _site_key(target)
    address = _web_address(target)
    if key in _SITES or address:
        label, home, search = _SITES.get(key, (target, address, None))
        if query and not search:
            return f"I can open {label}, but I don't have a search shortcut for it."
        url = search + quote_plus(query) if query else home
        if mac_run(["open", url]).returncode:
            return f"I couldn't open {label}."
        if search:
            _recent_site = (key, time.monotonic())
        return f"Searching {label} for {query}." if query else f"Opening {label}."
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

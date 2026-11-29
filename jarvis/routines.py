"""Voice-triggered daily briefing and Work Focus."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from xml.etree import ElementTree

import requests

from . import keys, music, whatsapp
from .mac import osascript

FOCUS_STATE = Path.home() / "Library/Application Support/Jarvis/focus-music-volume"


def focus_active():
    return FOCUS_STATE.is_file()


def _headlines():
    categories = {
        "Tech": "technology OR artificial intelligence",
        "Politics": "India politics OR world politics",
        "Money": "Indian economy OR financial markets",
    }
    cutoff = datetime.now(timezone.utc) - timedelta(days=1)

    def story(category, query):
        try:
            response = requests.get("https://news.google.com/rss/search", params={
                "q": query + " when:1d", "hl": "en-IN", "gl": "IN", "ceid": "IN:en",
            }, timeout=8)
            response.raise_for_status()
            for item in ElementTree.fromstring(response.content).findall("./channel/item"):
                title = item.findtext("title", "").strip()
                source = item.findtext("source", "").strip()
                try:
                    fresh = parsedate_to_datetime(item.findtext("pubDate", "")) >= cutoff
                except (ValueError, TypeError):
                    continue
                title = title.removesuffix(" - " + source).strip(" .")
                if fresh and 0 < len(title.split()) <= 18 and source:
                    return f"{category}. {title}. From {source}."
        except (requests.RequestException, ElementTree.ParseError):
            pass
        return f"{category}. I couldn't retrieve a fresh headline."

    with ThreadPoolExecutor(max_workers=3) as pool:
        return list(pool.map(lambda pair: story(*pair), categories.items()))


def daily_briefing():
    with ThreadPoolExecutor(max_workers=2) as pool:
        news = pool.submit(_headlines)
        chats = pool.submit(whatsapp.briefing)
        return "\n\n".join(["Daily briefing.", *news.result(), "WhatsApp. " + chats.result()])


def _work(enabled):
    command = "work-focus-on" if enabled else "work-focus-off"
    poster = keys.ensure_poster(require_helper=True)
    if poster == "python":
        from .work_focus import set_work
        return set_work(enabled)
    if poster == "helper":
        return keys.ask(command, timeout=10)
    return "access"


def focus_mode(enabled=True):
    status = _work(enabled)
    if status == "shortcut missing":
        name = "Jarvis Work Focus " + ("On" if enabled else "Off")
        return f"Create a Set Focus shortcut named {name} to switch Work Focus in the background."
    verified = status in {"changed", "already"}
    if not enabled:
        if focus_active():
            try:
                previous = int(FOCUS_STATE.read_text())
            except (OSError, ValueError):
                previous = None
            if previous is not None:
                ok, _ = osascript(f'tell application "Music" to set sound volume to {previous}', timeout=5)
                if not ok:
                    FOCUS_STATE.unlink(missing_ok=True)
                    return "WhatsApp is available again. I couldn't restore Music's volume."
            FOCUS_STATE.unlink(missing_ok=True)
        if not verified:
            return "WhatsApp is available again. I couldn't verify that Work Focus turned off in Control Center."
        return "Work Focus is off. WhatsApp is available again."
    if not verified:
        return "I couldn't switch Work Focus in Control Center. Check that Work exists and Jarvis has Accessibility access."

    ok, volume = osascript('tell application "Music" to get sound volume', timeout=5)
    FOCUS_STATE.parent.mkdir(parents=True, exist_ok=True)
    if not focus_active():
        FOCUS_STATE.write_text(volume.strip() if ok and volume.strip().isdigit() else "")
    pid = whatsapp._whatsapp_pid()
    whatsapp_closed = not pid
    if not whatsapp_closed:
        ok, _ = osascript(
            'function run(a) { ObjC.import("AppKit"); '
            'return $.NSRunningApplication.runningApplicationWithProcessIdentifier(Number(a[0])).terminate; }',
            args=[str(pid)], language="JavaScript", timeout=5,
        )
        whatsapp_closed = whatsapp._wait_for_process_exit()
    ok, _ = osascript('tell application "Music" to set sound volume to 15', timeout=5)
    playback = music.control_music("favourites") if ok else "I couldn't set a low Music volume."
    app_status = "WhatsApp is closed." if whatsapp_closed else "WhatsApp is still open. Jarvis has paused its WhatsApp commands."
    return f"Work Focus is on. {app_status} {playback}"

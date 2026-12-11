import json
from datetime import datetime
import psutil
import requests

from .mac import osascript
from .messages import find_contact, save_contact, send_message
from .music import control_music
from .remind import schedule
from .timer import timer
from .images import show_image
from .maths import calculate
from .web import search_web
from .whatsapp import check_whatsapp
from .gmail import gmail
from .apps import open_app
from .system import system_report
from .desk import desk


def set_dark_mode(enabled: bool) -> str:
    """Turn macOS dark mode on or off."""
    flag = "true" if enabled else "false"
    ok, text = osascript(f'''
tell application "System Events"
    tell appearance preferences
        set dark mode to {flag}
    end tell
end tell
''')
    if ok:
        return "Dark mode is on." if enabled else "Dark mode is off."
    return f"Couldn't change appearance: {text}. Allow Terminal to control System Events in Privacy & Security > Automation."

BLOCKED = ("do shell script", "rm -", "sudo")


def run_applescript(script: str) -> str:
    """Run an AppleScript snippet and return its output."""
    low = script.lower()
    if any(b in low for b in BLOCKED):
        return "Refused: script contains a disallowed command."
    if "spotify" in low or 'application "music"' in low:
        return "Refused. Use the control_music tool for Apple Music, never Spotify or Music AppleScript."
    ok, text = osascript(script)
    return text or "Done." if ok else f"Error: {text}"


def get_info(kind: str, location: str = "") -> str:
    """Fetch the time, weather (via wttr.in), or system stats."""
    if kind == "time":
        return datetime.now().strftime("It's %-I:%M %p.")
    if kind == "weather":
        r = requests.get(
            f"https://wttr.in/{location}",
            params={"format": "%l: %C, %t, humidity %h, wind %w"},
            timeout=10,
        )
        return r.text.strip()
    if kind == "system":
        return system_report()
    return "Unknown kind; use 'weather' or 'system'."


TOOL_SCHEMAS = [
    {"type": "function", "function": {
        "name": "open_app",
        "description": "Open a Mac app, website address, or named site such as YouTube. If they also said search, look up, or google, "
                       "pass that text as query so the search runs inside the app. "
                       "Safari and other browsers open a Google search. Do not answer the "
                       "search yourself and do not use search_web for it.",
        "parameters": {"type": "object", "properties": {
            "app": {"type": "string", "description": "App name, such as Safari or Notes"},
            "query": {"type": "string", "description": "What to search in that app, if they asked"}},
            "required": ["app"]}}},
    {"type": "function", "function": {
        "name": "run_applescript",
        "description": "Run AppleScript on macOS for volume or opening apps. "
                       "Do not use this for Messages or Music.",
        "parameters": {"type": "object", "properties": {
            "script": {"type": "string", "description": "AppleScript source"}}, "required": ["script"]}}},
    {"type": "function", "function": {
        "name": "desk",
        "description": "Mac controls Siri would do. action: volume_up, volume_down, volume_set, "
                       "volume_mute, volume_unmute, volume_status, battery, clipboard, calendar, "
                       "screenshot, lock, lockdown, shutdown, restart, sleep_display, trash. "
                       "amount is 0-100 for volume_set. "
                       "This is the Mac speaker volume, never Apple Music's slider.",
        "parameters": {"type": "object", "properties": {
            "action": {"type": "string"},
            "amount": {"type": "string"}},
            "required": ["action"]}}},
    {"type": "function", "function": {
        "name": "get_info",
        "description": "Get the current time, weather for a location, or this Mac's chip, cores, "
                       "memory use, memory pressure, CPU load, and thermal pressure.",
        "parameters": {"type": "object", "properties": {
            "kind": {"type": "string", "enum": ["time", "weather", "system"]},
            "location": {"type": "string", "description": "City for weather; empty for auto"}},
            "required": ["kind"]}}},
    {"type": "function", "function": {
        "name": "send_message",
        "description": "ONLY if they explicitly said iMessage, SMS, or blue bubble. "
                       "Otherwise use check_whatsapp. 'to' is mum, a Contacts name, phone, or email.",
        "parameters": {"type": "object", "properties": {
            "to": {"type": "string", "description": "Recipient alias, name, phone, or email"},
            "body": {"type": "string", "description": "Message text to send"}},
            "required": ["to", "body"]}}},
    {"type": "function", "function": {
        "name": "find_contact",
        "description": "Look up a person in macOS Contacts, including aliases like mum or dad.",
        "parameters": {"type": "object", "properties": {
            "name": {"type": "string"}}, "required": ["name"]}}},
    {"type": "function", "function": {
        "name": "save_contact",
        "description": "Remember an alias, e.g. alias='mum' and name_or_handle='Her Contacts name'.",
        "parameters": {"type": "object", "properties": {
            "alias": {"type": "string"},
            "name_or_handle": {"type": "string", "description": "Contacts name, phone, or email"}},
            "required": ["alias", "name_or_handle"]}}},
    {"type": "function", "function": {
        "name": "set_dark_mode",
        "description": "Turn macOS dark mode on or off.",
        "parameters": {"type": "object", "properties": {
            "enabled": {"type": "boolean", "description": "true for dark mode, false for light mode"}},
            "required": ["enabled"]}}},
    {"type": "function", "function": {
        "name": "control_music",
        "description": "Control Apple Music. A named song plays from Favourite Songs if it "
                       "is there, otherwise the library, otherwise the Apple Music catalog. "
                       "Change shuffle, repeat, or the Music volume only if explicitly requested. "
                       "action: play, pause, next, previous, now_playing, favourites, "
                       "play_song, play_artist, play_album, play_playlist, play_search, play_mood, "
                       "add_to_queue, play_next, remove_queue, remove_library, favourite, unfavourite, "
                       "restart_track, repeat_off, repeat_one, repeat_all, shuffle_on, shuffle_off, "
                       "volume, mute, unmute, seek, seek_relative. "
                       "Playing a song keeps the rest of its playlist queued. "
                       "Use add_to_queue to append, play_next to play a song next, and resume to continue playback. "
                       "Use play_search with the song title for 'play Die Trying'. "
                       "If the tool says the song was not found, say that. Do not agree. "
                       "Use play_mood for relaxing, focus, workout, or sleep.",
        "parameters": {"type": "object", "properties": {
            "action": {"type": "string"},
            "query": {"type": "string", "description": "Track title and optional artist, or seconds/percent for seek and volume."}},
            "required": ["action"]}}},
    {"type": "function", "function": {
        "name": "check_whatsapp",
        "description": "WhatsApp. action=send to message someone, action=summarize to recap a chat, "
                       "action=read to look at the thread, action=delete to unsend the last picture "
                       "in that chat. Delete uses scope=everyone by default; scope=me only if they "
                       "said delete for me. contact is mum or Alex. "
                       "body is exact text to send. For 'explain to X…', 'tell X how to…', or "
                       "'send X a few paragraphs about…', set compose to the topic instead of body "
                       "so Jarvis writes the explanation, then sends it. "
                       "To send a picture, set image to the subject "
                       "(or 'this' for the last picture shown) and optionally body as a caption. "
                       "Default channel; do not use send_message.",
        "parameters": {"type": "object", "properties": {
            "action": {"type": "string", "enum": ["open", "read", "send", "summarize", "delete"]},
            "contact": {"type": "string"},
            "body": {"type": "string"},
            "compose": {
                "type": "string",
                "description": "Topic to write into a few paragraphs, then send. Use instead of body.",
            },
            "image": {"type": "string", "description": "Picture subject, or 'this' for the last shown picture"},
            "scope": {"type": "string", "enum": ["everyone", "me"],
                      "description": "For delete: everyone (default) or me"}},
            "required": ["action"]}}},
    {"type": "function", "function": {
        "name": "schedule",
        "description": "Add a reminder to Apple Reminders or an event to Calendar. "
                       "kind=reminder (default) or kind=event. title is what to remember. "
                       "when is an ISO datetime or a phrase like 'tomorrow 3pm'. "
                       "Use reminder for 'remind me to…'. Use event for calendar, meetings, appointments.",
        "parameters": {"type": "object", "properties": {
            "kind": {"type": "string", "enum": ["reminder", "event"]},
            "title": {"type": "string"},
            "when": {"type": "string"},
            "minutes": {"type": "integer", "description": "Event length in minutes; default 60"}},
            "required": ["title"]}}},
    {"type": "function", "function": {
        "name": "timer",
        "description": "Set, cancel, or check a countdown timer. action=set with seconds "
                       "(and optional label), action=cancel, or action=status. "
                       "Use this when they ask to set a timer, countdown, or remind them in a duration.",
        "parameters": {"type": "object", "properties": {
            "action": {"type": "string", "enum": ["set", "cancel", "status"]},
            "seconds": {"type": "integer", "description": "Duration in seconds for action=set"},
            "label": {"type": "string", "description": "Optional name for the timer"}},
            "required": ["action"]}}},
    {"type": "function", "function": {
        "name": "show_image",
        "description": "Look up a picture on the internet and display it. Use when they "
                       "ask to pull up, show, or find an image, picture, or photo of something. "
                       "query is the subject, such as 'cat'.",
        "parameters": {"type": "object", "properties": {
            "query": {"type": "string", "description": "What the picture should show"}},
            "required": ["query"]}}},
    {"type": "function", "function": {
        "name": "calculate",
        "description": "Exact arithmetic. Use for sums, products, percentages, powers, "
                       "square roots, and any numeric calculation. Pass the expression in "
                       "expression, e.g. '17*23' or '12 percent of 80'.",
        "parameters": {"type": "object", "properties": {
            "expression": {"type": "string", "description": "The sum or formula to evaluate"}},
            "required": ["expression"]}}},
    {"type": "function", "function": {
        "name": "gmail",
        "description": "The user's own Gmail on this Mac, never Cursor's account. "
                       "action=connect with email to link their Gmail (app password via dialog). "
                       "action=inbox for unread, action=all for recent mail, action=status, "
                       "action=disconnect, action=send with to, body, optional subject.",
        "parameters": {"type": "object", "properties": {
            "action": {"type": "string", "enum": [
                "connect", "inbox", "all", "send", "status", "disconnect"
            ]},
            "email": {"type": "string", "description": "Their Gmail address for connect"},
            "to": {"type": "string"},
            "body": {"type": "string"},
            "subject": {"type": "string"}},
            "required": ["action"]}}},
    {"type": "function", "function": {
        "name": "search_web",
        "description": "Search the live internet or read a URL. Use this for news, facts, "
                       "people, sports, science, how-to questions, or anything that may have "
                       "changed. Pass query for a search, or url to read a specific page.",
        "parameters": {"type": "object", "properties": {
            "query": {"type": "string", "description": "Search question or keywords"},
            "url": {"type": "string", "description": "Optional specific page to read"}},
            "required": ["query"]}}},
]

REGISTRY = {
    "run_applescript": run_applescript,
    "get_info": get_info,
    "send_message": send_message,
    "find_contact": find_contact,
    "save_contact": save_contact,
    "control_music": control_music,
    "set_dark_mode": set_dark_mode,
    "check_whatsapp": check_whatsapp,
    "search_web": search_web,
    "calculate": calculate,
    "show_image": show_image,
    "timer": timer,
    "schedule": schedule,
    "gmail": gmail,
    "open_app": open_app,
    "desk": desk,
}


def call_tool(name: str, args) -> str:
    fn = REGISTRY.get(name)
    if not fn:
        return f"Unknown tool {name}"
    if isinstance(args, str):
        try:
            args = json.loads(args) if args.strip() else {}
        except json.JSONDecodeError:
            args = {}
    if not isinstance(args, dict):
        args = {}
    try:
        return fn(**args)
    except TypeError as e:
        return f"Tool error: {e}"
    except Exception as e:
        return f"Tool error: {e}"

"""Look up macOS Contacts and send iMessage/SMS via Messages.app."""
import json
import os
import re
import subprocess
import time
from typing import Dict, List, Optional

from .config import LOCAL
from .mac import osascript, run as mac_run

def contacts_automation_status():
    """Check the Apple Events grant without requesting permission or reading contacts."""
    import ctypes as ct
    ae = ct.CDLL("/System/Library/Frameworks/CoreServices.framework/CoreServices")
    class Descriptor(ct.Structure):
        _fields_ = [("kind", ct.c_uint32), ("handle", ct.c_void_p)]
    target = Descriptor()
    bundle = b"com.apple.AddressBook"
    status = ae.AECreateDesc(int.from_bytes(b"bund", "big"), bundle, len(bundle), ct.byref(target))
    if status == 0:
        try:
            status = ae.AEDeterminePermissionToAutomateTarget(ct.byref(target), int.from_bytes(b"core", "big"), int.from_bytes(b"getd", "big"), False)
        finally:
            ae.AEDisposeDesc(ct.byref(target))
    return {0: "allowed", -1744: "approval-needed", -1743: "denied", -600: "app-closed"}.get(status, str(status))


_LEGACY_CONTACTS_PATH = os.path.join(os.path.dirname(os.path.dirname(__file__)), "contacts.json")
CONTACTS_PATH = (os.path.expanduser("~/Library/Application Support/Jarvis/contacts.json")
                 if os.environ.get("JARVIS_LAUNCHER_PID") else _LEGACY_CONTACTS_PATH)
FAMILY_ALIASES = {
    "mum": ("mum", "mom", "mother", "mama", "mommy"),
    "mom": ("mum", "mom", "mother", "mama", "mommy"),
    "mother": ("mum", "mom", "mother", "mama", "mommy"),
    "dad": ("dad", "papa", "pops", "father", "daddy"),
    "papa": ("dad", "papa", "pops", "father", "daddy"),
    "pops": ("dad", "papa", "pops", "father", "daddy"),
    "father": ("dad", "papa", "pops", "father", "daddy"),
}

_LOOKUP = r'''
function run(argv) {
  const q = String(argv[0] || "").trim();
  if (!q) return "";
  const Contacts = Application("Contacts");
  let people = [];
  try {
    people = Contacts.people.whose({_or: [
      {name: {_contains: q}},
      {firstName: {_contains: q}},
      {lastName: {_contains: q}},
      {nickname: {_contains: q}}
    ]})();
  } catch (e) {
    return "";
  }
  const rows = [];
  const n = Math.min(people.length, 8);
  for (let i = 0; i < n; i++) {
    const p = people[i];
    let name = "", nick = "";
    try { name = String(p.name() || ""); } catch (e) { continue; }
    try { nick = String(p.nickname() || ""); } catch (e) {}
    if (nick === "null" || nick === "undefined" || nick === "missing value") nick = "";
    const phones = [], emails = [];
    try {
      const ph = p.phones();
      for (let j = 0; j < ph.length; j++) phones.push(String(ph[j].value()));
    } catch (e) {}
    try {
      const em = p.emails();
      for (let j = 0; j < em.length; j++) emails.push(String(em[j].value()));
    } catch (e) {}
    rows.push([name, nick, phones.join(","), emails.join(",")].join("\t"));
  }
  return rows.join("\n");
}
'''

_RELATED = r'''
function run() {
  const Contacts = Application("Contacts");
  try {
    const rel = Contacts.myCard().relatedNames();
    const rows = [];
    for (let i = 0; i < rel.length; i++) {
      rows.push(String(rel[i].label()) + "\t" + String(rel[i].value()));
    }
    return rows.join("\n");
  } catch (e) {
    return "";
  }
}
'''

_SEND_CHAT = r'''
on run argv
    set theBody to item 1 of argv
    set theName to item 2 of argv
    set handleList to {}
    if (count of argv) ≥ 3 then set handleList to items 3 thru -1 of argv
    tell application "Messages"
        set n to count of chats
        repeat with i from 1 to n
            set c to chat i
            set hid to ""
            try
                set hid to id of c as string
            end try
            repeat with h in handleList
                set hs to h as string
                if hs is not "" and hid contains hs then
                    send theBody to c
                    return "sent existing chat"
                end if
            end repeat
            try
                repeat with p in participants of c
                    set ph to ""
                    set pn to ""
                    try
                        set ph to handle of p as string
                    end try
                    try
                        set pn to name of p as string
                    end try
                    if theName is not "" and pn is theName then
                        send theBody to c
                        return "sent existing name"
                    end if
                    repeat with h in handleList
                        set hs to h as string
                        if hs is not "" and (ph contains hs or hid contains hs) then
                            send theBody to c
                            return "sent existing handle"
                        end if
                    end repeat
                end repeat
            end try
        end repeat
        error "no existing chat"
    end tell
end run
'''

_SEND_SMS = r'''
on run argv
    set theHandle to item 1 of argv
    set theBody to item 2 of argv
    tell application "Messages"
        set smsService to id of 1st account whose service type is SMS
        set theBuddy to participant theHandle of account id smsService
        send theBody to theBuddy
        return "sent SMS"
    end tell
end run
'''

_SEND_IMESSAGE = r'''
on run argv
    set theHandle to item 1 of argv
    set theBody to item 2 of argv
    tell application "Messages"
        set targetService to id of 1st account whose service type is iMessage
        set theBuddy to participant theHandle of account id targetService
        send theBody to theBuddy
        return "sent iMessage"
    end tell
end run
'''

_FIND_HANDLES = r'''
on run argv
    set theName to item 1 of argv
    tell application "Messages"
        set hs to {}
        set n to count of chats
        repeat with i from 1 to n
            try
                repeat with p in participants of chat i
                    set pn to ""
                    try
                        set pn to name of p as string
                    end try
                    if pn is theName or pn contains theName then
                        try
                            set end of hs to (handle of p as string)
                        end try
                    end if
                end repeat
            end try
        end repeat
        set AppleScript's text item delimiters to linefeed
        return hs as string
    end tell
end run
'''

_SEND_VIA = r'''
on run argv
    set theHandle to item 1 of argv
    set theBody to item 2 of argv
    set theService to item 3 of argv
    tell application "Messages"
        launch
        delay 0.6
        if theService is "SMS" then
            set acct to id of 1st account whose service type is SMS
            set prefix to "SMS;-;"
        else
            set acct to id of 1st account whose service type is iMessage
            set prefix to "iMessage;-;"
        end if
        try
            send theBody to chat id (prefix & theHandle)
            return "sent " & theService & " chat"
        end try
        set theBuddy to participant theHandle of account id acct
        send theBody to theBuddy
        return "sent " & theService & " participant"
    end tell
end run
'''

# iPhone contacts go via iMessage; Pops is SMS-only.
SERVICE_BY_KEY = {
    "mum": "imessage",
    "mom": "imessage",
    "mother": "imessage",
    "pops": "sms",
    "papa": "sms",
    "dad": "sms",
    "father": "sms",
    **LOCAL.get("message_services", {}),
}


def _load_saved() -> Dict[str, str]:
    path = CONTACTS_PATH if os.path.isfile(CONTACTS_PATH) else _LEGACY_CONTACTS_PATH
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        return {str(k).lower(): str(v).strip() for k, v in data.items() if str(v).strip()}
    except (OSError, json.JSONDecodeError):
        return {}


def save_contact(alias: str, name_or_handle: str) -> str:
    """Remember that an alias like 'mum' maps to a Contacts name, phone, or email."""
    alias = alias.strip().lower()
    name_or_handle = name_or_handle.strip()
    if not alias or not name_or_handle:
        return "Need both an alias and a name or phone number."
    data = _load_saved()
    data[alias] = name_or_handle
    if alias in ("mum", "mom", "mother"):
        for extra in ("mum", "mom", "mother"):
            data[extra] = name_or_handle
    os.makedirs(os.path.dirname(CONTACTS_PATH), exist_ok=True)
    with open(CONTACTS_PATH, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
    return f"Saved {alias} as {name_or_handle}."


def _related_aliases() -> Dict[str, str]:
    ok, text = osascript(_RELATED, language="JavaScript")
    if not ok or not text:
        return {}
    out = {}
    for line in text.splitlines():
        if "\t" not in line:
            continue
        label, value = line.split("\t", 1)
        key = re.sub(r"[^a-z]", "", label.lower())
        if key and value.strip():
            out[key] = value.strip()
    return out


def _parse_hits(text: str) -> List[dict]:
    people = []
    for line in text.splitlines():
        parts = line.split("\t")
        if not parts or not parts[0].strip():
            continue
        name = parts[0].strip()
        nick = parts[1].strip() if len(parts) > 1 and parts[1] != "missing value" else ""
        phones = [p.strip() for p in (parts[2].split(",") if len(parts) > 2 else []) if p.strip()]
        emails = [e.strip() for e in (parts[3].split(",") if len(parts) > 3 else []) if e.strip()]
        people.append({"name": name, "nickname": nick, "phones": phones, "emails": emails})
    return people


def _search_contacts(query: str) -> List[dict]:
    variants = []
    for variant in (query, query.strip().title(), query.strip().lower()):
        if variant and variant not in variants:
            variants.append(variant)
    found = []
    seen = set()
    for variant in variants:
        ok, text = osascript(_LOOKUP, args=[variant], timeout=12, language="JavaScript")
        if not ok or not text:
            continue
        for person in _parse_hits(text):
            key = person["name"].strip().lower()
            if key in seen:
                continue
            seen.add(key)
            found.append(person)
        if found:
            break
    return _prefer_exact(query, found)


def _prefer_exact(query: str, people: List[dict]) -> List[dict]:
    q = query.strip().lower()
    exact = [
        p for p in people
        if p["name"].strip().lower() == q or (p.get("nickname") or "").strip().lower() == q
    ]
    if exact:
        return exact
    # Prefer a saved full name over cousins named "X Mum"
    starts = [p for p in people if p["name"].strip().lower().startswith(q + " ")]
    return starts or people


def _is_handle(value: str) -> bool:
    v = value.strip()
    if "@" in v:
        return True
    digits = re.sub(r"\D", "", v)
    return len(digits) >= 8


def phone_variants(raw: str) -> List[str]:
    raw = (raw or "").strip()
    digits = re.sub(r"\D", "", raw)
    out = []
    def add(x):
        if x and x not in out:
            out.append(x)
    add(raw)
    add(digits)
    if digits:
        add("+" + digits)
        if digits.startswith("0") and len(digits) >= 10:
            add("+44" + digits[1:])
            add("44" + digits[1:])
        if digits.startswith("44"):
            add("+" + digits)
            add("0" + digits[2:])
        if digits.startswith("91") and len(digits) >= 12:
            add("+" + digits)
    return out


def find_contact(name: str) -> str:
    """Find a person in Contacts, including family aliases like mum or dad."""
    people, resolved = _resolve(name)
    if not people:
        hint = ""
        if name.strip().lower() in FAMILY_ALIASES.get("mum", ()):
            hint = " I don't have your mum saved yet. Tell me her name as it appears in Contacts."
        return f"No contact found for {name}." + hint
    lines = []
    for p in people:
        handles = ", ".join(p["phones"] + p["emails"]) or "no phone or email"
        nick = f" (nickname {p['nickname']})" if p["nickname"] else ""
        lines.append(f"{p['name']}{nick}: {handles}")
    prefix = f"Resolved {name} to {resolved}. " if resolved and resolved.lower() != name.strip().lower() else ""
    return prefix + " | ".join(lines)


def _resolve(name: str):
    q = name.strip()
    if not q:
        return [], ""
    saved = _load_saved()
    related = {}
    try:
        related = _related_aliases() if q.lower() in FAMILY_ALIASES and not saved.get(q.lower()) else {}
    except Exception:
        related = {}

    key = q.lower()
    mapped = saved.get(key) or related.get(key)
    if not mapped and key in FAMILY_ALIASES:
        for alt in FAMILY_ALIASES[key]:
            mapped = saved.get(alt) or related.get(alt)
            if mapped:
                break
        if not mapped:
            for alt in FAMILY_ALIASES[key]:
                hits = _search_contacts(alt)
                if hits:
                    return hits, alt
            return [], q

    lookup = mapped or q
    if _is_handle(lookup):
        return [{"name": q, "nickname": "", "phones": [lookup] if "@" not in lookup else [],
                 "emails": [lookup] if "@" in lookup else []}], lookup
    hits = _search_contacts(lookup)
    if hits:
        return hits, lookup
    return [], lookup


def _pick_handle(person: dict) -> Optional[str]:
    if person.get("phones"):
        return person["phones"][0]
    if person.get("emails"):
        return person["emails"][0]
    return None


def _all_handles(person: dict) -> List[str]:
    handles = []
    for phone in person.get("phones") or []:
        handles.extend(phone_variants(phone))
    for email in person.get("emails") or []:
        if email and email not in handles:
            handles.append(email)
    plus = [h for h in handles if str(h).startswith("+")]
    rest = [h for h in handles if h not in plus]
    return plus + rest


def _service_for(to: str, person_name: str) -> str:
    for key in (to.strip().lower(), person_name.strip().lower(), person_name.strip().lower().split(" ")[0]):
        if key in SERVICE_BY_KEY:
            return SERVICE_BY_KEY[key]
    return "imessage"


def _handles_from_messages(name: str) -> List[str]:
    ok, text = osascript(_FIND_HANDLES, args=[name], timeout=45)
    if not ok or not text:
        return []
    out = []
    for line in text.splitlines():
        h = line.strip()
        if h and h not in out and h != "missing value":
            out.append(h)
    return out


def send_message(to: str, body: str) -> str:
    """Send via iMessage for iPhone contacts, SMS for Pops."""
    body = (body or "").strip()
    if not body:
        return "Need a message body."
    people, resolved = _resolve(to)
    if not people:
        if to.strip().lower() in FAMILY_ALIASES.get("mum", ()):
            return ("I couldn't find your mum in Contacts. Tell me her name as it appears "
                    "in the Contacts app, and I will save it as mum.")
        return f"Couldn't find a contact for {to}."
    if len(people) > 1 and not _is_handle(resolved):
        named = [p for p in people if p["name"].strip().lower() == (resolved or to).strip().lower()]
        with_phone = [p for p in (named or people) if p.get("phones")]
        people = with_phone or named or people
    person = people[0]
    service = _service_for(to, person["name"])
    label = "iMessage" if service == "imessage" else "SMS"
    handles = _handles_from_messages(person["name"]) + _all_handles(person)
    # Unique, prefer +E.164 from Messages itself
    seen, ordered = set(), []
    for h in handles:
        if h and h not in seen:
            seen.add(h)
            ordered.append(h)
    handles = ordered
    if not handles:
        return f"Found {person['name']} but they have no phone or email."
    mac_run(["open", "-a", "Messages"], check=False, stdout=subprocess.DEVNULL)
    time.sleep(0.5)
    errors = []
    for handle in handles:
        ok, text = osascript(_SEND_VIA, args=[handle, body, label], timeout=30)
        print(f"  [msg] {label} {handle!r} -> {ok} {text}")
        if ok:
            kind = "iMessage" if service == "imessage" else "SMS"
            return f"{kind} sent to {person['name']}."
        errors.append(text)
    err = errors[-1] if errors else "unknown error"
    return (f"Couldn't send {label} to {person['name']}: {err}. "
            "In Messages, check that iMessage is signed in, then try once from the thread yourself.")

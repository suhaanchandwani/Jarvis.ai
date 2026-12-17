"""Gmail for Jarvis via IMAP/SMTP. Uses an address you choose, never Cursor's login."""
import email
import imaplib
import json
import os
import re
import smtplib
import subprocess
from email.header import decode_header, make_header
from email.utils import parseaddr, parsedate_to_datetime
from email.mime.text import MIMEText

from .mac import osascript, quiet_env
from .messages import _resolve

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_LEGACY_STORE = os.path.join(_ROOT, "data", "gmail.json")
_STORE = (os.path.expanduser("~/Library/Application Support/Jarvis/gmail.json")
          if os.environ.get("JARVIS_LAUNCHER_PID") else _LEGACY_STORE)
_KEYCHAIN = "jarvis-gmail"
_IMAP = "imap.gmail.com"
_SMTP = "smtp.gmail.com"


def _load():
    try:
        path = _STORE if os.path.isfile(_STORE) else _LEGACY_STORE
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict):
            return data
    except (OSError, ValueError):
        pass
    return {}


def _save(data: dict):
    os.makedirs(os.path.dirname(_STORE), exist_ok=True)
    with open(_STORE, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)


def _norm_email(raw: str) -> str:
    t = (raw or "").strip().lower()
    t = t.replace(" at ", "@").replace(" [@] ", "@")
    t = re.sub(r"\s+at\s+", "@", t)
    t = re.sub(r"\s+dot\s+", ".", t)
    t = re.sub(r"\s+", "", t)
    t = t.strip(" .,:;")
    if t and "@" not in t and re.match(r"^[\w.+-]+$", t):
        t = t + "@gmail.com"
    return t


def _valid_email(addr: str) -> bool:
    return bool(re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", addr or ""))


def connected_email() -> str:
    return (_load().get("email") or "").strip().lower()


def _keychain_get(account: str) -> str:
    p = subprocess.run(
        ["security", "find-generic-password", "-s", _KEYCHAIN, "-a", account, "-w"],
        capture_output=True, text=True, env=quiet_env(),
    )
    if p.returncode != 0:
        return ""
    return (p.stdout or "").strip()


def _keychain_set(account: str, password: str) -> bool:
    p = subprocess.run(
        [
            "security", "add-generic-password", "-U",
            "-s", _KEYCHAIN, "-a", account, "-w", password,
            "-l", "Jarvis Gmail",
        ],
        capture_output=True, text=True, env=quiet_env(),
    )
    return p.returncode == 0


def _ask(prompt: str, hidden: bool = False) -> str:
    hide = " with hidden answer" if hidden else ""
    safe = prompt.replace("\\", "\\\\").replace('"', '\\"')
    ok, text = osascript(
        f'display dialog "{safe}" default answer ""{hide} '
        f'buttons {{"Cancel", "OK"}} default button "OK" with title "Jarvis Gmail"',
        timeout=180,
    )
    if not ok:
        return ""
    m = re.search(r"text returned:(.*)$", text, re.S)
    return (m.group(1).strip() if m else "").strip()


def _decode_hdr(raw) -> str:
    if not raw:
        return ""
    try:
        return str(make_header(decode_header(raw)))
    except Exception:
        return str(raw)


def _login_imap(addr: str, password: str):
    box = imaplib.IMAP4_SSL(_IMAP, 993)
    box.login(addr, password)
    return box


def _try_login(addr: str, password: str) -> str:
    try:
        box = _login_imap(addr, password)
        box.logout()
        return ""
    except imaplib.IMAP4.error as e:
        return str(e) or "Gmail refused the login."
    except Exception as e:
        return str(e)


def _connect(email_addr: str = "") -> str:
    addr = _norm_email(email_addr) or connected_email()
    if not addr:
        addr = _norm_email(_ask("Which Gmail should Jarvis use? Not a Cursor account — yours."))
    if not _valid_email(addr):
        return (
            "Tell me the Gmail address to use, or say connect Gmail and type it in the box. "
            "I will not use Cursor's email."
        )
    password = _keychain_get(addr)
    if not password:
        password = _ask(
            f"Paste a Gmail app password for {addr}. "
            "Google Account, Security, 2-Step Verification, App passwords. "
            "Not your normal Gmail password.",
            hidden=True,
        )
        password = re.sub(r"\s+", "", password or "")
    if not password:
        return (
            f"I have {addr}, but I still need a Gmail app password. "
            "Create one in Google Account, Security, App passwords, then say connect Gmail again."
        )
    err = _try_login(addr, password)
    if err:
        return (
            f"Gmail would not sign in as {addr}. {err}. "
            "Use an app password, not your normal password, and check the address."
        )
    _save({"email": addr})
    _keychain_set(addr, password)
    return f"Gmail connected as {addr}."


def _disconnect() -> str:
    addr = connected_email()
    if addr:
        subprocess.run(
            ["security", "delete-generic-password", "-s", _KEYCHAIN, "-a", addr],
            capture_output=True, env=quiet_env(),
        )
    if _STORE != _LEGACY_STORE:
        _save({})  # Prevent reconnecting from the read-only legacy file.
    elif os.path.isfile(_STORE):
        try:
            os.remove(_STORE)
        except OSError:
            pass
    return "Gmail is disconnected from Jarvis."


def _creds():
    addr = connected_email()
    if not addr:
        return "", "", "Gmail is not connected. Say connect Gmail and give me your address."
    password = _keychain_get(addr)
    if not password:
        return addr, "", (
            f"I know {addr}, but the app password is missing. Say connect Gmail to paste a new one."
        )
    return addr, password, ""


def _inbox(limit: int = 8, unread_only: bool = True) -> str:
    addr, password, err = _creds()
    if err:
        return err
    try:
        box = _login_imap(addr, password)
    except Exception as e:
        return f"Couldn't reach Gmail: {e}."
    try:
        box.select("INBOX", readonly=True)
        kind = "UNSEEN" if unread_only else "ALL"
        status, data = box.search(None, kind)
        if status != "OK":
            return "Couldn't read the inbox."
        ids = (data[0] or b"").split()
        if not ids:
            return "No unread Gmail." if unread_only else "The inbox is empty."
        newest = list(reversed(ids[-limit:]))
        lines = []
        for i, uid in enumerate(newest, 1):
            status, raw = box.fetch(uid, "(BODY.PEEK[HEADER.FIELDS (FROM SUBJECT DATE)])")
            if status != "OK" or not raw or not raw[0]:
                continue
            blob = raw[0][1] if isinstance(raw[0], tuple) else raw[0]
            msg = email.message_from_bytes(blob or b"")
            who = parseaddr(_decode_hdr(msg.get("From")))[0] or parseaddr(msg.get("From") or "")[1]
            subj = _decode_hdr(msg.get("Subject")) or "(no subject)"
            when = ""
            try:
                dt = parsedate_to_datetime(msg.get("Date"))
                when = dt.strftime("%-I:%M %p")
            except Exception:
                pass
            bit = f"{who}: {subj}"
            if when:
                bit += f" ({when})"
            lines.append(bit)
        n = len(ids)
        head = f"{n} unread." if unread_only else f"{n} in the inbox."
        if not lines:
            return head
        spoken = head + " Latest: " + ". ".join(lines[:6]) + "."
        return spoken
    finally:
        try:
            box.logout()
        except Exception:
            pass


def _send(to: str, body: str, subject: str = "") -> str:
    addr, password, err = _creds()
    if err:
        return err
    to_raw = (to or "").strip()
    dest = _norm_email(to_raw) if "@" in to_raw or " at " in to_raw.lower() else ""
    if not _valid_email(dest):
        people, _ = _resolve(to_raw)
        if people:
            dest = (people[0].get("emails") or [None])[0] or ""
            who = people[0].get("name") or to_raw
        else:
            who = to_raw
            dest = ""
    else:
        who = dest
    if not _valid_email(dest):
        return f"I don't have an email address for {to_raw}."
    body = (body or "").strip()
    if not body:
        return "What should the email say?"
    subject = (subject or "").strip() or (body.split(". ")[0][:70])
    msg = MIMEText(body, "plain", "utf-8")
    msg["From"] = addr
    msg["To"] = dest
    msg["Subject"] = subject
    try:
        with smtplib.SMTP(_SMTP, 587, timeout=25) as smtp:
            smtp.starttls()
            smtp.login(addr, password)
            smtp.sendmail(addr, [dest], msg.as_string())
    except Exception as e:
        return f"Couldn't send the email: {e}."
    return f"Email sent to {who}."


def gmail(
    action: str = "inbox",
    email: str = "",
    to: str = "",
    body: str = "",
    subject: str = "",
) -> str:
    """Connect, read, or send Gmail for the address stored on this Mac."""
    action = (action or "inbox").strip().lower()
    if action in ("connect", "link", "setup", "sign_in", "signin"):
        return _connect(email)
    if action in ("disconnect", "sign_out", "signout", "logout"):
        return _disconnect()
    if action in ("status", "who"):
        addr = connected_email()
        if not addr:
            return "No Gmail is connected."
        return f"Gmail is connected as {addr}."
    if action in ("send", "compose"):
        return _send(to, body, subject=subject)
    unread = action in ("inbox", "unread", "check", "read", "latest", "new")
    if action in ("all", "inbox_all"):
        unread = False
    return _inbox(unread_only=unread)

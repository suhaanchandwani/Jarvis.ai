"""Send through WhatsApp's named accessibility controls in an authorised process."""
import ctypes as ct
import os
import re
import subprocess
import time

P = ct.c_void_p
CF = ct.CDLL("/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation")
AX = ct.CDLL("/System/Library/Frameworks/ApplicationServices.framework/ApplicationServices")


def function(lib, name, result, *args):
    fn = getattr(lib, name)
    fn.restype, fn.argtypes = result, args
    return fn


create_string = function(CF, "CFStringCreateWithCString", P, P, ct.c_char_p, ct.c_uint32)
cf_hash = function(CF, "CFHash", ct.c_ulong, P)
equal = function(CF, "CFEqual", ct.c_bool, P, P)
release = function(CF, "CFRelease", None, P)
copy_attr = function(AX, "AXUIElementCopyAttributeValue", ct.c_int, P, P, ct.POINTER(P))
set_attr = function(AX, "AXUIElementSetAttributeValue", ct.c_int, P, P, P)
press = function(AX, "AXUIElementPerformAction", ct.c_int, P, P)
create_app = function(AX, "AXUIElementCreateApplication", P, ct.c_int)
count = function(CF, "CFArrayGetCount", ct.c_long, P)
item = function(CF, "CFArrayGetValueAtIndex", P, P, ct.c_long)
type_id = function(CF, "CFGetTypeID", ct.c_ulong, P)
string_id = function(CF, "CFStringGetTypeID", ct.c_ulong)()
read_string = function(CF, "CFStringGetCString", ct.c_bool, P, P, ct.c_long, ct.c_uint32)
attributes = {n: create_string(None, n.encode(), 0x08000100) for n in (
    "AXRole", "AXDescription", "AXValue", "AXChildren", "AXPress", "AXFocused", "AXTitle", "AXMenuBar", "AXMenuItemMarkChar", "AXEnabled", "AXIdentifier", "AXWindows", "AXExtrasMenuBar", "AXParent", "AXFocusedUIElement", "AXSubrole", "AXSelectedRows", "AXFocusedWindow",
)}


_session_dictionary = function(AX, "CGSessionCopyCurrentDictionary", P)
_dictionary_value = function(CF, "CFDictionaryGetValue", P, P, P)
_boolean_value = function(CF, "CFBooleanGetValue", ct.c_bool, P)
_lock_key = create_string(None, b"CGSSessionScreenIsLocked", 0x08000100)


def screen_locked():
    session = _session_dictionary()
    if not session:
        return False
    try:
        locked = _dictionary_value(session, _lock_key)
        return bool(locked and _boolean_value(locked))
    finally:
        release(session)


def _chat_label(description):
    return re.sub(r"[, ]+\d+ unread(?: messages?)?\.?$", "", description, flags=re.I)


def clean(s):
    return " ".join("".join(c for c in s if c not in "\u200e\u200f").split())


class Tree:
    def __init__(self, pid):
        self.app = create_app(pid)
        self.owned = [self.app]

    def attr(self, element, name):
        result = P()
        if copy_attr(element, attributes[name], ct.byref(result)) == 0 and result.value:
            self.owned.append(result.value)
            return result.value

    def text(self, element, key):
        value = self.attr(element, key)
        buf = ct.create_string_buffer(32768)
        if value and type_id(value) == string_id and read_string(value, buf, len(buf), 0x08000100):
            return clean(buf.value.decode())
        return ""

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        for value in reversed(self.owned):
            release(value)

    def children(self, element):
        children = self.attr(element, "AXChildren")
        return [item(children, i) for i in range(count(children))] if children else []

    def elements(self, root=None, *, skip_messages=False):
        nodes = [root or self.app]
        seen = {}
        for element in nodes:
            bucket = seen.setdefault(cf_hash(element), [])
            if any(equal(element, other) for other in bucket):
                continue
            bucket.append(element)
            yield element
            if skip_messages and self.text(element, "AXIdentifier") == "ChatMessagesTableView":
                continue
            if element == self.app:
                windows = self.attr(element, "AXWindows")
                if windows:
                    nodes.extend(item(windows, i) for i in range(count(windows)))
                extras = self.attr(element, "AXExtrasMenuBar")
                if extras:
                    nodes.append(extras)
            nodes.extend(self.children(element)[:max(0, 3500 - len(nodes))])


def _message(value, contact):
    # WhatsApp AX values include the direction, timestamp and send status.
    match = re.fullmatch(
        r"(?:(?:Your )?message, )?(.+), (?:[^,]* )?\d{1,2}:\d{2}(?: [ap]m)?, "
        r"(Sent to|Received from) " + re.escape(contact) + r"(?:, (?:Sent|Delivered|Read|Red|Disappearing message))*\.?",
        value, re.I,
    )
    if match:
        direction = "you" if match[2].lower() == "sent to" else "them"
        return direction + ": " + match[1]
    return ""


def _outgoing_description(description, contact, body, *, group=False):
    if group and re.fullmatch(
        r"Your message, " + re.escape(body)
        + r", (?:[^,]* )?\d{1,2}:\d{2}(?: [ap]m)?, (?:Sent|Delivered|Read)\.?",
        description, re.I,
    ):
        return True
    return bool(re.fullmatch(
        r"(?:Replying to .*?\. )?Your message, " + re.escape(body)
        + r", (?:[^,]* )?\d{1,2}:\d{2}(?: [ap]m)?, Sent to "
        + re.escape(contact)
        + r"(?:(?:, (?:Sent|Delivered|Read|Red|Disappearing message))*)(?:\. Quoted message.*|\.?)",
        description,
        re.I,
    ))


def preview(contact):
    pid = int(subprocess.check_output(["pgrep", "-u", str(os.getuid()), "-x", "WhatsApp"]).split()[0])
    matches = set()
    with Tree(pid) as tree:
        for el in tree.elements():
            if tree.text(el, "AXRole") not in ("AXStaticText", "AXButton"):
                continue
            if _chat_label(tree.text(el, "AXDescription")).casefold() == contact.casefold():
                entry = _message(tree.text(el, "AXValue"), contact)
                if entry:
                    matches.add(entry)
    return matches.pop() if len(matches) == 1 else ""


_idle = function(AX, "CGEventSourceSecondsSinceLastEventType", ct.c_double, ct.c_int, ct.c_uint32)


def owner_returned(start):
    idle = _idle(1, 0xffffffff)  # HID system state, all hardware input events
    if idle >= time.monotonic() - start:
        return False
    from .mac import osascript

    ok, active = osascript(
        'ObjC.import("AppKit"); $.NSWorkspace.sharedWorkspace.frontmostApplication.bundleIdentifier.js',
        timeout=2, language="JavaScript",
    )
    return not ok or active.strip().casefold().startswith("net.whatsapp.")


def _field_focused(tree, field):
    focused = tree.attr(tree.app, "AXFocusedUIElement")
    if focused:
        return equal(focused, field)
    # Background Catalyst apps can expose focus only on the field.
    value = tree.attr(field, "AXFocused")
    return bool(value and _boolean_value(value))


def _type_field(tree, field, pid, text, post, *, replace=False):
    # Control characters can trigger shortcuts or submission in Catalyst.
    if any(c in text for c in "\r\n\t") or not _field_focused(tree, field):
        return False
    if replace:
        post(pid, 0, True)
    for i in range(0, len(text), 10):
        post(pid, 0, text=text[i:i+10])
    return True


def _write_field(tree, field, pid, text, post, *, replace=False):
    """Use native editing for a single-line composer so Catalyst enables Send."""
    if not replace and not any(c in text for c in "\r\n\t"):
        return _type_field(tree, field, pid, text, post)
    value = create_string(None, text.encode(), 0x08000100)
    if not value:
        return False
    try:
        if set_attr(field, attributes["AXValue"], value) == 0:
            if not replace:
                return True  # The composer is verified again before submission.
            if tree.text(field, "AXValue") == text:
                return True
            # Catalyst search may report success without changing the field.
    finally:
        release(value)
    return _type_field(tree, field, pid, text, post, replace=replace)


def _is_chat_search(tree, element):
    bar = tree.attr(element, "AXParent")
    return bool(bar and tree.text(bar, "AXIdentifier") == "WDSNavigationBar"
                and any(tree.text(child, "AXRole") == "AXHeading"
                        and tree.text(child, "AXDescription").casefold() == "chats"
                        for child in tree.children(bar)))


def _without_chat_suffix(name):
    # Contacts can append emoji that never appear in dictated names.
    return re.sub(r"[^\w]+$", "", name.casefold())


_SPOKEN_DIGITS = ("zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine")


def _close_chat(tree):
    menu = tree.attr(tree.app, "AXMenuBar")
    if menu is None:
        return False
    for element in tree.elements(menu):
        if (tree.text(element, "AXRole") == "AXMenuItem"
                and tree.text(element, "AXIdentifier") == "close_chat"
                and tree.text(element, "AXTitle") == "Close Chat"):
            enabled = tree.attr(element, "AXEnabled")
            return bool(enabled and _boolean_value(enabled)
                        and press(element, attributes["AXPress"]) == 0)
    return False


def send(contact, body, post, started=None, incoming=None, leave=False, linked_number=None, for_call=False, require_group=False, direct_only=False, expected_draft=None, edit_only=False):
    pid = int(subprocess.check_output(["pgrep", "-u", str(os.getuid()), "-x", "WhatsApp"]).split()[0])
    start = time.monotonic()
    deadline = start + 15
    def cancelled():
        return started is not None and owner_returned(started)

    if cancelled():
        return "owner returned"
    if incoming and incoming_previews(unread=True, target=contact).get(contact) != incoming:
        return "message changed"

    opened = written = submitted = searched = False
    search_started = None
    composer_focus_requested = send_focus_requested = retyped = False
    incoming_snapshot = None
    search_pressed = search_shortcut = backed_out = cleared_search = False
    reopened = requested_chats = False
    row_pressed_at = None
    search_only = False
    before_send = 0
    send_pressed_at = None
    keyboard_send = False
    saw_window = False
    body_clean = clean(body)
    for_call = for_call and not body and not linked_number
    target = contact.casefold()
    search_term = re.sub(r"^(?:the|my)\s+", "", contact, flags=re.I) if require_group else contact
    group_searches = [search_term]
    if require_group and search_term in "0123456789" and len(search_term) == 1:
        group_searches.append(_SPOKEN_DIGITS[int(search_term)])
    elif require_group and search_term.casefold() in _SPOKEN_DIGITS:
        group_searches.append(str(_SPOKEN_DIGITS.index(search_term.casefold())))
    match_targets = {_without_chat_suffix(candidate) for candidate in [target, *group_searches]} - {""}
    search_index = 0

    def matches(name):
        return name.casefold() == target or (
            (for_call or require_group) and _without_chat_suffix(name) in match_targets
        )
    while time.monotonic() < deadline:
        if screen_locked():
            return "unverified" if submitted else "screen locked"
        with Tree(pid) as tree:
            rows, fields, buttons, searches, back_buttons = [], [], [], [], []
            correct = confirmed = window = False
            call_labels = set()
            search_rows = []
            close_search = []
            resolved_chat = ""
            chats_visible = False
            chats_menu = None
            outgoing = 0
            group_header = False
            generic_group_label = ""
            outgoing_labels = []
            transcript = []
            elements = tree.elements(skip_messages=True) if for_call else tree.elements()
            for el in elements:
                role = tree.text(el, "AXRole")
                if (require_group or direct_only) and role == "AXMenuItem" and tree.text(el, "AXIdentifier") == "group_info":
                    enabled = tree.attr(el, "AXEnabled")
                    group_header |= bool(enabled and _boolean_value(enabled))
                if role == "AXMenuItem" and tree.text(el, "AXIdentifier") == "chats" and tree.text(el, "AXTitle") == "Chats":
                    chats_menu = el
                if role == "AXHeading" and tree.text(el, "AXDescription").casefold() == "chats":
                    chats_visible = True
                if role == "AXSheet" and linked_number and not body:
                    children = tree.children(el)
                    rejected = any(
                        "isn't on whatsapp" in tree.text(child, "AXValue").casefold()
                        and re.sub(r"\D", "", tree.text(child, "AXValue")) == linked_number
                        for child in children
                    )
                    if rejected:
                        ok = [child for child in children if tree.text(child, "AXTitle") == "OK"]
                        if len(ok) == 1 and press(ok[0], attributes["AXPress"]) == 0:
                            return "number not registered"
                        return "number alert blocked"
                window |= role == "AXWindow"
                if role not in ("AXGroup", "AXStaticText", "AXButton", "AXTextArea", "AXTextField"):
                    continue
                description = tree.text(el, "AXDescription")
                desc = description.casefold()
                if role == "AXStaticText" and body:
                    if desc.startswith(("your message, ", "replying to ")):
                        outgoing_labels.append(description)
                    if incoming and ("received from " in desc or "your message, " in desc):
                        transcript.append(description)
                if role == "AXGroup":
                    for prefix in ("messages in chat with ", "messages in group chat ", "messages in group "):
                        if desc.startswith(prefix):
                            label = description[len(prefix):]
                            if matches(label):
                                if require_group and "group" not in prefix:
                                    generic_group_label = label
                                else:
                                    correct = True
                                    resolved_chat = label
                            break
                identifier = tree.text(el, "AXIdentifier")
                if (require_group or direct_only) and desc in {"group info", "group information"}:
                    group_header = True
                if (for_call or direct_only) and identifier == "NavigationBar_CallButton" and desc.startswith("start voice call with "):
                    call_labels.add(desc[len("start voice call with "):])
                if identifier == "TokenizedSearchBar_TextView" and _is_chat_search(tree, el):
                    searches.append(el)
                if (role == "AXButton" and identifier == "TokenizedSearchBar_DeleteButton"
                        and desc == "close search" and _is_chat_search(tree, el)):
                    close_search.append(el)
                if role == "AXButton" and identifier == "BackButton":
                    parent = tree.attr(el, "AXParent")
                    if parent and tree.text(parent, "AXIdentifier") == "WDSNavigationBar":
                        back_buttons.append(el)
                if role == "AXTextArea" and identifier in ("", "ChatBar_ComposerTextView"):
                    fields.append(el)
                if role == "AXButton" and (identifier == "ChatBar_SendButton" or desc in ("send", "send message")):
                    buttons.append(el)
                row_name = _chat_label(description) if role == "AXButton" else description
                if role in ("AXStaticText", "AXButton") and matches(row_name):
                    value = tree.text(el, "AXValue")
                    if role == "AXButton":
                        parent = tree.attr(el, "AXParent")
                        if identifier == "ChatListSearchView_ChatResult":
                            candidates = search_rows
                        elif parent and tree.text(parent, "AXIdentifier") == "ChatListView_TableView":
                            candidates = rows
                        else:
                            candidates = None
                        if candidates is not None and not any(equal(el, row) for row in candidates):
                            candidates.append(el)
                    confirmed |= _message(value, contact) == "you: " + clean(body)
            if search_rows or search_only:
                rows = search_rows
            if generic_group_label and group_header and not correct:
                correct, resolved_chat = True, generic_group_label
            if correct and direct_only and (group_header or resolved_chat.casefold() not in call_labels):
                return "direct chat not verified"
            if correct:
                outgoing = sum(_outgoing_description(d, resolved_chat, body_clean, group=require_group)
                               for d in outgoing_labels)
            if require_group:
                confirmed = False
            saw_window |= window
            if cancelled():
                return "unverified" if submitted else "owner returned"
            if written and not correct:
                return "unverified" if submitted else "draft could not be sent"
            # Closing the last window leaves WhatsApp running. Request a
            # background reopen before searching or writing into any chat.
            if not saw_window and not reopened and time.monotonic() - start >= 1:
                reopened = True
                try:
                    subprocess.run(["open", "-g", "-a", "WhatsApp"], timeout=4,
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                except (OSError, subprocess.TimeoutExpired):
                    pass  # The next AX poll determines whether a window appeared.
            if window and not chats_visible:
                if submitted:
                    return "unverified"
                if not written and not requested_chats:
                    if not chats_menu or press(chats_menu, attributes["AXPress"]) != 0:
                        return "chats unavailable"
                    requested_chats = True
                elif not written and not backed_out and len(back_buttons) == 1:
                    backed_out = True
                    if press(back_buttons[0], attributes["AXPress"]) != 0:
                        return "chats unavailable"
                time.sleep(0.25)
                continue
            if correct and not body and (len(fields) == 1 or (for_call and resolved_chat.casefold() in call_labels)):
                if for_call:
                    if resolved_chat.casefold() != target and len(rows) > 1:
                        return "ambiguous chat"
                    return "ready " + resolved_chat
                return "ready"
            if (not linked_number and not correct and not opened and not searched and not cleared_search
                    and len(close_search) == 1 and len(searches) == 1
                    and tree.text(searches[0], "AXValue").casefold() != search_term.casefold()):
                cleared_search = True
                if press(close_search[0], attributes["AXPress"]) == 0:
                    time.sleep(0.2)
                    continue
            if not linked_number and not correct and len(rows) > 1:
                return "ambiguous chat"
            if not correct and row_pressed_at is not None and time.monotonic() - row_pressed_at > 2:
                if not reopened:
                    reopened = True
                    try:
                        subprocess.run(["open", "-g", "-a", "WhatsApp"], timeout=4,
                                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                    except (OSError, subprocess.TimeoutExpired):
                        pass
                    opened, row_pressed_at = False, None
                    time.sleep(0.25)
                    continue
                if searched or search_only:
                    return "chat or composer unavailable"
                # Sidebar rows can accept AXPress while an existing search
                # keeps that conversation from opening. Verify through search.
                opened, search_only, row_pressed_at = False, True, None
                rows = []
            if (searched and search_started is not None and not rows and not correct
                    and search_index + 1 < len(group_searches) and time.monotonic() - search_started > 1.5):
                search_index += 1
                search_term = group_searches[search_index]
                searched = search_pressed = search_shortcut = cleared_search = False
            if window and not linked_number and not correct and not opened and not rows and not searched:
                if len(searches) == 1:
                    if not _write_field(tree, searches[0], pid, search_term, post, replace=True):
                        if not search_pressed:
                            search_pressed = True
                            if press(searches[0], attributes["AXPress"]) == 0:
                                time.sleep(0.25)
                                continue
                        if search_shortcut:
                            return "search unavailable"
                        post(pid, 3, True)
                        search_shortcut = True
                        time.sleep(0.25)
                        continue
                    searched = True
                    search_started = time.monotonic()
                elif len(back_buttons) == 1 and not backed_out:
                    backed_out = True
                    press(back_buttons[0], attributes["AXPress"])
                elif not searches and not back_buttons:
                    return "chats unavailable"
                time.sleep(0.25)
                continue
            if submitted and correct and len(fields) == 1:
                current = tree.text(fields[0], "AXValue")
                after_send = outgoing + int(confirmed)
                if after_send > before_send and not current:
                    # Otherwise an open chat can mark the next reply read
                    # before the delegated unread watcher sees it.
                    if leave and not cancelled() and not _close_chat(tree):
                        post(pid, 53)
                    return "sent"
                # Some background Catalyst windows acknowledge AXPress but leave
                # Send and the exact pending draft in place. Only use Return
                # once, with the same focused composer and no outgoing evidence.
                if (not keyboard_send and current == body_clean and after_send == before_send
                        and len(buttons) == 1 and tree.text(buttons[0], "AXIdentifier") == "ChatBar_SendButton"
                        and (not incoming or transcript == incoming_snapshot)
                        and time.monotonic() - send_pressed_at >= 0.8
                        and _field_focused(tree, fields[0])):
                    post(pid, 36)
                    keyboard_send = True
            if not linked_number and not correct and not opened and len(rows) == 1:
                opened = press(rows[0], attributes["AXPress"]) == 0
                if opened:
                    row_pressed_at = time.monotonic()
            elif correct and len(fields) == 1 and not submitted:
                field = fields[0]
                current = tree.text(field, "AXValue")
                if incoming and not written:
                    if preview(contact) != "them: " + incoming[0] or cancelled():
                        return "message changed"
                    incoming_snapshot = transcript
                elif incoming and transcript != incoming_snapshot:
                    return "message changed"
                if expected_draft is not None and not written:
                    if current != expected_draft:
                        return "draft changed"
                    if current == body_clean:
                        written = True
                    elif _write_field(tree, field, pid, body, post, replace=True):
                        written = True
                    else:
                        return "draft could not be revised"
                    continue
                if written and current == body_clean:
                    if edit_only:
                        return "draft revised"
                    before_send = outgoing + int(confirmed)
                    if len(buttons) == 1:
                        # Catalyst can expose Send yet ignore AXPress until
                        # the confirmed chat's composer holds app-local focus.
                        if not _field_focused(tree, field):
                            if (send_focus_requested
                                    or tree.text(field, "AXIdentifier") != "ChatBar_ComposerTextView"
                                    or press(field, attributes["AXPress"]) != 0):
                                return "draft could not be sent"
                            send_focus_requested = True
                            time.sleep(0.12)
                            continue
                        press(buttons[0], attributes["AXPress"])
                        submitted = True
                        send_pressed_at = time.monotonic()
                    elif not buttons and not retyped:
                        # AXValue can update the visible text without notifying
                        # WhatsApp. Replace only the draft written by this attempt.
                        if _type_field(tree, field, pid, body, post, replace=True):
                            retyped = True
                        elif not composer_focus_requested and tree.text(field, "AXIdentifier") == "ChatBar_ComposerTextView":
                            composer_focus_requested = True
                            if press(field, attributes["AXPress"]) != 0:
                                return "draft could not be sent"
                        else:
                            return "draft could not be sent"
                    elif not buttons:
                        # Catalyst updates the toolbar asynchronously after editing.
                        # Poll until the existing deadline without typing again.
                        pass
                elif not written and not current:
                    if _write_field(tree, field, pid, body, post):
                        written = True
                    elif not composer_focus_requested and tree.text(field, "AXIdentifier") == "ChatBar_ComposerTextView":
                        composer_focus_requested = True
                        if press(field, attributes["AXPress"]) != 0:
                            return "composer unavailable"
                    else:
                        return "composer unavailable"
                elif current and not written:
                    return "another draft is open"
        time.sleep(0.12 if written else 0.25)
    if submitted:
        return "unverified"
    if requested_chats and not chats_visible:
        return "chats unavailable"
    if written:
        return "draft could not be sent"
    return "chat or composer unavailable" if saw_window else "window unavailable"


def incoming_previews(*, unread=False, target=None):
    """Take a few incoming chat-list previews, excluding outgoing rows."""
    result = {}
    pid = int(subprocess.check_output(["pgrep", "-u", str(os.getuid()), "-x", "WhatsApp"]).split()[0])
    with Tree(pid) as tree:
        for el in tree.elements(skip_messages=True):
            if tree.text(el, "AXRole") != "AXButton":
                continue
            name = tree.text(el, "AXDescription")
            value = tree.text(el, "AXValue")
            if not name or not value or value.casefold().startswith("draft:"):
                continue
            if unread:
                badge = re.fullmatch(r"(.+?)[, ]+([1-9]\d*) unread(?: messages?)?\.?", name, re.I)
                if not badge:
                    continue
                label = badge[1].strip(" ,")
                if target and target.casefold() != label.casefold():
                    continue
                entry = _message(value, label)
                if entry.startswith("them: ") and len(entry[6:]) <= 600:
                    key = target or label
                    if key in result and target:
                        return {}
                    result[key] = [entry[6:], value]
                continue
            # Recent WhatsApp releases append comma-separated metadata after the sender.
            found = re.fullmatch(
                r"(.+), (?:[^,]* )?\d{1,2}:\d{2}(?: [ap]m)?, Received from [^,]+(?:,.*)?",
                value, re.I,
            )
            if found:
                result.setdefault(name, found[1][:170])
            if target is None and len(result) >= 4:
                break
    return result


def call_control(action, contact):
    """Only operate on a contact-labelled control in the current user's WhatsApp."""
    from .whatsapp import _whatsapp_pid
    pid = _whatsapp_pid()
    if not pid or not contact:
        return "unavailable"
    if screen_locked():
        return "locked"
    with Tree(pid) as tree:
        if action in {"microphone", "route", "restore", "speaker_selected", "speaker_route", "speaker_restore"}:
            menu_title = "Speaker" if action.startswith("speaker_") else "Microphone"
            menu_bar = tree.attr(tree.app, "AXMenuBar")
            for el in tree.elements(menu_bar):
                if tree.text(el, "AXRole") != "AXMenuItem" or tree.text(el, "AXTitle") != menu_title:
                    continue
                choices = {tree.text(child, "AXTitle"): child for menu in tree.children(el)
                           for child in tree.children(menu)}
                selected = [label for label, child in choices.items() if tree.text(child, "AXMenuItemMarkChar")]
                if len(selected) != 1:
                    break
                previous = selected[0]
                restoring = action in {"restore", "speaker_restore"}
                expected, target = contact if restoring else (contact, contact)
                if action in {"microphone", "speaker_selected"}:
                    return "selected" if previous == expected else "unavailable"
                if restoring and previous != expected:
                    return "unchanged"
                if target in choices and (target == previous or press(choices[target], attributes["AXPress"]) == 0):
                    return "device " + previous
            return "unavailable"
        name = clean(contact).casefold()
        if action == "dial":
            buttons, menu_items = [], []
            chat_open = False
            for el in tree.elements(skip_messages=True):
                identifier = tree.text(el, "AXIdentifier")
                desc = tree.text(el, "AXDescription").casefold()
                if identifier == "NavigationBar_CallButton" and desc == "start voice call with " + name:
                    buttons.append(el)
                if identifier == "ChatMessagesTableView" and desc == "messages in chat with " + name:
                    chat_open = True
                if identifier == "voice_call" and tree.text(el, "AXRole") == "AXMenuItem":
                    enabled = tree.attr(el, "AXEnabled")
                    if enabled and _boolean_value(enabled):
                        menu_items.append(el)
            # The toolbar can accept AXPress without opening a call window.
            # Prefer the actual Voice Call menu command for the verified chat.
            options = menu_items if chat_open and len(menu_items) == 1 else buttons
            if len(options) == 1 and press(options[0], attributes["AXPress"]) == 0:
                return "pressed"
            return "unavailable"
        if action not in {"connected", "end", "unmute", "mute"}:
            return "unavailable"
        candidates = []
        windows = tree.attr(tree.app, "AXWindows")
        roots = [item(windows, index) for index in range(count(windows) if windows else 0)]
        for child in tree.children(tree.app):
            if tree.text(child, "AXRole") == "AXWindow" and not any(equal(child, root) for root in roots):
                roots.append(child)
        for root in roots:
            candidate = _call_window(tree, root, name)
            if candidate:
                candidates.append(candidate)
        if len(candidates) != 1:
            return "unavailable"
        end_button, status, unmute_button, mute_button = candidates[0]
        if action == "end":
            return "ended" if end_button and press(end_button, attributes["AXPress"]) == 0 else "unavailable"
        if action == "mute":
            if status != "connected":
                return "unavailable"
            if unmute_button:
                return "ready"
            if mute_button and press(mute_button, attributes["AXPress"]) == 0:
                return "requested"
            return "unavailable"
        if action == "unmute":
            if status != "connected":
                return "unavailable"
            if unmute_button:
                return "requested" if press(unmute_button, attributes["AXPress"]) == 0 else "unavailable"
            return "ready"
        return status


_CALL_END_BUTTONS = {"CallUI_EndCallButton", "CallUI_EndButton", "VoiceCall_RootHeader_EndCallButton"}
_CALL_TITLE = {"CallUI_HeaderViewHeaderLabel", "CallUI_HeaderViewTitle"}
_CALL_SUBTITLE = "CallUI_HeaderViewSubtitle"
_CALL_CLOCK = re.compile(r"(?<![\d:])(?:\d+:)?\d{1,2}:[0-5]\d(?![\d:])")
_CALL_UNANSWERED = re.compile(r"\b(?:declined|no answer|busy|unanswered|didn.t answer)\b", re.I)
_CALL_FAILED = re.compile(r"\bcall failed\b", re.I)
_CALL_ENDED = re.compile(r"\bcall ended\b", re.I)
_CALL_WAITING = re.compile(r"\b(?:ringing|calling|connecting|waiting)\b", re.I)
_CALL_INTERRUPTED = re.compile(r"\b(?:reconnecting|on hold)\b", re.I)


def _call_window(tree, window, name):
    """Read the recipient and connection status from the call UI itself."""
    nodes = [window]
    end_buttons = []
    titles, subtitles = set(), set()
    participant = False
    mute_button = unmute_button = None
    target = _without_chat_suffix(name)
    for el in nodes:
        identifier = tree.text(el, "AXIdentifier")
        role = tree.text(el, "AXRole")
        desc = tree.text(el, "AXDescription").casefold()
        if identifier == "CallUI_ParticipantAudioCell":
            label = re.sub(r" (?:is speaking|is muted)$", "", desc)
            participant |= _without_chat_suffix(label) == target
        if role == "AXButton" and desc in {"mute on", "turn on mic", "unmute", "unmute microphone"}:
            unmute_button = el
        if role == "AXButton" and desc in {"mute off", "turn off mic", "mute", "mute microphone"}:
            mute_button = el
        if role == "AXButton" and (identifier in _CALL_END_BUTTONS or desc == "leave call"):
            if not any(equal(el, other) for other in end_buttons):
                end_buttons.append(el)
        if identifier in _CALL_TITLE or identifier == _CALL_SUBTITLE or el == window:
            labels = {tree.text(el, key).casefold() for key in ("AXTitle", "AXDescription", "AXValue")}
            if identifier == _CALL_SUBTITLE:
                subtitles.update(labels - {""})
            else:
                titles.update(labels - {""})
        if identifier not in {"ChatMessagesTableView", "ChatListView_TableView"}:
            nodes.extend(tree.children(el)[:max(0, 500 - len(nodes))])
    named_window = any(
        title.endswith((" - whatsapp voice call", " – whatsapp voice call"))
        and _without_chat_suffix(re.split(r" [-–] whatsapp voice call$", title)[0]) == target
        for title in titles
    )
    if not (named_window or any(_without_chat_suffix(title) == target for title in titles)):
        return None
    if any(_CALL_FAILED.search(label) for label in subtitles):
        status = "failed"
    elif any(_CALL_UNANSWERED.search(label) for label in subtitles):
        status = "unanswered"
    elif any(_CALL_ENDED.search(label) for label in subtitles):
        status = "ended"
    elif any(_CALL_INTERRUPTED.search(label) for label in subtitles):
        status = "interrupted"
    elif any(_CALL_WAITING.search(label) for label in subtitles):
        status = "waiting"
    elif (named_window and participant) or any(label == "connected" or _CALL_CLOCK.search(label) for label in subtitles):
        status = "connected"
    else:
        status = "unknown"
    if len(end_buttons) == 1:
        return end_buttons[0], status, unmute_button, mute_button
    # The named terminal call window can outlive its hang-up control.
    if named_window and not end_buttons and status in {"unanswered", "ended", "failed"}:
        return None, status, None, None
    return None

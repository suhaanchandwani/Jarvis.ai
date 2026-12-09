"""Post keystrokes as Python.app, which is the process macOS has allowed.

Started hidden by Jarvis. osascript is never allowed to type (error 1002), and the
Jarvis launcher's own signature no longer matches the Accessibility switch.
"""
import os
import socket
import sys
import time
from ctypes import (
    CDLL, CFUNCTYPE, c_bool, c_char_p, c_int32, c_int64, c_uint16, c_uint32, c_void_p,
)

_cg = CDLL("/System/Library/Frameworks/CoreGraphics.framework/CoreGraphics")
_cf = CDLL("/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation")
_hi = CDLL(
    "/System/Library/Frameworks/ApplicationServices.framework/Frameworks/HIServices.framework/HIServices"
)

_cg.CGEventCreateKeyboardEvent.restype = c_void_p
_cg.CGEventCreateKeyboardEvent.argtypes = [c_void_p, c_uint16, c_bool]
_cg.CGEventPostToPid.argtypes = [c_int32, c_void_p]
_cg.CGEventSetFlags.argtypes = [c_void_p, c_int64]
_cf.CFRelease.argtypes = [c_void_p]
_hi.AXIsProcessTrusted.restype = c_bool


_cg.CGEventKeyboardSetUnicodeString.argtypes = [c_void_p, c_uint32, c_void_p]
CMD = 0x100000


def _hide_dock():
    try:
        CDLL("/System/Library/Frameworks/AppKit.framework/AppKit")
        objc = CDLL("/usr/lib/libobjc.A.dylib")
        objc.objc_getClass.restype = c_void_p
        objc.objc_getClass.argtypes = [c_void_p]
        objc.sel_registerName.restype = c_void_p
        objc.sel_registerName.argtypes = [c_void_p]
        msg2 = CFUNCTYPE(c_void_p, c_void_p, c_void_p)(("objc_msgSend", objc))
        msg3 = CFUNCTYPE(c_void_p, c_void_p, c_void_p, c_int64)(("objc_msgSend", objc))
        app = objc.objc_getClass(b"NSApplication")
        shared = msg2(app, objc.sel_registerName(b"sharedApplication"))
        msg3(shared, objc.sel_registerName(b"setActivationPolicy:"), 2)
    except Exception:
        pass


def _post(pid, code, cmd=False, text=""):
    if pid <= 0:
        raise ValueError("A target PID is required")
    encoded = text.encode("utf-16-le")
    for down in (True, False):
        event = _cg.CGEventCreateKeyboardEvent(None, code, down)
        if not event:
            raise RuntimeError("Could not create keyboard event")
        try:
            _cg.CGEventSetFlags(event, CMD if cmd else 0)
            if encoded:
                _cg.CGEventKeyboardSetUnicodeString(event, len(encoded) // 2, c_char_p(encoded))
            _cg.CGEventPostToPid(pid, event)
        finally:
            _cf.CFRelease(event)


def _dismiss_music_now_playing():
    import subprocess
    from jarvis.wa_access import Tree, attributes, press

    try:
        pid = int(subprocess.check_output(["pgrep", "-u", str(os.getuid()), "-x", "Music"]).split()[0])
    except (subprocess.CalledProcessError, IndexError, ValueError):
        return "unavailable"
    with Tree(pid) as tree:
        buttons = [e for e in tree.elements()
                   if tree.text(e, "AXIdentifier") == "Music.nowPlaying.dismissalGrabber"
                   and tree.text(e, "AXDescription") == "Dismiss Now Playing"]
        if len(buttons) == 1 and press(buttons[0], attributes["AXPress"]) == 0:
            time.sleep(0.4)
            return "ok"
    return "unavailable"


def _music_row_has_artist(tree, children, artist):
    expected = artist.casefold()
    for child in children:
        identifier = tree.text(child, "AXIdentifier")
        value = tree.text(child, "AXValue").casefold()
        if identifier == "valueField" and value == expected:
            return True
        if identifier == "secondaryLine" and (value == expected or value.endswith(" – " + expected)):
            return True
    return False


def _queue_from_more(tree, button, prefer_next):
    from jarvis.wa_access import attributes, press, _boolean_value

    append = ("Add to Queue", "Play Last")
    options = ("Play Next",) if prefer_next else (*append, "Play Next")

    def menus():
        return [el for el in tree.children(button) if tree.text(el, "AXRole") == "AXMenu"]

    if not menus():
        # Music may open the menu even when AXPress times out waiting for
        # menu tracking to finish. Verify the attached menu before proceeding.
        press(button, attributes["AXPress"])
    for _ in range(4):
        attached = menus()
        if len(attached) > 1:
            return "ambiguous"
        if attached:
            for label in options:
                candidates = [e for e in tree.children(attached[0])
                              if tree.text(e, "AXRole") == "AXMenuItem" and tree.text(e, "AXTitle") == label]
                if len(candidates) > 1:
                    return "ambiguous"
                if not candidates:
                    continue
                item = candidates[0]
                enabled = tree.attr(item, "AXEnabled")
                if enabled and _boolean_value(enabled):
                    if press(item, attributes["AXPress"]) != 0:
                        return "failed"
                    return "first" if label == "Play Next" and not prefer_next else "ok"
        time.sleep(0.2)
    return "unavailable"


def _selected_music_more(tree, title, artist):
    """The revealed row is usually selected. Verify it before scanning the library."""
    from jarvis.wa_access import count, item

    window = tree.attr(tree.app, "AXFocusedWindow")
    if not window:
        return None
    for table in tree.elements(window):
        if tree.text(table, "AXIdentifier") != "trackTable":
            continue
        selected = tree.attr(table, "AXSelectedRows")
        if not selected or count(selected) != 1:
            return None
        children = [el for cell in tree.children(item(selected, 0)) for el in tree.children(cell)]
        if not _music_row_has_artist(tree, children, artist):
            return None
        if not any(tree.text(el, "AXRole") == "AXStaticText"
                   and tree.text(el, "AXValue").rstrip(" \ufffc").casefold() == title.casefold()
                   for el in children):
            return None
        buttons = [el for el in children if tree.text(el, "AXIdentifier") == "actionButton"
                   and tree.text(el, "AXRole") == "AXButton" and tree.text(el, "AXDescription") == "More"]
        return buttons[0] if len(buttons) == 1 else None
    return None


def _queue_catalog(title, number, prefer_next, artist=""):
    import subprocess
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    if root not in sys.path:
        sys.path.insert(0, root)
    from jarvis.wa_access import Tree, equal

    try:
        pid = int(subprocess.check_output(["pgrep", "-u", str(os.getuid()), "-x", "Music"]).split()[0])
    except (subprocess.CalledProcessError, IndexError, ValueError):
        return "unavailable"
    deadline = time.monotonic() + (2 if artist else 10)
    while time.monotonic() < deadline:
        with Tree(pid) as tree:
            if artist and (selected := _selected_music_more(tree, title, artist)):
                return _queue_from_more(tree, selected, prefer_next)
            buttons = []
            for el in tree.elements():
                if tree.text(el, "AXRole") != "AXStaticText":
                    continue
                label = tree.text(el, "AXValue").rstrip(" \ufffc")
                if label.casefold() != title.casefold():
                    continue
                cell = tree.attr(el, "AXParent")
                row = tree.attr(cell, "AXParent") if cell else None
                if not row or tree.text(row, "AXRole") != "AXRow":
                    continue
                children = [item for column in tree.children(row) for item in tree.children(column)]
                if artist:
                    table = tree.attr(row, "AXParent")
                    if not table or tree.text(table, "AXIdentifier") != "trackTable":
                        continue
                    if not _music_row_has_artist(tree, children, artist):
                        continue
                elif str(number) not in {tree.text(item, "AXValue") for item in children}:
                    continue
                for item in children:
                    if (tree.text(item, "AXRole") == "AXButton"
                            and (not artist or tree.text(item, "AXIdentifier") == "actionButton")
                            and tree.text(item, "AXDescription") == "More"
                            and not any(equal(item, button) for button in buttons)):
                        buttons.append(item)
            if len(buttons) > 1:
                return "ambiguous"
            if buttons:
                return _queue_from_more(tree, buttons[0], prefer_next)
        time.sleep(0.25)
    return "unavailable"


def _music_queue_table(tree):
    window = tree.attr(tree.app, "AXFocusedWindow")
    if not window:
        return None
    tables = []
    for element in tree.elements(window):
        if tree.text(element, "AXRole") not in {"AXTable", "AXList", "AXOutline"}:
            continue
        labels = {tree.text(element, key).casefold() for key in ("AXIdentifier", "AXTitle", "AXDescription")}
        if labels & {"queuetable", "queuetableview", "playing next", "up next", "play queue", "playback queue"}:
            tables.append(element)
    return tables[0] if len(tables) == 1 else None


def _music_queue_rows(tree, table, title, artist):
    from jarvis.music import _exact_music_track

    rows = []
    for row in tree.children(table):
        if tree.text(row, "AXRole") != "AXRow":
            continue
        cells = [el for cell in tree.children(row) for el in [cell, *tree.children(cell)]]
        texts = [tree.text(el, "AXValue") or tree.text(el, "AXTitle") for el in cells
                 if tree.text(el, "AXRole") == "AXStaticText"]
        if texts and _exact_music_track(texts[0], texts[1] if len(texts) > 1 else "", title, artist):
            rows.append((row, cells))
    return rows


def _delete_selected_queue_row(tree, pid, table, row):
    from jarvis.wa_access import CF, P, attributes, count, equal, function, item, release, set_attr
    from ctypes import c_long, POINTER

    create_array = function(CF, "CFArrayCreate", P, P, POINTER(P), c_long, P)
    selection = create_array(None, (P * 1)(row), 1, None)
    if not selection:
        return False
    try:
        if set_attr(table, attributes["AXSelectedRows"], selection):
            return False
    finally:
        release(selection)
    set_attr(table, attributes["AXFocused"], P.in_dll(CF, "kCFBooleanTrue").value)
    focus = tree.attr(tree.app, "AXFocusedUIElement")
    selected = tree.attr(table, "AXSelectedRows")
    # Delete is also a library command. Send it only to the verified queue
    # table while that table owns focus and has exactly this row selected.
    if not focus or not (equal(focus, table) or equal(focus, row)):
        return False
    if not selected or count(selected) != 1 or not equal(item(selected, 0), row):
        return False
    _post(pid, 51)
    return True


def _remove_music_queue(title, artist):
    import subprocess
    from jarvis.wa_access import Tree, attributes, press, _boolean_value

    try:
        pid = int(subprocess.check_output(["pgrep", "-u", str(os.getuid()), "-x", "Music"]).split()[0])
    except (subprocess.CalledProcessError, IndexError, ValueError):
        return "unavailable"
    with Tree(pid) as tree:
        table = _music_queue_table(tree)
        if table is None:
            root = tree.attr(tree.app, "AXFocusedWindow")
            buttons = [el for el in tree.elements(root)
                       if tree.text(el, "AXRole") in {"AXButton", "AXCheckBox"}
                       and tree.text(el, "AXIdentifier") in {
                           "bottomPlayer.queueButton", "Music.miniPlayer.queueButton",
                           "Music.nowPlaying.footerButton.queue",
                       }
                       and tree.text(el, "AXDescription").casefold() == "playing next"]
            # The same control can be exposed in multiple Music views.
            buttons = [el for el in buttons if tree.text(el, "AXIdentifier") == "bottomPlayer.queueButton"] or buttons
            if len(buttons) != 1:
                return "unavailable"
            press(buttons[0], attributes["AXPress"])
            for _ in range(3):
                table = _music_queue_table(tree)
                if table is not None:
                    break
                time.sleep(0.12)
        if table is None:
            return "unavailable"
        rows = _music_queue_rows(tree, table, title, artist)
        if len(rows) > 1:
            return "ambiguous"
        if not rows:
            return "missing"
        row, elements = rows[0]
        remove = [el for el in elements if tree.text(el, "AXRole") in {"AXButton", "AXMenuItem"}
                  and any(tree.text(el, key).casefold() in {"remove", "remove from queue", "remove from playing next"}
                          for key in ("AXTitle", "AXDescription"))]
        if not remove:
            more = [el for el in elements if tree.text(el, "AXRole") == "AXButton"
                    and tree.text(el, "AXDescription").casefold() == "more"]
            if len(more) == 1:
                press(more[0], attributes["AXPress"])
            for _ in range(3 if len(more) == 1 else 0):
                menu_items = [el for menu in tree.children(more[0]) if tree.text(menu, "AXRole") == "AXMenu"
                              for el in tree.children(menu) if tree.text(el, "AXRole") == "AXMenuItem"]
                remove = [el for el in menu_items if tree.text(el, "AXTitle").casefold() in
                          {"remove", "remove from queue", "remove from playing next"}]
                if remove:
                    break
                time.sleep(0.12)
        if len(remove) > 1:
            return "ambiguous"
        if remove:
            enabled = tree.attr(remove[0], "AXEnabled")
            if not enabled or not _boolean_value(enabled) or press(remove[0], attributes["AXPress"]):
                return "unverified"
        elif not _delete_selected_queue_row(tree, pid, table, row):
            return "unavailable"
        for _ in range(4):
            refreshed = _music_queue_table(tree)
            if refreshed is not None and not _music_queue_rows(tree, refreshed, title, artist):
                return "ok"
            time.sleep(0.1)
        return "unverified"


def _handle(conn):
    fd = conn.fileno()
    data = b""
    while b"\n" not in data and len(data) <= 262144:
        chunk = conn.recv(8192)
        if not chunk:
            break
        data += chunk
    if b"\n" not in data or len(data) > 262144:
        os.write(fd, b"no\n")
        return
    cmd = data.decode(errors="replace").strip()
    if not _hi.AXIsProcessTrusted():
        os.write(fd, b"denied\n")
        return
    if cmd in {"ping", "prompt"}:
        os.write(fd, b"ok\n")
        return
    if cmd.startswith(("wa-background ", "wa-read ", "wa-target ", "wa-call ")) or cmd in {"wa-incoming", "wa-unread", "work-focus-on", "work-focus-off"}:
        import json
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        if root not in sys.path:
            sys.path.insert(0, root)
        from jarvis.wa_access import preview, send
        try:
            if cmd in {"work-focus-on", "work-focus-off"}:
                from jarvis.work_focus import set_work
                answer = set_work(cmd == "work-focus-on")
            elif cmd in {"wa-incoming", "wa-unread"}:
                from jarvis.wa_access import incoming_previews
                answer = json.dumps(incoming_previews(unread=cmd == "wa-unread"))
            elif cmd.startswith("wa-call "):
                from jarvis.wa_access import call_control
                answer = call_control(*json.loads(cmd[8:]))
            elif cmd.startswith("wa-target "):
                from jarvis.wa_access import incoming_previews
                answer = json.dumps(incoming_previews(unread=True, target=json.loads(cmd[10:])))
            elif cmd.startswith("wa-read "):
                answer = json.dumps(preview(json.loads(cmd[8:])))
            else:
                contact, body, *options = json.loads(cmd[len("wa-background "):])
                answer = send(contact, body, _post, *options)
        except Exception:
            answer = "could not inspect chat"
        conn.sendall((answer + "\n").encode())
        return
    if cmd == "whatsapp-previews":
        import json
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        if root not in sys.path:
            sys.path.insert(0, root)
        from jarvis.whatsapp import _preview_rows
        conn.sendall((json.dumps(_preview_rows()) + "\n").encode())
        return
    if cmd.startswith("pid-key "):
        try:
            pid, code, modifier = map(int, cmd.split()[1:])
            _post(pid, code, bool(modifier))
        except (RuntimeError, ValueError):
            os.write(fd, b"no\n")
            return
        os.write(fd, b"ok\n")
        return
    if cmd == "music-browser":
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        if root not in sys.path:
            sys.path.insert(0, root)
        conn.sendall((_dismiss_music_now_playing() + "\n").encode())
        return
    if cmd.startswith("queue-remove "):
        import json
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        if root not in sys.path:
            sys.path.insert(0, root)
        try:
            result = _remove_music_queue(*json.loads(cmd[len("queue-remove "):]))
        except (ImportError, OSError, TypeError, ValueError):
            result = "unavailable"
        conn.sendall((result + "\n").encode())
        return
    if cmd.startswith("queue-catalog "):
        import json
        try:
            result = _queue_catalog(*json.loads(cmd[len("queue-catalog "):]))
        except (ImportError, OSError, TypeError, ValueError):
            result = "unavailable"
        conn.sendall((result + "\n").encode())
        return
    os.write(fd, b"no\n")


def serve(status_path, sock_path, owner_pid):
    ok = bool(_hi.AXIsProcessTrusted())
    with open(status_path, "w", encoding="utf-8") as fh:
        fh.write("ok\n" if ok else "denied\n")
    _hide_dock()
    if not ok:
        return
    try:
        os.unlink(sock_path)
    except OSError:
        pass
    srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    srv.bind(sock_path)
    os.chmod(sock_path, 0o600)
    srv.listen(8)
    srv.settimeout(0.5)
    while True:
        try:
            os.kill(owner_pid, 0)
        except ProcessLookupError:
            break
        try:
            conn, _ = srv.accept()
        except socket.timeout:
            continue
        except OSError:
            break
        try:
            conn.settimeout(2)
            _handle(conn)
        except OSError:
            pass
        finally:
            conn.close()


if __name__ == "__main__":
    if len(sys.argv) != 4:
        sys.exit(2)
    serve(sys.argv[1], sys.argv[2], int(sys.argv[3]))

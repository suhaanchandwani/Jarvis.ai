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


def _music_menu(item: str) -> str:
    """Invoke an enabled Song menu item using the helper's Accessibility grant."""
    import subprocess

    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    if root not in sys.path:
        sys.path.insert(0, root)
    from jarvis.wa_access import CF, P, Tree, attributes, press

    try:
        pid = int(subprocess.check_output(["pgrep", "-u", str(os.getuid()), "-x", "Music"]).split()[0])
    except (subprocess.CalledProcessError, IndexError, ValueError):
        return "unavailable"
    with Tree(pid) as tree:
        bar = tree.attr(tree.app, "AXMenuBar")
        if not bar:
            return "unavailable"
        song = next((row for row in tree.children(bar) if tree.text(row, "AXTitle") == "Song"), None)
        if song is None:
            return "unavailable"
        if press(song, attributes["AXPress"]) != 0:
            return "unavailable"
        time.sleep(0.25)
        for menu in tree.children(song):
            for row in tree.children(menu):
                if tree.text(row, "AXTitle") != item:
                    continue
                if tree.attr(row, "AXEnabled") != P.in_dll(CF, "kCFBooleanTrue").value:
                    return "disabled"
                return "ok" if press(row, attributes["AXPress"]) == 0 else "failed"
    return "missing"


def _append_music():
    result = _music_menu("Add to Queue")
    if result == "missing":
        result = _music_menu("Play Last")
    if result == "disabled":
        # Music disables append before the first manual queue entry.
        if _music_menu("Play Next") == "ok":
            return "first"
    return result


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


def _queue_catalog(title, number, prefer_next, artist=""):
    import subprocess
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    if root not in sys.path:
        sys.path.insert(0, root)
    from jarvis.wa_access import CF, P, Tree, attributes, equal, press

    try:
        pid = int(subprocess.check_output(["pgrep", "-u", str(os.getuid()), "-x", "Music"]).split()[0])
    except (subprocess.CalledProcessError, IndexError, ValueError):
        return "unavailable"
    deadline = time.monotonic() + (2 if artist else 10)
    while time.monotonic() < deadline:
        with Tree(pid) as tree:
            buttons = []
            for el in tree.elements():
                if tree.text(el, "AXRole") != "AXStaticText":
                    continue
                label = tree.text(el, "AXValue").rstrip(" \ufffc")
                if label != title:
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
                            and tree.text(item, "AXDescription") == "More"
                            and not any(equal(item, button) for button in buttons)):
                        buttons.append(item)
            if len(buttons) > 1:
                return "ambiguous"
            if buttons:
                if press(buttons[0], attributes["AXPress"]):
                    return "unavailable"
                enabled = P.in_dll(CF, "kCFBooleanTrue").value
                options = ("Play Next",) if prefer_next else ("Add to Queue", "Play Last", "Play Next")
                # Music can expose the contextual menu after the AXPress returns.
                for _ in range(4):
                    menu_items = {}
                    for el in tree.elements():
                        if tree.text(el, "AXRole") != "AXMenuItem":
                            continue
                        label = tree.text(el, "AXTitle")
                        if label not in options or tree.attr(el, "AXEnabled") != enabled:
                            continue
                        menu = tree.attr(el, "AXParent")
                        parent = tree.attr(menu, "AXParent") if menu else None
                        if menu and (not parent or tree.text(parent, "AXRole") != "AXMenuBarItem"):
                            menu_items[label] = el
                    for label in options:
                        if label in menu_items:
                            if press(menu_items[label], attributes["AXPress"]) != 0:
                                return "failed"
                            return "first" if label == "Play Next" and not prefer_next else "ok"
                    time.sleep(0.2)
                return "unavailable"
        time.sleep(0.25)
    return "unavailable"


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
    if cmd.startswith("queue-catalog "):
        import json
        try:
            result = _queue_catalog(*json.loads(cmd[len("queue-catalog "):]))
        except (ImportError, OSError, TypeError, ValueError):
            result = "unavailable"
        conn.sendall((result + "\n").encode())
        return
    if cmd == "play-next":
        os.write(fd, (_music_menu("Play Next") + "\n").encode())
        return
    if cmd == "add-queue":
        os.write(fd, (_append_music() + "\n").encode())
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

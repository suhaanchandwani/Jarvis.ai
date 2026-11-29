"""Select the Work switch in macOS Control Center."""
import ctypes as ct
import os
import subprocess
import time

from .wa_access import CF, P, Tree, attributes, create_string, function, press, release

_number = function(CF, "CFNumberGetValue", ct.c_bool, P, ct.c_int, ct.c_void_p)
_type = function(CF, "CFGetTypeID", ct.c_ulong, P)
_number_type = function(CF, "CFNumberGetTypeID", ct.c_ulong)()


def _pid(name):
    result = subprocess.run(["pgrep", "-u", str(os.getuid()), "-x", name], capture_output=True, text=True)
    return int(result.stdout.split()[0]) if result.returncode == 0 else 0


def _find(tree, key, predicate):
    return next((el for el in tree.elements() if predicate(tree.text(el, key))), None)


def _work_checkbox(tree):
    for el in tree.elements():
        if tree.text(el, "AXRole") == "AXCheckBox" and tree.text(el, "AXDescription") == "Work":
            return el
    return None


def _checked(tree, element):
    value = tree.attr(element, "AXValue")
    if value == P.in_dll(CF, "kCFBooleanTrue").value:
        return True
    if value == P.in_dll(CF, "kCFBooleanFalse").value:
        return False
    if value and _type(value) == _number_type:
        number = ct.c_int()
        if _number(value, 9, ct.byref(number)) and number.value in (0, 1):
            return bool(number.value)
    return None


def set_work(enabled):
    pid = _pid("ControlCenter")
    if not pid:
        return "unavailable"
    # Opening Control Center itself can displace the user's key window.
    # Use an existing control, or a user-configured Set Focus shortcut.
    with Tree(pid) as tree:
        available = _work_checkbox(tree) or _find(
            tree, "AXIdentifier", lambda value: value.startswith("controlcenter-focus-modes"))
    if not available:
        name = "Jarvis Work Focus " + ("On" if enabled else "Off")
        try:
            result = subprocess.run(["/usr/bin/shortcuts", "run", name],
                                    capture_output=True, timeout=6)
        except (OSError, subprocess.TimeoutExpired):
            return "unavailable"
        return "changed" if result.returncode == 0 else "shortcut missing"
    with Tree(pid) as tree:
        work = _work_checkbox(tree)
        if not work:
            compact = _find(tree, "AXIdentifier", lambda value: value.startswith("controlcenter-focus-modes"))
            if not compact:
                return "unavailable"
            active = tree.text(compact, "AXDescription") == "Work"
            if active == enabled:
                return "already"
            if not enabled:
                if press(compact, attributes["AXPress"]):
                    return "unavailable"
                time.sleep(0.5)
                with Tree(pid) as check:
                    current = _find(check, "AXIdentifier", lambda value: value.startswith("controlcenter-focus-modes"))
                    if current and check.text(current, "AXDescription") != "Work":
                        return "changed"
                return "unverified"
            action = create_string(None, b"Name:show details\nTarget:0x0\nSelector:(null)", 0x08000100)
            try:
                if press(compact, action):
                    return "unavailable"
            finally:
                release(action)
    time.sleep(0.65)
    with Tree(pid) as tree:
        work = _work_checkbox(tree)
        state = _checked(tree, work) if work else None
        if state is None:
            return "unavailable"
        if state == enabled:
            return "already"
        if press(work, attributes["AXPress"]):
            return "unavailable"
    for _ in range(15):
        time.sleep(0.2)
        with Tree(pid) as tree:
            work = _work_checkbox(tree)
            if work and _checked(tree, work) == enabled:
                return "changed"
            compact = _find(tree, "AXIdentifier", lambda value: value.startswith("controlcenter-focus-modes"))
            if compact and (tree.text(compact, "AXDescription") == "Work") == enabled:
                return "changed"
    return "unverified"

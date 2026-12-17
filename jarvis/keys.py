"""Post keystrokes. The Jarvis app sends them, because that is the process macOS permitted."""
import os
import socket
import threading
import time
from ctypes import c_bool, c_void_p, cdll

_cf = cdll.LoadLibrary("/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation")
try:
    _hi = cdll.LoadLibrary(
        "/System/Library/Frameworks/ApplicationServices.framework/Frameworks/HIServices.framework/HIServices"
    )
except OSError:
    _hi = None

_cf.CFRelease.argtypes = [c_void_p]


def _ask_jarvis(cmd: str, timeout: float = 2.0):
    """Ask the Jarvis app to post a key. None when this process is not the app."""
    path = os.environ.get("JARVIS_KEYS_SOCK") or ""
    if not path:
        return None
    try:
        conn = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        conn.settimeout(timeout)
        conn.connect(path)
        conn.sendall((cmd.strip() + "\n").encode())
        data = b""
        while b"\n" not in data:
            chunk = conn.recv(64)
            if not chunk:
                break
            data += chunk
        conn.close()
    except Exception as exc:
        return f"err {exc}"
    return (data.decode(errors="replace").strip() or "err")


_PY_APPS = (
    "/Applications/Xcode.app/Contents/Developer/Library/Frameworks/Python3.framework/Versions/3.9/Resources/Python.app",
    "/Library/Developer/CommandLineTools/Library/Frameworks/Python3.framework/Versions/3.9/Resources/Python.app",
)
_helper_sock = ""
_helper_lock = threading.Lock()
_next_helper_launch = 0.0


def _ask_sock(path: str, cmd: str, timeout: float = 2.0):
    if not path:
        return None
    try:
        conn = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        conn.settimeout(timeout)
        conn.connect(path)
        conn.sendall((cmd.strip() + "\n").encode())
        data = b""
        while b"\n" not in data:
            chunk = conn.recv(64)
            if not chunk:
                break
            data += chunk
        conn.close()
    except Exception as exc:
        return f"err {exc}"
    return (data.decode(errors="replace").strip() or "err")


def _python_app() -> str:
    for path in _PY_APPS:
        if os.path.isdir(path):
            return path
    return ""


def ensure_poster(*, require_helper=False) -> str:
    """A process that is actually allowed to type. Empty when none is."""
    with _helper_lock:
        return _ensure_poster(require_helper)


def _ensure_poster(require_helper=False) -> str:
    global _helper_sock, _next_helper_launch
    if _own_ax():
        return "python"
    if _ask_jarvis("ping") == "ok" and not require_helper:
        return "jarvis"
    folder = os.path.expanduser("~/Library/Application Support/Jarvis")
    sock = os.path.join(folder, "pykeys-background-v2.sock")
    if _helper_sock and _ask_sock(_helper_sock, "ping") == "ok":
        return "helper"
    if _ask_sock(sock, "ping") == "ok":
        _helper_sock = sock
        return "helper"
    if time.monotonic() < _next_helper_launch:
        return ""
    _next_helper_launch = time.monotonic() + 30
    helper = os.path.join(os.path.dirname(os.path.abspath(__file__)), "key_helper.py")
    bundled = os.path.join(os.path.dirname(os.path.dirname(helper)), "runtime-venv", "bin", "Jarvis Controls")
    app = "" if os.access(bundled, os.X_OK) else _python_app()
    if not (app or os.access(bundled, os.X_OK)) or not os.path.isfile(helper):
        return ""
    os.makedirs(folder, exist_ok=True)
    status = os.path.join(folder, "pykeys.status")
    for path in (status, sock):
        try:
            os.remove(path)
        except OSError:
            pass
    import subprocess
    args = [helper, status, sock, str(os.getpid())]
    if app:
        subprocess.run(["open", "-g", "-n", "-a", app, "--args", *args], check=False,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    else:
        try:
            subprocess.Popen([bundled, *args], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError:
            return ""
    deadline = time.time() + 5
    while time.time() < deadline:
        if not app and os.path.isfile(status):
            with open(status, encoding="utf-8") as result:
                if result.readline().strip() == "denied":
                    return ""
        if _ask_sock(sock, "ping") == "ok":
            _helper_sock = sock
            return "helper"
        time.sleep(0.08)
    return ""


def _post(cmd: str) -> bool:
    """Type one shortcut from a process macOS has allowed."""
    if _own_ax():
        return False
    if _ask_jarvis(cmd) == "ok":
        return True
    if ensure_poster(require_helper=True) == "helper" and _helper_sock:
        return _ask_sock(_helper_sock, cmd) == "ok"
    return False


def ask(cmd: str, timeout: float = 8.0) -> str:
    """Send a command to the trusted key helper and return its reply."""
    catalog = cmd.startswith("queue-catalog ")
    remove = cmd.startswith("queue-remove ")
    if remove and _own_ax():
        import json
        from .key_helper import _remove_music_queue
        return _remove_music_queue(*json.loads(cmd[len("queue-remove "):]))
    if _own_ax() and cmd == "music-browser":
        from .key_helper import _dismiss_music_now_playing
        return _dismiss_music_now_playing()
    if _own_ax() and catalog:
        import json
        from .key_helper import _queue_catalog
        return _queue_catalog(*json.loads(cmd[len("queue-catalog "):]))
    ensure_poster(require_helper=catalog or remove or cmd == "music-browser")
    if _helper_sock:
        ans = _ask_sock(_helper_sock, cmd, timeout=timeout)
        if ans is not None:
            return ans
    if _ask_jarvis("ping") == "ok":
        ans = _ask_jarvis(cmd, timeout=timeout)
        if ans is not None:
            return ans
    return "err"


def _own_ax() -> bool:
    if _hi is None:
        return False
    try:
        _hi.AXIsProcessTrusted.restype = c_bool
        return bool(_hi.AXIsProcessTrusted())
    except Exception:
        return False


def ax_trusted() -> bool:
    if ensure_poster():
        return True
    if os.environ.get("JARVIS_KEYS_SOCK"):
        return _ask_jarvis("ping") == "ok"
    if _hi is None:
        return True
    try:
        _hi.AXIsProcessTrusted.restype = c_bool
        return bool(_hi.AXIsProcessTrusted())
    except Exception:
        return False


def prompt_ax() -> bool:
    """Ask macOS to show the Accessibility prompt if we do not have it yet."""
    ans = _ask_jarvis("prompt")
    if ans is not None:
        if ans == "ok":
            return True
        try:
            import subprocess
            subprocess.run(
                ["open", "x-apple.systempreferences:com.apple.preference.security?Privacy_Accessibility"],
                check=False,
            )
        except Exception:
            pass
        return False
    if ax_trusted():
        return True
    if _hi is None:
        return False
    try:
        _hi.AXIsProcessTrustedWithOptions.restype = c_bool
        _hi.AXIsProcessTrustedWithOptions.argtypes = [c_void_p]
        try:
            key = c_void_p.in_dll(_hi, "kAXTrustedCheckOptionPrompt")
        except ValueError:
            _cf.CFStringCreateWithCString.restype = c_void_p
            key = _cf.CFStringCreateWithCString(None, b"AXTrustedCheckOptionPrompt", 0x08000100)
        true = c_void_p.in_dll(_cf, "kCFBooleanTrue")
        keys_arr = (c_void_p * 1)(key)
        vals_arr = (c_void_p * 1)(true)
        _cf.CFDictionaryCreate.restype = c_void_p
        opts = _cf.CFDictionaryCreate(None, keys_arr, vals_arr, 1, None, None)
        _hi.AXIsProcessTrustedWithOptions(opts)
        if opts:
            _cf.CFRelease(opts)
    except Exception:
        pass
    return ax_trusted()


def tap(code: int, cmd: bool = False, pause: float = 0.03, *, pid: int):
    """Send a shortcut only to the explicitly selected process."""
    if pid <= 0:
        raise ValueError("A target PID is required")
    if _own_ax():
        from .key_helper import _post as post_to_pid
        post_to_pid(pid, code, cmd)
    elif not _post(f"pid-key {pid} {code} {int(cmd)}"):
        raise RuntimeError("Targeted keyboard input is unavailable.")
    time.sleep(pause)

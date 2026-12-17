"""Bridge to the native overlay (ui/ Swift app) over a localhost JSON-lines socket.

Python -> UI events:
  {"type":"show"} | {"type":"hide"}
  {"type":"state","value":"idle|listening|transcribing|thinking|speaking"}
  {"type":"level","value":0..1}             mic level while listening
  {"type":"user","text":"..."}              what Jarvis heard / what was typed
  {"type":"reply","text":"...","final":true}
  {"type":"done","source":"voice|typed"}    interaction finished (UI may auto-hide)
  {"type":"error","text":"..."}

UI -> Python commands (queued for the main loop):
  {"type":"ask","text":"..."}               typed request
  {"type":"ptt","down":true|false}          Option+Space held / released
  {"type":"cancel"}                         Esc: stop speaking / listening
"""
from concurrent.futures import Future
from uuid import uuid4
import json
import os
import queue
import socket
import subprocess
import threading

from . import config


_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_APP = os.path.join(_ROOT, "ui", "build", "Jarvis.app")
_BIN = os.path.join(_APP, "Contents", "MacOS", "Jarvis")
_BUILD = os.path.join(_ROOT, "ui", "build.sh")


class UI:
    def __init__(self, stop_event):
        self.stop = stop_event
        self.commands: "queue.Queue" = queue.Queue()
        self.enabled = bool(getattr(config, "UI_ENABLED", True))
        self.ptt_down = threading.Event()
        self.cancel = threading.Event()
        self._quitting = threading.Lock()
        self.cancel_hooks = []
        self.on_quit = None
        self._clients = []
        self._lock = threading.Lock()
        self._srv = None
        self._proc = None
        self.port = 0
        self.mic_status = "Starting microphone"
        self.screen_requests = {}

    # ---- lifecycle -----------------------------------------------------
    def start(self):
        if not self.enabled:
            return
        self._srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._srv.bind(("127.0.0.1", 0))
        self._srv.listen(2)
        self.port = self._srv.getsockname()[1]
        threading.Thread(target=self._accept, daemon=True).start()
        threading.Thread(target=self._launch, daemon=True).start()

    def _launch(self):
        bundled = bool(os.environ.get("JARVIS_LAUNCHER_PID"))
        if bundled and not os.path.isfile(_BIN):
            print("Bundled Jarvis interface is missing. Reinstall Jarvis.")
            self.enabled = False
            return
        if not bundled and (not os.path.isfile(_BIN) or _sources_newer_than(_BIN)):
            print("Building overlay (first run, ~30s)...")
            try:
                r = subprocess.run(["bash", _BUILD], capture_output=True, text=True, timeout=600)
                if r.returncode != 0:
                    print("Overlay build failed:\n" + (r.stderr or r.stdout)[-2000:])
                    self.enabled = False
                    return
            except Exception as e:
                print(f"Overlay build failed: {e}")
                self.enabled = False
                return
        env = os.environ.copy()
        env["MallocStackLogging"] = "0"
        env["MallocNanoZone"] = "0"
        try:
            self._proc = subprocess.Popen(
                [_BIN, "--port", str(self.port),
                 "--autohide", str(getattr(config, "UI_AUTOHIDE_SECONDS", 6))],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=env,
                start_new_session=True, close_fds=True,
            )
        except Exception as e:
            print(f"Overlay failed to start: {e}")
            self.enabled = False

    def close(self):
        try:
            self.emit(type="quit")
        except Exception:
            pass
        if self._proc is not None:
            try:
                self._proc.terminate()
            except Exception:
                pass

    # ---- socket --------------------------------------------------------
    def _accept(self):
        while not self.stop.is_set():
            try:
                conn, _ = self._srv.accept()
            except OSError:
                return
            conn.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            with self._lock:
                self._clients.append(conn)
            threading.Thread(target=self._read, args=(conn,), daemon=True).start()
            self._emit_info()

    def _read(self, conn):
        buf = b""
        try:
            while not self.stop.is_set():
                data = conn.recv(4096)
                if not data:
                    break
                buf += data
                while b"\n" in buf:
                    line, buf = buf.split(b"\n", 1)
                    if not line.strip():
                        continue
                    try:
                        msg = json.loads(line.decode("utf-8", "replace"))
                    except ValueError:
                        continue
                    self._on_command(msg)
        except OSError:
            pass
        finally:
            with self._lock:
                if conn in self._clients:
                    self._clients.remove(conn)
            try:
                conn.close()
            except OSError:
                pass

    def request_screen(self):
        request_id = uuid4().hex
        result = Future()
        self.screen_requests[request_id] = result
        self.emit(type="capture_for_command", id=request_id)
        return request_id, result

    def _on_command(self, msg):
        t = msg.get("type")
        if t == "ptt":
            if msg.get("down"):
                self.ptt_down.set()
                self.commands.put(msg)
            else:
                self.ptt_down.clear()
            return
        if t == "cancel":
            self.cancel.set()
            self.ptt_down.clear()
            return
        if t == "ask":
            text = (msg.get("text") or "").strip()
            if text:
                self.commands.put({"type": "ask", "text": text})
            return
        if t == "page_source":
            from . import remind
            remind.overlay_source = msg.get("bundle") or ""
            return
        if t == "mic_monitor":
            self.mic_monitor = bool(msg.get("enabled"))
            return
        if t in {"mic_refresh", "mic_select"}:
            device = msg.get("device", "")
            if isinstance(device, str):
                self.commands.put({"type": t, "device": device})
            return
        if t == "open_recap":
            self.commands.put({"type": t, "contact": msg.get("contact") or ""})
            return
        if t == "reply_decision":
            from .auto_reply import owner_reply
            owner_reply(msg.get("id"), msg.get("text") or "", msg.get("remember") is True)
            return
        if t == "enable_mic":
            self.commands.put({"type": t})
            return
        if t == "screen_for_command":
            pending = self.screen_requests.pop(msg.get("id"), None)
            if pending is not None:
                pending.set_result(msg.get("text") or "")
            return
        if t == "screen":
            self.commands.put({"type": "screen", "text": msg.get("text") or "", "error": msg.get("error") or ""})
            return
        if t == "sync":
            try:
                from .timer import push_state
                push_state()
            except Exception:
                pass
            self._emit_info()
            return
        if t == "quit" and self._quitting.acquire(blocking=False):
            self.cancel.set()
            self.ptt_down.clear()
            for interrupt in self.cancel_hooks:
                try:
                    interrupt()
                except Exception:
                    pass
            try:
                if self.on_quit is not None:
                    self.on_quit()
            finally:
                os._exit(0)

    def emit_focus(self):
        from .routines import focus_active
        self.emit(type="focus", enabled=focus_active())

    def _emit_info(self):
        self.emit_focus()
        voice = (
            "Kokoro Jarvis"
            if getattr(config, "TTS_USE_KOKORO", True)
            else f"say {getattr(config, 'TTS_FALLBACK_VOICE', 'Daniel')}"
        )
        self.emit(
            type="info",
            mic_status=self.mic_status,
            llm=getattr(config, "LLM_MODEL", "qwen2.5:7b"),
            whisper=getattr(config, "WHISPER_MODEL", ""),
            voice=voice,
        )

    def set_mic_status(self, value):
        self.mic_status = value
        self.emit(type="mic_status", value=value)

    def emit(self, **obj):
        if not self.enabled:
            return
        line = (json.dumps(obj) + "\n").encode("utf-8")
        with self._lock:
            dead = []
            for c in self._clients:
                try:
                    c.sendall(line)
                except OSError:
                    dead.append(c)
            for c in dead:
                self._clients.remove(c)

    # ---- helpers for the main loop ------------------------------------
    def state(self, value: str):
        self.emit(type="state", value=value)

    def level(self, value: float):
        self.emit(type="level", value=round(max(0.0, min(1.0, value)), 3))

    def next_command(self, timeout=0.0):
        try:
            return self.commands.get(timeout=timeout) if timeout else self.commands.get_nowait()
        except queue.Empty:
            return None


def _sources_newer_than(binary: str) -> bool:
    try:
        built = os.path.getmtime(binary)
    except OSError:
        return True
    src = os.path.join(_ROOT, "ui", "Sources")
    try:
        for name in os.listdir(src):
            if os.path.getmtime(os.path.join(src, name)) > built:
                return True
    except OSError:
        return False
    return False


class NullUI:
    """Same surface as UI but does nothing (UI_ENABLED = False)."""
    enabled = False
    port = 0

    def __init__(self, *a, **k):
        self.commands = queue.Queue()
        self.ptt_down = threading.Event()
        self.cancel = threading.Event()
        self.cancel_hooks = []

    def start(self): ...
    def close(self): ...
    def emit_focus(self): ...
    def emit(self, **obj): ...
    def state(self, value): ...
    def set_mic_status(self, value): ...
    def level(self, value): ...

    def next_command(self, timeout=0.0):
        try:
            return self.commands.get(timeout=timeout) if timeout else self.commands.get_nowait()
        except queue.Empty:
            return None


def make(stop_event):
    return UI(stop_event) if getattr(config, "UI_ENABLED", True) else NullUI()

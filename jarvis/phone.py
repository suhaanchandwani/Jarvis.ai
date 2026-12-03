"""A small page for a phone. Jarvis still thinks on this Mac."""
from concurrent.futures import Future, TimeoutError
import json
import os
import queue
import secrets
import socket
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

_PORT = 8787
_inbox = queue.Queue()
_token = ""


def submit(text: str, timeout: float = 180) -> str:
    result = Future()
    _inbox.put((text, result))
    try:
        return result.result(timeout=timeout)
    except TimeoutError:
        if result.cancel():
            return "The command expired before Jarvis could start it."
        return "Jarvis started the command and may still be working on it."


def poll():
    while True:
        try:
            text, result = _inbox.get_nowait()
        except queue.Empty:
            return None
        if result.set_running_or_notify_cancel():
            return text, result


def _code_path():
    folder = os.path.expanduser("~/Library/Application Support/Jarvis")
    os.makedirs(folder, exist_ok=True)
    return os.path.join(folder, "phone.code")


def _load_code() -> str:
    path = _code_path()
    if os.path.isfile(path):
        saved = open(path, encoding="utf-8").read().strip()
        if saved:
            return saved
    code = secrets.token_hex(3)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(code + "\n")
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass
    return code


def _lan_ip() -> str:
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.connect(("1.1.1.1", 80))
        ip = sock.getsockname()[0]
        sock.close()
        return ip
    except OSError:
        return "127.0.0.1"


_PAGE = """<!doctype html>
<html lang="en">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<title>Jarvis</title>
<style>
  html, body { margin: 0; height: 100%; background: #000; color: #fff;
    font-family: -apple-system, "SF Pro Text", sans-serif; }
  main { min-height: 100%; display: flex; flex-direction: column; padding: 28px 22px 24px; box-sizing: border-box; }
  h1 { margin: 8px 0 0; font-weight: 200; letter-spacing: 0.42em; font-size: 28px; text-align: center; }
  p.sub { margin: 10px 0 28px; text-align: center; letter-spacing: 0.34em; font-size: 11px;
    color: rgba(255,255,255,.42); font-weight: 500; }
  #log { flex: 1; overflow: auto; font-size: 17px; line-height: 1.45; font-weight: 300; }
  .you { color: rgba(255,255,255,.55); margin: 18px 0 6px; }
  .jarvis { margin: 0 0 8px; }
  form { display: flex; gap: 8px; margin-top: 16px; }
  input { flex: 1; background: transparent; color: #fff; border: 0; border-bottom: 1px solid rgba(255,255,255,.28);
    font: inherit; font-size: 17px; padding: 12px 2px; outline: none; }
  button { background: #fff; color: #000; border: 0; border-radius: 999px; padding: 0 16px; font: inherit; }
</style>
<main>
  <h1>JARVIS</h1>
  <p class="sub">THIS MAC</p>
  <div id="log"></div>
  <form id="ask">
    <input id="text" placeholder="Ask Jarvis" autocomplete="off" enterkeyhint="send">
    <button type="submit">Send</button>
  </form>
</main>
<script>
const log = document.getElementById("log");
const text = document.getElementById("text");
const key = "jarvis-phone-code";
function code() {
  let saved = localStorage.getItem(key);
  if (!saved) {
    saved = prompt("Phone code") || "";
    if (saved) localStorage.setItem(key, saved.trim());
  }
  return (saved || "").trim();
}
function add(cls, value) {
  const p = document.createElement("p");
  p.className = cls;
  p.textContent = value;
  log.appendChild(p);
  log.scrollTop = log.scrollHeight;
}
document.getElementById("ask").onsubmit = async (event) => {
  event.preventDefault();
  const q = text.value.trim();
  if (!q) return;
  text.value = "";
  add("you", q);
  try {
    const res = await fetch("/ask", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ code: code(), text: q })
    });
    const data = await res.json();
    add("jarvis", data.reply || data.error || "No reply.");
    if (res.status === 401) localStorage.removeItem(key);
  } catch (err) {
    add("jarvis", "The Mac did not answer.");
  }
};
</script>
"""


class _Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        return

    def _send(self, status, body, content="text/html; charset=utf-8"):
        data = body if isinstance(body, bytes) else body.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", content)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path.split("?", 1)[0] != "/":
            self._send(404, "Not found", "text/plain; charset=utf-8")
            return
        self._send(200, _PAGE)

    def do_POST(self):
        if self.path != "/ask":
            self._send(404, json.dumps({"error": "Not found"}), "application/json")
            return
        length = int(self.headers.get("Content-Length") or 0)
        if length <= 0 or length > 20000:
            self._send(400, json.dumps({"error": "Bad request"}), "application/json")
            return
        try:
            payload = json.loads(self.rfile.read(length).decode("utf-8"))
        except Exception:
            self._send(400, json.dumps({"error": "Bad request"}), "application/json")
            return
        if not isinstance(payload, dict):
            self._send(400, json.dumps({"error": "Bad request"}), "application/json")
            return
        given = str(payload.get("code") or "")
        if not secrets.compare_digest(given, _token):
            self._send(401, json.dumps({"error": "Wrong code."}), "application/json")
            return
        text = str(payload.get("text") or "").strip()
        if not text:
            self._send(400, json.dumps({"error": "Say something."}), "application/json")
            return
        reply = submit(text)
        self._send(200, json.dumps({"reply": reply}), "application/json")


def start():
    global _token
    _token = _load_code()
    server = ThreadingHTTPServer(("0.0.0.0", _PORT), _Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    ip = _lan_ip()
    print(f"Phone: http://{ip}:{_PORT}  code: {_token}")
    return f"http://{ip}:{_PORT}", _token

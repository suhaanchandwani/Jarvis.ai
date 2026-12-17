"""Always-listening local voice assistant: wake word / hotkey / typed -> STT -> Ollama(tools) -> TTS."""
from collections import deque
from concurrent.futures import TimeoutError as FutureTimeout
from functools import partial
import os
import re
import signal
import sys
import threading
import time

import numpy as np

os.environ["MallocStackLogging"] = "0"
os.environ["PYTHONUNBUFFERED"] = "1"
os.environ.setdefault("OLLAMA_FLASH_ATTENTION", "1")


def _one_instance():
    """A second launch must exit. Two copies both grab the mic and fight over Music."""
    import fcntl
    folder = os.path.expanduser("~/Library/Application Support/Jarvis")
    os.makedirs(folder, exist_ok=True)
    fh = open(os.path.join(folder, "instance.lock"), "a+")
    try:
        fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        print("Jarvis is already running.")
        os._exit(0)
    fh.seek(0)
    fh.truncate()
    fh.write(str(os.getpid()))
    fh.flush()
    globals()["_instance_lock"] = fh


if __name__ == "__main__":
    _one_instance()

from jarvis import audio, config, eggs, images, intent, timer as timers, ui as ui_mod, vocab
from jarvis.brain import Brain
from jarvis import phone as phone_mod
from jarvis.stt import release_idle as release_idle_whisper, transcribe, transcribe_barge
from jarvis.tts import Speaker, clean_text
from jarvis.wakeword import WakeWordDetector

stop = threading.Event()


class _QuietStderr:
    """Hide harmless macOS malloc warnings from afplay/say child processes."""

    def __init__(self, stream):
        self._stream = stream

    def write(self, data):
        if data and "MallocStackLogging" in data:
            return len(data)
        return self._stream.write(data)

    def flush(self):
        return self._stream.flush()

    def __getattr__(self, name):
        return getattr(self._stream, name)


sys.stderr = _QuietStderr(sys.stderr)
try:
    sys.stdout.reconfigure(line_buffering=True)
except Exception:
    pass


def _die(signum=None, frame=None):
    # Never print or allocate here — a blocked stdout lock is why Ctrl+C appeared dead.
    os._exit(1)


def _call(fn, *args):
    """Run blocking work off the main thread so Ctrl+C can always kill us."""
    box = {}

    def worker():
        try:
            box["r"] = fn(*args)
        except Exception as e:
            box["e"] = e

    t = threading.Thread(target=worker, daemon=True)
    t.start()
    while t.is_alive():
        if stop.is_set():
            os._exit(1)
        t.join(0.12)
    if "e" in box:
        raise box["e"]
    return box.get("r")


class _AnyEvent:
    """Event-like: set when any of the underlying events is set."""

    def __init__(self, *events):
        self._events = events

    def is_set(self):
        return any(e.is_set() for e in self._events)


class Jarvis:
    def __init__(self):
        self.ui = ui_mod.make(stop)
        from jarvis import auto_reply
        auto_reply._notify = self.ui.emit if self.ui.enabled else None
        self.speaker = Speaker()
        self.ui.on_quit = lambda: self.speaker.announce("Jarvis terminated.")
        self.ui.cancel_hooks.append(self.speaker.interrupt)
        self.ui.start()
        self.wake = WakeWordDetector()
        self.wake_preroll = deque(maxlen=12)
        self.brain = Brain()
        self.mic = audio.Mic(stop)
        self.mic_starting = threading.Lock()
        self.abort = _AnyEvent(stop, self.ui.cancel)
        timers.attach(emit=self.ui.emit)
        eggs.attach(emit=self.ui.emit)
        from jarvis.desk import attach as desk_attach
        desk_attach(emit=self.ui.emit)
        images.attach(emit=self.ui.emit)

    # ---- one interaction ------------------------------------------------
    def think(self, text: str, *, transcribed=False) -> str:
        mic_reply = self.microphone_command(text)
        if mic_reply is not None:
            return mic_reply
        if not transcribed:
            text = vocab.correct(text or "")
        self.ui.state("thinking")
        try:
            combined = intent.screen_music_reply(text)
            if combined:
                return _call(self.handle_screen_music_reply, *combined)
            return _call(self.brain.respond, text)
        except Exception as e:
            return f"Sorry, I couldn't reach my brain. {e}"
        finally:
            self.ui.emit_focus()

    def emit_microphones(self, message=""):
        devices = list(dict.fromkeys(audio.input_devices().values()))
        self.ui.emit(type="microphones", devices=devices, preferred=self.mic.preferred,
                     active=self.mic.device_name if self.mic.active else "", message=message)

    def microphone_command(self, text):
        command = (text or "").strip().strip(" .?!")
        if re.fullmatch(r"(?:what|which) (?:mic|microphone)(?: (?:am i|are you|is jarvis) using| is active)?", command, re.I):
            return f"I'm using {self.mic.device_name}." if self.mic.active else "No microphone is active."
        if re.fullmatch(r"(?:list|show)(?: me)? (?:my |available )?(?:mics|microphones)", command, re.I):
            devices = list(dict.fromkeys(audio.input_devices().values()))
            return "Available microphones are " + ", ".join(devices) + "." if devices else "No microphones found."
        match = re.fullmatch(
            r"(?:please )?(?:switch (?:my |the )?(?:mic|microphone) to|switch to|select|use) (?:the )?(.+)",
            command, re.I,
        )
        if not match:
            return None
        target = match[1]
        default = re.fullmatch(r"(?:system )?default(?: (?:mic|microphone))?", target, re.I)
        explicit_mic = re.search(r"\b(?:mic|microphone)\b", command, re.I)
        if not explicit_mic:
            if self.mic_starting.locked() or not any(
                name.casefold() == target.casefold() for name in audio.input_devices().values()
            ):
                return None
        return self.select_microphone("" if default else target)

    def select_microphone(self, target):
        if not self.mic_starting.acquire(blocking=False):
            return "macOS is still opening the microphone. Typed commands are available."
        try:
            if target:
                devices = list(audio.input_devices().values())
                needle = target.casefold()
                matches = [name for name in devices if name.casefold() == needle]
                if not matches:
                    needle = re.sub(r"\s+(?:mic|microphone)$", "", needle)
                    matches = [name for name in devices if needle in name.casefold()]
                if len(matches) != 1:
                    return ("Several microphones match that name. Say 'list microphones' for the full names."
                            if matches else "I couldn't find that microphone. Say 'list microphones' to see your options.")
                target = matches[0]
            self.mic.select(target)
        except (OSError, RuntimeError) as exc:
            self.ui.set_mic_status("Microphone ready" if self.mic.active else "Microphone unavailable")
            return f"I couldn't switch microphones. {exc}."
        finally:
            self.mic_starting.release()
        self.wake_preroll.clear()
        self.ui.set_mic_status("Microphone ready")
        self.emit_microphones()
        return f"I'm using {self.mic.device_name}."

    def handle_screen_music_reply(self, music_command, body):
        screen = ""
        request = self.ui.request_screen() if self.ui.enabled else None
        try:
            music = intent.handle(music_command)
            if self.abort.is_set():
                return music
            message = intent.reply_to_unread(body)
            if request:
                try:
                    screen = request[1].result(timeout=6)
                except FutureTimeout:
                    pass
        finally:
            if request:
                self.ui.screen_requests.pop(request[0], None)
        if self.abort.is_set():
            return f"{music} {message}"
        if screen:
            self.brain.set_screen(screen)
            try:
                summary = self.brain._from_screen("Summarize the visible text in two short sentences.")
            except Exception:
                summary = "I captured the screen but couldn't summarize it."
        else:
            summary = "I couldn't read the screen. Option–Shift lets you select a window."
        return f"{music} {message} {summary}"

    def deliver(self, reply: str, source: str):
        reply = clean_text(reply) or "Ok."
        print(f"Jarvis: {reply}")
        self.ui.emit(type="reply", text=reply, final=True)
        if self.ui.cancel.is_set():
            self.ui.state("idle")
            self.ui.emit(type="done", source=source)
            return
        # Kokoro plays on its own stream, so the mic can stay open and hear "stop".
        heard = threading.Event()
        done = threading.Event()
        kokoro = self.speaker.backend.startswith("kokoro")
        briefing = reply.startswith("Daily briefing.")
        # Prevent the mic from treating the briefing's own audio as a stop command.
        # Leave the stream open so it does not need to reacquire its device afterward.
        barge = kokoro and not briefing and self.mic.stream is not None
        paused_mic = not kokoro and not briefing and self.mic.stream is not None
        if barge:
            threading.Thread(
                target=self._while_speaking, args=(heard, done), daemon=True,
            ).start()
        elif paused_mic:
            self.mic.pause()
        try:
            self.speaker.speak(
                reply, _AnyEvent(self.abort, heard),
                on_start=lambda: self.ui.state("speaking"),
            )
        finally:
            done.set()
            if heard.is_set():
                print("Stopped.")
            self.ui.state("idle")
            self.ui.emit(type="done", source=source)
            self.wake.reset()
            self.wake_preroll.clear()
            if paused_mic:
                self.mic.resume()
            else:
                self.mic.flush()
        return not heard.is_set() and not self.abort.is_set()

    def _while_speaking(self, heard, done):
        """Cut speech off when the user says stop. Ignores the speaker echo."""
        buf, loud, quiet = [], 0.0, 0.0
        floor = None
        chunk_s = config.CHUNK / config.SAMPLE_RATE
        while not done.is_set() and not heard.is_set() and not stop.is_set():
            data = self.mic.read_chunk(0.12)
            if data is None:
                continue
            rms = float(np.sqrt(np.mean(data.astype(np.float32) ** 2)))
            if floor is None:
                floor = max(rms, 80.0)
            if rms > max(config.SILENCE_RMS * 1.4, floor * 2.4):
                buf.append(data)
                loud += chunk_s
                quiet = 0.0
                if loud > 1.7:  # continuous echo, not a one-word command
                    buf, loud = [], 0.0
                    floor = max(floor, rms * 0.85)
            elif buf:
                quiet += chunk_s
                buf.append(data)
                if quiet >= 0.32 and loud >= 0.26:
                    clip = np.concatenate(buf)
                    buf, loud, quiet = [], 0.0, 0.0
                    try:
                        said = transcribe_barge(clip)
                    except Exception:
                        said = ""
                    if not done.is_set() and intent.is_stop(said):
                        print(f"You: {said}")
                        heard.set()
                        self.speaker.interrupt()
                        return
            else:
                floor = 0.9 * floor + 0.1 * min(rms, floor * 1.5)

    def from_audio(self, uttered, source: str):
        if not uttered.size and not self.abort.is_set():
            self.finish_failed_capture(source, "I didn't capture any speech. Try again.")
            return
        followup = False
        while uttered.size and not self.abort.is_set():
            self.ui.state("transcribing")
            try:
                text = _call(partial(transcribe, followup=followup), uttered)
            except Exception as exc:
                print(f"Transcription failed: {type(exc).__name__}", flush=True)
                self.finish_failed_capture(source, "I couldn't transcribe that. Try again.")
                return
            if self.abort.is_set():
                break
            print(f"You: {text}")
            if text:
                self.ui.emit(type="heard", text=text)
            if not text:
                if followup:
                    break
                self.ui.emit(type="user", text="")
                reply = "I'm here." if source == "voice" else "I didn't catch that. Go ahead."
            else:
                if followup and intent.ends_conversation(text):
                    if text.casefold().strip(" .!?") in {"thanks", "thank you"}:
                        self.deliver("Anytime.", source)
                    break
                self.ui.emit(type="user", text=text)
                reply = self.think(text, transcribed=True)
            dialling = reply.startswith("Requested a WhatsApp voice call to ")
            if reply.startswith("I played your alert to ") or " replied, “" in reply:
                reply += " Anything else?"
            if not self.deliver(reply, source) or dialling or intent.ends_conversation(text):
                return
            if self.mic.stream is None:
                return
            self.ui.emit(type="state", value="listening", followup=True)
            followup = True
            uttered = self.mic.record_utterance(
                on_level=self.ui.level, cancel=self.abort, followup=True,
            )
        self.ui.state("idle")
        self.ui.emit(type="done", source=source)

    def finish_failed_capture(self, source, message):
        if not self.abort.is_set():
            self.ui.emit(type="user", text="Voice input")
            self.ui.emit(type="reply", text=message, final=True)
        self.wake.reset()
        self.wake_preroll.clear()
        self.mic.flush()
        self.ui.state("idle")
        self.ui.emit(type="done", source=source)

    def on_wake(self):
        print("Wake word detected. Speak now...")
        self.ui.cancel.clear()
        self.ui.emit(type="show", focus=False)
        self.ui.state("listening")
        preroll = list(self.wake_preroll)
        self.wake_preroll.clear()
        uttered = self.mic.record_utterance(
            preroll=preroll, on_level=self.ui.level, cancel=self.ui.cancel,
        )
        self.from_audio(uttered, "voice")

    def on_ptt(self):
        print("Push-to-talk...")
        self.ui.cancel.clear()
        self.ui.state("listening")
        uttered = self.mic.record_while(self.ui.ptt_down, on_level=self.ui.level)
        self.from_audio(uttered, "ptt")

    def on_phone(self, text: str) -> str:
        """Answer a phone without speaking into the room."""
        print(f"You (phone): {text}")
        self.ui.cancel.clear()
        self.ui.emit(type="user", text=text)
        reply = clean_text(self.think(text)) or "Ok."
        print(f"Jarvis: {reply}")
        self.ui.emit(type="reply", text=reply, final=True)
        self.ui.state("idle")
        self.ui.emit(type="done", source="phone")
        return reply

    def on_typed(self, text: str):
        print(f"You (typed): {text}")
        self.ui.cancel.clear()
        self.ui.emit(type="user", text=text)
        self.deliver(self.think(text), "typed")

    def on_screen(self, text: str, error: str = ""):
        self.brain.set_screen(text)
        self.ui.cancel.clear()
        self.ui.emit(type="user", text="Looking at the screen")
        if not (text or "").strip():
            self.deliver(
                {
                    "no_text": "I captured the screen, but couldn't find readable text. Try zooming in.",
                    "picker_failed": "macOS couldn't open the screen picker. Check Jarvis's Screen Recording access and reopen Jarvis.",
                }.get(error, "I couldn't capture the screen. Try selecting the window again."),
                "typed",
            )
            return
        app = ""
        for line in text.splitlines()[:3]:
            if line.startswith("App: "):
                app = line[5:].strip()
                break
        if app:
            self.deliver(f"I can see {app}. What would you like to know?", "typed")
        else:
            self.deliver("I have the screen. What would you like to know?", "typed")

    # ---- loop -----------------------------------------------------------
    def run(self):
        hot = f"Option+Space to talk, Option+Shift to see the screen (ui port {self.ui.port})." if self.ui.enabled else ""
        print(f"Listening for 'hey jarvis'. {hot} Ctrl+C to quit...")
        next_mic_attempt = 0.0
        pending_ptt = False

        def start_microphone(allow_prompt=False, ptt=False, startup=False):
            nonlocal next_mic_attempt
            next_mic_attempt = time.monotonic() + 5
            if self.mic.active or not self.mic_starting.acquire(blocking=False):
                return

            self.ui.set_mic_status("Connecting microphone")

            def open_device():
                try:
                    self.mic.start(allow_prompt=allow_prompt)
                    print("Microphone stream started.", flush=True)
                    self.ui.set_mic_status("Microphone ready")
                except Exception as exc:
                    print(f"Microphone unavailable ({exc}). Typed commands still work.")
                    authorized = audio.microphone_authorization() == 3
                    self.ui.set_mic_status("Microphone unavailable" if authorized else "Microphone permission needed")
                    if ptt or (allow_prompt and not startup):
                        self.ui.emit(type="show", focus=True)
                        detail = (f"Microphone unavailable ({exc}). Check the input in System Settings → Sound."
                                  if authorized else "Allow Jarvis in System Settings → Privacy & Security → Microphone.")
                        self.ui.emit(type="reply", text=detail, final=True)
                finally:
                    self.mic_starting.release()
                    self.emit_microphones()

            threading.Thread(target=open_device, daemon=True).start()

        if os.path.isfile(os.path.expanduser("~/Library/Application Support/Jarvis/check-contacts-permission")):
            from jarvis.messages import contacts_automation_status
            print("Contacts automation:", contacts_automation_status(), flush=True)
        mic_permission = audio.microphone_authorization()
        if mic_permission in (0, 3):
            start_microphone(allow_prompt=mic_permission == 0, startup=True)
        else:
            self.ui.set_mic_status("Microphone permission needed")
        self.speaker.announce("Jarvis initialised.")
        self.mic.flush()
        try:
            phone_mod.start()
        except OSError as exc:
            print(f"Phone access unavailable ({exc}). Local commands still work.")
        from jarvis.auto_reply import poll as poll_auto_reply
        try:
            while not stop.is_set():
                release_idle_whisper()
                self.speaker.release_idle()
                have_mic = self.mic.active
                if pending_ptt and not self.ui.ptt_down.is_set():
                    pending_ptt = False
                if not have_mic and time.monotonic() >= next_mic_attempt:
                    next_mic_attempt = time.monotonic() + 5
                    if audio.microphone_authorization() == 3:
                        start_microphone()
                        have_mic = self.mic.active
                remote = phone_mod.poll()
                if remote is not None:
                    text, result = remote
                    try:
                        result.set_result(self.on_phone(text))
                    except Exception as exc:
                        result.set_result(f"I couldn't finish the phone command. {exc}")
                    continue
                cmd = self.ui.next_command(timeout=0 if have_mic else 0.25)
                if cmd is not None:
                    if cmd["type"] == "open_recap":
                        from jarvis.auto_reply import open_recap
                        self.ui.emit(type="catch_up", rows=[])
                        self.ui.emit(type="reply", text=open_recap(cmd["contact"]), final=True)
                    elif cmd["type"] == "mic_refresh":
                        self.emit_microphones()
                    elif cmd["type"] == "mic_select":
                        self.emit_microphones(self.select_microphone(cmd["device"]))
                    elif cmd["type"] == "ask":
                        self.on_typed(cmd["text"])
                    elif cmd["type"] == "screen":
                        self.on_screen(cmd.get("text") or "", cmd.get("error") or "")
                    elif cmd["type"] == "enable_mic":
                        start_microphone(allow_prompt=True)
                    elif cmd["type"] == "ptt":
                        if not self.ui.ptt_down.is_set():
                            self.ui.state("idle")
                        elif self.mic.active:
                            pending_ptt = False
                            self.on_ptt()
                        else:
                            pending_ptt = True
                            start_microphone(allow_prompt=True, ptt=True)
                            self.ui.state("idle")
                    continue
                if pending_ptt and self.mic.active:
                    pending_ptt = False
                    if self.ui.ptt_down.is_set():
                        self.on_ptt()
                        continue
                poll_auto_reply()
                if not have_mic:
                    continue
                chunk = self.mic.read_chunk(0.25)
                if chunk is None:
                    continue
                if getattr(self.ui, "mic_monitor", False):
                    rms = float(np.sqrt(np.mean(chunk.astype(np.float32) ** 2)))
                    self.ui.emit(type="mic_sample", device=self.mic.device_name, level=audio._level(rms))
                self.wake_preroll.append(chunk)
                if self.wake.detect(chunk):
                    self.on_wake()
        finally:
            self.ui.close()
            self.mic.close()
            print("Bye.")


def main():
    signal.signal(signal.SIGINT, _die)
    signal.signal(signal.SIGTERM, _die)
    if os.environ.get("JARVIS_KEYS_SOCK"):
        from jarvis.key_helper import _hide_dock
        _hide_dock()
    launcher = os.environ.get("JARVIS_LAUNCHER_PID")
    if launcher:
        def watch_launcher():
            while not stop.wait(1):
                if os.getppid() != int(launcher):
                    os._exit(0)

        threading.Thread(target=watch_launcher, daemon=True).start()
    print("Loading models...")
    Jarvis().run()


if __name__ == "__main__":
    main()

"""The conversation loop, headless. Talks to the outside via events only."""
from __future__ import annotations

import threading
import time
from collections.abc import Iterator
from typing import Callable

from core.backends import Backends, load_backends
import config
from actions.router import ActionRouter
from core.events import (ActionsChanged, Event, Failure, Listener, MemoryChanged,
                         Message, SessionChanged, Status, StatusChanged, WakeChanged,
                         ScreenChanged, WakeHeard)
from memory.commands import MemoryCommands
from memory.store import MemoryStore
from core.speech_pipeline import SpeechPipeline
from lookup.types import Intent, LookupFailed
from screen.types import ScreenFailed

LISTEN_WINDOW = 6.0   # seconds each listen waits for speech (stt.record_until_silence)
# empty listens before the session ends: 3 x 6 s = about 18 s of silence by default
MAX_IDLE_LISTENS = max(1, round(config.SILENCE_TIMEOUT / LISTEN_WINDOW))
OFFLINE_MSG = ("I'm in offline mode, so I can't look that up. "
               "Switch online mode on in the window if you want me to check.")
LOOKUP_TIMEOUT = 15.0
SCREEN_TIMEOUT = 90.0  # capture (incl. a one-time permission prompt) + OCR
SCREEN_OFF_MSG = ("Screen reading is off. Switch it on with the screen button "
                  "in the window if you want me to look.")
ANNOUNCE_WAIT = 120.0  # how long a timer announcement waits for a conversation to end
WAKE_COOLDOWN = 0.8   # seconds after a session before listening for the wake word again
EXIT_PHRASES = {"goodbye", "bye", "stop", "exit", "that's all"}


def is_exit(text: str) -> bool:
    return text.lower().strip(" .!?,") in EXIT_PHRASES


class Assistant:
    """Owns the worker threads. All public methods are safe from any thread."""

    def __init__(self, listener: Listener,
                 loader: Callable[[], Backends] | None = None,
                 memory: MemoryStore | None = None,
                 actions: ActionRouter | None = None) -> None:
        self._listener = listener
        self._actions = actions            # None = no voice actions
        self._actions_on = actions is not None
        if actions is not None:
            actions.set_on_action(lambda detail: self._emit(Message("system", f"ACTION: {detail}")))
        self.memory = memory               # None = no long-term memory
        self._loader = loader or (lambda: load_backends(self.memory))
        self._memory_cmds = MemoryCommands(memory) if memory is not None else None
        if memory is not None:
            memory.on_change(lambda count: self._emit(MemoryChanged(count)))
        self._backends: Backends | None = None
        self._load_lock = threading.Lock()
        self._state_lock = threading.Lock()
        self._stop = threading.Event()
        self._running = False
        self._online = False   # always starts offline
        self._screen_on = False  # screen reading is opt-in: starts off
        self._status = Status.IDLE
        self._wake = False
        self._wake_threshold: float | None = None
        self._wake_thread: threading.Thread | None = None
        self._closing = False

    # ---- public API -----------------------------------------------------
    @property
    def active(self) -> bool:
        return self._running

    def preload(self) -> None:
        """Load models in the background so the first conversation is fast."""
        threading.Thread(target=self._preload, name="bati-load",
                         daemon=True).start()

    def start(self) -> None:
        with self._state_lock:
            if self._running:
                return
            self._running = True
            self._stop.clear()
        self._emit(SessionChanged(True))
        threading.Thread(target=self._run, name="bati-voice",
                         daemon=True).start()

    def stop(self) -> None:
        """End the current conversation as soon as possible."""
        self._stop.set()

    @property
    def online(self) -> bool:
        return self._online

    def set_online(self, online: bool) -> None:
        self._online = online
        self._emit(Message("system", "ONLINE: web lookups enabled." if online
                           else "OFFLINE: nothing leaves this machine."))

    @property
    def wake_enabled(self) -> bool:
        return self._wake

    def set_wake(self, enabled: bool) -> None:
        """Listen for the wake word while no conversation is running."""
        with self._state_lock:
            if enabled == self._wake:
                return
            self._wake = enabled
            start = enabled and (self._wake_thread is None
                                 or not self._wake_thread.is_alive())
            if start:
                self._wake_thread = threading.Thread(
                    target=self._wake_loop, name="bati-wake", daemon=True)
        self._emit(WakeChanged(enabled))
        if start:
            self._wake_thread.start()

    @property
    def actions_enabled(self) -> bool:
        return self._actions_on

    def set_actions(self, enabled: bool) -> None:
        if self._actions is None or enabled == self._actions_on:
            return
        self._actions_on = enabled
        self._actions.reset()
        self._emit(ActionsChanged(enabled))

    @property
    def screen_enabled(self) -> bool:
        return self._screen_on

    def set_screen(self, enabled: bool) -> None:
        """Allow (or forbid) looking at the screen when the user asks. Only the
        UI calls this; no spoken sentence can switch it on."""
        if enabled == self._screen_on:
            return
        self._screen_on = enabled
        self._emit(ScreenChanged(enabled))

    def announce(self, text: str) -> None:
        """Say something unprompted (a timer fired). Safe from any thread."""
        threading.Thread(target=self._announce, args=(text,), name="bati-announce",
                         daemon=True).start()

    def set_wake_threshold(self, value: float) -> None:
        """Wake word sensitivity (0..1 score needed); applies immediately."""
        self._wake_threshold = min(0.95, max(0.05, float(value)))
        if self._backends is not None:
            self._backends.set_wake_threshold(self._wake_threshold)

    def toggle(self) -> None:
        self.stop() if self._running else self.start()

    def shutdown(self) -> None:
        self._closing = True
        self.stop()
        if self._backends:
            self._backends.close()  # e.g. stop echo cancellation

    # ---- internals ------------------------------------------------------
    def _emit(self, event: Event) -> None:
        self._listener(event)

    def _set_status(self, status: Status) -> None:
        with self._state_lock:
            if status == self._status:
                return
            self._status = status
        self._emit(StatusChanged(status))

    def _should_stop(self) -> bool:
        return self._stop.is_set()

    def _ensure_loaded(self) -> Backends:
        with self._load_lock:
            if self._backends is None:
                self._set_status(Status.LOADING)
                self._backends = self._loader()
                if self._backends.info:
                    self._emit(Message("system", self._backends.info))
            return self._backends

    def _preload(self) -> None:
        try:
            self._ensure_loaded()
        except Exception as exc:  # noqa: BLE001 - surface any load failure
            self._emit(Failure(f"Could not load voice models: {exc}"))
        with self._state_lock:
            idle = not self._running
        if idle:
            self._set_status(Status.IDLE)

    def _announce(self, text: str) -> None:
        try:
            b = self._ensure_loaded()
            deadline = time.monotonic() + ANNOUNCE_WAIT
            while True:                       # wait our turn: never talk over a conversation
                with self._state_lock:
                    if not self._running:
                        self._running = True
                        self._stop.clear()
                        break
                if self._closing or time.monotonic() > deadline:
                    self._emit(Message("bati", text))   # at least show it
                    return
                time.sleep(0.2)
            try:
                b.acknowledge()
                SpeechPipeline(
                    b, should_stop=self._should_stop, on_status=self._set_status,
                    on_sentence=lambda t, first, secs: self._emit(
                        Message("bati", t, append=not first, seconds=secs)),
                ).run(iter([text]))
            finally:
                with self._state_lock:
                    self._running = False
                self._set_status(Status.IDLE)
        except Exception as exc:  # noqa: BLE001
            self._emit(Failure(f"Could not announce: {exc}"))

    # ---- wake word ------------------------------------------------------
    def _wake_idle(self) -> bool:
        """True when the detector should let go of the microphone."""
        return not self._wake or self._running or self._closing

    def _wake_loop(self) -> None:
        try:
            b = self._ensure_loaded()
            if b.wait_for_wake is None:
                self._emit(Message("system", "Wake word is not available."))
                self._wake_ended()
                return
            if self._wake_threshold is not None:
                b.set_wake_threshold(self._wake_threshold)
            self._emit(WakeChanged(True, b.wake_phrase))
            while self._wake and not self._closing:
                if self._running:                  # a conversation owns the mic
                    time.sleep(0.1)
                    continue
                if b.wait_for_wake(self._wake_idle):
                    self._emit(WakeHeard())
                    self._emit(Message("system", f"WAKE: heard “{b.wake_phrase}”."))
                    try:
                        b.acknowledge()            # chime or "Yes?"; never fatal
                    except Exception:  # noqa: BLE001
                        pass
                    self.start()
                    while self._running and not self._closing:
                        time.sleep(0.1)
                    time.sleep(WAKE_COOLDOWN)
        except Exception as exc:  # noqa: BLE001
            self._emit(Failure(f"Wake word stopped: {exc}"))
            self._wake_ended()

    def _wake_ended(self) -> None:
        """The wake listener is finished. Clear the flag AND the thread together, so turning
        wake back on straight away starts a new listener instead of trusting a dying one."""
        with self._state_lock:
            self._wake = False
            self._wake_thread = None
        self._emit(WakeChanged(False))

    def _run(self) -> None:
        try:
            backends = self._ensure_loaded()
            self._conversation(backends)
        except Exception as exc:  # noqa: BLE001
            self._emit(Failure(str(exc)))
        finally:
            if self._memory_cmds:
                self._memory_cmds.reset()      # a pending "forget all?" never outlives a session
            if self._actions:
                self._actions.reset()          # nor a pending "lock the screen?"
            with self._state_lock:
                self._running = False
            self._set_status(Status.IDLE)
            self._emit(SessionChanged(False))

    def _conversation(self, b: Backends) -> None:
        idle = 0
        pending: str | None = None  # words the user said while interrupting
        while idle < MAX_IDLE_LISTENS and not self._should_stop():
            if pending is None:
                self._set_status(Status.LISTENING)
                text = b.listen(self._should_stop)
            else:
                text, pending = pending, None
            if self._should_stop():
                return
            if not text:
                idle += 1
                continue
            idle = 0
            self._emit(Message("user", text))
            if is_exit(text):
                self._speak(b, iter(["Goodbye."]), barge_in=False)
                return
            pending = self._answer(b, text)
        if not self._should_stop():
            self._emit(Message("system", "Session ended: no speech heard."))

    def _answer(self, b: Backends, text: str) -> str | None:
        """Speak the reply. Returns what the user said if they interrupted."""
        if self._memory_cmds is not None:
            spoken = self._memory_cmds.handle(text)    # only ever the user's own words
            if spoken is not None:
                self._say_and_remember(b, text, spoken)
                return None
        if self._actions is not None and self._actions_on:
            if (set_say := getattr(self._actions, "set_say", None)) is not None:
                set_say(lambda line: self._speak(b, iter([line]), barge_in=False, record=False))
            spoken = self._actions.handle(text)        # only ever the user's own words
            if spoken is not None:
                self._say_and_remember(b, text, spoken)
                return None
        if b.wants_screen(text):                       # only ever the user's own words
            return self._screen_answer(b, text)
        intent = b.classify(text)
        if intent is None or b.run_lookup is None:
            return self._speak(b, b.reply(text, None), barge_in=True)
        if intent.needs_network and not self._online:
            self._say_and_remember(b, text, OFFLINE_MSG)   # never touches the net
            return None
        return self._lookup_answer(b, text, intent)

    def _screen_answer(self, b: Backends, text: str) -> str | None:
        """Look at the screen because the user asked, then answer from its text."""
        if not self._screen_on:
            self._say_and_remember(b, text, SCREEN_OFF_MSG)     # nothing is captured
            return None
        if b.read_screen is None or b.reply_screen is None:
            self._say_and_remember(b, text, "Screen reading isn't available.")
            return None
        box: dict[str, str] = {}

        def work() -> None:
            try:
                box["text"] = b.read_screen()
            except ScreenFailed as exc:
                box["error"] = str(exc)
            except Exception:  # noqa: BLE001
                box["error"] = "Something went wrong while reading the screen."

        self._emit(Message("system", "SCREEN: looking…"))
        worker = threading.Thread(target=work, name="bati-screen", daemon=True)
        worker.start()
        self._speak(b, iter(["Let me look."]), barge_in=False, record=False)
        if not self._await(worker, SCREEN_TIMEOUT):
            box.setdefault("error", "Reading the screen is taking too long, so I'll skip it.")
        if self._should_stop():
            return None
        if "error" in box:
            self._say_and_remember(b, text, box["error"])
            return None
        words = sum(1 for w in box["text"].split() if w != "|")
        self._emit(Message("system", f"SCREEN: read {words} words."))
        return self._speak(b, b.reply_screen(text, box["text"]), barge_in=True)

    def _await(self, worker: threading.Thread, timeout: float) -> bool:
        """Wait for a helper thread; False if it timed out. Returns early on stop."""
        deadline = time.monotonic() + timeout
        while worker.is_alive() and not self._should_stop():
            if time.monotonic() > deadline:
                return False
            worker.join(0.1)
        return True

    def _say_and_remember(self, b: Backends, text: str, spoken: str) -> None:
        self._speak(b, iter([spoken]), barge_in=False, record=False)
        b.record_exchange(text, spoken)

    def _lookup_answer(self, b: Backends, text: str, intent: Intent) -> str | None:
        box: dict[str, object] = {}

        def work() -> None:
            try:
                box["result"] = b.run_lookup(intent)
            except LookupFailed as exc:
                box["error"] = str(exc)
            except Exception:  # noqa: BLE001
                box["error"] = "Something went wrong while checking."

        worker = threading.Thread(target=work, name="bati-lookup", daemon=True)
        worker.start()
        if intent.needs_network:   # filler speech while the search runs
            self._speak(b, iter(["Let me check."]), barge_in=False, record=False)
        deadline = time.monotonic() + LOOKUP_TIMEOUT
        while worker.is_alive() and not self._should_stop():
            if time.monotonic() > deadline:
                box["error"] = "That's taking too long, so I'll skip it."
                break
            worker.join(0.1)
        if self._should_stop():
            return None
        if "error" in box:
            self._say_and_remember(b, text, str(box["error"]))
            return None
        result = box["result"]
        if result.spoken:                      # clock / weather: our own words
            self._say_and_remember(b, text, result.spoken)
            return None
        return self._speak(b, b.reply(text, result.context), barge_in=True)

    def _speak(self, b: Backends, sentences: Iterator[str],
               barge_in: bool, record: bool = True) -> str | None:
        monitor = None

        def on_status(status: Status) -> None:
            # Listen for an interruption only once Bati is actually talking.
            # Armed earlier, room noise during a long search/LLM wait would
            # silently cancel the answer that was still being prepared.
            nonlocal monitor
            if (status == Status.SPEAKING and monitor is None
                    and barge_in and b.start_barge_in):
                monitor = b.start_barge_in()
            self._set_status(status)

        def stop() -> bool:
            return self._should_stop() or bool(monitor and monitor.triggered())

        pipeline = SpeechPipeline(
            b, should_stop=stop, on_status=on_status,
            on_sentence=lambda t, first, secs: self._emit(
                Message("bati", t, append=not first, seconds=secs)))
        try:
            pipeline.run(sentences)
        finally:
            if record:
                b.record_reply(pipeline.spoken_text)  # only what was heard

        interrupted = bool(monitor and monitor.triggered())
        if pipeline.cut_off:
            self._emit(Message("bati", (pipeline.spoken_text + " …").strip(),
                               replace=True))
        try:
            if interrupted and not self._should_stop():
                self._set_status(Status.LISTENING)
                audio = monitor.finish(self._should_stop)
                if self._should_stop():
                    return None
                # Noise that transcribes to nothing is not "the user said
                # nothing": return None so it can't count toward ending the session.
                return b.transcribe(audio).strip() or None
            return None
        finally:
            if monitor:
                monitor.close()

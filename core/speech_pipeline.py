"""Overlaps the LLM, speech synthesis and playback, and tracks what was heard.

    LLM thread --sentences--> synth thread --audio--> playback (caller thread)

While sentence N plays, N+1 is being synthesized and N+2 generated. Queues
are small and bounded so slow stages don't steal CPU from playback.

`spoken_text` afterwards holds only what the user actually heard: complete
sentences plus, for a sentence cut off mid-way, its first words.
"""
from __future__ import annotations

import queue
import threading
from collections.abc import Callable, Iterator

from core.backends import Backends, StopCheck
from core.events import Status

_DONE = object()
_CANCELLED = object()
_POLL = 0.05  # seconds between stop checks while waiting on a queue
_FULL = 0.97  # played at least this much of a sentence = it was said in full


def spoken_prefix(text: str, fraction: float) -> str:
    """First words of text covering about `fraction` of it (rounded down)."""
    words = text.split()
    return " ".join(words[:int(len(words) * fraction)])


class SpeechPipeline:
    def __init__(
        self,
        backends: Backends,
        should_stop: StopCheck,
        on_status: Callable[[Status], None],
        on_sentence: Callable[[str, bool, float], None],  # (text, is_first, seconds)
    ) -> None:
        self._b = backends
        self._should_stop = should_stop
        self._on_status = on_status
        self._on_sentence = on_sentence
        self._spoken: list[str] = []
        self.cut_off = False   # True if a sentence was interrupted mid-way

    @property
    def spoken_text(self) -> str:
        return " ".join(self._spoken)

    def run(self, sentences: Iterator[str]) -> None:
        """Speak every sentence; returns when done, stopped, or on error."""
        cancel = threading.Event()
        text_q: queue.Queue = queue.Queue(maxsize=4)
        audio_q: queue.Queue = queue.Queue(maxsize=2)
        errors: list[BaseException] = []

        def guarded(fn: Callable[[], None]) -> Callable[[], None]:
            def wrapper() -> None:
                try:
                    fn()
                except BaseException as exc:  # noqa: BLE001
                    errors.append(exc)
                    cancel.set()
            return wrapper

        workers = [
            threading.Thread(target=guarded(lambda: self._generate(
                sentences, text_q, cancel)), name="bati-llm", daemon=True),
            threading.Thread(target=guarded(lambda: self._synthesize(
                text_q, audio_q, cancel)), name="bati-synth", daemon=True),
        ]
        for w in workers:
            w.start()

        speaker = self._b.open_speaker()
        try:
            self._play_loop(speaker, audio_q, cancel)
        finally:
            cancel.set()
            speaker.close(abort=self._should_stop())
            for w in workers:  # lets the LLM stream close
                w.join(timeout=3)
        if errors and not self._should_stop():
            raise errors[0]

    # ---- stages ---------------------------------------------------------
    def _generate(self, sentences: Iterator[str], out: queue.Queue,
                  cancel: threading.Event) -> None:
        try:
            for sentence in sentences:
                if not _put(out, sentence, cancel):
                    break
            else:
                _put(out, _DONE, cancel)
        finally:
            close = getattr(sentences, "close", None)
            if close:
                close()  # must run on this thread: it owns the generator

    def _synthesize(self, src: queue.Queue, out: queue.Queue,
                    cancel: threading.Event) -> None:
        while True:
            item = _get(src, cancel)
            if item is _CANCELLED:
                return
            if item is _DONE:
                _put(out, _DONE, cancel)
                return
            audio = self._b.synthesize(item)
            if not _put(out, (item, audio), cancel):
                return

    def _play_loop(self, speaker, audio_q: queue.Queue,
                   cancel: threading.Event) -> None:
        first = True
        self._on_status(Status.THINKING)
        while True:
            item = _get(audio_q, cancel, self._should_stop)
            if item is _CANCELLED or item is _DONE:
                return
            text, audio = item
            seconds = (len(audio.samples) / audio.sample_rate) if audio else 0.0
            self._on_sentence(text, first, seconds)
            first = False
            if audio is None:
                self._spoken.append(text)
                continue
            self._on_status(Status.SPEAKING)
            heard = speaker.play(audio, self._should_stop)
            fraction = heard / max(1, len(audio.samples))
            if fraction >= _FULL:
                self._spoken.append(text)
            else:
                self.cut_off = True
                part = spoken_prefix(text, fraction)
                if part:
                    self._spoken.append(part)
                return
            if self._should_stop():
                return
            self._on_status(Status.THINKING)


def _put(q: queue.Queue, item: object, cancel: threading.Event) -> bool:
    """Put, giving up if cancelled. Returns False when cancelled."""
    while not cancel.is_set():
        try:
            q.put(item, timeout=_POLL)
            return True
        except queue.Full:
            continue
    return False


def _get(q: queue.Queue, cancel: threading.Event,
         should_stop: StopCheck | None = None) -> object:
    while True:
        try:
            return q.get(timeout=_POLL)
        except queue.Empty:
            if cancel.is_set() or (should_stop and should_stop()):
                return _CANCELLED

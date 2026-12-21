"""The voice pipeline pieces the assistant needs, behind one small interface.

The real implementation imports stt/tts/brain lazily (they load big models),
so a front-end can show a "warming up" state while this runs in a worker.
Tests substitute a fake Backends.
"""
from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any, Callable, Protocol

from lookup.types import Intent, LookupResult

StopCheck = Callable[[], bool]


@dataclass(frozen=True)
class Audio:
    samples: Any        # int16 numpy array (opaque to the core)
    sample_rate: int


class Speaker(Protocol):
    def play(self, audio: Audio, should_stop: StopCheck) -> int:
        """Blocking, stoppable. Returns how many samples were actually heard."""

    def close(self, abort: bool = False) -> None: ...


class BargeInSession(Protocol):
    def triggered(self) -> bool: ...
    def finish(self, should_stop: StopCheck) -> Any:
        """After a trigger: wait for the user to finish; return their audio."""
    def close(self) -> None: ...


@dataclass(frozen=True)
class Backends:
    listen: Callable[[StopCheck], str]            # record + transcribe
    reply: Callable[[str, str | None], Iterator[str]]  # LLM; optional web context
    record_reply: Callable[[str], None]           # remember what was SPOKEN
    record_exchange: Callable[[str, str], None]   # remember a non-LLM turn
    synthesize: Callable[[str], Audio | None]     # text -> audio (CPU, no sound)
    open_speaker: Callable[[], Speaker]
    transcribe: Callable[[Any], str]              # audio -> text
    start_barge_in: Callable[[], BargeInSession] | None = None
    classify: Callable[[str], Intent | None] = lambda text: None
    run_lookup: Callable[[Intent], LookupResult] | None = None
    # Screen awareness: does this sentence ask to look at the screen, take and
    # read one screenshot (raises ScreenFailed with a speakable message), and
    # answer a question from that text.
    wants_screen: Callable[[str], bool] = lambda text: False
    read_screen: Callable[[], str] | None = None
    reply_screen: Callable[[str, str], Iterator[str]] | None = None
    wait_for_wake: Callable[[StopCheck], bool] | None = None  # blocks; True = heard
    wake_phrase: str = ""                         # what the user says, for display
    acknowledge: Callable[[], None] = lambda: None  # beep / "Yes?" after the wake word
    set_wake_threshold: Callable[[float], None] = lambda value: None
    close: Callable[[], None] = lambda: None
    info: str = ""                                # shown once after loading


def load_backends(memory: Any = None) -> Backends:
    import config
    from echo_cancel import EchoCanceller

    canceller = EchoCanceller()
    aec_note = "Echo cancellation off."
    if config.ECHO_CANCEL:
        active, reason = canceller.start()
        aec_note = f"Echo cancellation on ({reason})." if active else (
            f"Echo cancellation unavailable: {reason}.")
    from audio_route import route
    echo_cancelled = route.echo_cancelled

    import stt
    import tts
    from barge_in import BargeInMonitor
    from brain import Brain
    from lookup.intent import classify
    from lookup.service import run as run_lookup

    brain = Brain(facts=memory.texts if memory is not None else None)

    wants_screen, read_screen, reply_screen, screen_note = (lambda text: False), None, None, ""
    if config.SCREEN:
        try:
            from screen.intent import wants_screen
            from screen.service import ScreenReader
            wants_screen, read_screen = wants_screen, ScreenReader().read
            reply_screen = brain.reply_about_screen
        except Exception as exc:  # noqa: BLE001 - the rest of Bati still works
            screen_note = f" Screen reading unavailable: {exc}."

    class _Speaker:
        def __init__(self) -> None:
            self._s = tts.Speaker()

        def play(self, audio: Audio, should_stop: StopCheck) -> int:
            return self._s.play(audio.samples, audio.sample_rate, should_stop)

        def close(self, abort: bool = False) -> None:
            self._s.close(abort)

    def synthesize(text: str) -> Audio | None:
        result = tts.synthesize(text)
        return Audio(*result) if result else None

    barge_in_on = config.BARGE_IN == "on" or (
        config.BARGE_IN == "auto" and echo_cancelled)
    note = aec_note + (" You can interrupt me." if barge_in_on
                       else " Interrupting is off (use headphones + BATI_BARGE_IN=on).")

    wait_for_wake, wake_phrase, wake_note = None, "", ""
    set_wake_threshold: Callable[[float], None] = lambda value: None
    try:
        from wake import WakeDetector
        detector = WakeDetector(config.WAKE_WORD, config.WAKE_THRESHOLD, config.WAKE_MODEL)
        wait_for_wake, wake_phrase = detector.wait, detector.phrase
        set_wake_threshold = detector.set_threshold
    except Exception as exc:  # noqa: BLE001 - the rest of Bati still works
        wake_note = f" Wake word unavailable: {exc}."
    acknowledge = lambda: None  # noqa: E731
    if config.WAKE_REPLY == "yes":
        acknowledge = lambda: tts.speak("Yes?")  # noqa: E731
    elif config.WAKE_REPLY != "none" and config.WAKE_CHIME:
        import chime
        acknowledge = chime.play

    return Backends(
        listen=lambda should_stop: stt.transcribe(
            stt.record_until_silence(should_stop=should_stop)),
        reply=brain.reply,
        record_reply=brain.record_reply,
        record_exchange=brain.record_exchange,
        synthesize=synthesize,
        open_speaker=_Speaker,
        transcribe=stt.transcribe,
        start_barge_in=(lambda: BargeInMonitor().start()) if barge_in_on else None,
        classify=classify,
        run_lookup=run_lookup,
        wants_screen=wants_screen,
        read_screen=read_screen,
        reply_screen=reply_screen,
        wait_for_wake=wait_for_wake,
        wake_phrase=wake_phrase,
        acknowledge=acknowledge,
        set_wake_threshold=set_wake_threshold,
        close=canceller.stop,
        info=note + wake_note + screen_note,
    )

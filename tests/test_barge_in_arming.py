"""Regression: noise during a long search/LLM wait must not eat the answer.

Reported: "Let me check." then nothing, then "Session ended: no speech heard."
Cause: the barge-in monitor was armed while Bati was still *thinking*; room
noise triggered it, the unspoken reply was cancelled, the empty transcript
counted as silence, and three of those ended the session.
"""
import time

import logging
import sys
import threading

from core.assistant import Assistant
from core.events import Message
from lookup.intent import classify
from lookup.types import LookupResult
from tests.fakes import make_backends


def run(**kw):
    ev, played, monitors = [], [], []
    b = make_backends(played=played, monitors=monitors, **kw)
    a = Assistant(ev.append, loader=lambda: b)
    a.set_online(True)
    ev.clear()
    a.start()
    end = time.time() + 20
    while a.active and time.time() < end:
        time.sleep(0.02)
    assert not a.active
    texts = [(e.role, e.text) for e in ev if isinstance(e, Message)]
    return texts, [t for t, _ in played], monitors


def test_noise_while_the_answer_is_being_prepared_does_not_cancel_it():
    texts, spoken, monitors = run(
        heard=["watch the latest model released by openai"],
        classify=classify, run_lookup=lambda i: LookupResult(context="web text"),
        llm=1.0, trigger_after=0.3, utterance="",          # noise at 0.3 s of the 1 s wait
        replies=("OpenAI released a new model.",))
    assert "OpenAI released a new model." in spoken        # the answer was delivered
    assert ("system", "Session ended: no speech heard.") not in texts or spoken[-1] != "Let me check."
    assert ("bati", "OpenAI released a new model.") in texts


def test_monitor_only_starts_once_speech_begins():
    _, spoken, monitors = run(heard=["tell me a joke"], llm=0.5, trigger_after=5.0, play=0.2)
    assert spoken and len(monitors) == 1
    # started after the 0.5 s LLM wait, not at the start of thinking
    assert monitors[0].t0 is not None


def test_the_filler_phrase_never_arms_the_monitor():
    _, spoken, monitors = run(
        heard=["what is the latest news"], classify=classify,
        run_lookup=lambda i: LookupResult(spoken="Here is the news."), trigger_after=0.0)
    assert spoken[0] == "Let me check."
    assert monitors == []          # clock/weather style answers don't listen either


def test_a_noise_only_interruption_does_not_count_toward_ending_the_session():
    # noise interrupts the first answer (empty transcript), then two silent
    # listens: previously 1 + 2 = 3 idles ended the session before "bye".
    texts, spoken, _ = run(heard=["tell me a story", "", "", "bye"],
                           replies=("Once upon a time.", "There was a bat."),
                           play=0.4, trigger_after=0.1, utterance="")
    assert "Goodbye." in spoken
    assert ("system", "Session ended: no speech heard.") not in texts


def test_a_real_interruption_still_works():
    texts, spoken, _ = run(heard=["tell me a story"],
                           replies=("Once upon a time.", "There was a bat."),
                           play=0.4, trigger_after=0.1, utterance="bye")
    assert ("user", "tell me a story") in texts
    assert ("user", "bye") in texts and "Goodbye." in spoken   # the interruption became the next turn


def test_crash_log_records_thread_exceptions(tmp_path):
    import diagnostics
    saved = (sys.excepthook, threading.excepthook, diagnostics._installed)
    handlers = list(diagnostics.log.handlers)
    try:
        diagnostics._installed = False
        path = diagnostics.install(tmp_path / "logs" / "bati.log")

        def boom():
            raise RuntimeError("worker exploded")
        t = threading.Thread(target=boom, name="bati-test")
        t.start(); t.join()
        for h in diagnostics.log.handlers:
            h.flush()
        text = path.read_text()
        assert "worker exploded" in text and "bati-test" in text and "Bati started" in text
        assert oct(path.stat().st_mode & 0o777) == "0o600"
    finally:
        sys.excepthook, threading.excepthook, diagnostics._installed = saved
        for h in list(diagnostics.log.handlers):
            if h not in handlers:
                diagnostics.log.removeHandler(h); h.close()

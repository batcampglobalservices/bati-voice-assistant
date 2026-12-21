import time

from core.assistant import Assistant
from core.events import (Failure, Message, SessionChanged, Status,
                         StatusChanged)
from tests.fakes import make_backends


def make(**kw):
    events = []
    return Assistant(events.append, loader=lambda: make_backends(**kw)), events


def wait_idle(a, timeout=8):
    end = time.time() + timeout
    while a.active and time.time() < end:
        time.sleep(0.01)
    assert not a.active, "assistant did not finish"


def msgs(ev):
    return [(e.role, e.text, e.append, e.replace)
            for e in ev if isinstance(e, Message)]


def test_full_turn_then_goodbye():
    recorded = []
    a, ev = make(heard=["hello there", "goodbye"], recorded=recorded)
    a.start(); wait_idle(a)
    assert msgs(ev) == [
        ("user", "hello there", False, False),
        ("bati", "Sure thing.", False, False),
        ("bati", "Anything else?", True, False),
        ("user", "goodbye", False, False),
        ("bati", "Goodbye.", False, False),
    ]
    assert recorded[0] == "Sure thing. Anything else?"   # full reply was heard
    statuses = [e.status for e in ev if isinstance(e, StatusChanged)]
    assert {Status.LISTENING, Status.THINKING, Status.SPEAKING} <= set(statuses)
    assert statuses[-1] == Status.IDLE
    assert [e.active for e in ev if isinstance(e, SessionChanged)] == [True, False]


def test_silence_ends_session():
    a, ev = make(heard=[])
    a.start(); wait_idle(a)
    assert any(r == "system" for r, *_ in msgs(ev))


def test_stop_midspeech_records_only_heard():
    recorded = []
    a, ev = make(heard=["tell me a story"], play=0.5, recorded=recorded)
    a.start(); time.sleep(0.25)
    a.stop(); wait_idle(a)
    assert "Anything else?" not in recorded[0]
    assert not any(r == "system" for r, *_ in msgs(ev))


def test_barge_in_cuts_reply_and_answers_the_interruption():
    recorded, monitors = [], []
    a, ev = make(heard=["tell me about cats"], replies=[
        "Cats are small furry animals that people keep as pets at home.",
        "They sleep a lot."], play=1.0, trigger_after=0.4,
        recorded=recorded, monitors=monitors)
    a.start(); time.sleep(3.5)
    a.stop(); wait_idle(a)
    m = msgs(ev)
    # the Bati bubble was cut down to what was heard, marked with an ellipsis
    replaced = [x for x in m if x[3]]
    assert replaced and replaced[0][1].endswith("…")
    assert "They sleep a lot." not in replaced[0][1]
    # history keeps only the heard part, no ellipsis
    assert recorded[0] and "…" not in recorded[0]
    assert "They sleep a lot." not in recorded[0]
    # the interruption became the next user turn without a new listen()
    assert ("user", "actually, stop", False, False) in m
    assert all(mon.closed for mon in monitors)


def test_start_twice_runs_one_session():
    a, ev = make(heard=["hi", "bye"])
    a.start(); a.start(); wait_idle(a)
    assert [e.active for e in ev if isinstance(e, SessionChanged)] == [True, False]


def test_loader_failure_is_reported():
    ev = []
    def boom(): raise RuntimeError("no model")
    a = Assistant(ev.append, loader=boom)
    a.start(); wait_idle(a)
    assert any(isinstance(e, Failure) and "no model" in e.message for e in ev)


def test_preload_reports_loading_then_idle():
    a, ev = make()
    a.preload(); time.sleep(0.3)
    assert [e.status for e in ev if isinstance(e, StatusChanged)] == [
        Status.LOADING, Status.IDLE]

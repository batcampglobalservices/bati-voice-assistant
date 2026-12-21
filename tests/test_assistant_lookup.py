"""Online/offline gating, 'let me check', and keeping web text out of history."""
import time

from core.assistant import OFFLINE_MSG, Assistant
from core.events import Message
from lookup.intent import classify
from lookup.types import LookupFailed, LookupResult
from tests.fakes import make_backends


def wait_idle(a, timeout=8):
    end = time.time() + timeout
    while a.active and time.time() < end:
        time.sleep(0.01)
    assert not a.active


def setup(heard, lookup, online, **kw):
    calls, ex, ctx, ev, played = [], [], [], [], []

    def run_lookup(intent):
        calls.append(intent)
        return lookup(intent)

    b = make_backends(heard=heard + ["bye"], classify=classify, run_lookup=run_lookup,
                      exchanges=ex, contexts=ctx, played=played, **kw)
    a = Assistant(ev.append, loader=lambda: b)
    if online:
        a.set_online(True)
    ev.clear()
    return a, calls, ex, ctx, ev, played


def said(played):
    return [t for t, _ in played]


def test_default_is_offline():
    a = Assistant(lambda e: None, loader=lambda: None)
    assert a.online is False


def test_offline_never_runs_a_network_lookup():
    a, calls, ex, ctx, ev, played = setup(
        ["what's the weather in Paris"], lambda i: LookupResult(spoken="x"), online=False)
    a.start(); wait_idle(a)
    assert calls == []                                  # no lookup at all
    assert OFFLINE_MSG in said(played)
    assert ex[0] == ("what's the weather in Paris", OFFLINE_MSG)
    assert "Let me check." not in said(played)


def test_offline_web_search_is_blocked_too():
    a, calls, _, _, _, played = setup(["search for cats"], lambda i: None, online=False)
    a.start(); wait_idle(a)
    assert calls == [] and OFFLINE_MSG in said(played)


def test_clock_works_offline_without_filler():
    a, calls, ex, _, _, played = setup(
        ["what time is it"], lambda i: LookupResult(spoken="It's 3:42 PM."), online=False)
    a.start(); wait_idle(a)
    assert len(calls) == 1 and calls[0].kind == "time"
    assert "It's 3:42 PM." in said(played) and "Let me check." not in said(played)


def test_online_weather_says_let_me_check_then_answers():
    a, calls, ex, _, ev, played = setup(
        ["weather in Paris"], lambda i: LookupResult(spoken="In Paris it's 12 degrees."),
        online=True)
    a.start(); wait_idle(a)
    spoken = said(played)
    assert spoken.index("Let me check.") < spoken.index("In Paris it's 12 degrees.")
    assert ex[-1] == ("weather in Paris", "In Paris it's 12 degrees.")
    assert "Let me check." not in [e for pair in ex for e in pair]   # not in history


def test_online_web_passes_context_to_llm_not_history():
    a, calls, ex, ctx, ev, played = setup(
        ["search for monarch butterflies"],
        lambda i: LookupResult(context="[1] Monarchs: they migrate. (x.org)"),
        online=True, replies=("They migrate south each autumn.",))
    a.start(); wait_idle(a)
    assert ctx == ["[1] Monarchs: they migrate. (x.org)"]
    assert "Let me check." in said(played)
    assert "They migrate south each autumn." in said(played)
    assert ex == []        # LLM turns are recorded via record_reply, no snippet text


def test_lookup_failure_is_spoken():
    def boom(i): raise LookupFailed("I couldn't reach the web just now.")
    a, _, ex, _, _, played = setup(["search for cats"], boom, online=True)
    a.start(); wait_idle(a)
    assert "I couldn't reach the web just now." in said(played)


def test_unexpected_lookup_error_is_generic_not_leaky():
    def boom(i): raise RuntimeError("secret internal detail /home/x")
    a, _, _, _, ev, played = setup(["search for cats"], boom, online=True)
    a.start(); wait_idle(a)
    assert "Something went wrong while checking." in said(played)
    assert not any("secret" in getattr(e, "text", "") for e in ev)


def test_normal_chat_unaffected():
    a, calls, _, ctx, _, played = setup(["tell me a joke"], lambda i: None, online=False)
    a.start(); wait_idle(a)
    assert calls == [] and ctx == [None] and OFFLINE_MSG not in said(played)


def test_toggle_announces_mode():
    ev = []
    a = Assistant(ev.append, loader=lambda: None)
    a.set_online(True); a.set_online(False)
    texts = [e.text for e in ev if isinstance(e, Message)]
    assert texts[0].startswith("ONLINE") and texts[1].startswith("OFFLINE")

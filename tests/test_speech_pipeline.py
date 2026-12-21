import threading
import time

import pytest

from core.events import Status
from core.speech_pipeline import SpeechPipeline, spoken_prefix
from tests.fakes import make_backends


def run(b, sentences=None, stop=None):
    stop = stop or threading.Event()
    statuses, shown = [], []
    p = SpeechPipeline(b, stop.is_set, statuses.append,
                       lambda t, first, secs: shown.append((t, first)))
    p.run(sentences if sentences is not None else b.reply("x", None))
    return p, statuses, shown


def test_overlap_beats_sequential():
    played = []
    b = make_backends(replies=["s0", "s1", "s2"], llm=0.3, synth=0.2, play=0.3,
                      played=played)
    start = time.time()
    run(b)
    sequential = 3 * (0.3 + 0.2 + 0.3)
    assert [t for t, _ in played] == ["s0", "s1", "s2"]
    assert time.time() - start < sequential * 0.7


def test_everything_spoken_when_not_interrupted():
    b = make_backends(replies=["One.", "Two."], play=0.02)
    p, statuses, shown = run(b)
    assert p.spoken_text == "One. Two." and not p.cut_off
    assert shown == [("One.", True), ("Two.", False)]
    assert statuses[0] == Status.THINKING and Status.SPEAKING in statuses


def test_cut_off_keeps_only_heard_part():
    stop = threading.Event()
    b = make_backends(replies=["Alpha beta gamma delta epsilon zeta eta theta."],
                      play=1.0)
    threading.Timer(0.5, stop.set).start()   # interrupt halfway through
    p, *_ = run(b, stop=stop)
    assert p.cut_off
    words = p.spoken_text.split()
    assert 2 <= len(words) <= 6, p.spoken_text      # about half of 8 words
    assert p.spoken_text.startswith("Alpha beta")


def test_unplayed_sentences_never_in_spoken_text():
    stop = threading.Event()
    b = make_backends(replies=["First one here.", "Second never heard.",
                               "Third never heard."], play=0.6)
    threading.Timer(0.2, stop.set).start()
    p, *_ = run(b, stop=stop)
    assert "Second" not in p.spoken_text and "Third" not in p.spoken_text


def test_stop_is_quick_and_closes_llm_stream():
    stop = threading.Event()
    closed = threading.Event()

    def gen():
        try:
            for i in range(50):
                time.sleep(0.2)
                yield f"s{i}"
        finally:
            closed.set()

    b = make_backends(play=0.3)
    threading.Timer(0.8, stop.set).start()
    start = time.time()
    run(b, gen(), stop)
    assert time.time() - start < 2.0 and closed.is_set()


def test_worker_error_propagates():
    def bad():
        yield "ok"
        raise RuntimeError("llm died")
    with pytest.raises(RuntimeError, match="llm died"):
        run(make_backends(play=0.01), bad())


def test_empty_reply_finishes():
    p, *_ = run(make_backends(replies=[]))
    assert p.spoken_text == ""


def test_spoken_prefix():
    assert spoken_prefix("a b c d", 0.5) == "a b"
    assert spoken_prefix("a b c d", 0.1) == ""

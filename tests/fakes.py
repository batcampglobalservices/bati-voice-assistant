"""Fake voice backends shared by the tests."""
import time

from core.backends import Backends


class FakeSpeaker:
    """Plays 1 sample per 1/rate s of fake time: duration = len(samples)/rate."""

    def __init__(self, log, play_time):
        self.log, self.play_time = log, play_time

    def play(self, audio, should_stop):
        end = time.time() + self.play_time
        while time.time() < end:
            if should_stop():
                frac = 1 - (end - time.time()) / self.play_time
                heard = int(len(audio.samples) * max(0.0, frac))
                self.log.append((audio.text, heard / len(audio.samples)))
                return heard
            time.sleep(0.01)
        self.log.append((audio.text, 1.0))
        return len(audio.samples)

    def close(self, abort=False):
        pass


class FakeMonitor:
    """Triggers after trigger_after seconds; 'user speech' arrives later."""

    def __init__(self, trigger_after, utterance="actually, stop"):
        self.t0 = time.time()
        self.trigger_after = trigger_after
        self.utterance = utterance
        self.closed = False

    def triggered(self):
        return (self.trigger_after is not None
                and time.time() - self.t0 >= self.trigger_after)

    def finish(self, should_stop):
        time.sleep(0.05)
        return self.utterance

    def close(self):
        self.closed = True


def make_backends(*, replies=("Sure thing.", "Anything else?"), llm=0.0,
                  synth=0.0, play=0.0, heard=None, trigger_after=None,
                  monitors=None, recorded=None, played=None,
                  classify=None, run_lookup=None, exchanges=None, contexts=None,
                  wait_for_wake=None, wake_phrase="hey test", acknowledge=None,
                  utterance="actually, stop", wants_screen=None, read_screen=None,
                  reply_screen=None):
    """heard: iterator of what listen() returns. Returns Backends."""
    heard = iter(heard or [])
    played = played if played is not None else []
    recorded = recorded if recorded is not None else []

    def reply(_text, context=None):
        if contexts is not None:
            contexts.append(context)
        for r in replies:
            time.sleep(llm)
            yield r

    def synthesize(text):
        time.sleep(synth)
        return _TextAudio(text)

    def listen(should_stop):
        time.sleep(0.01)
        return next(heard, "")

    def start_barge_in():
        m = FakeMonitor(trigger_after, utterance)
        if monitors is not None:
            monitors.append(m)
        return m

    return Backends(
        listen=listen, reply=reply, record_reply=recorded.append,
        record_exchange=lambda u, a: (exchanges.append((u, a))
                                      if exchanges is not None else None),
        classify=classify or (lambda t: None), run_lookup=run_lookup,
        wants_screen=wants_screen or (lambda t: False),
        read_screen=read_screen, reply_screen=reply_screen,
        synthesize=synthesize,
        open_speaker=lambda: FakeSpeaker(played, play),
        transcribe=lambda audio: audio,
        start_barge_in=start_barge_in if trigger_after is not None else None,
        wait_for_wake=wait_for_wake, wake_phrase=wake_phrase,
        acknowledge=acknowledge or (lambda: None),
    )


class _TextAudio:
    """Audio stand-in that remembers its text and has 100 'samples'."""
    sample_rate = 16000

    def __init__(self, text):
        self.text = text
        self.samples = list(range(100))

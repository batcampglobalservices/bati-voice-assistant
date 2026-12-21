"""Compare sequential vs pipelined reply speech with the REAL LLM and TTS.

Playback is simulated by sleeping for the audio's duration, so it needs no
speaker and the numbers reflect real CPU contention between LLM and TTS.
Run from the project root:  python -m tools.bench_pipeline
"""
import threading
import time

from brain import Brain
from core.backends import Audio, Backends
from core.speech_pipeline import SpeechPipeline
import tts

PROMPTS = ["Explain briefly how rainbows form.",
           "Give me three tips for sleeping better."]


def fake_play(audio: Audio) -> None:
    time.sleep(len(audio.samples) / audio.sample_rate)


def synth(text: str) -> Audio | None:
    r = tts.synthesize(text)
    return Audio(*r) if r else None


def sequential(brain: Brain, prompt: str) -> tuple[float, float]:
    t0, first = time.time(), None
    for sentence in brain.reply(prompt):
        audio = synth(sentence)
        if first is None:
            first = time.time() - t0
        if audio:
            fake_play(audio)
    return first or 0.0, time.time() - t0


def pipelined(brain: Brain, prompt: str) -> tuple[float, float]:
    b = Backends(listen=lambda s: "", reply=brain.reply, synthesize=synth,
                 play=fake_play, interrupt_speech=lambda: None)
    t0, first = time.time(), []
    SpeechPipeline(b, lambda: False, lambda s: None,
                   lambda t, f: first.append(time.time() - t0) if f else None
                   ).run(brain.reply(prompt))
    return (first[0] if first else 0.0), time.time() - t0


if __name__ == "__main__":
    import statistics

    ROUNDS = 3
    brain = Brain()
    list(brain.reply("hi"))  # warm up the model
    synth("warm up")
    results: dict[tuple[str, str], list[tuple[float, float]]] = {}
    for rnd in range(ROUNDS):
        # alternate who goes first so warm caches / thermals don't bias it
        order = (("sequential", sequential), ("pipelined", pipelined))
        for name, fn in (order if rnd % 2 == 0 else order[::-1]):
            for prompt in PROMPTS:
                brain.history.clear()
                results.setdefault((prompt, name), []).append(fn(brain, prompt))
    print(f"{'prompt':40} {'mode':11} {'1st sentence':>12} {'total':>7}  (median of {ROUNDS})")
    for (prompt, name), runs in results.items():
        first = statistics.median(r[0] for r in runs)
        total = statistics.median(r[1] for r in runs)
        print(f"{prompt[:38]:40} {name:11} {first:11.1f}s {total:6.1f}s")

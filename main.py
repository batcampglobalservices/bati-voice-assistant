from brain import Brain
from stt import record_until_silence, transcribe
from tts import speak

MAX_IDLE_LISTENS = 3  # empty listens (about 6s each) before the session ends
EXIT_PHRASES = {"goodbye", "bye", "stop", "exit", "that's all"}


def is_exit(text: str) -> bool:
    return text.lower().strip(" .!?,") in EXIT_PHRASES


def conversation(brain: Brain) -> None:
    idle = 0
    while idle < MAX_IDLE_LISTENS:
        print("Listening...")
        text = transcribe(record_until_silence())
        if not text:
            idle += 1
            continue
        idle = 0
        print("You:", text)
        if is_exit(text):
            speak("Goodbye.")
            return
        said: list[str] = []
        for sentence in brain.reply(text):
            print("Bati:", sentence)
            said.append(sentence)
            speak(sentence)
        brain.record_reply(" ".join(said))
    print("(session ended: no speech)")


def main() -> None:
    brain = Brain()
    speak("Bati is ready.")
    while True:
        input("\nPress Enter to start a conversation (Ctrl+C to quit)...")
        speak("I'm listening.")
        conversation(brain)


if __name__ == "__main__":
    main()
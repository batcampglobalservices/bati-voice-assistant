# Bati

A fully offline voice assistant for Ubuntu/Linux. Wake word, speech-to-text
(faster-whisper), a local LLM (Ollama), text-to-speech (Piper), barge-in, echo
cancellation, voice actions (volume, timers, open apps), memory, weather/web
lookups and optional screen reading. Qt (PySide6) desktop UI.

## Install (Ubuntu 22.04+, PipeWire)

    git clone https://github.com/batcampglobalservices/bati-voice-assistant
    cd bati-voice-assistant
    ./install.sh

About 3 GB of one-time downloads. Then open "Bati" from the app menu and say
"hey jarvis".

## Configure
Settings are `BATI_*` environment variables, or lines in `~/.config/bati/bati.env`.
See `config.py`. Custom wake word: `docs/CUSTOM_WAKE_WORD.md`.

## Tests
    .venv/bin/python -m pytest

## License
MIT. The Piper voice (en_US-lessac) is downloaded separately under its own terms.

# Bati

A fully offline voice assistant for Ubuntu / Linux. Say the wake word, talk, and
Bati answers out loud, with no cloud speech or LLM service involved. Everything
runs on your machine, on CPU.

- **Wake word** that runs locally (openWakeWord), plus a standby mode that idles cheaply
- **Speech-to-text** with faster-whisper (`base.en`)
- **Local LLM** through [Ollama](https://ollama.com) (default `qwen2.5:3b`)
- **Text-to-speech** with Piper (`en_US-lessac-medium`)
- **Barge-in**: interrupt Bati while it talks (with PipeWire echo cancellation)
- **Voice actions**: timers and reminders, volume, system status, open apps, lock screen
- **Lookups**: weather, time, and web search handed to the LLM as untrusted context
- **Memory**: "remember that my dog is Max", stored in a local JSON file you control
- **Screen awareness** (optional): OCR the screen and read or summarize it
- **Qt desktop UI**: window, tray icon and a floating desktop pet

## Install

Requires Ubuntu 22.04+ (or similar) with PipeWire audio and a working microphone.

```bash
git clone https://github.com/batcampglobalservices/bati-voice-assistant
cd bati-voice-assistant
./install.sh
```

The script installs apt packages, Ollama, a Python venv and the models, then adds
Bati to your app menu. It needs internet once and downloads about 3 GB. After
that Bati works offline, except for weather and web lookups.

Start it from the app menu ("Bati") or run `.venv/bin/python -m gui`.
The default wake word is **"hey jarvis"**. A custom "hey bati" model is possible,
see [docs/CUSTOM_WAKE_WORD.md](docs/CUSTOM_WAKE_WORD.md).

## What you can say

| Say | What happens |
|---|---|
| "set a 10 minute timer" / "remind me in 5 minutes to call Sam" | Timer or reminder. "How much time is left?", "cancel the timer" also work. |
| "turn the volume up" / "set volume to 40" / "mute" | System volume |
| "open firefox" / "open the calculator" | Opens an allowed app (add more with `BATI_APPS`) |
| "lock the screen" | Locks the session |
| "what time is it" / "weather in Lagos" | Local clock, weather |
| "remember that my dog is Max" / "what do you remember" / "forget that" | Memory |
| "what's on my screen" / "explain this error" | Screen reading (OCR, secrets are redacted first) |
| anything else | Answered by the local LLM, with web context when useful |

Say "goodbye" or stay silent and Bati returns to standby.

## How it works

```
mic -> wake word -> VAD + echo cancel -> faster-whisper -> intent routing
                                                            |-- actions/  (timers, volume, apps, lock, status)
                                                            |-- memory/   (remember / recall / forget)
                                                            |-- screen/   (capture + OCR + redact)
                                                            `-- lookup/ + brain.py (Ollama) -> Piper TTS -> speaker
```

| Folder / file | Role |
|---|---|
| `core/` | Assistant state machine, speech pipeline, backends, events |
| `gui/` | PySide6 window, tray, pet, settings, memory dialog |
| `actions/` | Voice commands that do something on your system |
| `lookup/` | Time, weather and web search, treated as untrusted text |
| `memory/` | Store and voice commands for remembered facts |
| `screen/` | Screen capture, OCR and secret redaction |
| `wake.py`, `stt.py`, `tts.py`, `brain.py` | Wake word, STT, TTS, LLM |
| `tests/` | pytest suite |

## Configuration

Set `BATI_*` environment variables, or put `KEY=VALUE` lines in
`~/.config/bati/bati.env`. Real environment variables win over the file.
All options are in [config.py](config.py). The main ones:

| Variable | Default | Meaning |
|---|---|---|
| `BATI_WAKE_WORD` | `hey_jarvis` | `alexa`, `hey_mycroft`, `hey_marvin` also bundled |
| `BATI_WAKE_MODEL` | | Path to your own `.onnx` wake word model |
| `BATI_WAKE_THRESHOLD` | `0.5` | Higher = fewer false wakes, more misses |
| `BATI_WAKE_REPLY` | `chime` | `chime`, `yes` or `none` |
| `BATI_BARGE_IN` | `auto` | `on` (use headphones), `off` |
| `BATI_ECHO_CANCEL` | `1` | `0` skips PipeWire echo cancellation |
| `BATI_CITY` / `BATI_TEMP_UNIT` | | Default weather city, `celsius` or `fahrenheit` |
| `BATI_SEARCH_TOKENS` | `800` | Web context size. Smaller = faster on CPU |
| `BATI_MEMORY` / `BATI_MEMORY_FILE` | `1` | Turn memory off or move the file |
| `BATI_ACTIONS` | `1` | `0` disables all voice actions |
| `BATI_APPS` | | Extra apps, e.g. `spotify=spotify,code=code` |
| `BATI_SCREEN` | `1` | `0` removes screen reading |
| `BATI_PET` | `1` | `0` hides the desktop pet |
| `BATI_SILENCE_TIMEOUT` | `18` | Seconds of silence before standby |

To use a different LLM, change `MODEL` in `brain.py` and `ollama pull` it.

## Privacy

Audio and transcripts stay on your machine. The log at `~/.local/share/bati/bati.log`
records crashes and failures, never what was said. Memory lives in
`~/.local/share/bati/memory.json`. Only weather and web lookups use the network.
Screen text is redacted for passwords, keys and card numbers before use.

## Troubleshooting

- **Cannot connect to Ollama**: run `systemctl status ollama` or start `ollama serve`.
- **No sound or mic**: check PipeWire (`wpctl status`) and the default input device.
- **Wakes by itself or never wakes**: tune `BATI_WAKE_THRESHOLD`.
- **Bati hears itself**: use headphones, or keep `BATI_ECHO_CANCEL=1`.
- **Slow replies**: lower `BATI_SEARCH_TOKENS`, or use a smaller model.
- **Crashes**: see `~/.local/share/bati/bati.log`.

## Development

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt pytest
.venv/bin/python -m pytest
```

Issues and pull requests are welcome. Please keep new voice actions allow-listed
and run the tests before opening a PR.

## License

MIT, see [LICENSE](LICENSE). The Piper voice is downloaded separately under its
own terms.

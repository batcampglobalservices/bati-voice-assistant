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

The script installs apt packages, Ollama, a Python venv and the models, adds Bati to your
app menu, optionally sets up Spotify song search, and ends with a self-check
(`.venv/bin/python tools/doctor.py`, which you can run any time to see what's wrong). It needs internet once and downloads about 3 GB. After
that Bati works offline, except for weather and web lookups.

Start it from the app menu ("Bati") or run `.venv/bin/python -m gui`.
The default wake word is **"hey jarvis"**. A custom "hey bati" model is possible,
see [docs/CUSTOM_WAKE_WORD.md](docs/CUSTOM_WAKE_WORD.md).

## What you can say

| Say | What happens |
|---|---|
| "set a 10 minute timer" / "remind me in 5 minutes to call Sam" | Timer or reminder. "How much time is left?", "cancel the timer" also work. |
| "turn the volume up" / "set volume to 40" / "mute" | System volume |
| "open firefox" / "open spotify" / "open visual studio" | Opens any app in your app menu by name (or a clear part of it) |
| "set an alarm for 7 am" / "wake me up tomorrow at 6:30" | Alarm that still rings if Bati is closed (desktop notification + sound) |
| "remind me at 3 pm to call Sam" | Clock-time reminder, same as above. "What alarms do I have?", "cancel my alarms" |
| "pause the music" / "play music" / "next song" / "previous song" | Controls the Spotify desktop app |
| "what's playing" / "what song is this" | Reads the current Spotify track |
| "play Bohemian Rhapsody by Queen" / "play the album Thriller" / "play some Taylor Swift" | Searches Spotify and plays it (opt-in, see below) |
| "lock the screen" | Locks the session |
| "what time is it" / "weather in Lagos" | Local clock, weather |
| "remember that my dog is Max" / "what do you remember" / "forget that" | Memory |
| "what's on my screen" / "explain this error" | Screen reading (OCR, secrets are redacted first) |
| "did that work?" / "why did that fail?" / "what went wrong?" | Answers from a record of what Bati really did and checked, not from the LLM |
| anything else | Answered by the local LLM, with web context when useful |

You can chain up to three commands: "open Spotify and play music", "set a 10 minute timer and mute".
Bati only splits a sentence when every piece is a complete command by itself, so "play Simon and
Garfunkel" or "remind me to buy milk and eggs" stay whole. After opening an app it waits (up to
25 s) for that app to be ready before the next step. Risky steps like locking the screen are not chained.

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

### Checked results
Bati checks that an action really happened before saying so: after "open X" it looks for the
app's process, volume and mute are read back, alarms are confirmed registered, and Spotify's
play state is re-read. If a check fails it says so ("I started Spotify, but I don't see it
running"), stops any chained steps, and keeps the cause for "why did that fail?".

### Notes on alarms and Spotify
- **Spotify from a snap** (the Ubuntu Software default) blocks other programs from controlling it over
  D-Bus (AppArmor). If you've set up Spotify login (below), Bati controls it through Spotify's Web API
  instead; otherwise it tells you why it can't, and the `.deb` or Flatpak build also works.
- Alarms are systemd user timers. They survive closing Bati, but not a reboot or log-out.
  For "in 10 minutes" timers, Bati speaks the alert while it is running.
- Spotify control talks to the running Spotify desktop app over the local D-Bus (MPRIS),
  with no login and no network. If that is blocked or Spotify isn't running here, Bati uses the
  Web API with the login from the next section (Premium needed).

Without the song-search setup below, "play <song>" opens Spotify's search for that song and tells you to press
play; with it, Bati starts the song itself.

### Spotify song search (optional, needs Premium and internet)
Playing a specific song uses Spotify's Web API, so it is off until you set it up. You use
your own free Spotify developer app, so there is no shared key and no client secret.

1. Create an app at <https://developer.spotify.com/dashboard> and add the Redirect URI
   `http://127.0.0.1:8888/callback`. Copy its Client ID.
2. Add it to `~/.config/bati/bati.env`: `BATI_SPOTIFY_CLIENT_ID=your_client_id`
3. Log in once: `.venv/bin/python -m actions.spotify_auth` and approve in the browser.
4. Open the Spotify desktop app and restart Bati. Say "play Hello by Adele".

What you say after "play" is sent to Spotify as the search text. Tokens are stored in
`~/.config/bati/spotify.json` (mode 600) and never leave your machine except to Spotify.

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
| `BATI_APPS` | | Extra or overriding apps, e.g. `code=code,music=rhythmbox` |
| `BATI_APP_DISCOVERY` | `1` | `0` limits "open ..." to a few built-in apps plus `BATI_APPS` |
| `BATI_SPOTIFY_CLIENT_ID` | | Enables "play <song>" (see Spotify song search above) |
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
- **Wakes by itself or never wakes**: run the live meter, say the wake phrase a few times, then talk
  normally: `.venv/bin/python -m tools.wake_scores` (it uses the same echo-cancelled mic as the app).
  If your phrase peaks below the threshold (default 0.5), lower `BATI_WAKE_THRESHOLD` (or use the
  sensitivity slider in Settings), e.g. to just under your lowest phrase peak. Bati also logs
  "WAKE near miss: score 0.31" lines in `~/.local/share/bati/bati.log` when it heard something
  close to the phrase; seeing those means the mic works and only the threshold is too strict.
  Only the phrase "hey jarvis" is recognised by default, not "hey Bati" (see `docs/CUSTOM_WAKE_WORD.md`).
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

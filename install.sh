#!/usr/bin/env bash
# Installs Bati on Ubuntu (22.04 or newer). Run from this folder: ./install.sh
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"

if ! python3 -c 'import sys; sys.exit(sys.version_info < (3, 10))'; then
    echo "Bati needs Python 3.10 or newer (Ubuntu 22.04+)." >&2
    exit 1
fi

echo "==> System packages (asks for your password)"
# gtk-launch (open apps), wpctl (volume), notify-send (alarms), gdbus (system calls)
sudo apt-get update
sudo apt-get install -y python3 python3-venv python3-pip libportaudio2 \
    libxcb-cursor0 pipewire wireplumber curl libgtk-3-bin libnotify-bin libglib2.0-bin

if ! command -v ollama >/dev/null; then
    echo "==> Installing Ollama (official installer from ollama.com)"
    curl -fsSL https://ollama.com/install.sh | sh
fi

echo "==> Python environment"
python3 -m venv .venv
.venv/bin/pip install --upgrade pip
.venv/bin/pip install -r requirements.txt

echo "==> Piper voice (about 60 MB)"
mkdir -p voices
V=https://huggingface.co/rhasspy/piper-voices/resolve/v1.0.0/en/en_US/lessac/medium
for f in en_US-lessac-medium.onnx en_US-lessac-medium.onnx.json; do
    [ -f "voices/$f" ] || curl -fL -o "voices/$f" "$V/$f"
done

echo "==> Language model (about 2 GB, one time)"
if command -v systemctl >/dev/null && ! systemctl is-active --quiet ollama; then
    sudo systemctl enable --now ollama || true       # the official installer normally does this
fi
for _ in $(seq 1 20); do                              # wait for Ollama to answer
    curl -fs http://127.0.0.1:11434/api/tags >/dev/null && break
    sleep 1
done
ollama pull qwen2.5:3b

echo "==> Wake word models and speech model (one time download)"
.venv/bin/python -c "import openwakeword; openwakeword.utils.download_models()" || true
.venv/bin/python -c "from faster_whisper import WhisperModel; WhisperModel('base.en', device='cpu', compute_type='int8')"

echo "==> App menu launcher"
bash desktop/install_launcher.sh

# Optional: play songs by name needs your own Spotify developer app (free, Premium account).
ENVFILE="${XDG_CONFIG_HOME:-$HOME/.config}/bati/bati.env"
if [ -t 0 ] && ! grep -qs '^BATI_SPOTIFY_CLIENT_ID=' "$ENVFILE"; then
    echo
    echo "==> Optional: Spotify song search (\"play Hello by Adele\")"
    echo "    Create an app at https://developer.spotify.com/dashboard with the Redirect URI"
    echo "    http://127.0.0.1:8888/callback, then paste its Client ID. Press Enter to skip."
    read -r -p "    Client ID: " CID || CID=""
    if [[ "$CID" =~ ^[A-Za-z0-9]{20,64}$ ]]; then
        mkdir -p "$(dirname "$ENVFILE")"
        echo "BATI_SPOTIFY_CLIENT_ID=$CID" >> "$ENVFILE"
        chmod 600 "$ENVFILE"
        .venv/bin/python -m actions.spotify_auth || echo "    Login failed; retry later: .venv/bin/python -m actions.spotify_auth"
    elif [ -n "$CID" ]; then
        echo "    That doesn't look like a Client ID, skipping. You can set it later (see README)."
    fi
fi

echo
echo "==> Checking the install"
if ! .venv/bin/python tools/doctor.py; then
    echo
    echo "Install finished, but something above needs fixing before Bati will work fully." >&2
    echo "Fix it, then re-check with: .venv/bin/python tools/doctor.py" >&2
    exit 1
fi

echo
echo "Done. Open the app menu and search for 'Bati', or run: .venv/bin/python -m gui"
echo "Default wake word: 'hey jarvis'."

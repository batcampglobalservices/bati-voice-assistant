#!/usr/bin/env bash
# Installs Bati on Ubuntu (22.04 or newer). Run from this folder: ./install.sh
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"

echo "==> System packages (asks for your password)"
sudo apt-get update
sudo apt-get install -y python3 python3-venv python3-pip libportaudio2 \
    libxcb-cursor0 pipewire curl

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
ollama pull qwen2.5:3b

echo "==> Wake word models and speech model (one time download)"
.venv/bin/python -c "import openwakeword; openwakeword.utils.download_models()" || true
.venv/bin/python -c "from faster_whisper import WhisperModel; WhisperModel('base.en', device='cpu', compute_type='int8')"

echo "==> App menu launcher"
bash desktop/install_launcher.sh

echo
echo "Done. Open the app menu and search for 'Bati', or run: .venv/bin/python -m gui"
echo "Default wake word: 'hey jarvis'."

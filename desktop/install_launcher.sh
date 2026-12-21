#!/usr/bin/env bash
# Installs (or with --uninstall removes) the Bati launcher in the Ubuntu app menu.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
APPS="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
ICONS="${XDG_DATA_HOME:-$HOME/.local/share}/icons/hicolor/scalable/apps"
DESKTOP="$APPS/bati.desktop"

if [[ "${1:-}" == "--uninstall" ]]; then
    rm -f "$DESKTOP" "$ICONS/bati.svg"
    command -v update-desktop-database >/dev/null && update-desktop-database "$APPS" || true
    echo "Removed Bati launcher."
    exit 0
fi

[[ -x "$ROOT/.venv/bin/python" ]] || { echo "No .venv found in $ROOT" >&2; exit 1; }
mkdir -p "$APPS" "$ICONS"
cp "$ROOT/assets/bati.svg" "$ICONS/bati.svg"

cat > "$DESKTOP" <<DESK
[Desktop Entry]
Type=Application
Name=Bati
GenericName=Offline Voice Assistant
Comment=Fully offline voice assistant
Exec=$ROOT/.venv/bin/python -m gui
Path=$ROOT
Icon=bati
Terminal=false
Categories=AudioVideo;Audio;
Keywords=voice;assistant;speech;offline;
StartupNotify=false
StartupWMClass=bati
DESK
chmod +x "$DESKTOP"

command -v update-desktop-database >/dev/null && update-desktop-database "$APPS" || true
command -v gtk-update-icon-cache >/dev/null && gtk-update-icon-cache -q -t "${XDG_DATA_HOME:-$HOME/.local/share}/icons/hicolor" || true
command -v desktop-file-validate >/dev/null && desktop-file-validate "$DESKTOP" && echo "desktop file valid"
echo "Installed: $DESKTOP"
echo "Open the app menu and search for 'Bati'."

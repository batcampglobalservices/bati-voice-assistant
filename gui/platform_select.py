"""Pick the Qt platform before the QApplication exists.

GNOME's Wayland session ignores always-on-top and window placement requests
from applications, so the floating pet only works properly through XWayland
(Qt's "xcb" platform). We switch to it automatically when it can load and
leave Wayland alone otherwise, so the app never fails to start.

QT_QPA_PLATFORM set by the user always wins.
"""
from __future__ import annotations

import ctypes
import os
from dataclasses import dataclass

import config

# shared libraries Qt's xcb plugin needs, and the Ubuntu packages that ship them
_XCB_LIBS: dict[str, str] = {
    "libxcb-cursor.so.0": "libxcb-cursor0",
    "libxcb-icccm.so.4": "libxcb-icccm4",
    "libxcb-image.so.0": "libxcb-image0",
    "libxcb-keysyms.so.1": "libxcb-keysyms1",
    "libxcb-render-util.so.0": "libxcb-render-util0",
    "libxcb-xkb.so.1": "libxcb-xkb1",
    "libxkbcommon-x11.so.0": "libxkbcommon-x11-0",
}


@dataclass(frozen=True)
class PlatformChoice:
    platform: str          # what Qt will use ("" = Qt's own default)
    note: str = ""         # shown to the user when something is degraded


def missing_xcb_packages() -> list[str]:
    missing = []
    for lib, package in _XCB_LIBS.items():
        try:
            ctypes.CDLL(lib)
        except OSError:
            missing.append(package)
    return missing


def apply(env: dict[str, str] | None = None) -> PlatformChoice:
    """Set QT_QPA_PLATFORM if the pet needs XWayland. Call before QApplication."""
    env = os.environ if env is None else env
    forced = env.get("QT_QPA_PLATFORM", "")
    if forced:
        return PlatformChoice(forced)
    if not config.PET:
        return PlatformChoice("")
    on_wayland = bool(env.get("WAYLAND_DISPLAY")) and env.get("XDG_SESSION_TYPE") == "wayland"
    if not on_wayland:
        return PlatformChoice("")                      # plain X11: everything works
    if not env.get("DISPLAY"):
        return PlatformChoice("wayland", "No XWayland here: the pet cannot stay on top.")
    missing = missing_xcb_packages()
    if missing:
        return PlatformChoice(
            "wayland",
            "PET: running without always-on-top (Wayland blocks it). To enable it run: "
            "sudo apt install " + " ".join(missing))
    env["QT_QPA_PLATFORM"] = "xcb"
    return PlatformChoice("xcb")

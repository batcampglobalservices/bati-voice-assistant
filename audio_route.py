"""Which audio devices the voice modules should use (None = system default).

echo_cancel.py switches this to the echo-cancelled devices when available.
"""
from dataclasses import dataclass


@dataclass
class AudioRoute:
    input_device: int | str | None = None
    output_device: int | str | None = None
    echo_cancelled: bool = False


route = AudioRoute()

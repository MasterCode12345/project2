"""Audio device lookup (thin wrapper over sounddevice).

PortAudio reads the list of devices once, when it is initialised (``import sounddevice``), and does not
follow macOS afterwards: a headset paired again after it dropped keeps its old entry, and opening that
entry fails (``PaErrorCode -9986``). ``refresh`` starts PortAudio again so the list is current; the
orchestrator calls it at every Start, when no stream is open.
"""

from __future__ import annotations

import threading
from dataclasses import dataclass

# Held while PortAudio is restarted and while its list is read, so no thread reads a half-built list.
_PA_LOCK = threading.RLock()


class DeviceError(RuntimeError):
    """A device is missing, unusable, or disappeared mid-session."""


@dataclass(frozen=True)
class DeviceInfo:
    index: int | None
    name: str
    samplerate: float
    max_channels: int


def _sd():
    import sounddevice as sd

    return sd


def refresh() -> None:
    """Start PortAudio again, so its device list is what macOS has now. Only with no stream open
    (closing PortAudio under an open stream can bring the process down).

    Uses sounddevice's own ``_terminate`` / ``_initialize`` (sounddevice 0.5.6), which keep its count of
    initialisations right; a failed restart leaves PortAudio stopped, and the next call starts it.
    Raises ``DeviceError``."""
    sd = _sd()
    with _PA_LOCK:
        try:
            if getattr(sd, "_initialized", 1) > 0:
                sd._terminate()
            sd._initialize()
        except Exception as exc:
            raise DeviceError(f"Cannot refresh the audio devices: {exc}") from exc


def list_devices(kind: str) -> list[DeviceInfo]:
    """Return devices with at least one channel of ``kind`` ("input"/"output")."""
    sd = _sd()
    key = f"max_{kind}_channels"
    out = []
    with _PA_LOCK:
        found = sd.query_devices()
    for i, d in enumerate(found):
        if d[key] > 0:
            out.append(DeviceInfo(i, d["name"], float(d["default_samplerate"]), int(d[key])))
    return out


def resolve_device(name: str | None, kind: str) -> DeviceInfo:
    """Find a device by case-insensitive substring; ``None`` = system default.

    The default is only allowed for input; output must be named explicitly so
    translated speech is never routed to the user's speakers by accident.
    """
    sd = _sd()
    key = f"max_{kind}_channels"
    if name is None:
        if kind != "input":
            raise DeviceError("An output device must be chosen explicitly (e.g. 'BlackHole 2ch').")
        try:
            with _PA_LOCK:
                d = sd.query_devices(kind="input")
        except Exception as exc:  # no default input
            raise DeviceError(f"No default input device: {exc}") from exc
        return DeviceInfo(None, d["name"], float(d["default_samplerate"]), int(d[key]))
    needle = name.lower()
    found = list_devices(kind)  # one reading: indices stay those of one PortAudio start
    for dev in found:
        if dev.name.lower() == needle:
            return dev
    for dev in found:
        if needle in dev.name.lower():
            return dev
    hint = " (install with: brew install blackhole-2ch)" if "blackhole" in needle else ""
    raise DeviceError(f"{kind.capitalize()} device '{name}' not found{hint}")

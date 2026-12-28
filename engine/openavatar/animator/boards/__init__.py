"""The boards that turn positions into movement. Each kind has a driver; all drivers look the same from outside."""

from __future__ import annotations

import errno
import logging
import os
import sys
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

log = logging.getLogger("openavatar.boards")


class BoardError(Exception):
    """The message is shown to the user."""


@dataclass
class Reading:
    """What a board tells about itself."""

    state: str = "off"  # off, on, resting, halted
    pressed: bool = False  # its emergency stop button
    buttons: int = 0  # one bit for each push button that is held down
    trouble: str = ""
    motors: dict[str, dict[str, float]] = field(default_factory=dict)  # by motor: pos, load (%), volts, temp (°C)


class Driver:
    """One board. It is opened, used and closed by one thread; calls may take a few milliseconds, never longer than a quarter of a second.

    Positions are in the unit of the board (figures.unit). None instead of a position means: let go of the motor.
    """

    feels = False  # the motors know where they are, so that a movement can begin from there

    def __init__(self, board: dict, motors: list[dict], lamps: list[dict]):
        self.board, self.motors, self.lamps = board, motors, lamps
        self.info: dict[str, Any] = {}
        self.give_up: Callable[[], bool] = lambda: False  # asked while a board is being waited for

    def open(self) -> None:
        raise NotImplementedError

    def close(self) -> None:
        pass

    def change(self, motors: list[dict]) -> None:
        """The same motors at the same sockets with other settings. They may be moving just now."""
        self.motors = motors

    def go(self) -> dict[str, float]:
        """Motors on. Returns where the motors are, if they know."""
        return {}

    def off(self) -> None:
        """Let go of all motors."""

    def halt(self) -> None:
        """Emergency stop: everything off, at once."""
        self.off()

    def send(self, motors: dict[str, float | None], lamps: dict[str, float]) -> None:
        raise NotImplementedError

    def read(self) -> Reading:
        return Reading()


# ---------------------------------------------------------------- USB ports
# vendor and product numbers -> what it most likely is
KNOWN: dict[tuple[int, int | None], tuple[str, str]] = {
    (0x2341, 0x0043): ("arduino", "Arduino Uno"), (0x2341, 0x0001): ("arduino", "Arduino Uno"), (0x2341, 0x0243): ("arduino", "Arduino Uno"), (0x2A03, 0x0043): ("arduino", "Arduino Uno"),
    (0x2341, 0x0042): ("mega", "Arduino Mega"), (0x2341, 0x0010): ("mega", "Arduino Mega"), (0x2341, 0x0242): ("mega", "Arduino Mega"), (0x2A03, 0x0042): ("mega", "Arduino Mega"),
    **{k: ("", f"{name}: not suited, use an Uno (R3), Nano, Mega or Pico") for name, all_ in {"Arduino Leonardo": ((0x2341, 0x8036), (0x2341, 0x0036), (0x2A03, 0x8036)), "Arduino Micro": ((0x2341, 0x8037), (0x2341, 0x0037)),
                                                                                         "Arduino Uno R4": ((0x2341, 0x0069), (0x2341, 0x1002), (0x2341, 0x006D))}.items() for k in all_},
    (0x1FFB, 0x0089): ("maestro", "Pololu Maestro 6"), (0x1FFB, 0x008A): ("maestro", "Pololu Maestro 12"), (0x1FFB, 0x008B): ("maestro", "Pololu Maestro 18"), (0x1FFB, 0x008C): ("maestro", "Pololu Maestro 24"),
    (0x2E8A, None): ("pico", "Raspberry Pi Pico"), (0x303A, None): ("esp32", "ESP32"), (0x0403, 0x6014): ("dynamixel", "ROBOTIS U2D2 or similar"), (0x1A86, 0x55D3): ("feetech", "Servo bus adapter (CH343)"),
    (0x10C4, 0xEA60): ("esp32", "Board with CP210x: ESP32 or servo bus adapter"), (0x1A86, 0x7523): ("arduino", "Board with CH340: Arduino Nano, Uno or ESP32"), (0x0403, 0x6001): ("arduino", "Board with FTDI: Arduino Nano or DMX adapter"),
}


def ports() -> list[dict]:
    """Every serial port that something is plugged into."""
    from serial.tools import list_ports

    out = []
    for p in list_ports.comports():
        if p.vid is None:
            continue  # built into the PC, nothing is connected to it
        kind, name = KNOWN.get((p.vid or 0, p.pid)) or KNOWN.get((p.vid or 0, None)) or ("", p.product or p.description or "Serial port")
        out.append({"port": p.device, "kind": kind, "name": name, "serial": p.serial_number or "", "allowed": os.access(p.device, os.R_OK | os.W_OK) if os.name == "posix" else True})
    for extra in filter(None, os.environ.get("OPENAVATAR_PORTS", "").split(os.pathsep)):  # imitated boards, for tests
        if Path(extra).exists():
            out.append({"port": extra, "kind": "arduino", "name": "Imitated board", "serial": "", "allowed": True})
    return sorted(out, key=lambda x: x["port"])


def serial_open(port: str, baud: int, timeout: float = 0.05):
    """Opens a port for us alone. The reasons why that fails are told in plain words."""
    import serial

    try:
        s = serial.Serial(port, baud, timeout=timeout, write_timeout=0.25, exclusive=True if os.name == "posix" else None)
    except PermissionError as e:
        raise BoardError(_denied(port)) from e
    except serial.SerialException as e:
        text = str(e).lower()
        taken = sys.platform == "win32" and "permission" in text  # that is how Windows says that a port is in use
        if "permission" in text and not taken or "errno 13" in text:
            raise BoardError(_denied(port)) from e
        if taken or "busy" in text or "lock" in text or "resource temporarily" in text:
            raise BoardError(f"Another program is using {port}. Close it, for example the Arduino IDE.") from e
        raise BoardError("The board is not connected. Check its USB cable.") from e
    except (OSError, ValueError) as e:
        if isinstance(e, ValueError) or e.errno in (errno.ENOTTY, errno.EINVAL):
            raise BoardError(f"The cable or adapter at {port} cannot run at {baud} baud.") from e
        raise BoardError("The board is not connected. Check its USB cable.") from e
    return s


def _denied(port: str) -> str:
    if not sys.platform.startswith("linux"):
        return f"This user may not use {port}. Unplug the board and plug it in again."
    return f"This user may not use {port}. Unplug the board and plug it in again. If that does not help, run: sudo usermod -aG dialout $USER, then sign out and in again."


def locate(board: dict) -> str:
    """The port a board is at now. A board with a number of its own is found in any socket."""
    here = ports()
    if board["serial"]:
        for p in here:
            if p["serial"] == board["serial"]:
                return p["port"]
    if board["port"] and (any(p["port"] == board["port"] for p in here) or Path(board["port"]).exists()):
        return board["port"]
    return ""


def make(board: dict, motors: list[dict], lamps: list[dict]) -> Driver:
    kind = board["kind"]
    if kind in ("arduino", "mega", "pico", "esp32"):
        from .own import Own as D
    elif kind == "maestro":
        from .maestro import Maestro as D
    elif kind == "feetech":
        from .bus import Feetech as D
    elif kind == "dynamixel":
        from .bus import Dynamixel as D
    elif kind == "dmxpro":
        from .dmx import DmxPro as D
    elif kind == "artnet":
        from .dmx import ArtNet as D
    elif kind == "osc":
        from .osc import Osc as D
    else:
        from .simulated import Simulated as D
    return D(board, motors, lamps)

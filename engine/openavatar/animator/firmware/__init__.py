"""Puts our program on a board: no Arduino IDE needed. The ready programs lie beside this file; their source is in board/OpenAvatarBoard."""

from __future__ import annotations

import logging
import os
import shutil
import struct
import time
from collections.abc import Callable
from pathlib import Path

from ..boards import BoardError, serial_open

log = logging.getLogger("openavatar.firmware")
HERE = Path(__file__).resolve().parent
FILES = {"arduino": "uno-nano.hex", "mega": "mega2560.hex", "pico": "pico.uf2"}
SIGNATURES = {"arduino": (bytes((0x1E, 0x95, 0x0F)), bytes((0x1E, 0x95, 0x14)), bytes((0x1E, 0x95, 0x16))), "mega": (bytes((0x1E, 0x98, 0x01)),)}
Tell = Callable[[float, str], None]


def read_hex(text: str) -> bytes:
    """An Intel HEX file as one block that begins at address 0."""
    out, base = bytearray(), 0
    for line in text.split():
        raw = bytes.fromhex(line[1:])
        if sum(raw) & 255:
            raise BoardError("The board program that came with the Animator is damaged. Please install the Animator again.")
        n, at, kind, data = raw[0], raw[1] << 8 | raw[2], raw[3], raw[4:-1]
        if kind == 0:
            end = base + at + n
            if len(out) < end:
                out += b"\xff" * (end - len(out))
            out[base + at : end] = data
        elif kind == 2:
            base = (data[0] << 8 | data[1]) << 4
        elif kind == 4:
            base = (data[0] << 8 | data[1]) << 16
    return bytes(out)


class _Loader:
    """What the start programs of all Arduinos have in common."""

    page = 128

    def __init__(self, port: str, baud: int, reset: Callable[[], None] | None = None):
        self.s = serial_open(port, baud, 0.25)
        self._reset = reset

    def close(self) -> None:
        self.s.close()

    def reset(self) -> None:
        """A pulse on DTR and RTS restarts the board; for about a second it then waits for a new program."""
        if self._reset:
            self._reset()
            time.sleep(0.05)
        else:
            try:
                self.s.dtr = self.s.rts = False
                time.sleep(0.25)
                self.s.dtr = self.s.rts = True
                time.sleep(0.05)
            except OSError:  # a port without these wires: the reset button of the board does the same
                time.sleep(0.3)
        self.s.reset_input_buffer()

    def take(self, n: int, wait: float = 1.0) -> bytes:
        out, end = b"", time.monotonic() + wait
        while len(out) < n and time.monotonic() < end:
            try:
                out += self.s.read(n - len(out))
            except OSError as e:  # SerialException is one, too
                raise BoardError("The connection to the board was lost. Check its USB cable and repeat.") from e
        return out

    def give(self, data: bytes) -> None:
        try:
            self.s.write(data)
        except OSError as e:
            raise BoardError("The connection to the board was lost. Check its USB cable and repeat.") from e


class Uno(_Loader):
    """STK500 version 1: Uno (115200 baud), Nano (115200, older ones 57600)."""

    def _do(self, what: bytes, answer: int = 0, wait: float = 1.0) -> bytes:
        self.give(what + b"\x20")
        r = self.take(2 + answer, wait)
        if len(r) != 2 + answer or r[:1] != b"\x14" or r[-1:] != b"\x10":
            raise BoardError("The board stopped answering while its program was installed. Unplug it, plug it in again and repeat.")
        return r[1:-1]

    def begin(self) -> bool:
        for _ in range(2):
            self.reset()
            for _ in range(6):
                self.give(b"\x30\x20")
                r = self.take(2, 0.18)
                if r == b"\x14\x10":
                    time.sleep(0.02)
                    self.s.reset_input_buffer()
                    return True
                self.s.reset_input_buffer()
        return False

    def signature(self) -> bytes:
        self._do(b"\x50")
        return self._do(b"\x75", 3)

    def _at(self, address: int) -> None:
        self._do(b"\x55" + struct.pack("<H", address >> 1))

    def write(self, address: int, data: bytes) -> None:
        self._at(address)
        self._do(b"\x64" + struct.pack(">H", len(data)) + b"F" + data, wait=2.0)

    def read(self, address: int, n: int) -> bytes:
        self._at(address)
        return self._do(b"\x74" + struct.pack(">H", n) + b"F", n, 2.0)

    def end(self) -> None:
        self._do(b"\x51")


class Mega(_Loader):
    """STK500 version 2: Mega 2560."""

    page = 256

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.seq = 0

    def _do(self, body: bytes, wait: float = 1.0) -> bytes:
        self.seq = (self.seq + 1) & 255
        m = b"\x1b" + bytes((self.seq,)) + struct.pack(">H", len(body)) + b"\x0e" + body
        x = 0
        for b in m:
            x ^= b
        self.give(m + bytes((x,)))
        head = self.take(5, wait)
        if len(head) == 5 and head[0] == 0x1B and head[4] == 0x0E:
            n = head[2] << 8 | head[3]
            r = self.take(n + 1, wait)
            if len(r) == n + 1 and n >= 2 and r[0] == body[0] and r[1] == 0:
                return r[2:-1]
        raise BoardError("The board stopped answering while its program was installed. Unplug it, plug it in again and repeat.")

    def begin(self) -> bool:
        for _ in range(2):
            self.reset()
            for _ in range(4):
                try:
                    self._do(b"\x01", 0.3)
                    return True
                except BoardError:
                    self.s.reset_input_buffer()
        return False

    def signature(self) -> bytes:
        self._do(b"\x10" + bytes((200, 100, 25, 32, 0, 0x53, 3, 0xAC, 0x53, 0, 0)))
        return bytes(self._do(b"\x1d" + bytes((4, 4, 0, 0x30, 0, i, 0)))[3] for i in range(3))

    def _at(self, address: int) -> None:
        self._do(b"\x06" + struct.pack(">I", 0x80000000 | address >> 1))

    def write(self, address: int, data: bytes) -> None:
        self._at(address)
        self._do(b"\x13" + struct.pack(">H", len(data)) + bytes((0xC1, 10, 0x40, 0x4C, 0x20, 0, 0)) + data, 2.0)

    def read(self, address: int, n: int) -> bytes:
        self._at(address)
        return self._do(b"\x14" + struct.pack(">H", n) + b"\x20", 2.0)[:n]

    def end(self) -> None:
        self._do(b"\x11\x01\x01")


def install(port: str, kind: str, tell: Tell = lambda f, t: None, reset: Callable[[], None] | None = None) -> str:
    """Writes the program and reads it back. Returns the kind of board that was found."""
    if kind not in ("arduino", "mega"):
        raise BoardError("This board gets its program in another way.")
    ways = [(Uno, 115200, "arduino"), (Uno, 57600, "arduino"), (Mega, 115200, "mega")]
    ways.sort(key=lambda w: w[2] != kind)
    tell(0.02, "Looking for the board")
    for make, baud, found in ways:
        x = make(port, baud, reset)
        try:
            if not x.begin():
                continue
            if x.signature() not in SIGNATURES[found]:
                raise BoardError("This is an Arduino of another kind. An Uno, a Nano or a Mega 2560 is needed.")
            _write(x, read_hex((HERE / FILES[found]).read_text()), tell)
            x.end()
            log.info("installed the board program on %s at %s (%d baud)", found, port, baud)
            return found
        finally:
            x.close()
    raise BoardError("The board does not accept a program. Is it an Arduino Uno, Nano or Mega 2560? Unplug it, plug it in again and repeat.")


def _write(x: Uno | Mega, data: bytes, tell: Tell) -> None:
    pages = range(0, len(data), x.page)
    for i, at in enumerate(pages):
        x.write(at, data[at : at + x.page].ljust(x.page, b"\xff"))
        tell(0.05 + 0.6 * (i + 1) / len(pages), "Writing the program")
    for i, at in enumerate(pages):
        part = data[at : at + x.page]
        if x.read(at, x.page)[: len(part)] != part:
            raise BoardError("The program did not arrive correctly on the board. Please repeat; if it happens again, try another USB cable.")
        tell(0.65 + 0.35 * (i + 1) / len(pages), "Checking the program")


# ---------------------------------------------------------------- Raspberry Pi Pico: a USB drive that takes one file
def pico_drives() -> list[str]:
    """A Pico that was plugged in with its white button held down shows up as a small drive."""
    import psutil

    out = []
    for p in psutil.disk_partitions(all=False):
        info = Path(p.mountpoint) / "INFO_UF2.TXT"
        try:
            if info.is_file() and "RP2" in info.read_text(errors="ignore"):
                out.append(p.mountpoint)
        except OSError:
            continue
    return out


def install_pico(drive: str, tell: Tell = lambda f, t: None) -> None:
    f = HERE / FILES["pico"]
    if not (Path(drive) / "INFO_UF2.TXT").is_file():
        raise BoardError("The Pico is not there any more. Hold its white button while you plug it in.")
    tell(0.2, "Copying the program")
    try:
        with open(f, "rb") as a, open(Path(drive) / f.name, "wb") as b:
            shutil.copyfileobj(a, b)
            b.flush()
            os.fsync(b.fileno())
    except OSError as e:  # the drive vanishes as soon as the last byte has arrived, sometimes before we are told so
        if Path(drive, "INFO_UF2.TXT").exists():
            raise BoardError(f"The program could not be copied: {e.strerror or e}.") from e
    tell(1.0, "The Pico starts its new program")

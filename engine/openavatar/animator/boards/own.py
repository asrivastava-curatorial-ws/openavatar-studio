"""Boards with our own program (board/OpenAvatarBoard): Arduino Uno, Nano and Mega, Raspberry Pi Pico, ESP32."""

from __future__ import annotations

import logging
import re
import struct
import time

from .. import servos
from . import BoardError, Driver, Reading, locate, ports, serial_open

log = logging.getLogger("openavatar.boards")
KINDS = {1: "arduino", 2: "mega", 3: "pico", 4: "esp32"}
NAMES = {1: "Arduino Uno or Nano", 2: "Arduino Mega", 3: "Raspberry Pi Pico", 4: "ESP32"}
STATES = {0: "off", 1: "on", 2: "resting", 3: "halted"}
SILENCE = 500  # ms without a word from us until the board brings the motors to rest by itself
PROGRAM = (1, 0)  # the version of the program that comes with this Animator


def crc(data: bytes) -> int:
    c = 0
    for b in data:
        c ^= b << 8
        for _ in range(8):
            c = (c << 1) ^ 0x1021 if c & 0x8000 else c << 1
        c &= 0xFFFF
    return c


def frame(kind: str, payload: bytes = b"") -> bytes:
    body = bytes((len(payload), ord(kind))) + payload
    return b"\xa5" + body + struct.pack(">H", crc(body))


class Frames:
    """Cuts whatever arrives into frames. Damaged ones are counted and left out."""

    def __init__(self) -> None:
        self.buf, self.bad = bytearray(), 0

    def feed(self, data: bytes) -> list[tuple[str, bytes]]:
        self.buf += data
        out = []
        while True:
            i = self.buf.find(0xA5)
            if i < 0:
                self.buf.clear()
                return out
            del self.buf[:i]
            if len(self.buf) < 5 or len(self.buf) < 5 + self.buf[1]:
                return out
            n = self.buf[1]
            body, tail = bytes(self.buf[1 : 3 + n]), self.buf[3 + n : 5 + n]
            if struct.unpack(">H", tail)[0] == crc(body):
                out.append((chr(body[1]), body[2:]))
                del self.buf[: 5 + n]
            else:
                self.bad += 1
                del self.buf[:1]


def socket(port: str, kind: str) -> int:
    """'2.13' is socket 13 of the second servo board, 'D9', 'GP6' or 'IO4' a pin."""
    if m := re.fullmatch(r"([1-4])\.(\d{1,2})", port):
        if int(m[2]) < 16:
            return (int(m[1]) - 1) * 16 + int(m[2])
    elif m := re.fullmatch(r"(?:D|GP|IO)(\d{1,2})", port):
        return 64 + int(m[1])
    raise BoardError(f"There is no socket “{port}” on this board.")


def pins(kind: str, expanders: int) -> list[str]:
    """Every socket for motors and lamps."""
    own = {"arduino": [f"D{i}" for i in range(3, 12)], "mega": [f"D{i}" for i in (*range(3, 12), *range(22, 54))], "pico": [f"GP{i}" for i in range(6, 22)], "esp32": [f"IO{i}" for i in (4, 5, 13, 14, 16, 17, 18, 19, 23)]}
    return [f"{e + 1}.{c}" for e in range(expanders) for c in range(16)] + own.get(kind, [])


BUTTONS = {"arduino": ["A0", "A1", "A2", "A3"], "mega": ["A0", "A1", "A2", "A3"], "pico": ["GP26", "GP27", "GP28", "GP3"], "esp32": ["IO25", "IO26", "IO27", "IO32"]}


class Own(Driver):
    def __init__(self, board: dict, motors: list[dict], lamps: list[dict]):
        super().__init__(board, motors, lamps)
        self.s = None
        self.frames = Frames()
        self.seq = 0
        self.last = Reading()
        self.heard = 0.0

    # ------------------------------------------------------------ words
    def _write(self, data: bytes) -> None:
        import serial

        try:
            self.s.write(data)
        except (serial.SerialException, OSError) as e:
            raise BoardError("The connection to the board was lost. Check its USB cable.") from e

    def _hear(self, wait: float = 0.0) -> list[tuple[str, bytes]]:
        import serial

        end, out = time.monotonic() + wait, []
        while True:
            try:
                n = self.s.in_waiting
                data = self.s.read(n) if n else b""
            except (serial.SerialException, OSError, TypeError) as e:
                raise BoardError("The connection to the board was lost. Check its USB cable.") from e
            for kind, p in self.frames.feed(data):
                self.heard = time.monotonic()
                if kind == "s" and len(p) >= 9:
                    self._status(p)
                out.append((kind, p))
            if out or time.monotonic() >= end:
                return out
            time.sleep(0.002)

    def _status(self, p: bytes) -> None:
        state, flags, buttons, _seq, bad, slips, _n = struct.unpack("<BBBBHHB", p[:9])
        trouble = ""
        if flags & 8:
            trouble = "A servo board does not answer. Check its data cable and its 5 V."
        elif not flags & 2 and self.motors:
            trouble = "restarted"
        self.last = Reading(STATES.get(state, "off"), bool(flags & 1), buttons, trouble)
        self.info.update(bad=bad, slips=slips, tripped=bool(flags & 4))

    def _ask(self, kind: str, payload: bytes = b"", what: str = "k", wait: float = 0.3, tries: int = 3) -> bytes:
        for _ in range(tries):
            self._write(frame(kind, payload))
            end = time.monotonic() + wait
            while (left := end - time.monotonic()) > 0:
                for k, p in self._hear(left):
                    if k == what and (what != "k" or p[:1] == kind.encode()):
                        return p
        raise BoardError("The board does not answer any more. Unplug it and plug it in again.")

    # ------------------------------------------------------------ life
    def open(self) -> None:
        port = locate(self.board)
        found = [port] if port else [p["port"] for p in ports() if p["kind"] in ("arduino", "mega", "pico", "esp32", "")]
        if not found:
            raise BoardError("No board was found. Connect it with its USB cable.")
        why: Exception | None = None
        for p in found:
            try:
                self._meet(p)
                break
            except BoardError as e:
                why = e
                self.close()
        else:
            raise why or BoardError("No board was found.")
        self._configure()

    def _meet(self, port: str) -> None:
        self.s = serial_open(port, 115200)
        self.frames = Frames()
        end = time.monotonic() + 4.0  # opening the port restarts an Arduino; its start program waits for a new program first
        while time.monotonic() < end and not self.give_up():
            self._write(frame("H"))
            stop = time.monotonic() + 0.3
            while (left := stop - time.monotonic()) > 0:
                for k, p in self._hear(left):
                    if k == "h" and len(p) >= 14:
                        proto, major, minor, kind, slots, chips = p[:6]
                        if proto != 1:
                            raise BoardError("The program on the board is newer than this Animator. Install the board program again.")
                        self.info = {"port": port, "program": f"{major}.{minor}", "old": (major, minor) < PROGRAM, "kind": KINDS.get(kind, ""), "name": NAMES.get(kind, "Board"), "slots": slots, "expanders": [i + 1 for i in range(4) if chips & (1 << i)], "id": p[6:14].hex()}
                        return
        raise BoardError("This board does not have the OpenAvatar program yet. Press “Install the board program”.")

    def _configure(self) -> None:
        b, i = self.board, self.info
        if len(self.motors) + len(self.lamps) > i["slots"]:
            raise BoardError(f"{i['name']} can move at most {i['slots']} motors and lamps.")
        self._ask("B", struct.pack("<HBBH", SILENCE, {"none": 0, "opens": 1, "closes": 2}[b["estop"]], b["relay"], b["hz"]))
        for n, m in enumerate(self.motors):
            self._check(self._ask("C", struct.pack("<BBBHHHH", n, socket(m["port"], i["kind"]), 1, *self._fence(m))), m["name"], m["port"])
        for n, x in enumerate(self.lamps, len(self.motors)):
            self._check(self._ask("C", struct.pack("<BBBHHHH", n, socket(x["port"], i["kind"]), 2, 0, 4095, 0, 0)), x["name"], x["port"])
        self._ask("S", what="s")

    def _check(self, p: bytes, name: str, port: str) -> None:
        how = p[1] if len(p) > 1 else 9
        if how == 2 and port[:2] in ("1.", "2.", "3.", "4."):
            raise BoardError(f"{name}: servo board {port[0]} was not found. Check its data cable, its 5 V, and its address.")
        if how == 2:
            raise BoardError(f"{name}: the socket {port} cannot be used on this board.")
        if how:
            raise BoardError(f"{name}: the board did not accept its settings ({how}).")

    def close(self) -> None:
        if self.s is not None:
            try:
                self.s.close()
            except OSError:
                pass
            self.s = None

    def _fence(self, m: dict) -> list[int]:
        """The ends, the rest and the greatest speed of a motor: the board itself keeps to them as well."""
        s = servos.BY_ID[m["servo"]]
        return [round(x) for x in (*m["ends"], min(m["ends"][1], max(m["ends"][0], m["rest"])), max(50, min(60000, (m["speed"] or s.speed) * s.per_degree * 1.5)))]

    def change(self, motors: list[dict]) -> None:
        old, self.motors = self.motors, motors
        for n, (a, b) in enumerate(zip(old, motors, strict=True)):
            if self._fence(a) != self._fence(b):
                self._check(self._ask("E", struct.pack("<BHHHH", n, *self._fence(b))), b["name"], b["port"])

    # ------------------------------------------------------------ movement
    def go(self) -> dict[str, float]:
        p = self._ask("G")
        if p[1] == 2:
            raise BoardError("The emergency stop button is pressed. Release it first.")
        if p[1]:
            raise BoardError("The board has started again. Please try once more.")
        return {}

    def off(self) -> None:
        self._ask("R")

    def halt(self) -> None:
        self._write(frame("X") * 2)  # twice, in case one is damaged on the way

    def send(self, motors: dict[str, float | None], lamps: dict[str, float]) -> None:
        self.seq = (self.seq + 1) & 255
        v = [0 if (x := motors.get(m["id"])) is None else round(x) for m in self.motors] + [round(min(1, max(0, lamps.get(x["id"], 0))) * 4095) for x in self.lamps]
        self._write(frame("M", struct.pack(f"<B{len(v)}H", self.seq, *v)))

    def read(self) -> Reading:
        self._hear()
        if time.monotonic() - self.heard > 1.5:
            raise BoardError("The board does not answer any more. Check its USB cable.")
        if self.last.trouble == "restarted":
            raise BoardError("The board has started again. Is its supply strong enough?")
        return self.last

    def name_it(self, eight: bytes) -> None:
        self._ask("I", eight[:8].ljust(8, b"\0"))

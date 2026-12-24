"""Motors on a data line: Feetech STS/SMS (for example STS3215) and ROBOTIS Dynamixel X. They tell where they are, how hard they push and how warm they are."""

from __future__ import annotations

import logging
import struct
import time

from . import BoardError, Driver, Reading, locate, ports, serial_open

log = logging.getLogger("openavatar.boards")
STEPS = 4096 / 360  # both makers divide a turn into 4096 steps


class Bus(Driver):
    """What the two have in common."""

    feels = True
    maker = ""

    def open(self) -> None:
        port = locate(self.board) or next((p["port"] for p in ports() if p["kind"] == self.board["kind"]), "")
        if not port:
            raise BoardError(f"No adapter for {self.maker} motors was found. Connect it with its USB cable.")
        self.s = serial_open(port, self.board["baud"], 0.02)
        self.info, self.state, self.turn, self.missed = {"port": port, "name": f"{self.maker} motors"}, "off", 0, {}
        self.ids = {}
        for m in self.motors:
            if not m["port"].isdigit() or not 0 < int(m["port"]) < 253:
                raise BoardError(f"{m['name']}: type the number (ID) of the motor, 1 to 252.")
            self.ids[m["id"]] = int(m["port"])
        silent = [m["name"] for m in self.motors if not self._try(lambda n=self.ids[m["id"]]: self.ping(n))]
        if silent and len(silent) == len(self.motors):
            raise BoardError(f"No motor answers. Check the supply of the motors, the data line, and the speed ({self.board['baud']} baud).")
        if silent:
            raise BoardError(f"{', '.join(silent)}: this motor does not answer. Check its plug and its number.")
        self.now: dict[str, dict[str, float]] = {}
        self.before: dict[str, int] = {}
        for i in self.ids.values():
            self.prepare(i)

    def close(self) -> None:
        try:
            self.s.close()
        except (AttributeError, OSError):
            pass

    def _try(self, f, times: int = 3):
        for _ in range(times):
            r = f()
            if r is not None:
                return r
        return None

    def _write(self, data: bytes) -> None:
        try:
            self.s.reset_input_buffer()
            self.s.write(data)
        except OSError as e:
            raise BoardError("The connection to the adapter was lost. Check its USB cable.") from e

    def _take(self, n: int, wait: float) -> bytes:
        out, end = b"", time.monotonic() + wait
        try:
            while len(out) < n and time.monotonic() < end:
                out += self.s.read(n - len(out))
        except OSError as e:
            raise BoardError("The connection to the adapter was lost. Check its USB cable.") from e
        return out

    # ------------------------------------------------------------ giving a motor its number
    def renumber(self, port: str, new: int, tell=lambda f, t: None) -> int:
        """New motors all have the number 1. This gives the only motor on the line another one. Returns its old number."""
        self.s = serial_open(port, self.board["baud"], 0.02)
        found = []
        for n, i in enumerate((1, *(x for x in range(253) if x != 1))):
            tell(n / 253, f"Looking for the motor, number {i}")
            if self.ping(i) is not None or (i < 20 and self.ping(i) is not None):
                found.append(i)
                if len(found) > 1:
                    raise BoardError(f"More than one motor answers (numbers {found[0]} and {found[1]}). Connect only the motor that gets a new number.")
        if not found:
            raise BoardError(f"No motor answers. Check its supply, the data line, and the speed ({self.board['baud']} baud).")
        if found[0] != new:
            self.write_id(found[0], new)
            time.sleep(0.05)
            if self._try(lambda: self.ping(new)) is None:
                raise BoardError("The motor did not take its new number. Please try again.")
        return found[0]

    # what the makers do differently
    def write_id(self, old: int, new: int) -> None: ...
    def ping(self, i: int): ...
    def prepare(self, i: int) -> None: ...
    def torque(self, on: bool) -> None: ...
    def goals(self, want: list[tuple[int, int, int]]) -> None: ...
    def facts(self, i: int) -> dict[str, float] | None: ...

    def go(self) -> dict[str, float]:
        at = {}
        for m in self.motors:
            f = self._try(lambda n=self.ids[m["id"]]: self.facts(n))
            if f is None:
                raise BoardError(f"{m['name']}: this motor does not answer any more.")
            self.now[m["id"]] = f
            at[m["id"]] = f["pos"]
        self.before = {k: round(v * STEPS) for k, v in at.items()}
        self.goals([(self.ids[k], v, 200) for k, v in self.before.items()])  # its present place as its goal, or it would jump
        self.torque(True)
        self.goals([(self.ids[k], v, 200) for k, v in self.before.items()])
        self.state = "on"
        return at

    def off(self) -> None:
        self.torque(False)
        self.state = "off"

    def halt(self) -> None:
        for _ in range(2):
            self.torque(False)
        self.state = "halted"

    def send(self, motors: dict[str, float | None], lamps: dict[str, float]) -> None:
        if self.state != "on":
            return
        out = []
        for k, i in self.ids.items():
            if (v := motors.get(k)) is None:
                continue
            goal = min(4095, max(0, round(v * STEPS)))
            pace = abs(goal - self.before.get(k, goal)) * 50  # steps per second that bring it there by the next order
            self.before[k] = goal
            out.append((i, goal, max(60, round(pace * 1.25))))
        if out:
            self.goals(out)

    def read(self) -> Reading:
        """One motor in each round."""
        trouble = ""
        if self.motors:
            m = self.motors[self.turn % len(self.motors)]
            self.turn += 1
            f = self.facts(self.ids[m["id"]])
            if f is None:
                self.missed[m["id"]] = self.missed.get(m["id"], 0) + 1
            else:
                self.missed.pop(m["id"], None)
                self.now[m["id"]] = f
        lost = [m["name"] for m in self.motors if self.missed.get(m["id"], 0) >= 5]
        if lost:
            trouble = f"{', '.join(lost)}: this motor does not answer any more."
        hurt = [m["name"] for m in self.motors if self.now.get(m["id"], {}).get("error")]
        if hurt:
            trouble = f"{', '.join(hurt)}: this motor has switched itself off because of overload or heat. Switch its supply off and on again."
        return Reading(state=self.state, trouble=trouble, motors={k: dict(v) for k, v in self.now.items()})


class Feetech(Bus):
    maker = "Feetech"

    @staticmethod
    def _packet(i: int, order: int, params: bytes = b"") -> bytes:
        body = bytes((i, len(params) + 2, order)) + params
        return b"\xff\xff" + body + bytes((~sum(body) & 255,))

    def _ask(self, i: int, order: int, params: bytes, n: int) -> bytes | None:
        q = self._packet(i, order, params)
        self._write(q)
        r = self._take(6 + n, 0.012)
        if r.startswith(q):  # some adapters repeat what they have sent
            r = r[len(q) :] + self._take(6 + n - len(r) + len(q), 0.012)
        if len(r) < 6 + n or r[:2] != b"\xff\xff" or r[2] != i or ~sum(r[2 : 5 + n]) & 255 != r[5 + n]:
            return None
        return r[4 : 5 + n]  # status, then the data

    def ping(self, i: int):
        return self._ask(i, 0x01, b"", 0)

    def prepare(self, i: int) -> None:
        self._write(self._packet(i, 0x03, bytes((55, 1))))  # its lasting memory stays locked
        self._take(6, 0.01)

    def write_id(self, old: int, new: int) -> None:
        for i, address, value in ((old, 55, 0), (old, 5, new), (new, 55, 1)):  # open its lasting memory, write, close it again
            self._write(self._packet(i, 0x03, bytes((address, value))))
            self._take(6, 0.03)

    def _all(self, address: int, each: list[tuple[int, bytes]]) -> None:
        self._write(self._packet(0xFE, 0x83, bytes((address, len(each[0][1]))) + b"".join(bytes((i,)) + d for i, d in each)))

    def torque(self, on: bool) -> None:
        self._all(40, [(i, bytes((on,))) for i in self.ids.values()])

    def goals(self, want: list[tuple[int, int, int]]) -> None:
        self._all(41, [(i, struct.pack("<BHHH", 0, goal, 0, min(3400, pace))) for i, goal, pace in want])

    def facts(self, i: int) -> dict[str, float] | None:
        r = self._ask(i, 0x02, bytes((56, 10)), 10)
        if r is None:
            return None
        pos, _speed, load, volts, temp, _w, status = struct.unpack("<HHHBBBB", r[1:11])
        return {"pos": (-(pos & 0x7FFF) if pos & 0x8000 else pos) / STEPS, "load": (load & 0x3FF) / 10, "volts": volts / 10, "temp": temp, "error": float((r[0] | status) & 0b100100)}


def _crc(data: bytes) -> int:
    c = 0
    for b in data:
        c ^= b << 8
        for _ in range(8):
            c = ((c << 1) ^ 0x8005 if c & 0x8000 else c << 1) & 0xFFFF
    return c


class Dynamixel(Bus):
    maker = "Dynamixel"

    @staticmethod
    def packet(i: int, order: int, params: bytes = b"") -> bytes:
        body = (bytes((order,)) + params).replace(b"\xff\xff\xfd", b"\xff\xff\xfd\xfd")
        p = b"\xff\xff\xfd\x00" + bytes((i,)) + struct.pack("<H", len(body) + 2) + body
        return p + struct.pack("<H", _crc(p))

    def _ask(self, i: int, order: int, params: bytes, n: int) -> bytes | None:
        self._write(self.packet(i, order, params))
        r = self._take(11 + n, 0.02 if self.board["baud"] > 100000 else 0.035)
        at = r.find(b"\xff\xff\xfd\x00")
        if at < 0:
            return None
        r = r[at:] + (self._take(at, 0.01) if at else b"")
        if len(r) < 11 + n or r[4] != i or r[7] != 0x55:
            return None
        size = 7 + struct.unpack("<H", r[5:7])[0]
        r += self._take(size - len(r), 0.01)
        if len(r) < size or struct.unpack("<H", r[size - 2 : size])[0] != _crc(r[: size - 2]):
            return None
        return r[8 : size - 2].replace(b"\xff\xff\xfd\xfd", b"\xff\xff\xfd")  # error, then the data

    def ping(self, i: int):
        return self._ask(i, 0x01, b"", 3)

    def _put(self, i: int, address: int, data: bytes) -> bytes | None:
        return self._ask(i, 0x03, struct.pack("<H", address) + data, 0)

    def write_id(self, old: int, new: int) -> None:
        self._try(lambda: self._put(old, 64, b"\0"))
        self._put(old, 7, bytes((new,)))

    def prepare(self, i: int) -> None:
        self._try(lambda: self._put(i, 64, b"\0"))  # torque off: only then may the mode be changed
        mode = self._try(lambda: self._ask(i, 0x02, struct.pack("<HH", 11, 1), 1))
        if mode is not None and mode[1] != 3:
            self._try(lambda: self._put(i, 11, b"\x03"))

    def _all(self, address: int, each: list[tuple[int, bytes]]) -> None:
        self._write(self.packet(0xFE, 0x83, struct.pack("<HH", address, len(each[0][1])) + b"".join(bytes((i,)) + d for i, d in each)))

    def torque(self, on: bool) -> None:
        if on:
            self._all(98, [(i, b"\0") for i in self.ids.values()])
        self._all(64, [(i, bytes((on,))) for i in self.ids.values()])
        if on:
            self._all(98, [(i, bytes((25,))) for i in self.ids.values()])  # they stop by themselves if we fall silent for half a second

    def goals(self, want: list[tuple[int, int, int]]) -> None:
        self._all(112, [(i, struct.pack("<II", max(1, round(pace * 60 / 4096 / 0.229)), goal)) for i, goal, pace in want])

    def facts(self, i: int) -> dict[str, float] | None:
        r = self._ask(i, 0x02, struct.pack("<HH", 126, 21), 21)
        if r is None or len(r) < 22:
            return None
        load, _speed, pos = struct.unpack("<hii", r[1:11])
        volts, temp = struct.unpack("<HB", r[19:22])
        return {"pos": pos / STEPS, "load": abs(load) / 10, "volts": volts / 10, "temp": temp, "error": float(r[0] & 0x80)}

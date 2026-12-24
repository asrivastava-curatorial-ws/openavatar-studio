"""Pololu Maestro, the ready-made servo controllers with 6, 12, 18 or 24 channels. Compact protocol; positions in quarter microseconds."""

from __future__ import annotations

import time

from . import BoardError, Driver, Reading, locate, ports, serial_open

SILENT = "The Maestro does not answer. In the program Maestro Control Center, under Serial Settings, choose “USB Dual Port” and apply the settings."


class Maestro(Driver):
    def open(self) -> None:
        port = locate(self.board) or next((p["port"] for p in ports() if p["kind"] == "maestro"), "")
        if not port:
            raise BoardError("No Maestro was found. Connect it with its USB cable.")
        self.s = serial_open(port, 115200, 0.2)
        self.last, self.state, self.trouble, self.polled = {}, "off", "", 0.0
        name = next((p["name"] for p in ports() if p["port"] == port), "Pololu Maestro")
        self.size = int(name.split()[-1]) if name.split()[-1].isdigit() else 24
        self.info = {"port": port, "name": name}
        for x in [*self.motors, *self.lamps]:
            if not x["port"].isdigit() or int(x["port"]) >= self.size:
                raise BoardError(f"{x['name']}: this Maestro has the channels 0 to {self.size - 1}.")
        self._errors()

    def close(self) -> None:
        try:
            self.s.close()
        except (AttributeError, OSError):
            pass

    def _write(self, data: bytes) -> None:
        try:
            self.s.write(data)
        except OSError as e:
            raise BoardError("The connection to the Maestro was lost. Check its USB cable.") from e

    def _errors(self) -> int:
        try:
            self.s.reset_input_buffer()
            self._write(b"\xa1")
            r = self.s.read(2)
        except OSError as e:
            raise BoardError("The connection to the Maestro was lost. Check its USB cable.") from e
        if len(r) != 2:
            raise BoardError(SILENT)
        return r[0] | r[1] << 8

    def _set(self, want: dict[int, int]) -> None:
        new = {c: v for c, v in want.items() if self.last.get(c) != v}
        self.last.update(new)
        out, run = b"", []
        for c in [*sorted(new), None]:
            if run and (c is None or c != run[-1] + 1 or self.size < 12):
                if len(run) > 1:
                    out += bytes((0x9F, len(run), run[0])) + b"".join(bytes((new[x] & 127, new[x] >> 7 & 127)) for x in run)
                else:
                    out += bytes((0x84, run[0], new[run[0]] & 127, new[run[0]] >> 7 & 127))
                run = []
            if c is not None:
                run.append(c)
        if out:
            self._write(out)

    def go(self) -> dict[str, float]:
        self.last = {}
        self.state = "on"
        return {}

    def off(self) -> None:
        self.last = {}
        self._set({int(m["port"]): 0 for m in self.motors})  # 0: no pulses
        self.state = "off"

    def halt(self) -> None:
        self.off()
        self.state = "halted"

    def send(self, motors: dict[str, float | None], lamps: dict[str, float]) -> None:
        want = {int(x["port"]): 8000 if lamps.get(x["id"], 0) > 0.5 else 4000 for x in self.lamps}  # an output is on from 1500 microseconds
        if self.state == "on":
            want |= {int(m["port"]): 0 if (v := motors.get(m["id"])) is None else round(v * 4) for m in self.motors}
        self._set(want)

    def read(self) -> Reading:
        now = time.monotonic()
        if now - self.polled > 1.0:
            self.polled = now
            self.trouble = "The Maestro reports damaged orders on its cable." if self._errors() & 0b11111 else ""
        return Reading(state=self.state, trouble=self.trouble)

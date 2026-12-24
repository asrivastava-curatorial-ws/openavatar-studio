"""Your own controller, over the network. Every motor and lamp has an address, for example /figure/jaw, and gets a number from 0 to 1 (OSC, UDP)."""

from __future__ import annotations

import socket
import struct

from . import BoardError, Driver, Reading


def _text(s: str) -> bytes:
    raw = s.encode() + b"\0"
    return raw + b"\0" * (-len(raw) % 4)


def message(address: str, value: float) -> bytes:
    return _text(address) + b",f\0\0" + struct.pack(">f", value)


class Osc(Driver):
    def open(self) -> None:
        for x in [*self.motors, *self.lamps]:
            if not x["port"].startswith("/"):
                raise BoardError(f"{x['name']}: type an OSC address that begins with a slash, for example /figure/jaw.")
        self.to = (self.board["host"] or "127.0.0.1", self.board["net_port"] or 9000)
        self.s, self.state = socket.socket(socket.AF_INET, socket.SOCK_DGRAM), "off"
        self.info = {"port": f"{self.to[0]}:{self.to[1]}", "name": "Own controller (OSC)"}

    def close(self) -> None:
        try:
            self.s.close()
        except (AttributeError, OSError):
            pass

    def _out(self, items: list[tuple[str, float]]) -> None:
        body = b"#bundle\0" + struct.pack(">Q", 1)  # a bundle: everything belongs to the same moment
        for address, value in items:
            m = message(address, value)
            body += struct.pack(">I", len(m)) + m
        try:
            self.s.sendto(body, self.to)
        except OSError as e:
            raise BoardError(f"Nothing can be sent to {self.to[0]}: {e.strerror or e}. Check the network cable and the address.") from e

    def go(self) -> dict[str, float]:
        self.state = "on"
        self._out([("/figure/on", 1.0)])
        return {}

    def off(self) -> None:
        self.state = "off"
        self._out([("/figure/on", 0.0)])

    def halt(self) -> None:
        self.state = "halted"
        self._out([("/figure/stop", 1.0), ("/figure/on", 0.0)])

    def send(self, motors: dict[str, float | None], lamps: dict[str, float]) -> None:
        items = [(x["port"], min(1.0, max(0.0, lamps.get(x["id"], 0)))) for x in self.lamps]
        if self.state == "on":
            items += [(m["port"], v / 100) for m in self.motors if (v := motors.get(m["id"])) is not None]
        if items:
            self._out(items)

    def read(self) -> Reading:
        return Reading(state=self.state)

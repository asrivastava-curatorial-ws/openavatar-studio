"""Lighting cables: DMX through an Enttec USB Pro, or Art-Net over the network. For lamps, fog, and controllers of large figures that listen to DMX.

A socket is a channel, 1 to 512, or two of them for fine movements: "10/11" is the coarse and the fine half. There is no way to let go of a motor
over DMX: when the figure stops, the last values stay. Such machines need an emergency stop of their own.
"""

from __future__ import annotations

import re
import socket
import struct

from . import BoardError, Driver, Reading, locate, ports, serial_open


class Dmx(Driver):
    def _begin(self) -> None:
        self.data, self.state = bytearray(512), "off"
        self.at = {}
        for x in [*self.motors, *self.lamps]:
            m = re.fullmatch(r"(\d{1,3})(?:/(\d{1,3}))?", x["port"])
            c = [int(v) for v in m.groups() if v] if m else []
            if not c or not all(1 <= v <= 512 for v in c):
                raise BoardError(f"{x['name']}: type a DMX channel, 1 to 512, or two for fine movement, for example 10/11.")
            self.at[x["id"]] = c

    def _put(self, x: str, share: float) -> None:
        c, share = self.at[x], min(1.0, max(0.0, share))
        if len(c) == 2:
            v = round(share * 65535)
            self.data[c[0] - 1], self.data[c[1] - 1] = v >> 8, v & 255
        else:
            self.data[c[0] - 1] = round(share * 255)

    def go(self) -> dict[str, float]:
        self.state = "on"
        return {}

    def off(self) -> None:
        self.state = "off"

    def halt(self) -> None:
        self.state = "halted"

    def send(self, motors: dict[str, float | None], lamps: dict[str, float]) -> None:
        for x in self.lamps:
            self._put(x["id"], lamps.get(x["id"], 0))
        if self.state == "on":
            for m in self.motors:
                if (v := motors.get(m["id"])) is not None:
                    self._put(m["id"], v / 100)
        self.out(bytes(self.data))

    def out(self, data: bytes) -> None: ...

    def read(self) -> Reading:
        return Reading(state=self.state)


class DmxPro(Dmx):
    def open(self) -> None:
        self._begin()
        port = locate(self.board) or next((p["port"] for p in ports() if p["kind"] == "dmxpro" or "DMX" in p["name"]), "")
        if not port:
            raise BoardError("No DMX adapter was found. Connect it, then choose its USB port.")
        self.s = serial_open(port, 57600)
        self.info = {"port": port, "name": "Enttec DMX USB Pro"}

    def close(self) -> None:
        try:
            self.s.close()
        except (AttributeError, OSError):
            pass

    def out(self, data: bytes) -> None:
        try:
            self.s.write(b"\x7e\x06" + struct.pack("<H", len(data) + 1) + b"\0" + data + b"\xe7")
        except OSError as e:
            raise BoardError("The connection to the DMX adapter was lost. Check its USB cable.") from e


class ArtNet(Dmx):
    def open(self) -> None:
        self._begin()
        self.to = (self.board["host"] or "255.255.255.255", self.board["net_port"] or 6454)
        self.s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        self.n, self.info = 0, {"port": f"{self.to[0]}, universe {self.board['universe']}", "name": "Art-Net"}

    def close(self) -> None:
        try:
            self.s.close()
        except (AttributeError, OSError):
            pass

    def out(self, data: bytes) -> None:
        self.n = self.n % 255 + 1
        u = self.board["universe"]
        try:
            self.s.sendto(b"Art-Net\0" + struct.pack("<H", 0x5000) + bytes((0, 14, self.n, 0, u & 255, u >> 8 & 127)) + struct.pack(">H", len(data)) + data, self.to)
        except OSError as e:
            raise BoardError(f"Nothing can be sent to {self.to[0]}: {e.strerror or e}. Check the network cable and the address.") from e

"""A board that only exists here: everything can be tried without any hardware."""

from __future__ import annotations

from . import Driver, Reading


class Simulated(Driver):
    def open(self) -> None:
        self.info = {"name": "Simulated board"}
        self.state = "off"

    def go(self) -> dict[str, float]:
        self.state = "on"
        return {}

    def off(self) -> None:
        self.state = "off"

    def halt(self) -> None:
        self.state = "halted"

    def send(self, motors: dict[str, float | None], lamps: dict[str, float]) -> None:
        self.motors_now = motors

    def read(self) -> Reading:
        return Reading(state=self.state)

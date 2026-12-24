"""Motors that are easy to buy, with what a plan and a gentle movement need to know about them. Figures from the makers' data sheets."""

from __future__ import annotations

from dataclasses import asdict, dataclass


@dataclass(frozen=True)
class Servo:
    id: str
    name: str
    about: str
    kind: str  # "pwm": pulses · "feetech", "dynamixel": a data line · "other"
    deg: float  # full travel
    lo: float  # position at the lower and upper end: microseconds, or degrees for motors with a data line
    hi: float
    speed: float  # degrees per second at no load
    torque: float  # kg·cm
    stall: float  # ampere when it is blocked
    volts: str
    lag: int  # ms from the order until the motor visibly moves, with its pulse
    direct: bool = False  # so hungry that its supply wires must not run over the small servo board

    @property
    def per_degree(self) -> float:
        return (self.hi - self.lo) / self.deg

    @property
    def middle(self) -> float:
        return (self.lo + self.hi) / 2


SERVOS = [
    Servo("sg90", "SG90 (micro, plastic gears)", "Good enough for a test on the table", "pwm", 180, 500, 2400, 600, 1.8, 0.7, "4.8–6 V", 45),
    Servo("mg90s", "MG90S (micro, metal gears)", "Eyes, eyelids, brows, lips", "pwm", 180, 500, 2400, 600, 2.2, 0.7, "4.8–6 V", 45),
    Servo("mg996r", "MG996R (standard)", "Jaw, wrists, fingers", "pwm", 180, 500, 2500, 400, 11, 2.5, "4.8–7.2 V", 60, True),
    Servo("ds3225", "DS3225, 25 kg·cm (strong)", "Neck, elbows. Buy the 180° version", "pwm", 180, 500, 2500, 400, 26, 2.9, "4.8–6.8 V", 65, True),
    Servo("ds5160", "DS5160, 60 kg·cm (large)", "Shoulders, body. Buy the 180° version", "pwm", 180, 500, 2500, 350, 58, 4.1, "6–8.4 V", 80, True),
    Servo("pwm270", "Any servo with 270° travel", "", "pwm", 270, 500, 2500, 350, 25, 2.9, "", 65, True),
    Servo("sts3215", "Feetech STS3215 (data line)", "Reports position, load and temperature", "feetech", 360, 0, 360, 270, 19.5, 2.7, "6–7.4 V", 30, True),
    Servo("xl430", "Dynamixel XL430-W250 (data line)", "Reports position, load and temperature", "dynamixel", 360, 0, 360, 340, 14, 1.4, "11.1 V", 25, True),
    Servo("dynamixel", "Other Dynamixel X (data line)", "", "dynamixel", 360, 0, 360, 300, 30, 2.5, "12 V", 25, True),
    Servo("other", "Something else", "A motor behind a lighting controller, or your own controller", "other", 100, 0, 100, 100, 0, 0, "", 100, True),
]
BY_ID = {s.id: s for s in SERVOS}


def public() -> list[dict]:
    return [asdict(s) for s in SERVOS]


def convert(value: float, old: Servo, new: Servo) -> float:
    """The same angle for another motor: 90° from the middle stays 90° from the middle."""
    return new.middle + (value - old.middle) / old.per_degree * new.per_degree


SUPPLIES = (3, 5, 10, 15, 20, 30, 40, 60, 80, 100)


def supply(servos: list[Servo]) -> dict:
    """How strong the motor supply should be. Motors never all push against a wall at once; two fifths of the sum covers lively scenes."""
    total = sum(s.stall for s in servos)
    want = max(0.4 * total, 1.3 * max((s.stall for s in servos), default=0))
    return {"stall": round(total, 1), "amps": next((a for a in SUPPLIES if a >= want), round(want))}

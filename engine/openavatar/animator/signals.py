"""What an avatar can move. Displays report these values many times a second, and every motor follows one or more of them.

Left and right are always the figure's own. Arms count from hanging down with the thumb forward; both sides count the same way,
so that one motor set-up can be mirrored. `ui/src/avatars/signals.ts` has the same list in the same order; a test compares them.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Signal:
    id: str
    name: str
    group: str
    lo: float
    hi: float
    rest: float
    low: str  # what the lower end looks like, in the words of the calibration page
    high: str
    unit: str = ""  # "°" or nothing: a share of the full movement


def _arm(side: str, s: str) -> list[Signal]:
    g = f"{side} arm"
    n = side.lower()
    return [
        Signal(f"forward{s}", f"{side} arm forward", g, -40, 170, 2, "the arm points 40° backwards", "the arm is raised to the front, above the head", "°"),
        Signal(f"out{s}", f"{side} arm to the side", g, -10, 170, 8, "the arm touches the body", "the arm is raised sideways, above the head", "°"),
        Signal(f"twist{s}", f"{side} upper arm turns", g, -90, 90, 10, "the bent forearm points outwards", "the bent forearm lies across the body", "°"),
        Signal(f"elbow{s}", f"{side} elbow", g, 0, 150, 18, "the arm is straight", "the arm is fully bent", "°"),
        Signal(f"fore{s}", f"{side} forearm turns", g, -90, 90, 0, "the palm looks up", "the palm looks down", "°"),
        Signal(f"wrist{s}", f"{side} wrist", g, -80, 80, 0, "the hand is bent backwards", "the hand is bent towards the palm", "°"),
        Signal(f"side{s}", f"{side} wrist sideways", g, -35, 35, 0, "the hand is bent towards the little finger", "the hand is bent towards the thumb", "°"),
        *(Signal(f"{f}{s}", f"{side} {name}", g, 0, 1, 0.2, f"the {n} {name} is straight", f"the {n} {name} is closed")
          for f, name in (("thumb", "thumb"), ("index", "index finger"), ("middle", "middle finger"), ("ring", "ring finger"), ("little", "little finger"))),
    ]


SIGNALS: list[Signal] = [
    Signal("jaw", "Jaw", "Mouth", 0, 1, 0, "the mouth is closed", "the mouth is wide open"),
    Signal("wide", "Mouth corners apart", "Mouth", 0, 1, 0, "the mouth corners are at rest", "the mouth corners are pulled apart, as in “ee”"),
    Signal("round", "Lips rounded", "Mouth", 0, 1, 0, "the lips are at rest", "the lips are pushed forward, as in “oo”"),
    Signal("upper", "Upper lip", "Mouth", 0, 1, 0, "the upper lip is at rest", "the upper lip is raised"),
    Signal("lower", "Lower lip", "Mouth", 0, 1, 0, "the lower lip is at rest", "the lower lip is lowered"),
    Signal("press", "Lips pressed", "Mouth", 0, 1, 0, "the lips touch lightly", "the lips are pressed together, as in “m”"),
    Signal("smile", "Smile", "Mouth", -1, 1, 0, "the mouth corners hang", "a broad smile"),
    Signal("lidL", "Left eyelid", "Eyes", 0, 1, 0, "the left eye is open", "the left eye is closed"),
    Signal("lidR", "Right eyelid", "Eyes", 0, 1, 0, "the right eye is open", "the right eye is closed"),
    Signal("browL", "Left eyebrow", "Eyes", -1, 1, 0, "the left eyebrow is lowered", "the left eyebrow is raised"),
    Signal("browR", "Right eyebrow", "Eyes", -1, 1, 0, "the right eyebrow is lowered", "the right eyebrow is raised"),
    Signal("eyeX", "Eyes left and right", "Eyes", -35, 35, 0, "the eyes look to the figure's right", "the eyes look to the figure's left", "°"),
    Signal("eyeY", "Eyes up and down", "Eyes", -25, 25, 0, "the eyes look down", "the eyes look up", "°"),
    Signal("turn", "Head turns", "Head", -80, 80, 0, "the head is turned to the figure's right", "the head is turned to the figure's left", "°"),
    Signal("nod", "Head up and down", "Head", -45, 45, 0, "the chin is down", "the chin is up", "°"),
    Signal("tilt", "Head tilts", "Head", -35, 35, 0, "the head leans to the right shoulder", "the head leans to the left shoulder", "°"),
    Signal("bodyTurn", "Body turns", "Body", -40, 40, 0, "the body is turned to the figure's right", "the body is turned to the figure's left", "°"),
    Signal("bodyLean", "Body leans forward", "Body", -20, 30, 0, "the body leans back", "the body leans forward", "°"),
    Signal("bodyTilt", "Body tilts", "Body", -20, 20, 0, "the body leans to the figure's right", "the body leans to the figure's left", "°"),
    Signal("breath", "Breathing", "Body", 0, 1, 0.3, "breathed out", "breathed in"),
    *_arm("Left", "L"),
    *_arm("Right", "R"),
    Signal("voice", "Loudness of the voice", "What happens", 0, 1, 0, "silence", "loud"),
    Signal("listening", "Listens", "What happens", 0, 1, 0, "no", "yes"),
    Signal("thinking", "Thinks", "What happens", 0, 1, 0, "no", "yes"),
    Signal("speaking", "Speaks", "What happens", 0, 1, 0, "no", "yes"),
    Signal("awake", "Opening hours", "What happens", 0, 1, 1, "closed", "open"),
    Signal("visitor", "Somebody is there", "What happens", 0, 1, 0, "no", "yes"),
]
INDEX = {s.id: i for i, s in enumerate(SIGNALS)}
BY_ID = {s.id: s for s in SIGNALS}
REST = [s.rest for s in SIGNALS]
HAPPENS = [s.id for s in SIGNALS if s.group == "What happens"]  # for lamps, not for motors


def public() -> list[dict]:
    return [{"id": s.id, "name": s.name, "group": s.group, "lo": s.lo, "hi": s.hi, "rest": s.rest, "low": s.low, "high": s.high, "unit": s.unit} for s in SIGNALS]

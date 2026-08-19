"""Feature extraction from MediaPipe hand landmarks.

The important idea in this file is `aperture()`: a *scale-invariant* measure of
how open the hand is. Squeezing a bag-valve-mask is a periodic open/close, so
aperture over time is the raw signal we later band-pass to recover ventilation
rate. Normalising by hand scale is what stops the estimate drifting when the
trainee leans toward or away from the camera.
"""
from __future__ import annotations

import json
import math
from collections import deque
from dataclasses import dataclass, asdict
from typing import Iterable, Optional, Sequence, Tuple

Point = Tuple[float, float]

WRIST = 0
MIDDLE_MCP = 9
FINGERTIPS = (8, 12, 16, 20)  # index, middle, ring, pinky tips

HEAD, TORSO, FEET = "HEAD", "TORSO", "FEET"


def _dist(a: Point, b: Point) -> float:
    return math.hypot(a[0] - b[0], a[1] - b[1])


def hand_scale(lm: Sequence[Point]) -> float:
    """Wrist -> middle-finger MCP. Proxy for apparent hand size."""
    return _dist(lm[WRIST], lm[MIDDLE_MCP])


def aperture(lm: Sequence[Point]) -> Optional[float]:
    """Mean wrist->fingertip distance, divided by hand scale.

    Returns roughly ~2.2 for a flat open hand and ~1.2 for a closed fist,
    independent of how far the hand is from the camera.
    """
    s = hand_scale(lm)
    if s < 1e-6:
        return None
    total = sum(_dist(lm[WRIST], lm[t]) for t in FINGERTIPS)
    return total / (len(FINGERTIPS) * s)


def centroid(lm: Sequence[Point]) -> Point:
    xs = [p[0] for p in lm]
    ys = [p[1] for p in lm]
    return (sum(xs) / len(xs), sum(ys) / len(ys))


# --------------------------------------------------------------------------
# Zones: click-to-calibrate regions on the towel. Deliberately NOT auto-detected
# -- a 20 second manual calibration has zero failure modes, and towel detection
# has many.
# --------------------------------------------------------------------------

@dataclass
class Zone:
    name: str
    x: float
    y: float
    r: float = 0.14

    def distance(self, p: Point) -> float:
        return math.hypot(p[0] - self.x, p[1] - self.y)

    def contains(self, p: Point) -> bool:
        return self.distance(p) <= self.r


class Zones:
    """HEAD / TORSO / FEET regions in normalised image coords."""

    ORDER = (HEAD, TORSO, FEET)

    def __init__(self, zones: Optional[dict] = None):
        self._zones: dict[str, Zone] = zones or {}

    @property
    def ready(self) -> bool:
        return all(n in self._zones for n in self.ORDER)

    def set(self, name: str, x: float, y: float, r: float = 0.14) -> None:
        self._zones[name] = Zone(name, x, y, r)

    def next_unset(self) -> Optional[str]:
        for n in self.ORDER:
            if n not in self._zones:
                return n
        return None

    def get(self, name: str) -> Optional[Zone]:
        return self._zones.get(name)

    def all(self) -> Iterable[Zone]:
        return self._zones.values()

    CAPTURE_RADIUS = 0.30

    def classify(self, p: Point, capture_radius: Optional[float] = None) -> Optional[str]:
        """Nearest zone within capture_radius, else None.

        Deliberately NOT "inside the drawn circle". Measured on real data
        (data/diagnostic.csv): while ventilating, the trainee's hands sit
        ABOVE the towel, which in 2D image space puts them well outside a
        0.14-radius circle centred on the towel. 669 of 871 squeeze frames
        classified as no-zone, so the ventilation gate could never open --
        and even with hands held still, 28% of baseline frames fell outside.

        The circles are a calibration aid for the human. The semantics that
        actually matter are "which part of the baby is this hand nearest to",
        which is a nearest-neighbour question, not a containment one. The cap
        only rejects hands that are nowhere near the towel at all.
        """
        cap = self.CAPTURE_RADIUS if capture_radius is None else capture_radius
        best, best_d = None, float("inf")
        for z in self._zones.values():
            d = z.distance(p)
            if d < best_d:
                best, best_d = z.name, d
        return best if best_d <= cap else None

    def clear(self) -> None:
        self._zones.clear()

    def to_dict(self) -> dict:
        return {n: asdict(z) for n, z in self._zones.items()}

    def save(self, path: str) -> None:
        with open(path, "w") as f:
            json.dump(self.to_dict(), f, indent=2)

    @classmethod
    def load(cls, path: str) -> "Zones":
        with open(path) as f:
            raw = json.load(f)
        return cls({n: Zone(**d) for n, d in raw.items()})


class MotionEnergy:
    """Variance of the hand centroid over a short window.

    Distinguishes 'hands resting on the baby' from 'hands actively drying or
    stimulating'. Without this, a stationary hand in the TORSO zone would score
    as drying.
    """

    def __init__(self, window_s: float = 0.5):
        self.window_s = window_s
        self._t: deque[float] = deque()
        self._p: deque[Point] = deque()

    def push(self, t: float, p: Optional[Point]) -> None:
        if p is None:
            return
        self._t.append(t)
        self._p.append(p)
        while self._t and (t - self._t[0]) > self.window_s:
            self._t.popleft()
            self._p.popleft()

    def value(self) -> float:
        if len(self._p) < 3:
            return 0.0
        xs = [p[0] for p in self._p]
        ys = [p[1] for p in self._p]
        mx, my = sum(xs) / len(xs), sum(ys) / len(ys)
        var = sum((x - mx) ** 2 + (y - my) ** 2 for x, y in zip(xs, ys)) / len(xs)
        return var

    def reset(self) -> None:
        self._t.clear()
        self._p.clear()

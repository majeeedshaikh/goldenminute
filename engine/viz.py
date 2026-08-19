"""Drawing helpers for the local OpenCV window and the MJPEG stream."""
from __future__ import annotations

from typing import Optional, Sequence

import cv2

from .features import Zones, HEAD, TORSO, FEET

ZONE_COLOR = {HEAD: (255, 180, 60), TORSO: (90, 220, 120), FEET: (200, 140, 255)}
GREEN = (80, 220, 120)
RED = (70, 70, 240)
WHITE = (245, 245, 245)
DIM = (150, 150, 150)

HAND_EDGES = [
    (0, 1), (1, 2), (2, 3), (3, 4),
    (0, 5), (5, 6), (6, 7), (7, 8),
    (5, 9), (9, 10), (10, 11), (11, 12),
    (9, 13), (13, 14), (14, 15), (15, 16),
    (13, 17), (17, 18), (18, 19), (19, 20), (0, 17),
]


def draw_zones(frame, zones: Zones, pending: Optional[str] = None):
    h, w = frame.shape[:2]
    for z in zones.all():
        c = ZONE_COLOR.get(z.name, WHITE)
        # draw the CAPTURE radius, not z.r -- the circle on screen should show
        # the region that actually classifies, otherwise it misleads during
        # calibration
        cv2.circle(frame, (int(z.x * w), int(z.y * h)),
                   int(Zones.CAPTURE_RADIUS * w), c, 1)
        cv2.circle(frame, (int(z.x * w), int(z.y * h)), 6, c, -1)
        cv2.putText(frame, z.name, (int(z.x * w) - 26, int(z.y * h) - int(z.r * w) - 8),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.5, c, 1, cv2.LINE_AA)
    if pending:
        cv2.putText(frame, f"click the {pending}", (16, h - 20),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.7, WHITE, 2, cv2.LINE_AA)
    return frame


def draw_hands(frame, observations: Sequence):
    h, w = frame.shape[:2]
    for obs in observations:
        pts = [(int(x * w), int(y * h)) for x, y in obs.landmarks]
        for a, b in HAND_EDGES:
            cv2.line(frame, pts[a], pts[b], (200, 200, 200), 1, cv2.LINE_AA)
        for p in pts:
            cv2.circle(frame, p, 2, (60, 200, 255), -1, cv2.LINE_AA)
    return frame


def draw_hud(frame, m: dict):
    h, w = frame.shape[:2]
    cv2.rectangle(frame, (0, 0), (w, 92), (24, 24, 28), -1)

    state = m.get("state", "IDLE")
    cv2.putText(frame, state, (16, 34), cv2.FONT_HERSHEY_SIMPLEX, 0.8, WHITE, 2, cv2.LINE_AA)

    rate = m.get("rate_bpm")
    if rate is None:
        cv2.putText(frame, "-- /min", (16, 74), cv2.FONT_HERSHEY_SIMPLEX, 0.9, DIM, 2, cv2.LINE_AA)
    else:
        col = GREEN if m.get("rate_in_band") else RED
        cv2.putText(frame, f"{rate:0.0f} /min", (16, 74),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.9, col, 2, cv2.LINE_AA)

    tsb = m.get("t_since_birth")
    if tsb is not None:
        col = GREEN if tsb <= 60 else RED
        cv2.putText(frame, f"T+{tsb:0.1f}s", (w - 150, 34),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.7, col, 2, cv2.LINE_AA)

    cv2.putText(frame, f"score {m.get('score', 0):0.0f}", (w - 150, 74),
                cv2.FONT_HERSHEY_SIMPLEX, 0.7, WHITE, 2, cv2.LINE_AA)

    steps = m.get("steps", {})
    x = 190
    for name in ("dried", "stimulated", "airway", "ventilating"):
        col = GREEN if steps.get(name) else DIM
        cv2.putText(frame, name[:4].upper(), (x, 34),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.5, col, 1, cv2.LINE_AA)
        x += 62
    return frame

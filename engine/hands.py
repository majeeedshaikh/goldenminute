"""MediaPipe Hands wrapper -- works on BOTH the legacy Solutions API
(mediapipe 0.10.x) and the newer Tasks API (mediapipe 1.x, where
mp.solutions was removed).

Kept deliberately thin: every other module works on plain (x, y) tuples and
knows nothing about MediaPipe, so this is the only file that has to change if
the upstream API moves again.
"""
from __future__ import annotations

import os
import urllib.request
from dataclasses import dataclass
from typing import List, Optional, Tuple

Point = Tuple[float, float]

MODEL_URL = (
    "https://storage.googleapis.com/mediapipe-models/hand_landmarker/"
    "hand_landmarker/float16/1/hand_landmarker.task"
)
MODEL_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data")
MODEL_PATH = os.path.join(MODEL_DIR, "hand_landmarker.task")


@dataclass
class HandObservation:
    landmarks: List[Point]   # 21 points, normalised 0..1
    label: str               # "Left" / "Right"
    score: float


def _ensure_model() -> str:
    """Download the Tasks model once, then run forever offline."""
    if os.path.exists(MODEL_PATH) and os.path.getsize(MODEL_PATH) > 1000:
        return MODEL_PATH
    os.makedirs(MODEL_DIR, exist_ok=True)
    print(f"downloading hand_landmarker.task -> {MODEL_PATH}")
    urllib.request.urlretrieve(MODEL_URL, MODEL_PATH)
    print("done. This is cached; the demo runs offline from here on.")
    return MODEL_PATH


class HandTracker:
    """api attribute is 'solutions' or 'tasks' -- useful when debugging."""

    def __init__(
        self,
        max_hands: int = 2,
        detection_confidence: float = 0.6,
        tracking_confidence: float = 0.5,
        model_complexity: int = 0,
    ):
        try:
            import mediapipe as mp
        except Exception as exc:  # pragma: no cover
            raise RuntimeError(
                "MediaPipe failed to import. Try: pip install --upgrade mediapipe"
            ) from exc

        self._mp = mp
        self.api: Optional[str] = None
        self._frame_idx = 0

        # --- preferred: legacy Solutions API (mediapipe 0.10.x) -----------
        if hasattr(mp, "solutions") and hasattr(mp.solutions, "hands"):
            self._hands = mp.solutions.hands.Hands(
                static_image_mode=False,
                max_num_hands=max_hands,
                model_complexity=model_complexity,
                min_detection_confidence=detection_confidence,
                min_tracking_confidence=tracking_confidence,
            )
            self.api = "solutions"
            return

        # --- fallback: Tasks API (mediapipe 1.x) --------------------------
        from mediapipe.tasks import python as mp_python
        from mediapipe.tasks.python import vision

        opts = vision.HandLandmarkerOptions(
            base_options=mp_python.BaseOptions(model_asset_path=_ensure_model()),
            running_mode=vision.RunningMode.VIDEO,
            num_hands=max_hands,
            min_hand_detection_confidence=detection_confidence,
            min_hand_presence_confidence=tracking_confidence,
            min_tracking_confidence=tracking_confidence,
        )
        self._landmarker = vision.HandLandmarker.create_from_options(opts)
        self.api = "tasks"

    # ------------------------------------------------------------------
    def process(self, frame_bgr) -> List[HandObservation]:
        import cv2

        rgb = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2RGB)

        if self.api == "solutions":
            rgb.flags.writeable = False
            res = self._hands.process(rgb)
            out: List[HandObservation] = []
            if not res.multi_hand_landmarks:
                return out
            handed = res.multi_handedness or []
            for i, hl in enumerate(res.multi_hand_landmarks):
                label, score = "Unknown", 0.0
                if i < len(handed) and handed[i].classification:
                    c = handed[i].classification[0]
                    label, score = c.label, float(c.score)
                out.append(HandObservation(
                    landmarks=[(float(p.x), float(p.y)) for p in hl.landmark],
                    label=label, score=score))
            return out

        # Tasks API: needs a monotonically increasing integer ms timestamp.
        # Derived from a frame counter, not wall clock -- a non-increasing
        # timestamp makes detect_for_video throw.
        mp = self._mp
        image = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
        self._frame_idx += 1
        ts_ms = int(self._frame_idx * (1000 / 30))
        res = self._landmarker.detect_for_video(image, ts_ms)

        out = []
        if not res.hand_landmarks:
            return out
        for i, lms in enumerate(res.hand_landmarks):
            label, score = "Unknown", 0.0
            if res.handedness and i < len(res.handedness) and res.handedness[i]:
                c = res.handedness[i][0]
                label = getattr(c, "category_name", "Unknown") or "Unknown"
                score = float(getattr(c, "score", 0.0))
            out.append(HandObservation(
                landmarks=[(float(p.x), float(p.y)) for p in lms],
                label=label, score=score))
        return out

    def close(self) -> None:
        try:
            if self.api == "solutions":
                self._hands.close()
            else:
                self._landmarker.close()
        except Exception:
            pass

"""Ties tracking, features, DSP, state machine and scoring into one object.

Everything downstream (the OpenCV window, the FastAPI service, Unity) consumes
the dict returned by `Processor.process()`. That dict IS the interface contract
in docs/contract.json -- keep them in sync.
"""
from __future__ import annotations

import json
import os
import time
import uuid
from typing import List, Optional, Tuple

from .cues import CueEngine, metronome_for
from .dsp import RateEstimator, RollingMean, RateEstimate, in_target_band
from .features import MotionEnergy, Zones, aperture, centroid
from .hands import HandTracker, HandObservation
from .scoring import score as score_summary
from .state import HBBStateMachine, State, Thresholds


class Processor:
    def __init__(
        self,
        zones: Optional[Zones] = None,
        thresholds: Optional[Thresholds] = None,
        session_dir: str = "data/sessions",
        rate_window_s: float = 5.0,
        smooth_window_s: float = 10.0,
    ):
        self.zones = zones or Zones()
        self.tracker = HandTracker()
        self.motion = MotionEnergy(window_s=0.5)
        self.sm = HBBStateMachine(thresholds)
        self.cues = CueEngine()
        self.smooth = RollingMean(smooth_window_s)
        self._rate_window_s = rate_window_s
        self._estimators: dict[str, RateEstimator] = {}
        self.session_dir = session_dir
        self.session_id: Optional[str] = None
        self.trainee: str = "unknown"
        os.makedirs(session_dir, exist_ok=True)

    # ------------------------------------------------------------------
    def _estimator(self, label: str) -> RateEstimator:
        if label not in self._estimators:
            self._estimators[label] = RateEstimator(window_s=self._rate_window_s)
        return self._estimators[label]

    def start_session(self, trainee: str = "unknown", t: Optional[float] = None) -> str:
        t = time.monotonic() if t is None else t
        self.trainee = trainee
        self.session_id = uuid.uuid4().hex[:10]
        for e in self._estimators.values():
            e.reset()
        self.smooth.reset()
        self.motion.reset()
        self.cues.reset()
        self.sm.start(t)
        return self.session_id

    def stop_session(self) -> Optional[str]:
        if self.session_id is None:
            return None
        self.sm.finish()
        summary = self.sm.summary()
        breakdown = score_summary(summary)
        payload = {
            "session_id": self.session_id,
            "trainee": self.trainee,
            "recorded_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "summary": summary,
            "score": breakdown.as_dict(),
        }
        path = os.path.join(self.session_dir, f"{self.session_id}.json")
        with open(path, "w") as f:
            json.dump(payload, f, indent=2)
        self.session_id = None
        return path

    # ------------------------------------------------------------------
    def process(
        self, frame_bgr, t: Optional[float] = None
    ) -> Tuple[dict, List[HandObservation]]:
        t = time.monotonic() if t is None else t
        obs = self.tracker.process(frame_bgr)

        best: Optional[RateEstimate] = None
        cents = []
        for o in obs:
            a = aperture(o.landmarks)
            c = centroid(o.landmarks)
            cents.append(c)
            est = self._estimator(o.label or "Unknown")
            est.push(t, a)
            r = est.estimate()
            # two hands, one bag: whichever hand carries the cleaner periodic
            # signal wins, so we never have to ask which hand squeezes.
            if r is not None and (best is None or r.confidence > best.confidence):
                best = r

        mean_c = None
        if cents:
            mean_c = (
                sum(c[0] for c in cents) / len(cents),
                sum(c[1] for c in cents) / len(cents),
            )
        self.motion.push(t, mean_c)
        motion = self.motion.value()
        zone = self.zones.classify(mean_c) if (mean_c and self.zones.ready) else None

        state = self.sm.update(t, zone, motion, best)

        if best is not None and state == State.VENTILATE:
            self.smooth.push(t, best.bpm)
        display_rate = self.smooth.value()

        summary = self.sm.summary()
        breakdown = score_summary(summary)

        metrics = {
            "t": round(t, 3),
            "state": state.value,
            "rate_bpm": None if display_rate is None else round(display_rate, 1),
            "rate_instant": None if best is None else round(best.bpm, 1),
            "rate_in_band": in_target_band(display_rate),
            "confidence": None if best is None else round(best.confidence, 3),
            "t_since_birth": None if self.sm.elapsed is None else round(self.sm.elapsed, 2),
            "t_first_ventilation": (
                None if summary["t_first_ventilation"] is None
                else round(summary["t_first_ventilation"], 2)
            ),
            "frac_in_band": summary["frac_in_band"],
            "steps": summary["steps"],
            "score": round(breakdown.total, 1),
            "score_breakdown": breakdown.as_dict(),
            "hands_visible": bool(obs),
            "zone": zone,
            "motion": round(motion, 6),
            "zones_ready": self.zones.ready,
            "session_id": self.session_id,
        }
        # Additive fields. Voice coaching is the primary feedback channel
        # during a drill -- the trainee's hands and eyes are both busy, so
        # anything that requires looking at a screen arrives too late.
        metrics["cue"] = self.cues.update(metrics)
        metrics["metronome"] = metronome_for(metrics)
        return metrics, obs

    def close(self) -> None:
        self.tracker.close()

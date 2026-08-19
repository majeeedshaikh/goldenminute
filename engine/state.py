"""Helping Babies Breathe state machine.

Design note that matters: ventilation detection is deliberately
STATE-INDEPENDENT. A trainee who skips drying and goes straight to the mask
must still be measured, with the skip recorded as a sequence error. A machine
that refused to detect ventilation until drying was complete would silently
hide the exact mistake we are trying to teach out of people.
"""
from __future__ import annotations

from dataclasses import dataclass, field, asdict
from enum import Enum
from typing import List, Optional, Tuple

from .dsp import RateEstimate
from .features import HEAD, TORSO, FEET


class State(str, Enum):
    IDLE = "IDLE"
    DRY = "DRY"
    STIMULATE = "STIMULATE"
    ASSESS = "ASSESS"
    VENTILATE = "VENTILATE"
    DONE = "DONE"


@dataclass
class Thresholds:
    motion_min: float = 4e-4     # centroid variance -> "hands are working"
    dry_hold_s: float = 2.0
    stim_hold_s: float = 1.5
    airway_hold_s: float = 1.0
    # Calibrated on simulated streams (n=1536 positive / 1152 negative):
    # positives -- 42/50/58 bpm plus shallow squeezes, amplitude p1 = 0.066
    # negatives -- still hands, drying motion, fidgeting, amplitude max = 0.049
    # At these gates: 100% detection, 0% false trigger, before the 0.8s hold.
    # Calibrated on REAL hand data (data/diagnostic.csv, n=636 squeeze /
    # 656 baseline). Simulated sine waves gave confidence 0.79-0.82; a real
    # hand is not a pure sine, so spectral power spreads and confidence falls
    # to ~0.61 -- barely above the old 0.60 gate, which is why nothing was
    # ever detected. Amplitude does essentially all the discrimination
    # (baseline 0.050 vs squeeze 0.260); confidence is kept only as a sanity
    # floor against high-amplitude broadband flailing.
    # At these gates: 78.5% per-frame detection, 1.7% false.
    vent_conf_min: float = 0.35
    vent_amp_min: float = 0.10
    vent_decay: float = 1.5      # accumulator decay per dt on a missed frame
    vent_hold_s: float = 0.8     # sustained before we call it ventilation
    session_max_s: float = 120.0


@dataclass
class Steps:
    dried: bool = False
    stimulated: bool = False
    airway: bool = False
    ventilating: bool = False

    def as_dict(self) -> dict:
        return asdict(self)


class HBBStateMachine:
    def __init__(self, thresholds: Optional[Thresholds] = None):
        self.th = thresholds or Thresholds()
        self.reset()

    # ------------------------------------------------------------------
    def reset(self) -> None:
        self.state = State.IDLE
        self.t0: Optional[float] = None
        self._last_t: Optional[float] = None
        self.steps = Steps()
        self.t_first_ventilation: Optional[float] = None
        self.dried_before_ventilation = False
        self.vent_time = 0.0
        self.vent_time_in_band = 0.0
        self.rate_samples: List[Tuple[float, float]] = []
        self._vent_active = False
        self._last_sample_t = -1.0
        self._dry_run = 0.0
        self._stim_run = 0.0
        self._airway_run = 0.0
        self._vent_run = 0.0

    def start(self, t: float) -> None:
        """The 'birth' event. Everything is timed from here."""
        self.reset()
        self.t0 = t
        self._last_t = t
        self.state = State.DRY

    def finish(self) -> None:
        if self.state != State.IDLE:
            self.state = State.DONE

    # ------------------------------------------------------------------
    @property
    def elapsed(self) -> Optional[float]:
        if self.t0 is None or self._last_t is None:
            return None
        return self._last_t - self.t0

    @property
    def frac_in_band(self) -> float:
        if self.vent_time <= 0:
            return 0.0
        return self.vent_time_in_band / self.vent_time

    # ------------------------------------------------------------------
    def update(
        self,
        t: float,
        zone: Optional[str],
        motion: float,
        rate: Optional[RateEstimate],
    ) -> State:
        if self.t0 is None or self.state in (State.IDLE, State.DONE):
            return self.state

        dt = 0.0 if self._last_t is None else max(0.0, t - self._last_t)
        self._last_t = t
        elapsed = t - self.t0

        if elapsed > self.th.session_max_s:
            self.state = State.DONE
            return self.state

        th = self.th
        venting = (
            zone == HEAD
            and rate is not None
            and rate.confidence >= th.vent_conf_min
            and rate.amplitude >= th.vent_amp_min
        )

        # Debounced accumulator, NOT a hard reset.
        #
        # Real hand tracking passes the detection gate on about 79% of frames.
        # Zeroing this counter on every miss while requiring 0.8s sustained
        # means needing 24 consecutive passes at 30fps -- 0.785**24 = 0.3%,
        # i.e. it would never fire however the thresholds are set. Decaying on
        # a miss tolerates intermittent dropout; sustained absence still
        # clears it.
        if venting:
            self._vent_run = min(self._vent_run + dt, th.vent_hold_s * 2.0)
        else:
            self._vent_run = max(0.0, self._vent_run - dt * th.vent_decay)

        if self._vent_run >= th.vent_hold_s:
            if not self.steps.ventilating:
                self.steps.ventilating = True
                # back-date to the onset of the sustained run, not the moment
                # we became confident about it
                self.t_first_ventilation = max(0.0, elapsed - self._vent_run)
                self.dried_before_ventilation = self.steps.dried
            self._vent_active = True
        elif self._vent_run <= 0.0:
            self._vent_active = False

        if self._vent_active:
            self.state = State.VENTILATE
            # Time passes during ventilation whether or not the estimator
            # momentarily lost confidence on a given frame, so accumulate on
            # every frame once ventilation is established.
            self.vent_time += dt
            if rate is not None:
                if rate.in_band:
                    self.vent_time_in_band += dt
                # throttle the trace to ~5 Hz; 30 Hz bloats the session JSON
                if elapsed - self._last_sample_t >= 0.2:
                    self._last_sample_t = elapsed
                    self.rate_samples.append((round(elapsed, 3), round(rate.bpm, 2)))
            return self.state

        # --- pre-ventilation progression -------------------------------
        active = motion >= th.motion_min

        if zone == TORSO and active:
            self._dry_run += dt
            if self._dry_run >= th.dry_hold_s:
                self.steps.dried = True

        if zone in (TORSO, FEET) and active:
            self._stim_run += dt
            if self._stim_run >= th.stim_hold_s and self.steps.dried:
                self.steps.stimulated = True

        if zone == HEAD and active:
            self._airway_run += dt
            if self._airway_run >= th.airway_hold_s:
                self.steps.airway = True

        if self.steps.ventilating:
            self.state = State.ASSESS
        elif self.steps.stimulated:
            self.state = State.ASSESS
        elif self.steps.dried:
            self.state = State.STIMULATE
        else:
            self.state = State.DRY

        return self.state

    # ------------------------------------------------------------------
    def summary(self) -> dict:
        return {
            "t_first_ventilation": self.t_first_ventilation,
            "dried_before_ventilation": self.dried_before_ventilation,
            "vent_time": round(self.vent_time, 2),
            "vent_time_in_band": round(self.vent_time_in_band, 2),
            "frac_in_band": round(self.frac_in_band, 4),
            "steps": self.steps.as_dict(),
            "duration": round(self.elapsed or 0.0, 2),
            "rate_samples": self.rate_samples,
        }

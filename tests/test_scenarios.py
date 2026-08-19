#!/usr/bin/env python3
"""End-to-end scenario tests: no camera, no MediaPipe.

Drives synthetic zone / motion / aperture streams straight through
RateEstimator -> HBBStateMachine -> scoring, and asserts the six cases that
matter. Run this after ANY change to dsp.py, state.py or scoring.py.

    python tests/test_scenarios.py

These caught two real bugs already: a bin-quantisation error in the PSD peak,
and a confidence metric that collapsed when the FFT was zero-padded (which made
ventilation undetectable while the rate itself was accurate to 0.1 bpm).
"""
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from engine.dsp import RateEstimator
from engine.features import HEAD, TORSO, FEET
from engine.scoring import score
from engine.state import HBBStateMachine

FS = 30.0
JITTER = 0.02  # realistic MediaPipe landmark noise on normalised aperture


def simulate(script, rate_bpm=50.0, seed=0, squeeze=0.35):
    """script = [(duration_s, zone, hands_active), ...]"""
    rng = np.random.default_rng(seed)
    est = RateEstimator(window_s=5.0, fs=FS)
    sm = HBBStateMachine()
    t = 0.0
    sm.start(t)
    f = rate_bpm / 60.0
    for dur, zone, active in script:
        for _ in range(int(dur * FS)):
            t += 1.0 / FS
            v = squeeze * np.sin(2 * np.pi * f * t) if (zone == HEAD and active) else 0.0
            est.push(t, 1.70 + v + rng.normal(0, JITTER))
            sm.update(t, zone, 8e-4 if active else 1e-5, est.estimate())
    s = sm.summary()
    return s, score(s)


def show(name, s, sc):
    print(f"\n--- {name} ---")
    print(f"  first breath : {s['t_first_ventilation']}")
    print(f"  steps        : {s['steps']}")
    print(f"  in band      : {s['frac_in_band']*100:.0f}%   vent {s['vent_time']}s")
    print(f"  SCORE        : {sc.as_dict()}")


TEXTBOOK = [(8, TORSO, True), (5, FEET, True), (30, HEAD, True)]


def main():
    s, sc = simulate(TEXTBOOK, rate_bpm=50, seed=1)
    show("TEXTBOOK (dry -> stimulate -> ventilate @50)", s, sc)
    assert all(s["steps"][k] for k in ("dried", "stimulated", "ventilating"))
    assert s["dried_before_ventilation"] is True
    assert s["t_first_ventilation"] < 20
    assert sc.total > 85, sc.total

    # Skipping a step must still be MEASURED, not hidden.
    s2, sc2 = simulate([(30, HEAD, True)], rate_bpm=50, seed=2)
    show("SKIPPED DRYING (straight to the mask)", s2, sc2)
    assert s2["steps"]["ventilating"] is True, "must still detect ventilation"
    assert s2["dried_before_ventilation"] is False
    assert sc2.sequence_points == 6.0

    s3, sc3 = simulate(TEXTBOOK, rate_bpm=30, seed=3)
    show("TOO SLOW (30/min)", s3, sc3)
    assert sc3.rate_points < 6 and sc3.time_points == 40.0

    s4, sc4 = simulate(TEXTBOOK, rate_bpm=80, seed=4)
    show("TOO FAST (80/min)", s4, sc4)
    assert sc4.rate_points < 6

    s5, sc5 = simulate([(50, TORSO, True), (25, FEET, True), (25, HEAD, True)],
                       rate_bpm=50, seed=5)
    show("LATE (first breath after the golden minute)", s5, sc5)
    assert s5["t_first_ventilation"] > 60
    assert 0 < sc5.time_points < 40

    s6, sc6 = simulate([(20, TORSO, True), (20, FEET, True)], seed=6)
    show("NEVER VENTILATED", s6, sc6)
    assert s6["t_first_ventilation"] is None
    assert sc6.time_points == 0.0 and sc6.rate_points == 0.0
    # dried-first credit is relative to ventilation; no ventilation, no credit
    assert sc6.total == 6.0, sc6.total

    print("\n\nALL 6 SCENARIOS PASSED")


if __name__ == "__main__":
    main()

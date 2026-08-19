#!/usr/bin/env python3
"""Accuracy evidence for slide 4.

Two modes:

  python eval/metronome_test.py --synthetic
      Validates the estimator itself against synthetic signals with realistic
      noise, timing jitter and baseline drift. Run this FIRST -- it proves the
      DSP is sound before MediaPipe is even in the picture.

  python eval/metronome_test.py --live --true-rate 50 --duration 45
      Real evidence. Set a metronome to the stated rate, squeeze in time with
      it in front of the camera, and this logs estimate vs truth.

Produces eval/figures/bland_altman.png and prints MAE in breaths/min.
"""
from __future__ import annotations

import argparse
import os
import sys
import time

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from engine.dsp import RateEstimator  # noqa: E402

FIG_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "figures")
DEFAULT_RATES = [30, 40, 50, 60, 70]


def synth_signal(rate_bpm, duration=30.0, fs=30.0, noise=0.04, seed=0):
    """Aperture-like trace: open/close around a drifting baseline."""
    rng = np.random.default_rng(seed)
    n = int(duration * fs)
    # timing jitter -- webcams do not deliver perfectly uniform frames
    t = np.cumsum(rng.normal(1.0 / fs, 0.15 / fs, n))
    t -= t[0]
    f = rate_bpm / 60.0
    base = 1.70 + 0.12 * np.sin(2 * np.pi * 0.03 * t)          # slow drift
    wave = 0.35 * np.sin(2 * np.pi * f * t + rng.uniform(0, 3))  # the squeeze
    harm = 0.05 * np.sin(4 * np.pi * f * t)                     # not a pure sine
    return t, base + wave + harm + rng.normal(0, noise, n)


def run_synthetic(rates, duration, repeats):
    rows = []
    for rate in rates:
        for rep in range(repeats):
            t, v = synth_signal(rate, duration=duration, seed=rate * 100 + rep)
            est = RateEstimator(window_s=5.0, fs=30.0)
            preds = []
            for ti, vi in zip(t, v):
                est.push(ti, vi)
                if ti < 6.0:      # warm-up: need a full window first
                    continue
                r = est.estimate()
                if r is not None:
                    preds.append(r.bpm)
            if preds:
                rows.append((rate, float(np.median(preds)), len(preds)))
            else:
                rows.append((rate, float("nan"), 0))
    return rows


def report(rows, title):
    print(f"\n{title}")
    print(f"{'true':>6} {'est':>8} {'error':>8} {'n':>5}")
    errs = []
    for true, est, n in rows:
        if np.isnan(est):
            print(f"{true:>6} {'--':>8} {'--':>8} {n:>5}")
            continue
        e = est - true
        errs.append(e)
        print(f"{true:>6} {est:>8.2f} {e:>+8.2f} {n:>5}")
    if not errs:
        print("no estimates produced")
        return None
    errs = np.asarray(errs)
    mae = float(np.mean(np.abs(errs)))
    bias = float(np.mean(errs))
    sd = float(np.std(errs))
    print(f"\nMAE  {mae:.2f} breaths/min")
    print(f"bias {bias:+.2f}   SD {sd:.2f}")
    print(f"95% limits of agreement: {bias - 1.96*sd:+.2f} to {bias + 1.96*sd:+.2f}")
    return mae, bias, sd


def bland_altman(rows, path):
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except Exception:
        print("matplotlib unavailable, skipping figure")
        return
    pairs = [(t, e) for t, e, _ in rows if not np.isnan(e)]
    if not pairs:
        return
    truth = np.array([p[0] for p in pairs], dtype=float)
    est = np.array([p[1] for p in pairs], dtype=float)
    mean = (truth + est) / 2
    diff = est - truth
    bias, sd = float(np.mean(diff)), float(np.std(diff))

    os.makedirs(os.path.dirname(path), exist_ok=True)
    fig, ax = plt.subplots(figsize=(6.5, 4.2), dpi=160)
    ax.axhspan(40, 60, alpha=0)  # keep axes honest
    ax.scatter(mean, diff, s=42, alpha=0.8, edgecolor="white", linewidth=0.6)
    ax.axhline(bias, linestyle="-", linewidth=1.2, label=f"bias {bias:+.2f}")
    ax.axhline(bias + 1.96 * sd, linestyle="--", linewidth=1)
    ax.axhline(bias - 1.96 * sd, linestyle="--", linewidth=1)
    ax.set_xlabel("mean of true and estimated rate (breaths/min)")
    ax.set_ylabel("estimated - true (breaths/min)")
    ax.set_title("Ventilation-rate agreement")
    ax.legend(frameon=False)
    ax.spines[["top", "right"]].set_visible(False)
    fig.tight_layout()
    fig.savefig(path)
    print(f"figure -> {path}")


def run_live(true_rate, duration, camera):
    import cv2
    from engine.features import aperture, centroid
    from engine.hands import HandTracker

    tracker = HandTracker()
    est = RateEstimator(window_s=5.0, fs=30.0)
    cap = cv2.VideoCapture(camera)
    if not cap.isOpened():
        print("camera unavailable", file=sys.stderr)
        return []

    print(f"Set a metronome to {true_rate} bpm. Squeeze in time. {duration}s...")
    t0 = time.monotonic()
    preds = []
    try:
        while True:
            t = time.monotonic() - t0
            if t > duration:
                break
            ok, frame = cap.read()
            if not ok:
                break
            frame = cv2.flip(frame, 1)
            for o in tracker.process(frame):
                est.push(t, aperture(o.landmarks))
            if t > 6.0:
                r = est.estimate()
                if r is not None:
                    preds.append(r.bpm)
            cv2.imshow("metronome test", frame)
            if cv2.waitKey(1) & 0xFF == ord("q"):
                break
    finally:
        tracker.close()
        cap.release()
        cv2.destroyAllWindows()

    if not preds:
        return [(true_rate, float("nan"), 0)]
    return [(true_rate, float(np.median(preds)), len(preds))]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--synthetic", action="store_true")
    ap.add_argument("--live", action="store_true")
    ap.add_argument("--true-rate", type=float, default=50.0)
    ap.add_argument("--duration", type=float, default=30.0)
    ap.add_argument("--repeats", type=int, default=3)
    ap.add_argument("--camera", type=int, default=0)
    args = ap.parse_args()

    if not args.synthetic and not args.live:
        args.synthetic = True

    rows = []
    if args.synthetic:
        rows = run_synthetic(DEFAULT_RATES, args.duration, args.repeats)
        report(rows, "SYNTHETIC VALIDATION (estimator only, no camera)")
    if args.live:
        live_rows = run_live(args.true_rate, args.duration, args.camera)
        report(live_rows, "LIVE METRONOME")
        rows = rows + live_rows

    bland_altman(rows, os.path.join(FIG_DIR, "bland_altman.png"))


if __name__ == "__main__":
    main()

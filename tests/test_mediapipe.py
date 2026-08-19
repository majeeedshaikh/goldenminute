#!/usr/bin/env python3
"""Probe the MediaPipe path with NO camera involved.

Isolates 'the MediaPipe API changed' from 'macOS has not granted camera
access', which otherwise present identically. Run this before run_local.py.

    python tests/test_mediapipe.py
"""
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def main() -> int:
    import mediapipe as mp
    print(f"mediapipe {mp.__version__}")
    print(f"  mp.Image        : {hasattr(mp, 'Image')}")
    print(f"  mp.ImageFormat  : {hasattr(mp, 'ImageFormat')}")
    print(f"  mp.solutions    : {hasattr(mp, 'solutions')}")

    from engine.hands import HandTracker
    from engine.features import aperture, centroid

    print("\ninstantiating HandTracker...")
    tracker = HandTracker()
    print(f"  -> API in use: {tracker.api}")

    # Synthetic frames: we expect ZERO hands. The point is that the call
    # completes without throwing, and that repeated calls keep working
    # (the Tasks API rejects non-increasing timestamps).
    print("\nrunning 5 synthetic frames...")
    rng = np.random.default_rng(0)
    for i in range(5):
        frame = rng.integers(0, 255, (480, 640, 3), dtype=np.uint8)
        obs = tracker.process(frame)
        print(f"  frame {i+1}: {len(obs)} hands detected (0 expected on noise)")

    # Exercise the feature maths on a synthetic 21-point hand so a shape or
    # indexing error surfaces here rather than mid-demo.
    fake = [(0.5, 0.5)] * 21
    fake[9] = (0.5, 0.42)
    for t in (8, 12, 16, 20):
        fake[t] = (0.5, 0.30)
    a = aperture(fake)
    c = centroid(fake)
    print(f"\naperture on synthetic hand : {a:.4f}  (expect ~2.5)")
    print(f"centroid                   : ({c[0]:.3f}, {c[1]:.3f})")
    assert a is not None and 0.5 < a < 6.0, a

    tracker.close()
    print("\nMEDIAPIPE PATH OK — safe to run run_local.py")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"\nFAILED: {type(exc).__name__}: {exc}")
        print("\nPaste this whole output back — it tells us exactly which call moved.")
        raise

#!/usr/bin/env python3
"""Find a MediaPipe Tasks config that does not abort on this Mac.

The Metal-service failure is a hard C++ abort(), not a Python exception, so it
cannot be caught -- each candidate has to run in its own subprocess. This tries
every combination and reports which survive.

    python tests/probe_config.py
"""
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MODEL = os.path.join(ROOT, "data", "hand_landmarker.task")

CHILD = r'''
import sys, os, numpy as np
delegate_name, mode_name, disable_gpu = sys.argv[1], sys.argv[2], sys.argv[3]
if disable_gpu == "1":
    os.environ["MEDIAPIPE_DISABLE_GPU"] = "1"
import mediapipe as mp
from mediapipe.tasks import python as mp_python
from mediapipe.tasks.python import vision

delegate = getattr(mp_python.BaseOptions.Delegate, delegate_name)
mode = getattr(vision.RunningMode, mode_name)
opts = vision.HandLandmarkerOptions(
    base_options=mp_python.BaseOptions(model_asset_path=sys.argv[4], delegate=delegate),
    running_mode=mode, num_hands=2)
lm = vision.HandLandmarker.create_from_options(opts)
rng = np.random.default_rng(0)
for i in range(3):
    img = mp.Image(image_format=mp.ImageFormat.SRGB,
                   data=rng.integers(0,255,(480,640,3),dtype=np.uint8))
    if mode_name == "VIDEO":
        lm.detect_for_video(img, int(i*33))
    else:
        lm.detect(img)
lm.close()
print("CHILD_OK")
'''

def try_config(delegate, mode, disable_gpu):
    p = subprocess.run(
        [sys.executable, "-c", CHILD, delegate, mode, disable_gpu, MODEL],
        capture_output=True, text=True, timeout=120, cwd=ROOT,
    )
    ok = "CHILD_OK" in p.stdout
    reason = ""
    if not ok:
        tail = (p.stderr or "").strip().splitlines()
        for line in tail:
            if "Check failed" in line or "Error" in line or "error" in line:
                reason = line.strip()[:110]
                break
        if not reason and tail:
            reason = tail[-1][:110]
        if p.returncode < 0:
            reason = f"killed by signal {-p.returncode}. {reason}"
    return ok, reason


def main():
    if not os.path.exists(MODEL):
        print(f"model missing at {MODEL} -- run tests/test_mediapipe.py once first")
        return 1

    print("Probing MediaPipe Tasks configurations (each in its own process)\n")
    winners = []
    for disable_gpu in ("0", "1"):
        for delegate in ("CPU", "GPU"):
            for mode in ("IMAGE", "VIDEO"):
                label = f"delegate={delegate:<3} mode={mode:<5} DISABLE_GPU={disable_gpu}"
                try:
                    ok, reason = try_config(delegate, mode, disable_gpu)
                except subprocess.TimeoutExpired:
                    ok, reason = False, "timeout"
                if ok:
                    print(f"  OK      {label}")
                    winners.append((delegate, mode, disable_gpu))
                else:
                    print(f"  crash   {label}   {reason}")

    print()
    if winners:
        d, m, g = winners[0]
        print(f"USE THIS: delegate={d}, running_mode={m}, MEDIAPIPE_DISABLE_GPU={g}")
        print(f"({len(winners)} working configuration(s) found)")
    else:
        print("NOTHING WORKED on mediapipe 1.0.1.")
        print("Fallback: a Python 3.12 env with mediapipe 0.10.x, which has the")
        print("well-tested legacy Solutions API. engine/hands.py already supports it.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

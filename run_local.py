#!/usr/bin/env python3
"""Standalone OpenCV trainer window -- the fastest way to test M1+M2+M3.

    python run_local.py

Keys:
    c   recalibrate zones (then click HEAD, TORSO, FEET on the towel)
    b   BIRTH -- starts the clock
    e   end session and save it to data/sessions/
    r   reset
    q   quit

First run on macOS will prompt for camera permission. If the window never
appears, grant Terminal (or your IDE) camera access in
System Settings > Privacy & Security > Camera, then run it again.
"""
from __future__ import annotations

import argparse
import os
import sys
import time

import cv2

from engine.features import Zones
from engine.pipeline import Processor
from engine.viz import draw_hands, draw_hud, draw_zones

ZONES_PATH = "data/zones.json"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--camera", type=int, default=0)
    ap.add_argument("--trainee", default="unknown")
    ap.add_argument("--width", type=int, default=1280)
    ap.add_argument("--height", type=int, default=720)
    args = ap.parse_args()

    zones = Zones.load(ZONES_PATH) if os.path.exists(ZONES_PATH) else Zones()
    proc = Processor(zones=zones)

    cap = cv2.VideoCapture(args.camera)
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, args.width)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, args.height)
    if not cap.isOpened():
        print("Could not open the camera. Check camera permissions.", file=sys.stderr)
        return 1

    win = "Golden Minute - trainer"
    cv2.namedWindow(win)

    state = {"calibrating": not zones.ready}

    def on_mouse(event, x, y, flags, _param):
        if event != cv2.EVENT_LBUTTONDOWN or not state["calibrating"]:
            return
        h, w = state.get("shape", (720, 1280))
        nxt = proc.zones.next_unset()
        if nxt is None:
            state["calibrating"] = False
            return
        proc.zones.set(nxt, x / w, y / h)
        if proc.zones.next_unset() is None:
            state["calibrating"] = False
            os.makedirs("data", exist_ok=True)
            proc.zones.save(ZONES_PATH)
            print(f"zones saved -> {ZONES_PATH}")

    cv2.setMouseCallback(win, on_mouse)
    print(__doc__)

    try:
        while True:
            ok, frame = cap.read()
            if not ok:
                break
            frame = cv2.flip(frame, 1)  # mirror, so left hand reads as left
            state["shape"] = frame.shape[:2]

            metrics, obs = proc.process(frame, time.monotonic())

            draw_hands(frame, obs)
            draw_zones(frame, proc.zones, proc.zones.next_unset() if state["calibrating"] else None)
            draw_hud(frame, metrics)
            cv2.imshow(win, frame)

            key = cv2.waitKey(1) & 0xFF
            if key == ord("q"):
                break
            elif key == ord("c"):
                proc.zones.clear()
                state["calibrating"] = True
            elif key == ord("b"):
                if not proc.zones.ready:
                    print("calibrate the three zones first (press c)")
                else:
                    sid = proc.start_session(args.trainee)
                    print(f"BIRTH -- session {sid}")
            elif key == ord("e"):
                path = proc.stop_session()
                print(f"saved -> {path}" if path else "no active session")
            elif key == ord("r"):
                proc.sm.reset()
                print("reset")
    finally:
        proc.close()
        cap.release()
        cv2.destroyAllWindows()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

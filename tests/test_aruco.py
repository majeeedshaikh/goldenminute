#!/usr/bin/env python3
"""Live marker tracking check — run this the moment the marker is printed.

    python tests/test_aruco.py

Put the marker flat on the towel and look for:

  * coloured axes on the marker  (red = X, green = Y, blue = Z pointing UP)
  * a wireframe box the size of a newborn, with HEAD and FEET labelled
  * ROTATE THE TOWEL. The box must rotate with it. That is the whole test.

If the box tracks and stays the right size, every rendering option after this
works -- 2D warp, projected mesh, or Three.js. This is the shared foundation.

Keys:  q quit   b toggle box   a toggle axes   + / -  resize the baby
"""
from __future__ import annotations

import os
import sys
import time

import cv2
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from engine.aruco_pose import MarkerTracker, MARKER_MM

# Newborn lying supine, marker at the chest. Y runs head->feet.
BABY_LEN_MM = 500.0
BABY_WID_MM = 200.0
BABY_DEP_MM = 130.0


def baby_box(scale=1.0):
    L, W, D = BABY_LEN_MM*scale/2, BABY_WID_MM*scale/2, BABY_DEP_MM*scale
    return np.array([
        [-W, -L, 0], [W, -L, 0], [W, L, 0], [-W, L, 0],      # base 0-3
        [-W, -L, D], [W, -L, D], [W, L, D], [-W, L, D],      # top  4-7
    ], dtype=np.float64)


EDGES = [(0,1),(1,2),(2,3),(3,0),(4,5),(5,6),(6,7),(7,4),(0,4),(1,5),(2,6),(3,7)]


def main() -> int:
    tracker = MarkerTracker()
    cap = cv2.VideoCapture(0)
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, 1280)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)
    if not cap.isOpened():
        print("camera unavailable — check camera permissions")
        return 1

    show_box, show_axes, scale = True, True, 1.0
    win = "ArUco tracking — rotate the towel, the box must follow"
    cv2.namedWindow(win)
    print(__doc__)
    last, fps = time.monotonic(), 0.0

    try:
        while True:
            ok, frame = cap.read()
            if not ok:
                break
            frame = cv2.flip(frame, 1)
            now = time.monotonic()
            fps = 0.9*fps + 0.1*(1.0/max(now-last, 1e-3)); last = now

            pose = tracker.detect(frame)
            h, w = frame.shape[:2]
            cv2.rectangle(frame, (0,0), (w,74), (22,22,26), -1)

            if pose is None:
                cv2.putText(frame, "NO MARKER", (14,34), cv2.FONT_HERSHEY_SIMPLEX,
                            0.8, (80,80,240), 2, cv2.LINE_AA)
                cv2.putText(frame, "marker flat and fully visible? enough light?",
                            (14,62), cv2.FONT_HERSHEY_SIMPLEX, 0.55,
                            (150,150,150), 1, cv2.LINE_AA)
            else:
                if show_axes:
                    tracker.draw_axes(frame, pose)
                if show_box:
                    pts = tracker.project(pose, baby_box(scale)).astype(np.int32)
                    for a, b in EDGES:
                        cv2.line(frame, tuple(pts[a]), tuple(pts[b]),
                                 (90,220,120), 2, cv2.LINE_AA)
                    head = pts[[0,1,5,4]].mean(axis=0).astype(int)
                    feet = pts[[2,3,7,6]].mean(axis=0).astype(int)
                    cv2.putText(frame, "HEAD", tuple(head), cv2.FONT_HERSHEY_SIMPLEX,
                                0.7, (60,200,255), 2, cv2.LINE_AA)
                    cv2.putText(frame, "FEET", tuple(feet), cv2.FONT_HERSHEY_SIMPLEX,
                                0.7, (60,200,255), 2, cv2.LINE_AA)

                R = pose.rotation_matrix()
                yaw = np.degrees(np.arctan2(R[1,0], R[0,0]))
                cv2.putText(frame, f"TRACKING  id {pose.marker_id}", (14,34),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.8, (90,220,120), 2, cv2.LINE_AA)
                cv2.putText(frame,
                            f"{pose.distance_mm:.0f} mm   yaw {yaw:+.0f}deg   "
                            f"baby {BABY_LEN_MM*scale:.0f} mm   {fps:.0f} fps",
                            (14,62), cv2.FONT_HERSHEY_SIMPLEX, 0.55,
                            (220,220,220), 1, cv2.LINE_AA)

            cv2.putText(frame, f"marker set to {MARKER_MM:.0f} mm — measure the print!",
                        (14, h-16), cv2.FONT_HERSHEY_SIMPLEX, 0.5,
                        (160,160,160), 1, cv2.LINE_AA)
            cv2.imshow(win, frame)

            k = cv2.waitKey(1) & 0xFF
            if k == ord("q"): break
            elif k == ord("b"): show_box = not show_box
            elif k == ord("a"): show_axes = not show_axes
            elif k in (ord("+"), ord("=")): scale = min(scale*1.08, 3.0)
            elif k == ord("-"): scale = max(scale/1.08, 0.3)
    finally:
        cap.release()
        cv2.destroyAllWindows()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

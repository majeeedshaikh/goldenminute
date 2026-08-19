#!/usr/bin/env python3
"""Log what the rate estimator ACTUALLY sees from a real hand.

The thresholds in Thresholds() were calibrated against simulated signals. This
records the real ones so they can be set from data instead of guesswork.

    python tests/diagnose_live.py

On screen you get the raw aperture, the filtered amplitude and the confidence,
live, with the current gate values shown next to them. Keys:

    b   mark BASELINE  (hold hands still over the head zone, ~10s)
    s   mark SQUEEZE   (mime bag squeezes at a steady pace, ~20s)
    q   quit and write the CSV

Do baseline first, then squeeze. That gives a clean positive/negative split.
"""
from __future__ import annotations

import csv
import os
import sys
import time

import cv2

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from engine.dsp import RateEstimator
from engine.features import Zones, aperture, centroid
from engine.hands import HandTracker
from engine.viz import draw_hands, draw_zones

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ZONES = os.path.join(ROOT, "data", "zones.json")
OUT = os.path.join(ROOT, "data", "diagnostic.csv")

GATE_CONF = 0.60   # current Thresholds.vent_conf_min
GATE_AMP = 0.05    # current Thresholds.vent_amp_min


def main() -> int:
    zones = Zones.load(ZONES) if os.path.exists(ZONES) else Zones()
    tracker = HandTracker()
    ests: dict[str, RateEstimator] = {}

    cap = cv2.VideoCapture(0)
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, 1280)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)
    if not cap.isOpened():
        print("camera unavailable")
        return 1

    rows = []
    label = "idle"
    t0 = time.monotonic()
    win = "diagnostic - b=baseline  s=squeeze  q=quit"
    cv2.namedWindow(win)
    print(__doc__)

    try:
        while True:
            ok, frame = cap.read()
            if not ok:
                break
            frame = cv2.flip(frame, 1)
            t = time.monotonic() - t0
            obs = tracker.process(frame)

            best = None
            best_ap = None
            cents = []
            for o in obs:
                ap = aperture(o.landmarks)
                cents.append(centroid(o.landmarks))
                key = o.label or "Unknown"
                if key not in ests:
                    ests[key] = RateEstimator(window_s=5.0, fs=30.0)
                ests[key].push(t, ap)
                r = ests[key].estimate()
                if ap is not None and (best_ap is None):
                    best_ap = ap
                if r is not None and (best is None or r.confidence > best.confidence):
                    best = r

            zone = None
            if cents and zones.ready:
                mc = (sum(c[0] for c in cents) / len(cents),
                      sum(c[1] for c in cents) / len(cents))
                zone = zones.classify(mc)

            rows.append({
                "t": round(t, 3), "label": label, "zone": zone or "",
                "hands": len(obs),
                "cx": "" if not cents else round(sum(c[0] for c in cents)/len(cents), 4),
                "cy": "" if not cents else round(sum(c[1] for c in cents)/len(cents), 4),
                "aperture": "" if best_ap is None else round(best_ap, 5),
                "bpm": "" if best is None else round(best.bpm, 2),
                "confidence": "" if best is None else round(best.confidence, 4),
                "amplitude": "" if best is None else round(best.amplitude, 5),
                "agreement": "" if best is None else int(best.agreement),
            })

            draw_hands(frame, obs)
            draw_zones(frame, zones)
            h, w = frame.shape[:2]
            cv2.rectangle(frame, (0, 0), (w, 132), (22, 22, 26), -1)

            def put(txt, y, col=(240, 240, 240), sz=0.62):
                cv2.putText(frame, txt, (14, y), cv2.FONT_HERSHEY_SIMPLEX, sz, col, 2, cv2.LINE_AA)

            put(f"MARK: {label}", 28, (90, 200, 255), 0.7)
            put(f"hands {len(obs)}   zone {zone or '--'}   aperture "
                f"{'--' if best_ap is None else f'{best_ap:.3f}'}", 56)

            if best is None:
                put("no estimate yet (needs ~5s of signal)", 84, (150, 150, 150))
            else:
                ok_c = best.confidence >= GATE_CONF
                ok_a = best.amplitude >= GATE_AMP
                cc = (90, 220, 120) if ok_c else (80, 80, 240)
                ca = (90, 220, 120) if ok_a else (80, 80, 240)
                cv2.putText(frame, f"conf {best.confidence:.3f} (gate {GATE_CONF})",
                            (14, 84), cv2.FONT_HERSHEY_SIMPLEX, 0.62, cc, 2, cv2.LINE_AA)
                cv2.putText(frame, f"amp {best.amplitude:.4f} (gate {GATE_AMP})",
                            (14, 112), cv2.FONT_HERSHEY_SIMPLEX, 0.62, ca, 2, cv2.LINE_AA)
                cv2.putText(frame, f"{best.bpm:5.1f} /min",
                            (w - 210, 84), cv2.FONT_HERSHEY_SIMPLEX, 0.85,
                            (90, 220, 120) if (ok_c and ok_a) else (150, 150, 150),
                            2, cv2.LINE_AA)
                cv2.putText(frame, "WOULD DETECT" if (ok_c and ok_a) else "would NOT detect",
                            (w - 250, 112), cv2.FONT_HERSHEY_SIMPLEX, 0.55,
                            (90, 220, 120) if (ok_c and ok_a) else (80, 80, 240),
                            2, cv2.LINE_AA)

            cv2.imshow(win, frame)
            k = cv2.waitKey(1) & 0xFF
            if k == ord("q"):
                break
            elif k == ord("b"):
                label = "baseline"; print(f"[{t:6.1f}s] BASELINE - hold still")
            elif k == ord("s"):
                label = "squeeze"; print(f"[{t:6.1f}s] SQUEEZE - steady pace")
    finally:
        tracker.close()
        cap.release()
        cv2.destroyAllWindows()

    if rows:
        with open(OUT, "w", newline="") as f:
            wr = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
            wr.writeheader()
            wr.writerows(rows)
        n_b = sum(1 for r in rows if r["label"] == "baseline")
        n_s = sum(1 for r in rows if r["label"] == "squeeze")
        print(f"\nwrote {len(rows)} rows -> {OUT}")
        print(f"  baseline {n_b}   squeeze {n_s}")
        if not n_s:
            print("  WARNING: no squeeze rows. Press 's' before miming next time.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

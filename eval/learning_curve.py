#!/usr/bin/env python3
"""Learning curve across attempts — the second figure on slide 4.

Reads every session in data/sessions/ and plots, per trainee:
  * time to first ventilation by attempt number (against the 60s golden minute)
  * share of ventilation time inside the 40-60/min band

    python eval/learning_curve.py

This is the figure that turns "we built a thing" into "the thing measurably
teaches people". Run at least 5 attempts per person.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from collections import defaultdict

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

SESSIONS = os.path.join(ROOT, "data", "sessions")
FIG_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "figures")


def load(session_dir: str):
    by_trainee = defaultdict(list)
    if not os.path.isdir(session_dir):
        return by_trainee
    for name in sorted(os.listdir(session_dir)):
        if not name.endswith(".json"):
            continue
        try:
            with open(os.path.join(session_dir, name)) as f:
                s = json.load(f)
        except Exception:
            continue
        by_trainee[s.get("trainee", "unknown")].append(s)
    return by_trainee


def summarise(by_trainee):
    print(f"{'trainee':<14}{'n':>4}{'first t_fv':>12}{'last t_fv':>11}{'delta':>9}{'band%':>8}")
    deltas = []
    for name, sessions in by_trainee.items():
        tfv = [s["summary"].get("t_first_ventilation") for s in sessions]
        tfv = [t for t in tfv if t is not None]
        band = [s["summary"].get("frac_in_band", 0.0) for s in sessions]
        if len(tfv) < 2:
            print(f"{name:<14}{len(sessions):>4}{'--':>12}{'--':>11}{'--':>9}"
                  f"{np.mean(band)*100 if band else 0:>7.0f}%")
            continue
        d = tfv[0] - tfv[-1]
        deltas.append(d)
        print(f"{name:<14}{len(sessions):>4}{tfv[0]:>12.1f}{tfv[-1]:>11.1f}"
              f"{d:>+9.1f}{np.mean(band)*100:>7.0f}%")
    if deltas:
        print(f"\nmean improvement in time-to-first-breath: {np.mean(deltas):+.1f}s")
        print("Quote this on slide 4 as the headline impact number.")


def plot(by_trainee, path):
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except Exception:
        print("matplotlib unavailable, skipping figure")
        return
    if not by_trainee:
        print("no sessions to plot")
        return

    os.makedirs(os.path.dirname(path), exist_ok=True)
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(11, 4.2), dpi=160)

    for name, sessions in by_trainee.items():
        tfv = [s["summary"].get("t_first_ventilation") for s in sessions]
        xs = [i + 1 for i, t in enumerate(tfv) if t is not None]
        ys = [t for t in tfv if t is not None]
        if xs:
            ax1.plot(xs, ys, marker="o", label=name, linewidth=2)
        band = [s["summary"].get("frac_in_band", 0.0) * 100 for s in sessions]
        ax2.plot(range(1, len(band) + 1), band, marker="o", label=name, linewidth=2)

    ax1.axhline(60, linestyle="--", linewidth=1.2, color="#3ddc84")
    ax1.text(0.99, 61, "golden minute", ha="right", fontsize=9, color="#2a9d63",
             transform=ax1.get_yaxis_transform())
    ax1.set_xlabel("attempt")
    ax1.set_ylabel("time to first breath (s)")
    ax1.set_title("Skill acquisition")

    ax2.set_ylim(0, 100)
    ax2.set_xlabel("attempt")
    ax2.set_ylabel("% of ventilation in 40-60/min")
    ax2.set_title("Rate control")

    for ax in (ax1, ax2):
        ax.spines[["top", "right"]].set_visible(False)
        ax.legend(frameon=False, fontsize=9)

    fig.tight_layout()
    fig.savefig(path)
    print(f"figure -> {path}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sessions", default=SESSIONS)
    args = ap.parse_args()

    by_trainee = load(args.sessions)
    if not by_trainee:
        print(f"No sessions found in {args.sessions}.")
        print("Run some attempts first: python run_local.py  (b = birth, e = end)")
        return
    summarise(by_trainee)
    plot(by_trainee, os.path.join(FIG_DIR, "learning_curve.png"))


if __name__ == "__main__":
    main()

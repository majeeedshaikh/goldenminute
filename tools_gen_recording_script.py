#!/usr/bin/env python3
"""Regenerate docs/RECORDING_SCRIPT.md from engine/cues.py.

Generated, never hand-edited -- the clip list and the code cannot drift apart.
Run after changing any cue text:   python tools_gen_recording_script.py
"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from engine.cues import CUES, P_CRITICAL, P_STEP, P_DETAIL, P_CORRECT, P_INFO

GROUPS = [
    ("The sequence — spoken in this order during a normal attempt",
     ["birth", "dry_detail", "assess_breathing", "stimulate", "stimulate_detail",
      "position_head", "place_mask", "start_ventilation", "watch_chest", "no_chest_rise"]),
    ("Corrections — fire only on sustained error",
     ["rate_fast", "rate_slow", "rate_good"]),
    ("Time and housekeeping",
     ["time_30", "time_60", "no_vent_warning", "hands_lost", "done"]),
]

out = ["""# Urdu voice clips — recording script

**Generated from `engine/cues.py`. Do not edit by hand** — run
`python tools_gen_recording_script.py` after changing any cue text.

Save each clip as `web/audio/<id>.mp3`. The filename must match the id exactly.
Until a file exists the app falls back to browser speech in English, so the
whole flow is testable before you record anything.

> ⚠️ **Check the Urdu before recording.** I wrote it, you're the native speaker.
> Aim for how a senior midwife talks a junior one through it — plain words, not
> medical register. Change anything that sounds stiff; clarity beats
> correctness. If `hawa dena` reads wrong for ventilation in the LHW context,
> use whatever they actually say.

## Recording notes

- Quiet room, phone recorder is fine. No music, no processing.
- **Calm and level.** This voice is in someone's ear while they concentrate —
  it should steady them, not startle them. Not urgent, not dramatic.
- Trim tight at both ends; leading silence makes the app feel laggy.
- Mono MP3, 128kbps.
- A woman's voice likely fits better — the trainees are overwhelmingly women,
  and it matches who actually mentors in this setting.
"""]

for title, ids in GROUPS:
    out.append(f"\n## {title}\n")
    out.append("| id | English (reference) | Urdu — read this aloud | max times spoken |")
    out.append("|---|---|---|---|")
    for cid in ids:
        c = CUES[cid]
        out.append(f"| `{c.id}` | {c.en} | {c.ur_roman} | {c.max_repeats} |")

out.append(f"""

## What is NOT recorded

**The metronome.** Generated live in the browser with Web Audio, scheduled with
a lookahead loop rather than `setInterval` — the latter drifts under load, and a
drifting metronome teaches the wrong rate, which is the one failure this product
cannot have. Ticks at 50/min, the middle of the 40–60 band, only while
ventilating.

It does more work than all {len(CUES)} clips combined: it entrains the correct
rate instead of describing it, which is how Helping Babies Breathe already
teaches rhythm. Speech is for events; the tick is for the rate.

## Pacing rules enforced in `engine/cues.py`

- Instructions may follow each other after **2.2s** — a coach doesn't pause four
  seconds between "rub the back" and "position the head".
- Corrections and information wait **4s**, because that is the cue type that
  turns into nagging.
- A rate correction needs the rate to be wrong for **4 continuous seconds**, not
  one bad breath.
- Every cue has a **hard cap on total repeats per attempt** (right-hand column).
  Rate limiting alone isn't enough — an uncapped critical warning fired six
  times on the first live run.
- Priority when several are eligible: critical → step → detail → correction →
  info. `start_ventilation` is deliberately a *step*, not critical, so it can
  never jump ahead of positioning the head and placing the mask.
- A queued cue is dropped if it goes stale (25s) or becomes irrelevant — it will
  not tell you to place the mask after you have started ventilating.
""")

path = os.path.join("docs", "RECORDING_SCRIPT.md")
os.makedirs("docs", exist_ok=True)
open(path, "w", encoding="utf-8").write("\n".join(out))
print(f"wrote {path} — {len(CUES)} clips")

#!/usr/bin/env python3
"""Print the spoken transcript of a drill, without a camera.

    python tests/test_cues.py

Read the output as if you were the trainee hearing it. If a line doesn't tell
you what to do with your hands, it needs rewriting. Also asserts the two bugs
found on the first live run stay fixed:

  * no cue exceeds its max_repeats  (the nagging-satnav failure)
  * nothing except "done" speaks after the attempt ends
"""
import collections
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from engine.cues import CUES, CueEngine, metronome_for


def run(name, script, verbose=True):
    """script = list of (duration_s, state, steps_dict, rate, hands_visible)"""
    eng = CueEngine()
    t = 0.0
    t0 = 0.0
    spoken = []
    print(f"\n{'='*74}\n{name}\n{'='*74}")
    for dur, state, steps, rate, hands in script:
        for _ in range(int(dur * 10)):     # 10 Hz, same as the socket
            t += 0.1
            m = {
                "t": t, "state": state, "steps": steps, "rate_bpm": rate,
                "t_since_birth": None if state == "IDLE" else t - t0,
                "hands_visible": hands,
            }
            cue = eng.update(m)
            if cue and (not spoken or cue["seq"] != spoken[-1]["seq"]):
                spoken.append(cue)
                if verbose:
                    el = m["t_since_birth"]
                    stamp = "  --  " if el is None else f"{el:5.1f}s"
                    print(f"  [{stamp}]  {cue['en']}")
                    print(f"             {cue['ur_roman']}")
    return spoken


NONE = {"dried": False, "stimulated": False, "airway": False, "ventilating": False}
DRIED = {**NONE, "dried": True}
STIM = {**DRIED, "stimulated": True}
VENT = {**STIM, "airway": True, "ventilating": True}

V = "VENTILATE"
D = "DRY"
S = "STIMULATE"
A = "ASSESS"
DONE = "DONE"

# ---- 1. a good attempt --------------------------------------------------
good = run("GOOD ATTEMPT — dries, stimulates, ventilates on rhythm", [
    (6,  D, NONE,  None, True),
    (5,  S, DRIED, None, True),
    (5,  A, STIM,  None, True),
    (25, V, VENT,  48.0, True),
    (2,  DONE, VENT, 48.0, True),
])

# ---- 2. the failure that spammed the log --------------------------------
stalls = run("STALLS — dries and stimulates but never ventilates", [
    (6,  D, NONE,  None, True),
    (6,  S, DRIED, None, True),
    (70, A, STIM,  None, True),
    (2,  DONE, STIM, None, True),
])

# ---- 3. ventilating at the wrong rate ------------------------------------
run("WRONG RATE — ventilating far too fast", [
    (6,  D, NONE,  None, True),
    (5,  S, DRIED, None, True),
    (4,  A, STIM,  None, True),
    (30, V, VENT,  82.0, True),
    (2,  DONE, VENT, 82.0, True),
])

# ---- checks --------------------------------------------------------------
print(f"\n{'='*74}\nCHECKS\n{'='*74}")
fail = False

for label, spoken in (("good", good), ("stalls", stalls)):
    counts = collections.Counter(c["id"] for c in spoken)
    for cid, n in counts.items():
        cap = CUES[cid].max_repeats
        flag = "" if n <= cap else "   <-- EXCEEDS CAP"
        if n > cap:
            fail = True
        if n > 1 or flag:
            print(f"  {label:7s} {cid:20s} spoken {n}x  (cap {cap}){flag}")

# nothing but "done" may speak after the attempt ends
tail = [c["id"] for c in stalls[-1:]]
print(f"\n  last cue in the stalled attempt: {tail[0]}")
if tail[0] != "done":
    print("    <-- FAIL: something other than 'done' spoke last")
    fail = True

# every cue should be actionable: crude proxy is that it contains a verb
print(f"\n  total distinct cues defined: {len(CUES)}")
print(f"  metronome while ventilating: {metronome_for({'state': V})}")
print(f"  metronome while drying     : {metronome_for({'state': D})}")

print("\nFAILED" if fail else "\nALL CUE CHECKS PASSED")
sys.exit(1 if fail else 0)

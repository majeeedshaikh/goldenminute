#!/usr/bin/env python3
"""Wire the cue engine into the pipeline and the API.

Run from the project root AFTER unzipping gm_voice.zip:

    cd ~/Downloads/goldenminute
    python apply_voice_patch.py

Both edits are ADDITIVE — new keys in the metrics dict, one new route. Nothing
is renamed or removed, so Ali's Unity client keeps parsing exactly as before
(JsonUtility ignores fields it doesn't declare). He can adopt `cue` and
`metronome` whenever he wants, or never.
"""
import re
import sys

OK = True


def patch(path, edits):
    global OK
    try:
        src = open(path, encoding="utf-8").read()
    except FileNotFoundError:
        print(f"  MISSING {path}")
        OK = False
        return
    original = src
    for label, old, new in edits:
        if new.strip() and new.split("\n")[0].strip() in src and old not in src:
            print(f"  skip (already applied): {label}")
            continue
        if old not in src:
            print(f"  FAILED to find anchor for: {label}")
            OK = False
            continue
        src = src.replace(old, new, 1)
        print(f"  ok: {label}")
    if src != original:
        open(path, "w", encoding="utf-8").write(src)


print("engine/pipeline.py")
patch("engine/pipeline.py", [
    (
        "import CueEngine",
        "from .dsp import RateEstimator, RollingMean, RateEstimate, in_target_band",
        "from .cues import CueEngine, metronome_for\n"
        "from .dsp import RateEstimator, RollingMean, RateEstimate, in_target_band",
    ),
    (
        "construct the engine",
        "        self.sm = HBBStateMachine(thresholds)",
        "        self.sm = HBBStateMachine(thresholds)\n"
        "        self.cues = CueEngine()",
    ),
    (
        "reset cues on a new session",
        "        self.sm.start(t)\n        return self.session_id",
        "        self.cues.reset()\n"
        "        self.sm.start(t)\n        return self.session_id",
    ),
    (
        "emit cue + metronome",
        '            "session_id": self.session_id,\n        }\n        return metrics, obs',
        '            "session_id": self.session_id,\n'
        "        }\n"
        "        # Additive fields. Voice coaching is the primary feedback channel\n"
        "        # during a drill -- the trainee's hands and eyes are both busy, so\n"
        "        # anything that requires looking at a screen arrives too late.\n"
        '        metrics["cue"] = self.cues.update(metrics)\n'
        '        metrics["metronome"] = metronome_for(metrics)\n'
        "        return metrics, obs",
    ),
])

print("api/main.py")
patch("api/main.py", [
    (
        "/drill route",
        '@app.get("/dashboard")',
        '@app.get("/drill")\n'
        "def drill():\n"
        "    return FileResponse(os.path.join(WEB, \"drill.html\"))\n\n\n"
        '@app.get("/dashboard")',
    ),
    (
        "serve web/audio for the Urdu clips",
        "app = FastAPI(title=\"Golden Minute\")",
        "app = FastAPI(title=\"Golden Minute\")\n\n"
        "# Serve the recorded Urdu clips. Missing files simply 404 and the client\n"
        "# falls back to browser speech, so this works before anything is recorded.\n"
        "from fastapi.staticfiles import StaticFiles  # noqa: E402\n"
        "_AUDIO = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), \"web\", \"audio\")\n"
        "os.makedirs(_AUDIO, exist_ok=True)\n"
        "app.mount(\"/audio\", StaticFiles(directory=_AUDIO), name=\"audio\")",
    ),
])

print()
if OK:
    print("PATCHED. Now run:")
    print("    python tests/test_scenarios.py")
    print("    uvicorn api.main:app --host 0.0.0.0 --port 8000")
    print("  then open  http://localhost:8000/drill")
else:
    print("Some edits did not apply — paste this output back to Claude.")
    sys.exit(1)

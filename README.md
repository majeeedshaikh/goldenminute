# The Golden Minute

A markerless AR trainer for neonatal resuscitation.
CATCH_VR 2026 · Cohort 2 · Charlie Squad · **Category: Augmented Reality**

675 newborns die every day in Pakistan and most of those deaths are decided in the
first sixty seconds of life. Midwives keep the *knowledge* — 99% still pass the written
test six months after Helping Babies Breathe training. Only 81% still pass the
bag-and-mask **skills** test. You cannot practise a physical skill from a poster, and
the mannequins that fix skill decay cost more than a rural BHU's equipment budget.

This turns a rolled towel into a training mannequin: AR renders the newborn, the laptop
camera scores the actual resuscitation.

---

## Install

```bash
cd goldenminute
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
```

**Verify MediaPipe on Apple Silicon first — this is the single biggest environment risk:**

```bash
python3 -c "import mediapipe, cv2; print('mediapipe', mediapipe.__version__)"
```

If that fails, the fallback is MediaPipe Tasks in the browser with the DSP staying in
Python. Find out now, not at 3am.

---

## Run

**Fastest path — standalone OpenCV window:**

```bash
python run_local.py
```

Keys: `c` calibrate · `b` birth · `e` end and save · `r` reset · `q` quit

**Full service (needed for Unity):**

```bash
uvicorn api.main:app --host 0.0.0.0 --port 8000
```

- Trainer UI → http://localhost:8000
- Dashboard → http://localhost:8000/dashboard
- Unity connects to `ws://<laptop-ip>:8000/ws`

macOS will prompt for camera permission on first run. If the window never appears,
grant Terminal camera access in System Settings → Privacy & Security → Camera.

---

## Evidence (this is slide 4 — do not skip)

```bash
python eval/metronome_test.py --synthetic
python eval/metronome_test.py --live --true-rate 50 --duration 45
```

Synthetic validation of the estimator: **MAE 0.39 breaths/min, bias −0.02, SD 0.48**
across 30–80 bpm with timing jitter, baseline drift and noise.

The live metronome number will be worse than the synthetic one — that is expected and
honest. Report both, and say which is which.

---

## How it works

```
hands on towel → MediaPipe Hands → scale-invariant palm aperture
   → detrend → Butterworth bandpass 0.4–1.6 Hz → Welch PSD (zero-padded,
     parabolic-interpolated peak) cross-checked against median inter-peak interval
   → ventilation rate
   → HBB state machine (dry → stimulate → assess → ventilate)
   → score /100 → FastAPI/WebSocket → browser UI + Unity AR
```

Two design decisions worth defending out loud if a judge asks:

1. **The band is 0.4–1.6 Hz (24–96/min), deliberately wider than the 40–60 clinical
   target.** A filter that only passed the target band could never *report* that
   someone is ventilating at 32. Detecting the error is the entire pedagogical point.

2. **Ventilation detection is state-independent.** A trainee who skips drying and goes
   straight to the mask is still measured, with the skip recorded as a sequence error.
   A machine that refused to detect ventilation until drying completed would hide the
   exact mistake we are trying to teach out of people.

This is the same digital-twin architecture the bootcamp taught — sensor → Python
analysis → API → Unity twin → feedback to the operator. The bootcamp twinned a fan
driven by a DS18B20. We twinned a resuscitation, driven by a camera.

---

## Scoring

| Component | Points | Rule |
|---|---|---|
| Time to first ventilation | 40 | Full ≤60s, linear decay to 0 at 120s |
| Rate in target band | 40 | Share of ventilation time inside 40–60/min |
| Sequence correctness | 20 | Dried first 8 · stimulated 6 · ventilated 6 |

These weights are a defensible teaching choice, **not a clinical standard**. Say exactly
that if asked. The 60-second cutoff is the one number that comes straight from the
protocol — HBB calls it the Golden Minute.

---

## What this does NOT measure

Ventilation pressure, mask seal, chest rise. Not possible without hardware. If a judge
asks, say so directly and redirect to what is measured and how it was validated. That
honesty scores better than a bluff, and bluffing in front of a clinician is how teams
lose the presentation criterion.

No clinical validation is claimed. This is a training tool with measured
skill-acquisition data on our own team.

---

## Layout

```
engine/     features · dsp · state · scoring · hands · viz · pipeline
api/        FastAPI service (MJPEG + WebSocket + session control)
web/        trainer UI and dashboard (no CDN — must run with wifi off)
eval/       metronome validation, learning curve
docs/       contract.json (Unity mock) · unity_spec.md (Ali's handoff)
data/       zones.json · sessions/
```

"""Voice coaching engine — a guided Helping Babies Breathe session.

Two design principles.

1. DURING A DRILL THE TRAINEE'S EYES ARE ON THE BABY, NOT ON A SCREEN. Audio is
   the only feedback channel that works when both hands and both eyes are busy
   -- which is also true in the real event, so training this way trains the
   right reflex.

2. EVERY CUE TELLS YOU WHAT TO DO WITH YOUR HANDS. "Dry the baby" is a label,
   not an instruction. "Wipe the head, then the body, then the arms and legs"
   is something a person who has never done this can actually follow. A trainer
   standing next to you would say the second thing.

Repetition is capped, not just rate-limited. A cue that can fire forever
becomes a nagging satnav and people stop using the app -- which for a
skill-decay product is the only failure that actually matters.

The metronome is NOT emitted here: the browser schedules it with Web Audio,
which is sample-accurate. This engine only says on/off and target.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Optional

# Deliberately NO imports from .dsp or .state. The cue engine is pure policy:
# given a metrics dict, decide what to say. Keeping it dependency-free means it
# can be tested without scipy, MediaPipe or a camera anywhere at all -- which is
# how the transcript test runs.
TARGET_LO_BPM = 40.0
TARGET_HI_BPM = 60.0

# State values, mirrored from engine/state.py as plain strings.
ST_IDLE = "IDLE"
ST_DRY = "DRY"
ST_VENTILATE = "VENTILATE"
ST_DONE = "DONE"

P_CRITICAL = 0   # time is running out and the baby is not being ventilated
P_STEP = 1       # the protocol moved on
P_DETAIL = 2     # how to physically do the current step
P_CORRECT = 3    # sustained rate error
P_INFO = 4       # time markers, encouragement


@dataclass(frozen=True)
class Cue:
    id: str
    en: str
    ur_roman: str
    priority: int
    min_gap_s: float = 12.0   # cooldown before this same cue may repeat
    max_repeats: int = 2      # hard cap on total firings per attempt


def _c(*a, **kw) -> Cue:
    return Cue(*a, **kw)


CUES: Dict[str, Cue] = {c.id: c for c in [
    # ---- the drill opens -------------------------------------------------
    _c("birth", "The baby is not crying. Start now. Dry the baby with the cloth.",
       "Bacha ro nahi raha. Abhi shuru karein. Kapre se bache ko khushk karein.",
       P_STEP, 30, 1),
    _c("dry_detail", "Wipe the head first, then the body, then the arms and legs.",
       "Pehle sar, phir jism, phir baazu aur taangein saaf karein.",
       P_DETAIL, 20, 1),

    # ---- assess ----------------------------------------------------------
    _c("assess_breathing", "Now look at the chest. Is the baby breathing?",
       "Ab seene ko dekhein. Kya bacha saans le raha hai?",
       P_STEP, 20, 2),

    # ---- stimulate -------------------------------------------------------
    _c("stimulate", "Not breathing. Rub the back firmly, two or three times.",
       "Saans nahi le raha. Kamar ko mazbooti se do teen baar ragrein.",
       P_STEP, 20, 2),
    _c("stimulate_detail", "Rub up and down along the spine. Keep the baby warm.",
       "Reerh ki haddi ke saath upar neeche ragrein. Bache ko garam rakhein.",
       P_DETAIL, 20, 1),

    # ---- airway ----------------------------------------------------------
    _c("position_head", "Still not breathing. Position the head. Chin slightly up, neck straight.",
       "Ab bhi saans nahi le raha. Sar ko seedha karein. Thodi thori si upar, gardan seedhi.",
       P_STEP, 20, 2),
    _c("place_mask", "Place the mask over the mouth and nose. Press the edges to make a firm seal.",
       "Mask ko munh aur naak par rakhein. Kinaron ko dabaein taake hawa na nikle.",
       P_STEP, 20, 2),

    # ---- ventilate -------------------------------------------------------
    # P_STEP, not P_CRITICAL: this is a normal step in the sequence and must
    # NOT outrank position_head / place_mask, which have to come first. The
    # time-pressure escalation lives in no_vent_warning instead.
    _c("start_ventilation", "Now squeeze the bag. Follow the tick.",
       "Ab bag ko dabaein. Tick ke saath chalein.",
       P_STEP, 15, 3),
    _c("watch_chest", "Watch the chest. It should rise gently with every squeeze.",
       "Seene ko dekhein. Har dabao par halka sa uthna chahiye.",
       P_DETAIL, 25, 2),
    _c("no_chest_rise", "If the chest is not rising, reposition the head, then the mask.",
       "Agar seena nahi uth raha, pehle sar phir mask theek karein.",
       P_DETAIL, 30, 1),

    # ---- rate corrections ------------------------------------------------
    _c("rate_fast", "Too fast. Slow down to the tick.",
       "Bohat tez. Tick ke saath aahista karein.", P_CORRECT, 10, 4),
    _c("rate_slow", "Too slow. Squeeze a little faster.",
       "Bohat aahista. Thora tez dabaein.", P_CORRECT, 10, 4),
    _c("rate_good", "Good rhythm. Keep going.",
       "Raftaar durust hai. Jaari rakhein.", P_INFO, 25, 2),

    # ---- time ------------------------------------------------------------
    _c("time_30", "Thirty seconds gone.",
       "Tees second guzar gaye.", P_INFO, 999, 1),
    _c("time_60", "One minute. The golden minute is over.",
       "Aik minute. Golden minute khatam ho gaya.", P_INFO, 999, 1),
    _c("no_vent_warning", "You have still not given a breath. Start ventilating now.",
       "Aap ne abhi tak saans nahi di. Abhi hawa dena shuru karein.",
       P_CRITICAL, 20, 2),

    # ---- housekeeping ----------------------------------------------------
    _c("hands_lost", "I cannot see your hands. Move them over the baby.",
       "Aap ke haath nazar nahi aa rahe. Bache ke upar laayein.",
       P_INFO, 15, 3),
    _c("done", "Attempt finished. Check your score.",
       "Mashq mukammal hui. Apna score dekhein.", P_INFO, 999, 1),
]}


# A queued cue is dropped instead of spoken if it has become irrelevant while
# it waited. Without this the app tells you to place the mask ten seconds after
# you already started ventilating.
STILL_RELEVANT = {
    "dry_detail":        lambda st, v, h: not st.get("dried"),
    "assess_breathing":  lambda st, v, h: not st.get("stimulated"),
    "stimulate":         lambda st, v, h: not st.get("stimulated"),
    "stimulate_detail":  lambda st, v, h: not st.get("stimulated"),
    "position_head":     lambda st, v, h: not st.get("ventilating"),
    "place_mask":        lambda st, v, h: not st.get("ventilating"),
    "start_ventilation": lambda st, v, h: not st.get("ventilating"),
    "no_vent_warning":   lambda st, v, h: not st.get("ventilating"),
    "watch_chest":       lambda st, v, h: v,
    "no_chest_rise":     lambda st, v, h: v,
    "rate_fast":         lambda st, v, h: v,
    "rate_slow":         lambda st, v, h: v,
    "rate_good":         lambda st, v, h: v,
    "hands_lost":        lambda st, v, h: not h,
}
PENDING_TTL_S = 25.0   # a cue nobody got round to saying is stale eventually


class CueEngine:
    # Instructions may follow each other closely -- a coach talking you through
    # a sequence does not pause four seconds between "rub the back" and "now
    # position the head". Corrections stay spaced out, because THAT is the one
    # that turns into nagging.
    SPEECH_GAP_S = 4.0          # corrections and information
    SPEECH_GAP_INSTRUCT_S = 2.2  # step and detail cues
    RATE_ERROR_HOLD_S = 4.0
    HANDS_LOST_HOLD_S = 3.0

    def __init__(self):
        self.reset()

    def reset(self) -> None:
        self.seq = 0
        self.active: Optional[dict] = None
        self._last_spoken_t = -99.0
        self._last_by_id: Dict[str, float] = {}
        self._count_by_id: Dict[str, int] = {}
        self._prev_state: Optional[str] = None
        self._prev_steps: Dict[str, bool] = {}
        self._rate_bad_since: Optional[float] = None
        self._rate_good_since: Optional[float] = None
        self._hands_lost_since: Optional[float] = None
        self._vent_started_at: Optional[float] = None
        self._fired_once: set = set()
        self._pending: list = []   # [(cue_id, queued_at)]

    def _eligible(self, cue_id: str, t: float) -> bool:
        cue = CUES[cue_id]
        if self._count_by_id.get(cue_id, 0) >= cue.max_repeats:
            return False
        gap = (self.SPEECH_GAP_INSTRUCT_S if cue.priority <= P_DETAIL
               else self.SPEECH_GAP_S)
        if t - self._last_spoken_t < gap:
            return False
        if t - self._last_by_id.get(cue_id, -99.0) < cue.min_gap_s:
            return False
        return True

    def _emit(self, cue_id: str, t: float) -> dict:
        cue = CUES[cue_id]
        self.seq += 1
        self._last_spoken_t = t
        self._last_by_id[cue_id] = t
        self._count_by_id[cue_id] = self._count_by_id.get(cue_id, 0) + 1
        self.active = {
            "seq": self.seq, "id": cue.id, "en": cue.en,
            "ur_roman": cue.ur_roman, "audio": f"audio/{cue.id}.mp3",
            "priority": cue.priority,
        }
        return self.active

    # ------------------------------------------------------------------
    def update(self, m: dict) -> Optional[dict]:
        state = m.get("state")
        if state in (None, ST_IDLE):
            return None

        t = float(m.get("t") or 0.0)

        # Once the attempt is over, ONLY the closing cue may fire. Without this
        # the critical warnings keep talking after the user has pressed End,
        # which is exactly what happened on the first live run.
        if state == ST_DONE:
            if "done" not in self._fired_once:
                self._fired_once.add("done")
                return self._emit("done", t)
            return self.active

        elapsed = m.get("t_since_birth")
        steps = m.get("steps") or {}
        rate = m.get("rate_bpm")
        venting = state == ST_VENTILATE
        cands: List[str] = []

        # --- opening ------------------------------------------------------
        if self._prev_state is None:
            cands.append("birth")
        if elapsed is not None and 3.0 <= elapsed < 12.0 and not steps.get("dried"):
            cands.append("dry_detail")

        # --- step transitions ---------------------------------------------
        if steps.get("dried") and not self._prev_steps.get("dried"):
            cands.append("assess_breathing")
        if steps.get("stimulated") and not self._prev_steps.get("stimulated"):
            cands.append("position_head")

        if elapsed is not None and steps.get("dried") and not steps.get("stimulated"):
            cands.append("stimulate")
            if elapsed >= 10.0:
                cands.append("stimulate_detail")

        if steps.get("stimulated") and not steps.get("ventilating"):
            cands.append("place_mask")
            cands.append("start_ventilation")

        # --- critical: no breath given yet ---------------------------------
        if elapsed is not None and not steps.get("ventilating") and elapsed >= 45.0:
            cands.append("no_vent_warning")

        # --- while ventilating ----------------------------------------------
        if venting:
            if self._vent_started_at is None:
                self._vent_started_at = t
                cands.append("watch_chest")
            elif t - self._vent_started_at >= 15.0:
                cands.append("no_chest_rise")

            if rate is not None:
                if rate > TARGET_HI_BPM or rate < TARGET_LO_BPM:
                    self._rate_good_since = None
                    if self._rate_bad_since is None:
                        self._rate_bad_since = t
                    elif t - self._rate_bad_since >= self.RATE_ERROR_HOLD_S:
                        cands.append("rate_fast" if rate > TARGET_HI_BPM else "rate_slow")
                else:
                    self._rate_bad_since = None
                    if self._rate_good_since is None:
                        self._rate_good_since = t
                    elif t - self._rate_good_since >= 6.0:
                        cands.append("rate_good")
        else:
            self._rate_bad_since = self._rate_good_since = None

        # --- time markers ----------------------------------------------------
        if elapsed is not None:
            for mark, cid in ((30.0, "time_30"), (60.0, "time_60")):
                if elapsed >= mark and cid not in self._fired_once:
                    self._fired_once.add(cid)
                    cands.append(cid)

        # --- tracking lost ----------------------------------------------------
        if not m.get("hands_visible"):
            if self._hands_lost_since is None:
                self._hands_lost_since = t
            elif t - self._hands_lost_since >= self.HANDS_LOST_HOLD_S:
                cands.append("hands_lost")
        else:
            self._hands_lost_since = None

        self._prev_state = state
        self._prev_steps = dict(steps)

        # Queue rather than fire-or-lose. A one-shot transition cue blocked by
        # the speech gap used to vanish permanently -- which is why "position
        # the head" and "place the mask", the two most instructional steps in
        # the whole protocol, were never actually spoken on a clean run.
        queued = {c for c, _ in self._pending}
        for cid in cands:
            if cid not in queued:
                self._pending.append((cid, t))
                queued.add(cid)

        hands = bool(m.get("hands_visible"))
        alive = []
        for cid, qt in self._pending:
            if t - qt > PENDING_TTL_S:
                continue
            check = STILL_RELEVANT.get(cid)
            if check and not check(steps, venting, hands):
                continue
            if self._count_by_id.get(cid, 0) >= CUES[cid].max_repeats:
                continue
            alive.append((cid, qt))
        self._pending = alive

        for cid, _ in sorted(self._pending, key=lambda p: (CUES[p[0]].priority, p[1])):
            if self._eligible(cid, t):
                self._pending = [p for p in self._pending if p[0] != cid]
                return self._emit(cid, t)
        return self.active


def metronome_for(m: dict) -> dict:
    """Runs only while ventilating. 50/min is the middle of the 40-60 target
    band and matches the 'squeeze-two-three' rhythm HBB already teaches, so it
    entrains the correct rate rather than describing it."""
    return {"on": m.get("state") == ST_VENTILATE, "bpm": 50}

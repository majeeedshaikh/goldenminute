# Urdu voice clips — recording script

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


## The sequence — spoken in this order during a normal attempt

| id | English (reference) | Urdu — read this aloud | max times spoken |
|---|---|---|---|
| `birth` | The baby is not crying. Start now. Dry the baby with the cloth. | Bacha ro nahi raha. Abhi shuru karein. Kapre se bache ko khushk karein. | 1 |
| `dry_detail` | Wipe the head first, then the body, then the arms and legs. | Pehle sar, phir jism, phir baazu aur taangein saaf karein. | 1 |
| `assess_breathing` | Now look at the chest. Is the baby breathing? | Ab seene ko dekhein. Kya bacha saans le raha hai? | 2 |
| `stimulate` | Not breathing. Rub the back firmly, two or three times. | Saans nahi le raha. Kamar ko mazbooti se do teen baar ragrein. | 2 |
| `stimulate_detail` | Rub up and down along the spine. Keep the baby warm. | Reerh ki haddi ke saath upar neeche ragrein. Bache ko garam rakhein. | 1 |
| `position_head` | Still not breathing. Position the head. Chin slightly up, neck straight. | Ab bhi saans nahi le raha. Sar ko seedha karein. Thodi thori si upar, gardan seedhi. | 2 |
| `place_mask` | Place the mask over the mouth and nose. Press the edges to make a firm seal. | Mask ko munh aur naak par rakhein. Kinaron ko dabaein taake hawa na nikle. | 2 |
| `start_ventilation` | Now squeeze the bag. Follow the tick. | Ab bag ko dabaein. Tick ke saath chalein. | 3 |
| `watch_chest` | Watch the chest. It should rise gently with every squeeze. | Seene ko dekhein. Har dabao par halka sa uthna chahiye. | 2 |
| `no_chest_rise` | If the chest is not rising, reposition the head, then the mask. | Agar seena nahi uth raha, pehle sar phir mask theek karein. | 1 |

## Corrections — fire only on sustained error

| id | English (reference) | Urdu — read this aloud | max times spoken |
|---|---|---|---|
| `rate_fast` | Too fast. Slow down to the tick. | Bohat tez. Tick ke saath aahista karein. | 4 |
| `rate_slow` | Too slow. Squeeze a little faster. | Bohat aahista. Thora tez dabaein. | 4 |
| `rate_good` | Good rhythm. Keep going. | Raftaar durust hai. Jaari rakhein. | 2 |

## Time and housekeeping

| id | English (reference) | Urdu — read this aloud | max times spoken |
|---|---|---|---|
| `time_30` | Thirty seconds gone. | Tees second guzar gaye. | 1 |
| `time_60` | One minute. The golden minute is over. | Aik minute. Golden minute khatam ho gaya. | 1 |
| `no_vent_warning` | You have still not given a breath. Start ventilating now. | Aap ne abhi tak saans nahi di. Abhi hawa dena shuru karein. | 2 |
| `hands_lost` | I cannot see your hands. Move them over the baby. | Aap ke haath nazar nahi aa rahe. Bache ke upar laayein. | 3 |
| `done` | Attempt finished. Check your score. | Mashq mukammal hui. Apna score dekhein. | 1 |


## What is NOT recorded

**The metronome.** Generated live in the browser with Web Audio, scheduled with
a lookahead loop rather than `setInterval` — the latter drifts under load, and a
drifting metronome teaches the wrong rate, which is the one failure this product
cannot have. Ticks at 50/min, the middle of the 40–60 band, only while
ventilating.

It does more work than all 18 clips combined: it entrains the correct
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

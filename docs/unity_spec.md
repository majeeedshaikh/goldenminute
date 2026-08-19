# Phase 2 — Unity AR spec (Ali)

You can build **all of this without waiting for the Python side.** Point the app at
`docs/contract.json` as a mock file first; swapping in the live WebSocket at the end
is a ten-line change.

> **Design rule, non-negotiable:** this layer is *additive*. The laptop demo must be a
> complete, winning demo on its own. If the APK isn't ready on Thursday morning we
> present the laptop version and lose one bullet point, not the project. Build
> accordingly — never make the laptop depend on the phone.

---

## 1. What the app does

Point an Android phone at a rolled towel with a printed marker on it. A newborn
appears lying on the towel. A floating HUD above it shows the live protocol step,
the ventilation rate, a ring that turns green inside 40–60/min, and a countdown to
the 60-second golden minute. All values arrive from the laptop over WebSocket.

**The pitch line this enables:** a training mannequin costs more than a rural BHU's
equipment budget. This turns a towel into one.

---

## 2. Project setup

- **Unity 2022.3 LTS** (or Unity 6). Platform: **Android**.
- Package Manager → install:
  - `AR Foundation`
  - `Google ARCore XR Plugin`
  - `NativeWebSocket` (Add package from git URL: `https://github.com/endel/NativeWebSocket.git#upm`)
- **Project Settings → XR Plug-in Management → Android tab → tick ARCore.**
- **Player Settings → Android:**
  - Minimum API Level **24**
  - Scripting Backend **IL2CPP**
  - Target Architectures → **ARM64** only (untick ARMv7)
  - Graphics APIs → remove Vulkan, leave **OpenGLES3** (ARCore is happier)
  - Requires ARCore: **Required**

---

## 3. Scene graph

```
AR Session
XR Origin (AR)
 ├── Camera Offset
 │    └── Main Camera        (AR Camera Manager, AR Camera Background)
 ├── AR Session Origin components:
 │      AR Tracked Image Manager   <- primary anchor
 │      AR Plane Manager           <- fallback only
 │      AR Raycast Manager
Directional Light
Canvas (Screen Space) — connection status, Retry button
```

### Tracked image (primary path)
1. Create a **Reference Image Library**: `Assets → Create → XR → Reference Image Library`.
2. Add one image — the A5 marker printed at GIKI. Set **Specify Size = 0.148 × 0.105 m**
   (A5 landscape). Getting the physical size right is what makes the baby the correct
   scale; a wrong size here is the single most common reason the model looks absurd.
3. Assign the library to `AR Tracked Image Manager`, and set **Tracked Image Prefab =
   `NewbornRig`**.

### Fallback path
If the marker isn't detected within ~4 seconds, enable `AR Plane Manager` and let the
user tap to place `NewbornRig` via `AR Raycast Manager`. Wire this up — marker printing
can fail on the day and you do not want that to be fatal.

---

## 4. `NewbornRig` prefab

```
NewbornRig
 ├── NewbornModel      (the 3D model, rotated to lie supine on the marker plane)
 └── HUD               (World Space Canvas, ~0.30 m wide, +0.22 m above the marker)
      ├── StepList     (4 rows: Dry / Stimulate / Airway / Ventilate)
      ├── RateText     (large number)
      ├── RateRing     (Image, type=Filled, Radial360)
      ├── ClockText    (T+00.0s)
      └── ScoreText
```

- Model: grab a **CC-licensed** newborn/infant from Sketchfab. Scale to ~50 cm long.
  **Record the licence and the author** — CC-BY requires attribution and it goes on the
  final slide. One of these judges will notice if it's missing.
- Set the HUD canvas to face the camera each frame (simple billboard script).

---

## 5. Data contract

Laptop emits this at ~10 Hz on `ws://<laptop-ip>:8000/ws`. Full example in
`docs/contract.json`.

```json
{
  "t": 12.34,
  "state": "VENTILATE",
  "rate_bpm": 48.2,
  "rate_in_band": true,
  "t_since_birth": 43.1,
  "t_first_ventilation": 38.6,
  "steps": { "dried": true, "stimulated": true, "airway": false, "ventilating": true },
  "score": 78.0,
  "hands_visible": true
}
```

`state` ∈ `IDLE | DRY | STIMULATE | ASSESS | VENTILATE | DONE`

### C# model

```csharp
[System.Serializable]
public class Steps {
    public bool dried, stimulated, airway, ventilating;
}

[System.Serializable]
public class Metrics {
    public float t;
    public string state;
    public float rate_bpm;
    public bool  rate_in_band;
    public float t_since_birth;
    public float t_first_ventilation;
    public Steps steps;
    public float score;
    public bool  hands_visible;
}
```

> ⚠️ `rate_bpm`, `t_since_birth` and `t_first_ventilation` are **null** before the first
> measurement. Unity's `JsonUtility` turns a null number into `0`, which would render as
> "0 breaths/min" rather than "--". Either treat `0` as "no reading" in the UI, or have
> the Python side send `-1` instead of `null` — agree which with Abdul and write it down.

### Client sketch

```csharp
using NativeWebSocket;
using UnityEngine;

public class MetricsClient : MonoBehaviour {
    [SerializeField] string url = "ws://192.168.1.50:8000/ws";
    [SerializeField] bool useMock = true;
    [SerializeField] TextAsset mockJson;      // docs/contract.json

    public Metrics Current { get; private set; } = new Metrics();
    WebSocket ws;

    async void Start() {
        if (useMock) { Current = JsonUtility.FromJson<Metrics>(mockJson.text); return; }
        ws = new WebSocket(url);
        ws.OnMessage += bytes =>
            Current = JsonUtility.FromJson<Metrics>(System.Text.Encoding.UTF8.GetString(bytes));
        ws.OnError += e => Debug.LogError($"ws: {e}");
        await ws.Connect();
    }

    void Update() {
        #if !UNITY_WEBGL || UNITY_EDITOR
        ws?.DispatchMessageQueue();
        #endif
    }

    async void OnApplicationQuit() { if (ws != null) await ws.Close(); }
}
```

Build the whole HUD against `useMock = true`. Only flip it at the very end.

---

## 6. HUD behaviour

| Element | Rule |
|---|---|
| Step rows | Grey when false, green when true. Drive straight off `steps` |
| Rate text | `rate_bpm` rounded, or `--` when there's no reading |
| Rate ring | `fillAmount = Mathf.InverseLerp(20f, 100f, rate)`. Green when `rate_in_band`, red otherwise |
| Clock | `T+{t_since_birth:0.0}s`, turns red above 60 |
| Score | `score` rounded |
| Connection lost | Dim the HUD and show "reconnecting" — never freeze on a stale number |

Optional and worth it if time allows: an audio click at 50 bpm as a pacing metronome.

---

## 7. Networking on the day

- **Phone hotspot or the laptop's hotspot. Never GIKI wifi.**
- Find the laptop IP: `ipconfig getifaddr en0` on macOS.
- Run the server with `uvicorn api.main:app --host 0.0.0.0 --port 8000` — `0.0.0.0`,
  not `127.0.0.1`, or the phone cannot reach it.
- Put the IP in a text field in the app so you can retype it without rebuilding. You
  will need this.

---

## 8. Deliverables

1. Signed APK, installed on **two** phones (one is a spare)
2. A 60-second screen recording of the AR working, saved **locally on the laptop**
3. The marker printed twice, plus the image on a phone screen as third backup

---

## 9. Test checklist

- [ ] Marker detected within 2s under presentation-room lighting
- [ ] Baby appears at plausible size (~50 cm) and lies flat on the towel
- [ ] Tap-to-place fallback works with the marker hidden
- [ ] HUD readable from 2 m away
- [ ] Reconnects cleanly after the laptop server restarts
- [ ] Airplane mode + hotspot only — verify no dependency on GIKI wifi
- [ ] Screen recording captured and playable offline

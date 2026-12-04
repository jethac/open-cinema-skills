# FACS Micro-Expression, Blocking & Performance Transfer Guide

A practical, vendor-neutral reference for directing believable human performance in AI video generation without abstract emotion labels.

---

## 1. FACS-Inspired Micro-Expression Cue Library

Use these observable physical descriptions directly inside `[Shot k]` timelines instead of emotion adjectives:

| Subtext / State | Observable Muscle & Eye Mechanics (Prompt-Ready) | Avoid Writing |
|---|---|---|
| **Quiet Grief / Restraint** | Inner eyebrows angle slightly upward (`AU1`), lower eyelids tighten gently, chin dimples subtly (`AU17`), lips press together softly (`AU24`), slow blink followed by a long downward gaze. | *"looks sad / heartbroken"* |
| **Suppressed Anger / Tension** | Brows draw inward and down (`AU4`), upper eyelids narrow slightly, jaw muscles flex along the masseter, lips flatten and press tight (`AU23`), nostrils flare subtly on a slow nasal exhale. | *"looks furious / angry"* |
| **Guarded Suspicion** | One brow lowers fractionally, head tilts down 5 degrees while eyes track upward without moving the head, mouth stays neutral and still, minimal blinking. | *"looks suspicious"* |
| **Genuine Relief / Warmth** | Outer eye corners crinkle into soft crow's-feet (`AU6`), cheeks lift, lip corners rise asymmetrically (`AU12`), shoulders drop 2 cm on a slow audible exhale. | *"smiles warmly / feels relieved"* |
| **Sudden Realization / Shock** | Upper eyelids lift exposing extra sclera (`AU5`), brows raise briefly (`AU1+AU2`), jaw loosens and parts slightly (`AU26`) without speaking, body freezes mid-gesture. | *"looks shocked / realizes the truth"* |
| **Concealed Guilt / Evasion** | Rapid double-blink, gaze flicks down-left away from the listener's eyes, throat swallows visibly, fingers tap or adjust a sleeve cuff once before stopping. | *"acts guilty / nervous"* |
| **Exhausted Resolve** | Heavy upper eyelids, slow blink lasting half a second, shoulders settle back, chin lifts slightly, steady unblinking eye contact as voice drops to a low register. | *"looks determined yet tired"* |

---

## 2. Physical Business & Blocking Anchors

Pair every emotional beat with **one concrete hand or posture action** so the model has physical geometry to animate:

- **Interruption Beat:** Actor is pouring coffee / wiping a lens / folding a map -> hand stops mid-motion for `1.0s` when the key word lands -> resumes slower than before.
- **Territory & Distance:** Leaning forward over a table narrows the two-shot and raises pressure; stepping back half a pace to lean against a doorframe creates defensive distance.
- **Weight & Rhythm:** A character hiding fear moves with overly deliberate, controlled slowness; a character losing composure rushes a small task (fumbling a key, snagging a zipper).
- **Stillness Contrast:** In a tense two-shot, keep one character completely still (locked posture, steady gaze) while the other fidgets or paces—contrast reads immediately on camera.

---

## 3. Dialogue Pacing & Reaction Timing

### Word & Pause Budget (MiniMax H3 Safe)
- Reserve `B >= 1.5s` of non-speaking time in every dialogue clip (`U = D - B`).
- Keep total spoken words `<= floor(2.5 * U)` and each shot's words `<= floor(2.5 * shot_usable_seconds)`.
- Place pauses **physically** in the timeline rather than relying on ellipsis alone:
  > `(S1) pauses, sets the porcelain mug down onto the saucer with a soft clink, looks up at (S2), and says in a quiet, measured tone <d>[English] You knew before the rain started.</d>`

### Three-Beat Reaction Structure (for `8s–12s` Two-Shots)
1. **Setup (`0.00s – 3.50s`):** Speaker `(S1)` delivers the line while performing minor physical business; listener `(S2)` holds neutral attention.
2. **Landing (`3.50s – 5.50s`):** Cut or push-in (`dolly push-in with small amplitude at slow speed`) onto `(S2)`. `(S2)` absorbs the line silently—single blink, slight jaw clench, gaze drops then returns.
3. **Turn (`5.50s – 9.00s`):** `(S2)` exhales and delivers a short counter-line (`<= 8 words`), or turns away without speaking while the final `1.5s` holds on the consequence.

---

## 4. Multimodal Video & Audio Performance Transfer (`full-reference`)

When conditioning a `full-reference` shot with `<Video N>` and/or `<Audio N>`:

1. **Framing Parity (Critical):** Match the shot scale and camera angle of `<Video N>` to your target composition. If `<Video 1>` is a chest-up `50mm` medium close-up, frame the target shot as a chest-up `50mm` medium close-up. Do not transfer a full-body walk cycle onto a tight headshot.
2. **Proportion & Silhouette Alignment:** Keep subject build, shoulder width, and head-to-frame ratio similar between `<Subject 1>` / `<Picture 1>` and the performer in `<Video 1>`.
3. **Explicit Retention Split:** In the `retention_analysis:` block, state clearly:
   - What stays locked to `<Subject 1>` / `<Picture 1>` (facial identity, hair, wardrobe, lighting, environment).
   - What transfers from `<Video 1>` (exact head turn timing, hand gesture arc, posture shift).
   - What transfers from `<Audio 1>` (vocal cadence, breath pauses, acoustic texture).
4. **Visual Anchor Mandate:** Always supply at least one image (`<Picture N>` / `<Subject N>`) or video (`<Video N>`) alongside any `<Audio N>` reference—audio-only conditioning is invalid.
5. **Clean Action Density:** Transfer 1–2 clear performance beats per clip; avoid stacking rapid choreography on top of dense `<d>` dialogue.

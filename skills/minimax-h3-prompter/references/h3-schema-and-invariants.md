# MiniMax H3 Schema & Invariants Reference

Grounded in MiniMax H3's official base (`T2VA/I2VA/FL2VA/L2VA`) and Full-Reference prompt specifications.

---

## 1. Base-Mode Alignment Headers

Prepend the exact line below + one blank line before `integrated_multimodal_description:` when using keyframes:

- **I2VA (First Frame):**
  ```text
  For the target video, at 0.00 seconds into the target video, <Picture 1> (from [Shot 1]) is fully referenced.
  ```
- **FL2VA (First + Last Frame):**
  ```text
  How the reference pictures align with the target video — Picture 1 (from Shot 1) aligns with the 0.00-second mark of the target video; Picture 2 (from Shot N) aligns with the S.SS-second mark of the target video.
  ```
- **L2VA (Last Frame):**
  ```text
  How the reference pictures align with the target video — <Picture 1> (from [Shot N]) aligns with the S.SS-second mark of the target video.
  ```

*(Replace `N` with the final shot number and `S.SS` with effective duration to two decimal places, e.g. `12.00`.)*

---

## 2. Base-Mode Body Schema

```text
integrated_multimodal_description: [Shot 1] <Visual style, camera grammar, initial composition matching Picture 1, lighting, chronological observable actions and synchronized diegetic audio cues.> [Shot 2] At 00:05.500, the camera cuts to <new view, continuous subject/eyeline carry, action, reaction>.

overall_soundscape: <Continuous environmental bed first, then chronological material-specific physical sounds caused by visible actions.>

non_diegetic_music: <Instrumentation, tempo, and dynamic development tied to visual hinges — or exact "N/A".>
```

---

## 3. Full-Reference Schema (Multi-Asset Conditioning)

Use when combining reusable character sheets (`<Subject N>`), concrete frame anchors (`<Picture N>`), motion videos (`<Video N>`), or audio beds (`<Audio N>`):

```text
subject_definitions:
<Subject 1>: <Person/prop/environment extracted from Picture 1, exact wardrobe & physical traits.>
<Picture 2>: <Concrete first-frame environment anchor.>

summary:
<2–3 sentence overview of the clip's dramatic arc and camera style.>

retention_analysis:
<What must stay strictly locked from each reference vs. what changes over the clip.>

detailed_description:
[Shot 1] ...
[Shot 2] At 00:06.000, ...

overall_soundscape:
...

non_diegetic_music:
...
```

---

## 4. Shot Budget Table (`D = 5..15` Seconds)

| Duration `D` (s) | 5 | 6 | 7 | 8 | 9 | 10 | 11 | 12 | 13 | 14 | 15 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| **Default `M(D)`** | 1 | 2 | 2 | 2 | 2 | 2 | 2 | 3 | 3 | 3 | 3 |
| **Ceiling `P(D)`** | 2 | 2 | 2 | 3 | 3 | 3 | 3 | 3 | 3 | 4 | 4 |

- Keep every shot span `>= 2.0s`.
- Final beat should start at or before `~75%` of `D` so the consequence reads cleanly.

---

## 5. Dialogue & Voiceover Rules

- **Budget:** `dialogue_words <= floor(2.5 * U)` where `U = D - B` (reserve `B >= 1.5s` for breath, action, and reaction).
- **First speech:** `The quiet bearded veteran in a damp olive flannel jacket, speaking in a low, weathered baritone (S1), says <d>[English] Keep your head down.</d>`
- **Subsequent speech:** `(S1) replies <d>[English] Roof gets fixed before the frost.</d>`
- **Cross-cut speech:** Place `<scenetrans>` at both connecting points and explicitly state that the voice continues uninterrupted across the cut.
- **Off-screen voiceover:** Write `says in an off-screen voiceover <d>[English] ...</d>` and immediately follow with `The on-screen character's lips remain completely closed.`
- **Visible text whitelist:** Put intended signage/words in `"double quotes"` and explicitly exclude stray/garbled text when crisp brand fidelity matters.

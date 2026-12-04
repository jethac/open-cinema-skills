# Director Shot QC & Continuity Rubric

Use this rubric alongside `scripts/qc_clips.py` (`qc_report.json` + `<shot_id>_strip.jpg`) to judge every rendered clip before running `scripts/assemble_trailer.py`.

## 1. Automated Thresholds (`qc_clips.py`)

| Check | PASS | WARN | FAIL |
| :--- | :--- | :--- | :--- |
| **File & Probe** | `<shot_id>.mp4` exists, readable video stream | — | Missing file, unreadable, or `0s` duration |
| **Duration Drift** | `\|actual - target\| <= 1.2s` | `\|actual - target\| > 1.2s` (and `>= 50%` target) | `actual < 50%` of `shot["duration_sec"]` |
| **Black Frames** (`blackdetect=d=0.5`) | None | `>= 0.5s` black segment (`< 50%` of clip) | Black for `>= 50%` of clip duration |
| **Frozen Video** (`freezedetect=n=0.003:d=2.0`) | None | `>= 2.0s` frozen segment (`< 50%` of clip) | Frozen for `>= 50%` of clip duration |
| **Audio & Silence** (`silencedetect=n=-45dB:d=2.5`) | Audio stream present, no `>= 2.5s` silence | Missing audio stream or `>= 2.5s` silence | — |

> **Exit behavior:** `qc_clips.py` exits `0` when all shots are `PASS` or `WARN`, and exits `1` if any shot is `FAIL`. Both `FAIL` and `WARN` shot IDs are included in the printed `--shots ... --force` re-roll command so the director can inspect and decide.

---

## 2. Visual & Editorial Checklist (3-Frame Strips + Playback)

### A. Camera Grammar Lock (`gameplay` vs `cinematic`)
- **Gameplay shots:**
  - Must maintain the locked elevated/isometric pitch and altitude (e.g., ~18–20m overhead, ~40° downward pitch) across `10%`, `50%`, and `90%`.
  - **Reject (`FAIL`):** Camera drops to eye-level, zooms into a character close-up, inserts an unrequested reverse cut, or tilts into a horizon shot.
- **Cinematic shots:**
  - Framing, focal length feel, and multi-shot cut timing must match the manifest's `[Shot 1]` / `[Shot 2]` beat structure.
  - **Reject (`FAIL`):** Wrong shot scale (e.g., wide shot when an intimate over-the-shoulder or close-up was scripted) or jarring unmotivated whip/jump cuts.

### B. Identity & Wardrobe Continuity
- Compare adjacent shots in the same scene/act:
  - Face structure, hair length/color, facial hair, and age remain consistent.
  - Wardrobe (jackets, cardigans, boots) and signature props (bandaged wrist, tools, weapons, vehicles) match the reference assets.
  - Lighting direction, weather, and time-of-day palette match neighboring cuts.
- **Threshold:** Minor background prop shift = `WARN`; wrong outfit, swapped character identity, or day-for-night mismatch = `FAIL`.

### C. Motion & Physics Artifacts
- Inspect `10% -> 50% -> 90%` progression and spot-play flagged clips:
  - Characters walk, grip tools, pour, or drive with grounded weight and contact shadows.
  - **Reject (`FAIL`):** Frozen mannequin pose, rubbery/extra limbs, characters sliding without foot contact, vehicles clipping through walls, or background architecture melting mid-shot.

### D. Typography & Signage Hallucinations
- **In-world signage:** Storefronts, road signs, and papers must either be legible/plausible or naturally out of focus. Garbled gibberish front-and-center in frame = `FAIL`.
- **Fake HUD / Watermarks:** Raw `gameplay` renders must **not** bake in garbled UI bars, fake minimaps, or corner watermarks (clean HUD overlays are composited deterministically by `assemble_trailer.py`).

### E. Audio & Dialogue Sync
- Verify dialogue/VO clips have intelligible speech with no abrupt mid-word cutoffs at clip end.
- **Off-screen VO vs On-screen Dialogue:** If the prompt specifies off-screen voiceover (`lips remain completely closed`), reject clips where the character visibly mouths words. If on-screen dialogue is scripted, confirm the speaking character's jaw/head movement aligns roughly with the audio beat.
- **Ambient / SFX:** Ensure `silencedetect` warnings are genuinely intentional quiet pauses rather than dead/muted renders.

---

## 3. Decision Matrix

- **PASS:** Automated checks green + strip frames match camera grammar, identity, motion, and hygiene. Ready for `assemble_trailer.py`.
- **WARN (Hold / Spot-Check):** Minor duration drift (`1.2s–2.0s`), brief silence on an atmospheric beat, or minor background variance. Watch the clip once; keep if the edit hides it, otherwise re-roll.
- **FAIL (Mandatory Re-Roll):** Missing/short clip, camera grammar break (e.g., isometric dropping to eye-level), identity/wardrobe swap, severe physics/text artifact, or `>= 50%` black/frozen frames. Re-roll via `render_pipeline.py --shots <ids> --force`.

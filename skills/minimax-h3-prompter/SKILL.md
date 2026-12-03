---
name: minimax-h3-prompter
description: "Compile production-grade MiniMax H3 audiovisual prompts (T2VA, I2VA, FL2VA, L2VA, Full-Reference) enforcing exact schema fields, shot budgets M(D)/P(D), dialogue word ceilings, speaker IDs, and legal camera qualifiers."
---

# MiniMax H3 Prompter

Draft, audit, and repair prompts specifically for **MiniMax H3** (`5s–15s` native audiovisual clips with stereo soundscape, spoken dialogue, and multimodal references).

Read [h3-schema-and-invariants.md](references/h3-schema-and-invariants.md) for the exact templates, budget tables, and Full-Reference 6-section format.

## 1. Mode Selection

Pick the mode automatically from the available assets:
- **`t2va`**: No visual anchor images; generate audiovisual timeline purely from text.
- **`i2va`**: One concrete first-frame anchor image (`Picture 1`) developed forward in time.
- **`fl2va`**: Exact first frame (`Picture 1`) transitioning smoothly to an exact last frame (`Picture 2`).
- **`l2va`**: Infer an opening that converges cleanly onto `Picture 1` at the final timestamp.
- **`full-reference`**: Combine multiple reusable assets — character turnaround sheets, environment plates, source motion videos, or audio beds (`<Subject N>`, `<Picture N>`, `<Video N>`, `<Audio N>`).

## 2. Hard Invariants (Never Violate)

1. **Exact Base-Mode Field Order:**
   - Optional keyframe alignment line + blank line (for `i2va` / `fl2va` / `l2va`),
   - `integrated_multimodal_description: [Shot 1] ...`
   - `overall_soundscape: ...`
   - `non_diegetic_music: ...`
2. **Timestamp Discipline:**
   - `[Shot 1]` NEVER has a timestamp.
   - Every subsequent shot begins `[Shot k] At 00:SS.mmm, ...` with strictly increasing timestamps inside `D`.
   - Every shot span MUST be `>= 2.0` seconds.
   - Respect the shot budget table `M(D)` default / `P(D)` ceiling (`D=5..15`).
3. **Dialogue Budget & Exact Tagging:**
   - Tag all speech as `<d>[English] exact words.</d>` (using the actual spoken language).
   - Introduce each speaker once with visible + vocal traits + contiguous ID `(S1)`, `(S2)`. Reuse only `(S1)` on later lines. Never assign an ID to silent characters.
   - Let `U = D - B` (usable speech seconds after pauses/entrances/actions). Keep total spoken words `<= floor(2.5 * U)` and each shot's words `<= floor(2.5 * shot_usable_seconds)`.
   - For off-screen voiceover: write `says in an off-screen voiceover` and immediately after `</d>` state that the on-screen character's lips remain completely closed.
   - For silent scenes: NEVER write quoted thoughts or imagined dialogue (MiniMax H3 may speak them aloud). Describe emotion strictly via observable physical movement.
4. **Legal Camera Qualifiers:**
   - Amplitude MUST be `small` or `large`. **`medium amplitude` is strictly forbidden.**
   - Speed MUST be `slow` or `fast`. **`medium speed` is strictly forbidden.**
5. **Action Density:**
   - Match action count to duration `D`. Prioritize 1–2 clear, observable physical state changes per shot instead of cramming 6 competing micro-gestures.
   - State explicitly what must remain unchanged (e.g., locked isometric camera angle, character wardrobe, spatial layout of Picture 1).
6. **Sound Layers:**
   - `overall_soundscape`: 1–4 continuous English sentences — environmental bed first, then chronological screen-order physical sounds caused by visible actions. Never duplicate `<d>` dialogue here.
   - `non_diegetic_music`: 1–3 sentences describing audience-only score (instrumentation, tempo, dynamic arc), OR exact `N/A` if no score is desired.

## 3. Prompt Quality Audit Checklist

Before finalizing any prompt:
- [ ] Mode header matches attached images (`I2VA` / `FL2VA` / `Full-Reference`) with exact `S.SS` duration for `FL2VA`/`L2VA`.
- [ ] First described state in `I2VA` matches `Picture 1` exactly (no invented preceding action).
- [ ] Shot count `<= P(D)` and every shot span `>= 2.0s`.
- [ ] Zero occurrences of `medium amplitude` or `medium speed`.
- [ ] Dialogue word count `<= floor(2.5 * U)`.
- [ ] Visible signs/UI text quoted in double quotes only when intended; all unintended random text excluded.
- [ ] Verified with `python scripts/validate_manifest.py <manifest.json>`.

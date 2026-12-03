---
name: character-continuity
description: "Maintain cross-shot character, wardrobe, prop, and environment consistency without proprietary LoRA/Soul-ID lock-in by managing canonical reference sheets and multi-reference anchors."
---

# Character Continuity

An open, model-agnostic replacement for proprietary character-identity systems (like Soul ID). Instead of locking your cast inside a hosted identity model, you maintain a **local Asset Registry** inside your production `manifest.json` linking every character, wardrobe state, and recurring location to concrete still reference plates.

Read [reference-sheet-guide.md](references/reference-sheet-guide.md) for turnaround prompting and multi-reference anchoring rules.

## 1. Three-Stage Continuity Ladder

1. **Stage 1 — Canonical Reference Sheets (`assets.characters` / `assets.environments`):**
   - One locked turnaround or lineup plate per character/group showing face, silhouette, proportions, hair, and primary wardrobe.
   - One locked environment hero plate per recurring location (e.g., Farmstead Overview, Main Street Dusk, Sawmill Interior, Diner Booth).
2. **Stage 2 — Scene Hero Stills (Optional Bridge):**
   - For high-stakes shots with novel blocking, generate a single scene still conditioned on the character sheet + location plate, visually approve it, and feed it as `Picture 1` (`I2VA`).
3. **Stage 3 — Video Conditioning (`I2VA` / `FL2VA` / `Full-Reference`):**
   - Pass the locked location still as `first_frame` (`I2VA`) and the character sheet(s) as `reference_images` (`Full-Reference` `<Subject N>`).
   - For consecutive shots in the same scene, enable `chain_from_previous_last_frame: true` in the manifest so `render_pipeline.py` automatically extracts the final frame of clip `k-1` with `ffmpeg` and feeds it as `first_frame` of clip `k`.

## 2. Continuity Anchoring Rules

- **Never drift wardrobe silently:** Keep an explicit wardrobe string per character per Act (e.g., `damp olive-charcoal waxed flannel overshirt, dark work jeans, scuffed leather boots, white gauze bandage wrapped around left forearm`).
- **Track persistent state across the trailer:** Injuries (bandaged wrist/shoulder), weather (rain-wet hair vs. dry indoor knitwear), time of day, and world progression (broken bridge -> repaired cedar bridge; boarded storefront -> warmly lit open store) MUST be logged on the shot entry.
- **Describe concrete physical identity cues** in every new clip rather than relying only on proper names — video models do not know who "Marcus" or "Elena" is unless anchored via `<Subject N>` and visible cues.

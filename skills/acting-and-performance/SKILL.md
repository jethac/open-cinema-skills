---
name: acting-and-performance
description: "Direct human acting, emotional subtext, FACS micro-expressions, gaze shifts, silence/pauses, physical business, and multimodal video/audio performance transfer in AI video generation (including MiniMax H3)."
---

# Acting & Performance Direction

AI video models flatten vague emotion labels ("sad", "angry", "emotional") into melodramatic mugging or blank stares. Direct performances through **observable physical mechanics**: facial muscle tension, gaze vectors, breath timing, posture shifts, and tactile hand business.

Read [facs-and-blocking.md](references/facs-and-blocking.md) for the complete FACS-inspired micro-expression cue library, dialogue pacing rules, reaction timing formulas, and multimodal video/audio transfer guidelines.

---

## 1. Core Rule: Show Mechanics, Never Abstract Emotions

Never write `"she looks devastated"` or `"he feels guilty"`. Translate every internal state into **camera-visible anatomy**:
- **Eyes & Brows:** Blink rate, lid aperture, brow furrow (`AU4`), inner-brow lift (`AU1`), gaze aversion vs. held eye contact.
- **Mouth & Jaw:** Jaw clench (`AU23`/`AU24` lip press), subtle chin dimpling (`AU17`), asymmetric corner pull, parted lips before an interrupted line.
- **Breath & Posture:** Sharp nasal inhale before speaking, shoulder drop on exhale, weight shift from front foot to heel, throat swallow.
- **Physical Business:** Give the actor's hands a concrete object and task (wiping a counter, unthreading a cuff, turning a brass key) so subtext registers through rhythm changes—pausing mid-wipe, gripping tighter, setting the object down too carefully.

---

## 2. Gaze Shifts & Eyeline Discipline

Gaze carries more narrative weight than dialogue:
- **Avoidance:** Eyes drop to the tabletop or hands just *before* delivering an evasion, then flick up on the final word to check the listener's reaction.
- **Realization:** Eyes hold steady on the other speaker, then go still—no blink for 1.5 seconds—before a slow, small-amplitude head turn away.
- **Power Shift:** Lowering the chin slightly while keeping the gaze locked upward (`chin down, eyes up`) reads as quiet threat or resolve without raising vocal volume.
- **Shot/Reverse-Shot Continuity:** Always state frame-left / frame-right screen direction and where each character's eyeline lands (`looks frame-right toward S2`).

---

## 3. Silence, Pauses & Reaction Timing

In `5s–15s` clips, **silence is an active beat**:
- **Reserve Beat Time (`B`):** Leave `>= 1.5s` of non-speaking time in every dialogue clip for breath, physical business, and reaction landing.
- **Delayed Response:** Let the listener absorb a line for `0.8s–1.5s` (blinking once, jaw tightening, setting a cup down) before replying.
- **Silent Clips:** Never write quoted internal thoughts or unspoken lines in silent scenes—audiovisual models may vocalize them. Describe the silent beat purely via facial/body action and diegetic room tone.
- **Off-Screen Voiceover:** Explicitly state `says in an off-screen voiceover <d>[Language] ...</d>` and immediately follow with `The on-screen character's lips remain completely closed.`

---

## 4. Multimodal Video & Audio Performance Transfer

When using `full-reference` mode with `<Video N>` motion/performance references and/or `<Audio N>` vocal/sound references:
- **Never Audio-Only:** Every `<Audio N>` reference MUST be paired with at least one visual anchor (`<Picture N>`, `<Subject N>`, or `<Video N>`).
- **Match Framing & Proportions:** Keep camera distance and body proportions consistent between `<Video N>` and the target shot (e.g., medium close-up performance video -> medium close-up target framing). Mismatched framing causes limb warping or stiff head-bobbing.
- **Lock Identity vs. Transfer Motion:** In `retention_analysis:`, explicitly separate what comes from `<Subject 1>` / `<Picture 1>` (face, wardrobe, lighting, set) from what transfers from `<Video 1>` (head cadence, hand gesture timing, posture shift) and `<Audio 1>` (vocal timbre, cadence, breath rhythm).
- **Respect H3 Qualifiers:** Describe performance camera moves using only `small` / `large` amplitude and `slow` / `fast` speed (never `medium`).

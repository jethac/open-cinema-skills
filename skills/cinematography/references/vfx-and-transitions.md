# Open VFX & Transition Recipes

A vendor-neutral library of visual effects and shot-transition recipes for AI video generation, using **MiniMax H3-safe camera qualifiers** (`small` | `large` amplitude and `slow` | `fast` speed ONLY — **never** `medium`).

---

## 1. Camera-Driven VFX Recipes

### Bullet Time (360° Freeze-Orbit)
- **Use for:** Tactical peak, mid-air impact, raindrop/shell-casing suspension, hero reveal.
- **Mode:** `i2va` or `full-reference` (`8s–12s`, single `[Shot 1]` recommended).
- **Prompt Phrasing:**
  > `The subject and surrounding debris—raindrops, brass shell casings, and splintered wood—freeze completely suspended in mid-air while the camera executes a smooth 360-degree orbit around the subject with large amplitude at fast speed, 35mm anamorphic lens, crisp specular highlights.`
- **Lock Rule:** Explicitly state that the subject's pose, facial expression, and suspended particles remain frozen while only the camera orbits.

### Earth / Satellite Zoom (Orbital-to-Street or Street-to-Orbital)
- **Use for:** Geographic scale reveal, cold-open world anchor, rapid extraction/surveillance drop.
- **Mode:** `fl2va` (`10s–15s`, bridging `<Picture 1>` orbital/high-altitude plate to `<Picture 2>` street/rooftop plate) or `t2va`/`i2va`.
- **Prompt Phrasing (Descend):**
  > `Continuous unbroken aerial zoom in with large amplitude at fast speed descending from high-altitude cloud cover through drifting mist, past coastal ridges and pine canopy, locking smoothly onto the wet asphalt street below without cuts.`
- **Prompt Phrasing (Ascend):**
  > `Continuous unbroken vertical pull-out and zoom out with large amplitude at fast speed rising from the character on the porch, clearing the cedar roofline and valley fog until the entire peninsula and cloud deck are visible.`

### World Morph (FL2VA First + Last Frame Bridge)
- **Use for:** Dream-to-reality shift, past/present architectural transformation, intact-to-ruined location morph.
- **Mode:** `fl2va` (`8s–12s`) with `<Picture 1>` as the opening world state and `<Picture 2>` as the transformed target state.
- **Prompt Phrasing:**
  > `How the reference pictures align with the target video — Picture 1 (from Shot 1) aligns with the 0.00-second mark of the target video; Picture 2 (from Shot 1) aligns with the 10.00-second mark of the target video.`
  > `integrated_multimodal_description: [Shot 1] Static shot on a locked tripod; keeping the foreground framing and horizon line anchored, the sunlit timber storefront in Picture 1 seamlessly weathers and transforms in place—paint peeling, ivy creeping across the glass, warm afternoon light shifting into cold blue twilight rain—converging cleanly onto the exact abandoned state of Picture 2.`
- **Lock Rule:** Keep camera movement `static` or `dolly push-in with small amplitude at slow speed` so the morph reads cleanly without geometry smear.

### One-Take Continuous VFX
- **Use for:** Unbroken tracking through impossible spatial transitions (e.g., passing through a mirror, windowpane, or smoke wall into a new location).
- **Mode:** `i2va` or `fl2va` (`10s–15s`, single `[Shot 1]`, zero internal cuts).
- **Prompt Phrasing:**
  > `Continuous unbroken tracking shot with small amplitude at slow speed following the character forward toward the rain-streaked diner window; the camera glides seamlessly through the glass plane without cutting, emerging inside the warm tungsten-lit kitchen as steam parts around the lens.`

---

## 2. Editorial & Spatial Transitions

When cutting between `[Shot k]` and `[Shot k+1]` inside a single clip (remembering every shot span MUST be `>= 2.0s` and total shots `<= P(D)`):

| Transition | Prompt Phrasing (H3-Safe) | Best Used For |
|---|---|---|
| **Match-Cut (Shape / Motion)** | `[Shot 1] ... a circular brass compass spins in the palm. <scenetrans> [Shot 2] At 00:04.500, match-cut on the spinning circular motion to a round vinyl record rotating on a diner turntable, static shot on a locked tripod.` | Linking disparate locations or timelines via shared geometry/motion |
| **Whip-Pan Transition** | `[Shot 1] ... the character looks toward the alley. [Shot 2] At 00:04.000, rapid whip-pan right with large amplitude at fast speed blurring the brick wall into a neon-lit arcade interior, settling onto the suspect at the counter.` | High-energy kinetic shift between adjacent spaces |
| **Doorway / Occlusion Cutaway** | `[Shot 1] ... over-the-shoulder tracking shot with small amplitude at slow speed as the character steps through a dark doorframe that briefly fills the frame, emerging seamlessly into the sunlit courtyard on the other side.` | Hiding an interior/exterior lighting shift without a hard cut |
| **Isometric Roof Cutaway** | `[Shot 1] ... elevated three-quarter isometric tracking shot with small amplitude at slow speed; as the character breaches the front door, the building roof and upper walls cleanly cut away to expose the lit interior floorplan.` | Tactical gameplay interior breaches |
| **Cross-Cut Spoken Bridge** | Place `<scenetrans>` at the cut point and state: `(S1)'s voice continues uninterrupted across the cut as [Shot 2] At 00:05.000 cuts to ...` | Carrying dialogue smoothly across an edit |

---

## 3. Weather & Season Timelapse

- **Use for:** Establishing passage of time, crop/settlement growth, storm arrival, day-to-night mood shift.
- **Mode:** `i2va` or `fl2va` (`8s–12s`, single `[Shot 1]`).
- **Prompt Phrasing (Day-to-Night / Storm Arrival):**
  > `Static wide shot on a locked tripod; time accelerates smoothly over the valley farmstead as fast-moving cumulus clouds thicken into slate storm fronts, golden afternoon sunlight fades to deep cobalt dusk, warm tungsten lights flicker on inside the farmhouse windows, and light rain begins misting across the wet gravel.`
- **Prompt Phrasing (Season Shift via FL2VA):**
  > `Static wide shot on a locked tripod; keeping the barn roofline and pine ridge fixed, autumn amber foliage drops from the orchard trees, frost coats the fence rails, and light snow settles evenly across the roof until the frame matches Picture 2.`
- **Guardrail:** Keep foreground architecture locked on a tripod (`static shot on a locked tripod` or `pan right with small amplitude at slow speed`) so the temporal shift reads cleanly without melting structures.

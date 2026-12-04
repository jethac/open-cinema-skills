# Emotion Wheel & Virtual Camera/Lens Optics Reference

An open, model-agnostic reference for **Storyboard Studio** pre-visualization, emotion-driven blocking, and virtual optics selection. Use these tables when planning shots in `manifest.json` or generating visual beat boards with `scripts/build_storyboard.py`.

---

## 1. The 8-Spoke Cinematic Emotion Wheel

Each shot in a storyboard maps to one primary emotion (plus an intensity level `1`–`3`: `1 = subtle/simmering`, `2 = clear/engaged`, `3 = peak/overwhelming`). Optional manifest fields on a shot:

```json
"emotion": { "primary": "Tension", "intensity": 2 }
```

When `emotion` is omitted, `build_storyboard.py` infers a sensible default from the shot's `category`, `act`, `prompt`, and `hud` keywords.

| Emotion | Color Hex | Facial & Body Blocking | Lighting & Color Temp | Sound & Score Cue |
|---|---|---|---|---|
| **Tension** | `#E07A5F` | Off-center framing, tightened jaw, still hands hovering near a prop, averted or locked eye-line | Cool key (`5200K–6000K`) with hard single-source rim; deep shadow ratio `4:1` | Low sustained cello/synth pedal, ticking or distant metallic hum, sparse room tone |
| **Wonder** | `#F2CC8F` | Slow upward gaze, relaxed shoulders, open posture stepping into negative space | Warm golden rim (`3200K–3800K`) cutting through atmospheric mist or dust motes | Shimmering acoustic harmonics, airy pad swell, wide stereo environmental reverb |
| **Melancholy** | `#6B8CAE` | Downcast eyes, weighted shoulders, hands occupied with small repetitive ritual | Overcast silver-blue (`6500K`), soft diffused top light, muted desaturated mids | Solo felt piano or sparse fingerpicked acoustic, steady rain or distant wind |
| **Triumph** | `#E9C46A` | Chin lifted, squared stance, expansive arm/body motion across frame center | Warm late-afternoon sun (`3400K`), crisp specular highlights, lifted shadows `2:1` | Rising brass/strings or bright major-key acoustic cadence, crisp impact Foley |
| **Dread** | `#9B5DE5` | Deep background silhouette, obstructed foreground (doorframe/bars), slow recoil | Cold cyan/sodium split (`3800K` vs `6800K`), harsh overhead pools, crushed blacks | Sub-bass rumble, muffled heartbeat thump, hollow room resonance, sudden silence |
| **Intimacy** | `#E5989B` | Close two-shot or OTS, soft eye contact, shared prop (mug, letter, bandage) | Warm tungsten practicals (`2700K–3000K`), creamy bokeh falloff, gentle skin wrap | Close-mic breath, soft fabric/ceramic Foley, delicate solo instrument |
| **Chaos** | `#E63946` | Dynamic diagonal blocking, rapid cover-to-cover motion, debris/muzzle-flash accents | High-contrast strobe/practical flashes, mixed sodium/cyan, sparks and smoke | Punchy transient percussive hits, layered gunfire/glass/timber Foley, driving pulse |
| **Serenity** | `#81B29A` | Balanced rule-of-thirds, unhurried stride, rhythmic domestic or nature task | Soft balanced daylight (`5000K–5600K`), natural foliage bounce, clean midtones | Flowing water, birdcall, gentle breeze, warm unhurried acoustic groove |

---

## 2. Virtual Camera Bodies & Sensor Formats

Specify via `"optics": { "camera": "...", "lens": "...", "aperture": "...", "move": "...", "tempo": "..." }` or let `build_storyboard.py` parse from the prompt text.

| Camera Body Profile | Sensor / Aesthetic | Halation & Grain | Best Paired With |
|---|---|---|---|
| **35mm Film** | Classic 4-perf 35mm photochemical curve, rich shadow roll-off | Subtle warm highlight halation, fine organic 250D/500T grain | Prestige cutscenes, period drama, porch/diner dialogue |
| **Cinema Digital** | Large-format digital cinema (`4K/6K` clean latitude), neutral skin tones | Zero halation, ultra-clean low-light shadows | Modern thrillers, crisp night exteriors, sleek neo-noir |
| **Isometric Engine** | Locked elevated 3/4 orthographic/telephoto game camera (`38°–42°` pitch) | Clean PBR speculars, zero lens vignette or chromatic aberration | `gameplay` clips, tactical breaches, farm/town loops |
| **16mm Indie** | Textured `16mm` reversal/negative, pronounced grain structure | Strong halation around practicals, organic gate weave | Flashbacks, raw handheld intimacy, memory fragments |
| **Anamorphic Scope** | `2.39:1` widescreen squeeze aesthetic, oval bokeh, horizontal streak flares | Subtle cyan/amber horizontal streak on bright practicals | Wide valley establishing shots, climax standoffs |
| **Surveillance / Bodycam** | `28mm` wide rectilinear, slight edge distortion, cool cast | Digital sensor noise in shadows, timestamp HUD overlay | Syndicate intel, warehouse security, dead-drop recon |

---

## 3. Lens Focal Lengths & Depth-of-Field (`f`-Stop)

| Focal Length | Field of View & Perspective | Recommended `f`-Stop | Visual Effect |
|---|---|---|---|
| **18mm–24mm** | Ultra-wide; exaggerates foreground depth and architecture | `f/5.6 – f/8` | Cramped interiors, looming ceilings, surveillance |
| **28mm–35mm** | Wide-normal; environmental context while keeping faces readable | `f/2.2 – f/4` | Two-shots in diners/porches, walking-and-talking |
| **50mm** | Natural human-eye perspective; zero geometric distortion | `f/1.8 – f/2.8` | Intimate dialogue, prop handoffs, grounded realism |
| **65mm (Iso)** | Narrow tactical compression; keeps vertical walls parallel | `f/8 – f/11` | Elevated 3/4 isometric gameplay clarity |
| **85mm–135mm** | Portrait telephoto; compresses background into creamy bokeh | `f/1.4 – f/2.0` | Emotional hinges, eyes, hands, burner phone close-ups |

---

## 4. Era / Film Stock Look Profiles

- **Modern Prestige PBR:** Clean highlights, deep neutral-cool shadows, natural skin texture, zero cartoon outlines.
- **1970s Tungsten Negative (500T):** Warm amber midtones, lifted milky blacks, subtle halation on diner neons.
- **1990s PNW Neo-Noir:** Cool silver-blue overcast (`6500K`), emerald evergreen saturation, wet asphalt mirror speculars.
- **Bleach-Bypass Tactical:** Desaturated midtones, crushed blacks, metallic silver highlights for breach/combat beats.

---

## 5. Tempo Curves & Pacing

| Tempo | Cut / Beat Rhythm | Camera Speed Qualifier |
|---|---|---|
| **Slow Burn** | `8–15s` unbroken holds, minimal cuts | `with small amplitude at slow speed` |
| **Measured** | `4–7s` per shot, deliberate OTS/reverse | `with small amplitude at slow speed` |
| **Escalating** | `2.5–4s` tightening shots or accelerating track | `with large amplitude at slow speed` -> `fast speed` |
| **Kinetic Peak** | `2.0–3.0s` impacts or rapid tactical tracking | `with small amplitude at fast speed` / `large amplitude at fast speed` |

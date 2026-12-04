# In-Scene Hero Plates: Production Craft Guide

## 1. Why In-Scene Hero Plates Beat Studio Portrait Lineups

When anchoring characters for video generation, teams often default to generating straight-on, neutral-gray studio portrait lineups ("character mugshots" on a blank backdrop). In practice, **in-scene hero plates**—characters placed naturally inside their actual environment lighting and camera grammar—are superior for two critical reasons:

1. **Identity & World Continuity:**
   - Video models condition heavily on the color temperature, bounce light, shadow direction, and lens depth of `first_frame`. A studio-lit portrait pasted into a rain-slicked dusk forest or warm lantern-lit diner creates an immediate lighting mismatch ("cutout" look) and causes skin tones, hair highlights, and fabric textures to flicker during the first second of motion.
   - An **in-scene plate** locks the character's silhouette, wardrobe, and facial structure *already bathed in the scene's key light, rim light, and atmospheric haze*, giving `I2VA` and `Full-Reference` a seamless physical baseline.
2. **Avoiding Anti-Deepfake Portrait Moderation Blocks:**
   - Straight-on, tightly cropped, studio-lit human face portraits frequently trigger automated anti-deepfake and biometric-likeness moderation filters on image and video APIs—even for fictional characters.
   - Placing the character **in-scene** (medium shot or 3/4 view, engaged in a grounded physical action, with natural environmental context, stylized/cinematic grading, and asymmetric lighting) frames the image clearly as **narrative cinema or game art** rather than a biometric headshot, dramatically reducing false-positive moderation rejections.

### Practical Rule of Thumb
- Use **in-scene medium/wide hero plates** for `first_frame` (`I2VA` / `FL2VA`) and primary scene anchors.
- Keep characters in **3/4 profile or natural action poses** (looking toward a prop, workbench, horizon, or scene partner) rather than staring dead-center into the lens.
- Always specify **diegetic light sources** (sodium-vapor streetlamp, overcast skylight, amber hearth, CRT monitor glow) so character skin and clothing share the environment's palette.

---

## 2. Concrete Prompt Recipes

### Recipe A: Environment Establishing Plate (No Characters / World Anchor)
Use this to lock architecture, weather, time of day, and color palette before introducing characters.

```text
Wide 35mm anamorphic establishing plate of [LOCATION], [TIME OF DAY & WEATHER].
[ARCHITECTURAL / TERRAIN DETAILS: materials, wear, props, foliage].
Lighting: [PRIMARY DIEGETIC LIGHT SOURCE] casting [DIRECTION] shadows, balanced by
[AMBIENT FILL / SKY BOUNCE], subtle atmospheric haze catching light shafts.
Camera: 28mm wide-angle lens, eye-level tripod lock-off, deep focus, crisp foreground-to-background
layering. Naturalistic film grain, muted cinema color grade, zero text, zero UI, zero watermarks.
```

**Example:**
```text
Wide 35mm anamorphic establishing plate of a weathered cedar coastal sawmill at blue hour
after light rain. Wet timber stacks, rusted corrugated awning, puddles reflecting warm
amber tungsten bulbs strung along the eaves, misty pine ridge in the background.
Lighting: warm 2700K practical work-lamps contrasting against cool slate-blue twilight sky,
soft wet specular highlights on planks. Camera: 28mm wide-angle lens, static tripod
eye-level framing, deep focus, clean negative space in upper-left sky. Natural film texture,
zero text, zero UI.
```

---

### Recipe B: Isometric Gameplay Plate (Simulated Gameplay Anchor)
Use this for `>= 66.7%` simulated-gameplay trailers so `I2VA` starts from authentic elevated 3/4 game-cam geometry rather than drifting into a movie close-up.

```text
Elevated 3/4 isometric gameplay camera plate of [BIOME / ARENA / BASE], looking down at a
40-degree angle. [PLAYER CHARACTER SILHOUETTE & DISTINCTIVE WARDROBE] positioned at
[SCREEN THIRD], [ACTION / STANCE: e.g., holding lantern, inspecting workbench, bracing shield]
facing [DIRECTION] with clear walkable ground and readable pathing ahead.
Environment: [GRID-READABLE PROPS, COVER, INTERACTIVE OBJECTS, TERRAIN TEXTURES].
Style: crisp stylized-realistic game engine render, high silhouette contrast between character
and floor, clean ambient occlusion, directional key light from upper-left casting grounded
contact shadows. Zero HUD, zero health bars, zero floating icons, zero text.
```

**Example:**
```text
Elevated 3/4 isometric gameplay camera plate of an overgrown stone ruin courtyard at dusk,
looking down at a 40-degree angle. A lone explorer in a dusty ochre poncho and slate backpack
stands on the lower-left cobblestone path, holding a warm brass lantern toward a cracked
moss-covered archway ahead. Clear walkable stone tiles, scattered wooden crates, glowing
blue rune brazier on the right. Crisp game-engine render, high figure-ground contrast,
grounded contact shadows, directional moonlight from upper-left. Zero HUD, zero UI, zero text.
```

---

### Recipe C: 35mm Cutscene Plate (In-Scene Character Hero Frame)
Use this for narrative beats, dialogue setups, and `FL2VA` start/end keyframes. Keeps the character grounded in the scene and avoids portrait-mugshot moderation triggers.

```text
35mm cinematic cutscene still, medium-wide 3/4 framing of [CHARACTER: age, build, hair,
distinctive wardrobe & persistent state e.g. bandaged forearm] inside [ENVIRONMENT].
Pose & blocking: [NATURAL ACTION / 3/4 GAZE DIRECTION—not staring into camera],
[INTERACTING WITH PROP OR SCENE PARTNER].
Lighting: [MOTIVATED KEY LIGHT] sculpting one side of the face and shoulders, cool/warm
[RIM LIGHT] separating silhouette from background, natural depth-of-field falloff.
Optics: 50mm spherical cinema lens, f/2.0, subtle halation, realistic skin and fabric texture,
cinematic color grade matching [ACT PALETTE]. Zero text, zero letterboxing, zero watermarks.
```

**Example:**
```text
35mm cinematic cutscene still, medium-wide 3/4 framing of a weathered mechanic in her late 30s
with tied-back dark hair, oil-stained olive canvas jacket, and a white gauze wrap on her
left wrist, standing beside a cluttered wooden repair bench in a dim garage. She leans
forward in 3/4 profile, adjusting a brass pressure gauge with a wrench, eyes focused on the
mechanism. Lighting: warm overhead incandescent drop-lamp sculpting her brow and jacket folds,
cool overcast daylight spilling from a cracked roll-up door behind her. 50mm cinema lens,
f/2.0, shallow depth of field, subtle film grain, zero text, zero watermarks.
```

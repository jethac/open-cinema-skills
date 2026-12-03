---
name: cinematography
description: "Direct camera optics, lenses, lighting, DoP movement presets, and dual camera grammar (elevated 3/4 isometric gameplay-cam vs. 35mm cinematic scenes) for AI video generation."
---

# Cinematography

Replace vague adjectives ("cinematic", "epic", "amazing camera") with **production-exact camera language**: focal length, sensor/stock texture, camera elevation, motivated movement, amplitude/speed qualifiers, lighting contrast, and blocking.

Read [camera-presets.md](references/camera-presets.md) for the complete open library of 30+ DoP camera movement, lens, and lighting recipes.

## 1. Shot Composition Formula

Construct shot types compositionally — never as bloated keyword soup:

`[SIZE? + MOVE? + ANGLE? + TIME-OF-DAY? + OTHER?] + shot`

Use **1–2 production-meaningful modifiers** per shot (e.g., `elevated three-quarter tracking shot`, `over-the-shoulder push-in shot`, `low-angle dusk static shot`).

## 2. Dual Camera Grammar (Game Trailers)

### Mode A: Simulated Gameplay Camera (Isometric / Tactical 3D)
When generating `category: "gameplay"` clips for an elevated 3/4 isometric 3D game (e.g., *XCOM 2* / *Crusader: No Remorse* / *Stardew 3D*):
- **Angle & Elevation:** Elevated 3/4 isometric angle pitched down ~35°–42°, narrow telephoto lens feel (`50mm–85mm` equivalent compression so vertical walls stay nearly parallel with minimal wide-angle barrel distortion).
- **Camera Behavior:** Smooth **player-locked tracking** (`tracking with small amplitude at slow speed` for farm/town exploration; `tracking with small amplitude at fast speed` + brief micro-shake on breaches/explosions during combat).
- **Interiors:** Explicitly describe **clean architectural roof/upper-wall cutaway** when the player breaches or enters a building so the interior floorplan, doorways, cover, and enemies remain 100% readable from above.
- **Forbidden in Gameplay Clips:** No dutch angles, no shallow bokeh macro close-ups, no rack-focus pulls onto faces, no shaky handheld documentary wobble.

### Mode B: 35mm Cinematic Cutscene Camera
When generating `category: "cinematic"` clips:
- **Optics:** 35mm anamorphic or spherical prime (`35mm` environmental two-shot, `50mm` intimate conversation, `85mm` shallow DoF portrait at `f/1.8–f/2.0`), natural tungsten/rain speculars, restrained film grain and halation.
- **Movement:** Motivated, deliberate DoP moves — slow dolly push-in on emotional realization, subtle arc around a two-shot, locked tripod static shot for tension, over-the-shoulder shot/reverse-shot across dialogue cuts.
- **Blocking & Eye-line:** Always specify who is frame-left vs. frame-right, where they look, and what physical business their hands perform (pouring coffee, tightening a bandage, setting keys on a counter).

## 3. Formal Movement Qualifiers (MiniMax H3 Compatible)

When appending formal movement qualifiers:
- **Legal Amplitude:** `small` or `large` ONLY. (**Never** write `medium amplitude`.)
- **Legal Speed:** `slow` or `fast` ONLY. (**Never** write `medium speed`.)
- **Do not duplicate speed** in both an adjective and a formal slot (e.g., write `dolly push-in with small amplitude at slow speed`, NOT `slow dolly push-in at slow speed`).

## 4. Lighting & Atmosphere Anchors

Define **three concrete lighting layers** in `[Shot 1]` of every clip:
1. **Key source & temperature:** e.g., cool overcast silver-blue PNW sky, warm 2800K tungsten diner pendant, harsh overhead sodium floodlight.
2. **Atmosphere & surface response:** e.g., drifting pine mist, rain-slicked wet asphalt specular reflections, damp dark loam, cordite smoke catching flashlight cones.
3. **Shadow / silhouette discipline:** keep the player character and focal props separated from the background via rim light, backlit doorway haze, or contrasting wardrobe value.

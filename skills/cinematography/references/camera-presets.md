# Open DoP Camera, Lens & Lighting Presets

An open-source, model-agnostic replacement for proprietary cinema camera/motion preset menus. Pick **one** camera move per shot and motivate it by story or gameplay state.

---

## 1. Camera Movement Presets (DoP Library)

### Framing & Approach Moves
| Preset | Prompt Phrasing (H3-Safe Qualifiers) | Best Used For |
|---|---|---|
| **Dolly Push-In** | `dolly push-in with small amplitude at slow speed` | Realization, tension tightening, dialogue hinge |
| **Dolly Pull-Out** | `dolly pull-out with large amplitude at slow speed` | Isolation, revealing full scale of an estate or aftermath |
| **Crash Zoom** | `zoom in with large amplitude at fast speed` | Sudden threat, weapon draw, shock punctuation |
| **Slow Creep Zoom** | `zoom in with small amplitude at slow speed` | Uncanny surveillance, quiet menace |
| **Pedestal Up / Crane Reveal** | `pedestal up and tilt down with large amplitude at slow speed` | Transitioning from 35mm cutscene up into elevated 3/4 gameplay view |
| **Pedestal Down / Drop-In** | `pedestal down with large amplitude at slow speed` | Descending from wide world overview into intimate street/porch scene |

### Orbital & Lateral Moves
| Preset | Prompt Phrasing | Best Used For |
|---|---|---|
| **Arc Left / Right (45°)** | `arc left around the subject with small amplitude at slow speed` | Two-shot tension, hero reveal, weapon inspection |
| **360° Orbit** | `orbit around the subject with large amplitude at fast speed` | Freeze-frame / bullet-time tactical peak or hero turnaround |
| **Lateral Truck** | `truck right parallel to the subject with large amplitude at slow speed` | Walking down Main Street, passing storefronts, parallax trees |
| **Pan Reveal** | `pan right with small amplitude at slow speed` | Following an eyeline from a prop to a character |
| **Tilt Reveal** | `tilt up with small amplitude at slow speed` | Boots on wet gravel up to face, or porch up to mountain valley |

### Tracking, Tactical & Gameplay Moves
| Preset | Prompt Phrasing | Best Used For |
|---|---|---|
| **Isometric Calm Follow** | `elevated three-quarter isometric tracking shot following the player character with small amplitude at slow speed` | Farming, watering, fishing approach, town walking |
| **Isometric Tactical Combat** | `elevated three-quarter isometric tracking shot leading slightly ahead of the player character with small amplitude at fast speed` | Gun-fu breaches, cover-to-cover rolls, vaulting |
| **Isometric Overview Sweep** | `high elevated three-quarter isometric truck across the valley with large amplitude at slow speed` | Multi-acre farmstead / seasonal estate transformation |
| **Doorway Breach Cutaway** | `elevated three-quarter static shot as the building roof cleanly cuts away to expose the interior floorplan, subtle impact shake on breach` | Interior room raids, tactical sightlines |
| **Over-the-Shoulder Follow** | `over-the-shoulder tracking shot with small amplitude at slow speed` | Entering a diner, approaching a dead-drop pier |
| **Locked Tripod Static** | `static shot on a locked tripod` | Deadpan comedy, menacing standoff, clean HUD readability |
| **Handheld Tension** | `handheld shot with small amplitude at slow speed` | Post-raid exhaustion, late-night burner phone dread |

---

## 2. Lens & Camera Body Profiles

| Profile | Visual Signature | Pair With |
|---|---|---|
| **Isometric Tactical Telephoto (`65mm` equiv, `f/8`)** | Minimal perspective distortion, crisp deep focus across ground, crops, cover, and characters | All `gameplay` clips |
| **35mm Anamorphic Prestige (`35mm`, `f/2.2`)** | Subtle horizontal flare, rich shadow roll-off, natural environmental context around subjects | Establishing cutscenes, diner two-shots |
| **50mm Intimate Natural (`50mm`, `f/1.8`)** | Human-eye perspective, clean skin/fabric PBR detail, soft background separation | Dialogue, porch meetings, Pemberley reveal |
| **85mm Portrait Compression (`85mm`, `f/1.4`)** | Creamy bokeh, tight focus on eyes/micro-expressions/hands/props | Emotional hinges, burner phone close-ups |
| **Security / Cold Surveillance (`28mm`, `f/5.6`)** | Crisp deep focus, slight cool greenish fluorescent cast | Warehouse/port intel, syndicate operations |

---

## 3. Lighting Recipes (PNW / Noir / Prestige PBR)

- **PNW Rain Dawn:** Overcast cool silver-blue skylight (`6500K`), wet reflective cedar and mud, soft volumetric valley mist clinging to Douglas fir ridges, warm `2800K` porch bulb spilling onto rain droplets.
- **Twin Peaks Diner Tungsten:** Warm amber pendant lamps (`2700K`), glowing red-orange neon sign through rain-streaked glass, deep cool teal night outside, glossy formica reflections.
- **Wet Asphalt Dusk:** Cobalt twilight sky (`5200K`), golden storefront interiors, wet gravel and asphalt mirror reflections, drifting chimney smoke.
- **Sawmill Breach Night:** Cold cyan moonlight + harsh overhead sodium/halogen work lamps (`3800K`), drifting sawdust and rain illuminated by muzzle flashes, bright orange electrical transformer sparks.
- **Golden Mist Estate (Payoff):** Low late-afternoon amber sun (`3400K`) cutting sideways through valley mist over green-gold orchards, warm rim light on hair and knitwear.

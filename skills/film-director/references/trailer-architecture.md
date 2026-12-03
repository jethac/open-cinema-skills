# Long-Form Game Trailer Architecture (3–5 Minutes, >= 2/3 Simulated Gameplay)

A 5-minute (300-second) reveal trailer plays like a **miniature short film fused with a playable vertical slice**. Audiences drop off if it feels like 300 seconds of disconnected b-roll or a pure CGI movie with no proof of playability.

## 1. The 70/30 Split Rule

When the brief calls for **"at least two-thirds simulated gameplay"**, target **70% gameplay / 30% cinematic + title cards** (~210s gameplay, ~90s cinematics/titles in a 300s cut):

- **Buffer against edit trims:** Crossfades and tight trims during assembly can shave 0.3–0.5s off clip tails; starting at 70% guarantees the finished master stays comfortably above 66.7%.
- **Gameplay clips must look *playable*:**
  - Consistent camera angle, FOV, and movement velocity across every gameplay clip of the same genre mode.
  - Readable player-character silhouette near frame center (with slight cursor/aim lead during combat).
  - Real-time physical cause-and-effect (tool hits soil -> soil darkens; bullet hits crate -> splinters fly; character opens door -> interior roof cuts away).
  - Clean, understated HUD composited deterministically in `ffmpeg` (clock, weather, cash/resources, ammo/stamina) — **never** ask the video model to hallucinate fine HUD typography.

## 2. Five-Act 5-Minute Pacing Blueprint (300 Seconds)

| Act | Window | Runtime | Gameplay Share | Dramatic & Mechanical Goal |
|---|---|---|---|---|
| **Act I — World & Daily Loop** | 0:00–0:58 | ~58s | ~36–40s | Hook atmosphere in 35mm, crane smoothly into gameplay camera, establish the quiet core loop (farm/explore/interact/cozy ritual). |
| **Act II — Friction & Cast** | 0:58–1:56 | ~58s | ~40–44s | Walk the hub/town in gameplay; introduce NPCs, social stakes, and the antagonist pressure squeezing the world; one tight 35mm dialogue scene. |
| **Act III — The Strategic Dilemma** | 1:56–2:58 | ~62s | ~42–46s | Reveal the core systemic tension (e.g., dual economy / contract bifurcation / stealth vs. loud); contrast two distinct playstyles in gameplay. |
| **Act IV — Climax & Escalation** | 2:58–4:08 | ~70s | ~54–60s | Peak simulated-gameplay showcase: kinetic action, environmental destruction, morning-after consequences, and progression/takeover payoff. |
| **Act V — Emotional Payoff & Lockup** | 4:08–5:00 | ~52s | ~30–34s | Wide seasonal/world-evolution gameplay montage proving long-term payoff -> 35mm emotional reveal -> crisp title card + tagline. |

## 3. Clip Duration & Rhythm Guidelines (MiniMax H3)

MiniMax H3 produces 5s–15s clips with native synchronized audio:
- **12–15s clips (`M(D)=3` internal shots):** Use for continuous gameplay sequences (walking across a zone, multi-beat combat encounters, sustained dialogue exchanges) to maximize temporal coherence and minimize hard jumps.
- **8–10s clips (`M(D)=2` internal shots):** Use for montage beats, contrasts, and escalating action sequences.
- **4–6s clips (`M(D)=1–2`):** Use for sharp visual punctuation, title cards, or impact reveals.
- **Total clips for 300s:** Typically **24–30 clips** (far easier to keep visually coherent than 60+ disconnected 5-second clips).

## 4. Audio & Music Arc Across Multi-Clip Trailers

Because each video clip generates its own stereo audio bed, keep sonic continuity across cuts by:
1. Locking a **consistent global instrumentation palette** in `non_diegetic_music` across each Act (e.g., Act I: sparse acoustic steel-string guitar + cello drone; Act III: muted pulsing synth bass + brushed snare; Act IV: low industrial percussion + bowed strings; Act V: warm piano + swelling strings).
2. Keeping `overall_soundscape` grounded in shared environmental beds (PNW rain, river rush, wet gravel footsteps, distant timber/industrial hum) so `ffmpeg` short audio crossfades (`acrossfade=d=0.25`) knit clips seamlessly.
3. Reserving `<d>…</d>` spoken lines for **high-impact 35mm cutscenes and crisp radio/VO hooks** (≤ 2.5 words/sec), letting diegetic gameplay SFX (soil, river splash, door kick, suppressed rifle, shattering glass) carry the gameplay stretches.

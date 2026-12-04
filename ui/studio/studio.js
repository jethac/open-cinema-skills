/* Open Cinema Studio — Client Application */

(() => {
  "use strict";

  const SHOT_CEILING = {
    4: 2, 5: 2, 6: 2, 7: 2, 8: 3, 9: 3,
    10: 3, 11: 3, 12: 3, 13: 3, 14: 4, 15: 4,
  };

  const EMOTIONS = [
    { name: "Tension",    color: "#38bdf8" },
    { name: "Urgency",    color: "#f43f5e" },
    { name: "Resolve",    color: "#f59e0b" },
    { name: "Warmth",     color: "#fb923c" },
    { name: "Serenity",   color: "#10b981" },
    { name: "Awe",        color: "#2dd4bf" },
    { name: "Melancholy", color: "#60a5fa" },
    { name: "Dread",      color: "#94a3b8" },
  ];

  const INTENSITY_LABELS = ["", "Low", "Mid", "Peak"];

  const OP_DEFAULTS = {
    swap_person:     { backend: "api",   prompt: "Replace target performer identity and wardrobe using reference plate while preserving blocking, gaze, and lighting." },
    change_angle:    { backend: "api",   prompt: "Re-shoot beat from a dramatic low three-quarter camera angle with natural spatial parallax and matched pacing." },
    change_location: { backend: "api",   prompt: "Transplant foreground subject performance cleanly into the target environment plate with matched ambient lighting." },
    move_camera:     { backend: "api",   prompt: "Apply a smooth 35mm dolly push-in with small amplitude at slow speed holding horizon lock." },
    relight:         { backend: "comfy", prompt: "Warm tungsten rim from camera right, cool overcast ambient fill, natural shadow rolloff." },
    inpaint:         { backend: "comfy", prompt: "Cleanly remove unwanted background rig/prop with temporally stable texture fill." },
    upscale:         { backend: "comfy", prompt: "Upscale to 1080p temporal diffusion enhancement with LAB color lock and crisp micro-detail." },
    reframe:         { backend: "api",   prompt: "Reframe composition cleanly for target aspect ratio preserving subject headroom and kinetic continuity." },
  };

  const state = {
    project: null,
    manifest: null,
    shotsMetaById: {},
    assets: {},
    v2v: null,
    activeTab: "timeline",
    selectedShotId: null,
    playheadSec: 0,
    fps: 24,
    pxPerSec: 11,
    monitorSource: "clip", // "clip" | "master"
    showGuides: true,
    showHud: true,
    actFilterTimeline: "all",
    sbActFilter: "all",
    sbCatFilter: "all",
    sbSearch: "",
    erSelectedShotId: null,
    erViewMode: "split",
    erWipePct: 50,
    dirty: false,
    shuttleRate: 1.0,
    cmdj: {
      kind: "cinematic",
      preset: "35mm Push-In",
      refs: [],
      dryRun: true,
    },
    dragShotId: null,
  };

  const $ = (sel) => document.querySelector(sel);
  const $$ = (sel) => Array.from(document.querySelectorAll(sel));

  /* ==================== HELPERS ==================== */
  function clamp(val, min, max) {
    return Math.max(min, Math.min(max, val));
  }

  function formatTimecode(sec, fps = state.fps) {
    const safe = Math.max(0, Number(sec) || 0);
    const totalFrames = Math.floor(safe * fps + 0.0001);
    const frames = totalFrames % Math.round(fps);
    const totalSec = Math.floor(totalFrames / Math.round(fps));
    const s = totalSec % 60;
    const m = Math.floor(totalSec / 60) % 60;
    const h = Math.floor(totalSec / 3600);
    const pad = (n) => String(n).padStart(2, "0");
    return `${pad(h)}:${pad(m)}:${pad(s)}:${pad(frames)}`;
  }

  function formatMMSS(sec) {
    const s = Math.max(0, Math.round(sec || 0));
    const m = Math.floor(s / 60);
    const r = s % 60;
    return `${String(m).padStart(2, "0")}:${String(r).padStart(2, "0")}`;
  }

  function toast(msg, kind = "info", durationMs = 3400) {
    const container = $("#toast-container");
    const el = document.createElement("div");
    el.className = `toast ${kind}`;
    el.textContent = msg;
    container.appendChild(el);
    setTimeout(() => {
      el.style.opacity = "0";
      el.style.transition = "opacity 220ms ease";
      setTimeout(() => el.remove(), 250);
    }, durationMs);
  }

  function setDirty(flag) {
    state.dirty = flag;
    $("#dirty-dot").classList.toggle("hidden", !flag);
  }

  async function apiJson(url, opts = {}) {
    const res = await fetch(url, {
      headers: { "Content-Type": "application/json", ...(opts.headers || {}) },
      ...opts,
    });
    const data = await res.json().catch(() => ({ ok: false, error: `HTTP ${res.status}` }));
    if (!res.ok || data.ok === false) {
      throw new Error(data.error || data.stderr || `Request failed (${res.status})`);
    }
    return data;
  }

  function getShots() {
    return (state.manifest && state.manifest.shots) ? state.manifest.shots : [];
  }

  function getShotById(id) {
    return getShots().find((s) => s.id === id) || null;
  }

  function getShotMeta(id) {
    return state.shotsMetaById[id] || null;
  }

  function recomputeTimelineLayout() {
    let cursor = 0;
    let gp = 0;
    let cin = 0;
    let tc = 0;
    let rendered = 0;

    for (const [idx, shot] of getShots().entries()) {
      const dur = Number(shot.duration_sec) || 0;
      const meta = state.shotsMetaById[shot.id] || {
        id: shot.id,
        rendered: false,
        staged: false,
        video_url: null,
        thumb_url: shot.first_frame && state.assets[shot.first_frame] ? state.assets[shot.first_frame].url : null,
        cues: [],
        has_dialogue: false,
        studio: { emotion: "Tension", intensity: 2, lens: "35mm", aperture: "f/2.8", camera_move: "Dolly Push-In", tempo: "Measured", notes: "" },
      };
      meta.index = idx;
      meta.start_sec = cursor;
      meta.end_sec = cursor + dur;
      meta.duration_sec = dur;
      if (shot.studio) {
        meta.studio = { ...meta.studio, ...shot.studio };
      } else {
        shot.studio = { ...meta.studio };
      }
      state.shotsMetaById[shot.id] = meta;

      if (shot.category === "gameplay") gp += dur;
      else if (shot.category === "title_card") tc += dur;
      else cin += dur;

      if (meta.rendered) rendered += 1;
      cursor += dur;
    }

    const total = cursor;
    const gpPct = total > 0 ? (gp / total) * 100 : 0;
    const cinPct = total > 0 ? (cin / total) * 100 : 0;
    const tcPct = total > 0 ? (tc / total) * 100 : 0;
    const minGp = Number((state.manifest && state.manifest.min_gameplay_ratio) || 0) * 100;

    $("#metric-duration").textContent = formatMMSS(total);
    const gpEl = $("#metric-gp");
    gpEl.textContent = `${Math.round(gpPct)}% GP`;
    gpEl.className = `mono ${gpPct + 0.05 >= minGp ? "gp-ok" : "gp-warn"}`;
    $("#metric-rendered").textContent = `${rendered}/${getShots().length}`;
    $("#ratio-bar-gp").style.width = `${gpPct.toFixed(1)}%`;
    $("#ratio-bar-cin").style.width = `${cinPct.toFixed(1)}%`;
    $("#ratio-bar-tc").style.width = `${tcPct.toFixed(1)}%`;
    $("#tc-total").textContent = formatTimecode(total);
    $("#th-v1-count").textContent = `${getShots().length} clips`;

    return total;
  }

  function getTotalDuration() {
    return getShots().reduce((acc, s) => acc + (Number(s.duration_sec) || 0), 0);
  }

  function findShotAtTime(sec) {
    const shots = getShots();
    if (!shots.length) return null;
    for (const s of shots) {
      const m = getShotMeta(s.id);
      if (m && sec >= m.start_sec && sec < m.end_sec) return s;
    }
    return shots[shots.length - 1];
  }

  /* ==================== LOAD PROJECT ==================== */
  async function loadProject() {
    const data = await apiJson("/api/project");
    state.project = data;
    state.manifest = data.manifest;
    state.assets = data.assets || {};
    state.v2v = data.v2v_manifest;
    state.fps = Number((data.metrics && data.metrics.fps) || 24);

    state.shotsMetaById = {};
    for (const m of data.shots_meta || []) {
      state.shotsMetaById[m.id] = m;
    }

    $("#project-title").textContent = data.metrics.project || data.manifest_name;
    $("#project-title").title = data.metrics.project || data.manifest_name;
    $("#monitor-spec").textContent = `${data.metrics.output_size || "1344x768"} · ${state.fps}fps`;
    $("#btn-source-master").disabled = !data.master_video;

    recomputeTimelineLayout();

    const shots = getShots();
    if (shots.length > 0) {
      state.selectedShotId = shots[0].id;
      state.playheadSec = 0;
    }
    if (state.v2v && state.v2v.shots && state.v2v.shots.length > 0) {
      state.erSelectedShotId = state.v2v.shots[0].id;
    }

    renderAll();
    if (state.selectedShotId) {
      loadMonitorForShot(state.selectedShotId, 1.2);
    }
  }

  function renderAll() {
    recomputeTimelineLayout();
    renderActFilterPills();
    renderTimeline();
    renderNleInspector();
    renderStoryboard();
    renderEditingRoom();
  }

  /* ==================== TAB NAVIGATION ==================== */
  function switchTab(tabName) {
    state.activeTab = tabName;
    $$(".tab-btn").forEach((b) => {
      const active = b.dataset.tab === tabName;
      b.classList.toggle("active", active);
      b.setAttribute("aria-selected", active ? "true" : "false");
    });
    $$(".workspace-view").forEach((v) => v.classList.remove("active"));
    $(`#view-${tabName}`).classList.add("active");

    if (tabName === "storyboard") {
      renderStoryboard();
    } else if (tabName === "editing-room") {
      renderEditingRoom();
    } else if (tabName === "timeline") {
      renderTimeline();
    }
  }

  /* ==================== TAB 1: PREVIEW MONITOR ==================== */
  const nleVideo = $("#nle-video");
  const nlePoster = $("#nle-fallback-poster");

  function loadMonitorForShot(shotId, initialLocalSeek = 1.2) {
    const shot = getShotById(shotId);
    const meta = getShotMeta(shotId);
    if (!shot || !meta) return;

    $("#monitor-shot-pill").textContent = `${shot.id} · ${shot.title || shot.id}`;
    $("#hud-shot-badge").textContent = `${shot.id.toUpperCase()} · ACT ${shot.act || 1} · ${(shot.mode || "").toUpperCase()}`;
    const catBadge = $("#hud-cat-badge");
    catBadge.textContent = (shot.category || "cinematic").replace("_", " ").toUpperCase();
    catBadge.style.color =
      shot.category === "gameplay" ? "#6ee7b7" :
      shot.category === "cinematic" ? "#fcd34d" : "#e2e8f0";

    updateLiveSubtitle(meta, initialLocalSeek);

    if (state.monitorSource === "master" && state.project && state.project.master_video) {
      nlePoster.classList.add("hidden");
      nleVideo.classList.remove("hidden");
      const masterUrl = state.project.master_video.url;
      if (!nleVideo.dataset.loadedSrc || nleVideo.dataset.loadedSrc !== masterUrl) {
        nleVideo.dataset.loadedSrc = masterUrl;
        nleVideo.src = masterUrl;
      }
      const targetTime = meta.start_sec + Math.min(initialLocalSeek, Math.max(0, meta.duration_sec - 0.2));
      seekVideoSafely(nleVideo, targetTime);
      return;
    }

    if (meta.video_url) {
      nlePoster.classList.add("hidden");
      nleVideo.classList.remove("hidden");
      if (meta.thumb_url) nleVideo.poster = meta.thumb_url;
      if (nleVideo.dataset.loadedSrc !== meta.video_url) {
        nleVideo.dataset.loadedSrc = meta.video_url;
        nleVideo.src = meta.video_url;
      }
      const seekAt = Math.min(initialLocalSeek, Math.max(0.15, meta.duration_sec * 0.3));
      seekVideoSafely(nleVideo, seekAt);
    } else {
      nleVideo.pause();
      nleVideo.classList.add("hidden");
      if (meta.thumb_url) {
        nlePoster.src = meta.thumb_url;
        nlePoster.classList.remove("hidden");
      } else {
        nlePoster.classList.add("hidden");
      }
    }
    updateTransportReadout();
  }

  function seekVideoSafely(videoEl, sec) {
    const target = Math.max(0, Number(sec) || 0);
    const apply = () => {
      try {
        if (isFinite(videoEl.duration) && videoEl.duration > 0) {
          videoEl.currentTime = clamp(target, 0, Math.max(0, videoEl.duration - 0.04));
        } else {
          videoEl.currentTime = target;
        }
      } catch (_) { /* ignore seek race */ }
    };
    if (videoEl.readyState >= 1) {
      apply();
    } else {
      videoEl.addEventListener("loadedmetadata", apply, { once: true });
    }
  }

  function updateLiveSubtitle(meta, localSec) {
    const el = $("#hud-subtitle-live");
    if (!meta || !meta.cues || !meta.cues.length) {
      el.classList.add("hidden");
      return;
    }
    const active = meta.cues.find((c) => localSec >= c.offset_sec && localSec <= c.offset_sec + c.duration_sec) || meta.cues[0];
    if (active) {
      el.textContent = active.kind === "dialogue" ? `${active.speaker}: "${active.text}"` : active.text;
      el.classList.remove("hidden");
    } else {
      el.classList.add("hidden");
    }
  }

  function updateTransportReadout() {
    $("#tc-current").textContent = formatTimecode(state.playheadSec);
    $("#tl-playhead-tc").textContent = formatTimecode(state.playheadSec);
    $("#playhead").style.left = `${Math.round(state.playheadSec * state.pxPerSec)}px`;

    const meta = getShotMeta(state.selectedShotId);
    if (meta && meta.duration_sec > 0) {
      const local = clamp(state.playheadSec - meta.start_sec, 0, meta.duration_sec);
      $("#clip-scrubber").value = String(Math.round((local / meta.duration_sec) * 1000));
      updateLiveSubtitle(meta, local);
    }
  }

  function selectShot(shotId, seekLocal = 0.8) {
    const shot = getShotById(shotId);
    const meta = getShotMeta(shotId);
    if (!shot || !meta) return;
    state.selectedShotId = shotId;
    state.playheadSec = meta.start_sec + Math.min(seekLocal, Math.max(0, meta.duration_sec - 0.1));
    renderNleInspector();
    highlightSelectedTimelineClip();
    loadMonitorForShot(shotId, seekLocal);
    updateTransportReadout();
    if (state.activeTab === "storyboard") {
      renderStoryboardInspector();
    }
  }

  function highlightSelectedTimelineClip() {
    $$(".clip-block").forEach((el) => el.classList.toggle("selected", el.dataset.shotId === state.selectedShotId));
    $$(".audio-block").forEach((el) => el.classList.toggle("selected", el.dataset.shotId === state.selectedShotId));
  }

  function togglePlayPause() {
    if (nleVideo.classList.contains("hidden")) return;
    if (nleVideo.paused) {
      nleVideo.playbackRate = Math.max(0.25, Math.abs(state.shuttleRate));
      nleVideo.play().catch(() => {});
    } else {
      nleVideo.pause();
    }
    syncPlayButtons();
  }

  function syncPlayButtons() {
    const playing = !nleVideo.paused;
    $("#icon-play").classList.toggle("hidden", playing);
    $("#icon-pause").classList.toggle("hidden", !playing);
  }

  function stepFrame(deltaFrames) {
    if (nleVideo.classList.contains("hidden")) return;
    nleVideo.pause();
    syncPlayButtons();
    const stepSec = deltaFrames / state.fps;
    seekVideoSafely(nleVideo, (nleVideo.currentTime || 0) + stepSec);
    state.playheadSec = clamp(state.playheadSec + stepSec, 0, getTotalDuration());
    updateTransportReadout();
  }

  function jumpRelativeShot(delta) {
    const shots = getShots();
    const idx = shots.findIndex((s) => s.id === state.selectedShotId);
    if (idx < 0) return;
    const nextIdx = clamp(idx + delta, 0, shots.length - 1);
    selectShot(shots[nextIdx].id, 0.5);
  }

  nleVideo.addEventListener("timeupdate", () => {
    if (nleVideo.paused) return;
    if (state.monitorSource === "master") {
      state.playheadSec = nleVideo.currentTime || 0;
      const hit = findShotAtTime(state.playheadSec);
      if (hit && hit.id !== state.selectedShotId) {
        state.selectedShotId = hit.id;
        renderNleInspector();
        highlightSelectedTimelineClip();
      }
    } else {
      const meta = getShotMeta(state.selectedShotId);
      if (meta) {
        state.playheadSec = meta.start_sec + (nleVideo.currentTime || 0);
      }
    }
    updateTransportReadout();
  });
  nleVideo.addEventListener("play", syncPlayButtons);
  nleVideo.addEventListener("pause", syncPlayButtons);

  /* ==================== TAB 1: SHOT INSPECTOR ==================== */
  function renderNleInspector() {
    const shot = getShotById(state.selectedShotId);
    const meta = getShotMeta(state.selectedShotId);
    if (!shot || !meta) return;

    $("#insp-shot-id").textContent = shot.id;
    const statusEl = $("#insp-status-badge");
    if (meta.staged) {
      statusEl.textContent = "STAGED MP4";
      statusEl.className = "status-pill rendered";
    } else if (meta.rendered) {
      statusEl.textContent = "RAW MP4";
      statusEl.className = "status-pill rendered";
    } else {
      statusEl.textContent = "UNRENDERED";
      statusEl.className = "status-pill pending";
    }

    $("#insp-title").value = shot.title || "";
    $("#insp-category").value = shot.category || "cinematic";
    $("#insp-mode").value = shot.mode || "i2va";
    $("#insp-duration").value = String(shot.duration_sec || 8);
    $("#insp-act").value = String(shot.act || 1);

    const st = meta.studio || {};
    $("#insp-camera-notes").value = st.notes || `${st.lens || "35mm"} ${st.camera_move || ""} · ${st.aperture || "f/2.8"}`.trim();

    const promptVal = shot.category === "title_card"
      ? JSON.stringify(shot.title_card || {}, null, 2)
      : (shot.prompt || "");
    $("#insp-prompt").value = promptVal;

    const words = promptVal.trim() ? promptVal.trim().split(/\s+/).length : 0;
    const ceiling = SHOT_CEILING[shot.duration_sec] || 4;
    $("#insp-prompt-meta").textContent = `${words} words · H3 max ${ceiling} cuts`;

    // Reference thumbnails
    const strip = $("#insp-refs-strip");
    strip.innerHTML = "";
    const refs = [];
    if (shot.first_frame) refs.push({ key: shot.first_frame, role: "1ST" });
    for (const r of shot.reference_images || []) {
      refs.push({ key: r, role: "REF" });
    }
    $("#insp-ref-count").textContent = `${refs.length} plate${refs.length === 1 ? "" : "s"}`;

    if (!refs.length) {
      strip.innerHTML = `<span class="muted" style="font-size:11px;">No reference plates bound</span>`;
    } else {
      for (const r of refs) {
        const asset = state.assets[r.key];
        const chip = document.createElement("div");
        chip.className = "ref-thumb-chip";
        const imgHtml = asset && asset.url ? `<img src="${asset.url}" alt="${r.key}" />` : "";
        chip.innerHTML = `${imgHtml}<span>${r.key}</span><span class="ref-role-badge">${r.role}</span>`;
        strip.appendChild(chip);
      }
    }
  }

  function bindInspectorInputs() {
    const updateField = (fn) => {
      const shot = getShotById(state.selectedShotId);
      if (!shot) return;
      fn(shot);
      setDirty(true);
      recomputeTimelineLayout();
      renderTimeline();
      renderNleInspector();
    };

    $("#insp-title").addEventListener("input", (e) => {
      updateField((s) => { s.title = e.target.value; });
    });
    $("#insp-category").addEventListener("change", (e) => {
      updateField((s) => { s.category = e.target.value; });
    });
    $("#insp-mode").addEventListener("change", (e) => {
      updateField((s) => { s.mode = e.target.value; });
    });
    $("#insp-duration").addEventListener("change", (e) => {
      const v = clamp(parseInt(e.target.value, 10) || 4, 2, 15);
      updateField((s) => { s.duration_sec = v; });
    });
    $("#insp-act").addEventListener("change", (e) => {
      const v = clamp(parseInt(e.target.value, 10) || 1, 1, 12);
      updateField((s) => { s.act = v; });
    });
    $("#insp-camera-notes").addEventListener("input", (e) => {
      const shot = getShotById(state.selectedShotId);
      const meta = getShotMeta(state.selectedShotId);
      if (!shot || !meta) return;
      shot.studio = { ...(meta.studio || {}), notes: e.target.value };
      meta.studio = shot.studio;
      setDirty(true);
    });
    $("#insp-prompt").addEventListener("input", (e) => {
      const shot = getShotById(state.selectedShotId);
      if (!shot) return;
      if (shot.category === "title_card") {
        try { shot.title_card = JSON.parse(e.target.value); } catch (_) { /* typing */ }
      } else {
        shot.prompt = e.target.value;
      }
      setDirty(true);
    });

    $("#btn-move-shot-left").addEventListener("click", () => moveSelectedShot(-1));
    $("#btn-move-shot-right").addEventListener("click", () => moveSelectedShot(1));
    $("#btn-reroll-shot").addEventListener("click", async () => {
      const shot = getShotById(state.selectedShotId);
      if (!shot) return;
      try {
        const res = await apiJson("/api/generate-at-playhead", {
          method: "POST",
          body: JSON.stringify({
            shot_id: shot.id,
            title: shot.title,
            kind: shot.category,
            mode: shot.mode,
            duration: shot.duration_sec,
            act: shot.act,
            prompt: shot.prompt || "",
            first_frame: shot.first_frame || null,
            reference_assets: [
              ...(shot.first_frame ? [shot.first_frame] : []),
              ...(shot.reference_images || []),
            ],
            dry_run: true,
          }),
        });
        toast(`Re-roll verified (${shot.id}): ${res.status}`, "ok");
      } catch (err) {
        toast(`Re-roll failed: ${err.message}`, "err");
      }
    });
  }

  function moveSelectedShot(delta) {
    const shots = getShots();
    const idx = shots.findIndex((s) => s.id === state.selectedShotId);
    const target = idx + delta;
    if (idx < 0 || target < 0 || target >= shots.length) return;
    const [item] = shots.splice(idx, 1);
    shots.splice(target, 0, item);
    setDirty(true);
    renderAll();
    toast(`Moved ${item.id} to position #${target + 1}`, "info", 1800);
  }

  /* ==================== TAB 1: MULTI-TRACK TIMELINE ==================== */
  function renderActFilterPills() {
    const acts = Array.from(new Set(getShots().map((s) => Number(s.act || 1)))).sort((a, b) => a - b);
    const build = (containerSel, activeVal, onSelect) => {
      const wrap = $(containerSel);
      wrap.innerHTML = "";
      const allBtn = document.createElement("button");
      allBtn.className = `act-pill ${activeVal === "all" ? "active" : ""}`;
      allBtn.textContent = "All Acts";
      allBtn.onclick = () => onSelect("all");
      wrap.appendChild(allBtn);
      for (const a of acts) {
        const b = document.createElement("button");
        b.className = `act-pill ${String(activeVal) === String(a) ? "active" : ""}`;
        b.textContent = `Act ${a}`;
        b.onclick = () => onSelect(String(a));
        wrap.appendChild(b);
      }
    };

    build("#tl-act-filters", state.actFilterTimeline, (val) => {
      state.actFilterTimeline = val;
      renderActFilterPills();
      renderTimeline();
      if (val !== "all") {
        const first = getShots().find((s) => String(s.act) === val);
        if (first) {
          const m = getShotMeta(first.id);
          if (m) $("#tracks-scroll").scrollLeft = Math.max(0, m.start_sec * state.pxPerSec - 24);
        }
      }
    });

    build("#sb-act-filters", state.sbActFilter, (val) => {
      state.sbActFilter = val;
      renderActFilterPills();
      renderStoryboard();
    });
  }

  function deterministicWaveHeights(seedStr, count, hasDialogue) {
    let h = 2166136261;
    for (let i = 0; i < seedStr.length; i++) {
      h ^= seedStr.charCodeAt(i);
      h = Math.imul(h, 16777619);
    }
    const out = [];
    for (let i = 0; i < count; i++) {
      h ^= h << 13;
      h ^= h >>> 17;
      h ^= h << 5;
      const norm = ((h >>> 0) % 100) / 100;
      const env = Math.sin(((i + 0.5) / count) * Math.PI);
      const base = hasDialogue ? 0.32 : 0.2;
      out.push(Math.round((base + norm * (hasDialogue ? 0.65 : 0.52) * (0.55 + 0.45 * env)) * 100));
    }
    return out;
  }

  function renderTimeline() {
    const totalSec = getTotalDuration();
    const px = state.pxPerSec;
    const widthPx = Math.max(1200, Math.ceil(totalSec * px) + 80);

    const canvas = $("#tracks-canvas");
    canvas.style.width = `${widthPx}px`;

    // 1. Time Ruler
    const ruler = $("#ruler-lane");
    ruler.innerHTML = "";
    const majorStep = px >= 16 ? 5 : px >= 9 ? 10 : 20;
    const minorStep = majorStep / 2;
    for (let t = 0; t <= totalSec + majorStep; t += minorStep) {
      const tick = document.createElement("div");
      const isMajor = Math.abs(t % majorStep) < 0.01;
      tick.className = `ruler-tick ${isMajor ? "major" : "minor"}`;
      tick.style.left = `${Math.round(t * px)}px`;
      if (isMajor) tick.textContent = formatMMSS(t);
      ruler.appendChild(tick);
    }

    // 2. Acts Marker Bar
    const actsLane = $("#acts-lane");
    actsLane.innerHTML = "";
    const actSpans = [];
    for (const s of getShots()) {
      const m = getShotMeta(s.id);
      const act = Number(s.act || 1);
      if (!actSpans.length || actSpans[actSpans.length - 1].act !== act) {
        actSpans.push({ act, start: m.start_sec, end: m.end_sec, count: 1 });
      } else {
        actSpans[actSpans.length - 1].end = m.end_sec;
        actSpans[actSpans.length - 1].count += 1;
      }
    }
    for (const sp of actSpans) {
      const el = document.createElement("div");
      const actColorIdx = ((sp.act - 1) % 4) + 1;
      el.className = `act-span act-span-${actColorIdx}`;
      el.style.left = `${Math.round(sp.start * px) + 1}px`;
      el.style.width = `${Math.max(24, Math.round((sp.end - sp.start) * px) - 3)}px`;
      el.innerHTML = `<span>ACT ${sp.act}</span><span>${Math.round(sp.end - sp.start)}s · ${sp.count}</span>`;
      actsLane.appendChild(el);
    }

    // 3. V1 Video, A1 Audio, S1 Subtitles
    const v1 = $("#v1-lane");
    const a1 = $("#a1-lane");
    const s1 = $("#s1-lane");
    v1.innerHTML = "";
    a1.innerHTML = "";
    s1.innerHTML = "";

    for (const shot of getShots()) {
      const meta = getShotMeta(shot.id);
      const leftPx = Math.round(meta.start_sec * px) + 1;
      const wPx = Math.max(28, Math.round(meta.duration_sec * px) - 3);
      const dimmed = state.actFilterTimeline !== "all" && String(shot.act) !== state.actFilterTimeline;

      // V1 Clip Card
      const clip = document.createElement("div");
      clip.className = `clip-block cat-${shot.category || "cinematic"} ${shot.id === state.selectedShotId ? "selected" : ""} ${dimmed ? "dimmed" : ""}`;
      clip.dataset.shotId = shot.id;
      clip.draggable = true;
      clip.style.left = `${leftPx}px`;
      clip.style.width = `${wPx}px`;
      clip.title = `${shot.id} — ${shot.title} (${shot.duration_sec}s · ${shot.mode})`;

      const thumbHtml = meta.thumb_url
        ? `<img class="clip-thumb-bg" src="${meta.thumb_url}" alt="${shot.id}" />`
        : "";
      const kindShort = shot.category === "gameplay" ? "GP" : shot.category === "title_card" ? "TITLE" : "CIN";

      clip.innerHTML = `
        ${thumbHtml}
        <div class="clip-scrim"></div>
        <div class="clip-cat-bar"></div>
        <div class="clip-inner">
          <div class="clip-top">
            <span class="clip-id-group">
              <span class="render-dot ${meta.rendered ? "ok" : "missing"}"></span>
              <span class="clip-id">${shot.id}</span>
            </span>
            ${wPx >= 56 ? `<span class="clip-dur">${shot.duration_sec}s</span>` : ""}
          </div>
          <div class="clip-title">${escapeHtml(shot.title || shot.id)}</div>
          <div class="clip-bottom">
            <span class="clip-kind-tag">${kindShort}</span>
            ${wPx > 96 ? `<span class="mono" style="font-size:9px;color:#94a3b8;">${shot.mode || ""}</span>` : ""}
          </div>
        </div>
      `;

      clip.addEventListener("click", () => selectShot(shot.id, 1.0));
      clip.addEventListener("dragstart", (e) => {
        state.dragShotId = shot.id;
        e.dataTransfer.effectAllowed = "move";
        e.dataTransfer.setData("text/plain", shot.id);
      });
      clip.addEventListener("dragover", (e) => {
        e.preventDefault();
        clip.classList.add("drag-over");
      });
      clip.addEventListener("dragleave", () => clip.classList.remove("drag-over"));
      clip.addEventListener("drop", (e) => {
        e.preventDefault();
        clip.classList.remove("drag-over");
        const fromId = state.dragShotId || e.dataTransfer.getData("text/plain");
        if (fromId && fromId !== shot.id) {
          reorderShotDrag(fromId, shot.id);
        }
      });
      v1.appendChild(clip);

      // A1 Audio Block
      const ab = document.createElement("div");
      const isTitle = shot.category === "title_card";
      ab.className = `audio-block ${isTitle ? "silent" : ""} ${meta.has_dialogue ? "has-dialogue" : ""} ${shot.id === state.selectedShotId ? "selected" : ""}`;
      ab.dataset.shotId = shot.id;
      ab.style.left = `${leftPx}px`;
      ab.style.width = `${wPx}px`;
      ab.onclick = () => selectShot(shot.id, 0.5);

      const barCount = clamp(Math.floor(wPx / 5), 4, 42);
      const heights = deterministicWaveHeights(shot.id + (shot.title || ""), barCount, meta.has_dialogue);
      const barsHtml = isTitle
        ? `<span class="mono muted" style="font-size:9px;padding-left:4px;">SILENT / TITLE</span>`
        : `<div class="wave-bars">${heights.map((h) => `<span class="wave-bar" style="height:${h}%"></span>`).join("")}</div>`;
      ab.innerHTML = `${barsHtml}${meta.has_dialogue ? `<span class="audio-dl-badge">VO/DLG</span>` : ""}`;
      a1.appendChild(ab);

      // S1 Subtitles / Title Cues
      for (const cue of meta.cues || []) {
        const cueLeft = Math.round((meta.start_sec + cue.offset_sec) * px) + 1;
        const cueW = Math.max(46, Math.round(cue.duration_sec * px) - 2);
        const pill = document.createElement("div");
        pill.className = `sub-pill ${cue.kind === "title_card" ? "title-cue" : ""}`;
        pill.style.left = `${cueLeft}px`;
        pill.style.width = `${Math.min(cueW, Math.max(46, wPx - 2))}px`;
        pill.title = `${cue.speaker}: ${cue.text}`;
        pill.innerHTML = `<span class="sub-speaker">${escapeHtml(cue.speaker)}</span><span>${escapeHtml(cue.text)}</span>`;
        pill.onclick = () => selectShot(shot.id, cue.offset_sec);
        s1.appendChild(pill);
      }
    }

    updateTransportReadout();
  }

  function reorderShotDrag(fromId, targetId) {
    const shots = getShots();
    const fromIdx = shots.findIndex((s) => s.id === fromId);
    const toIdx = shots.findIndex((s) => s.id === targetId);
    if (fromIdx < 0 || toIdx < 0 || fromIdx === toIdx) return;
    const [moved] = shots.splice(fromIdx, 1);
    shots.splice(toIdx, 0, moved);
    setDirty(true);
    renderAll();
    toast(`Reordered ${moved.id} before ${targetId}`, "info", 2000);
  }

  function bindTimelineScrubbing() {
    let scrubbing = false;
    const scrubToClientX = (clientX) => {
      const scrollEl = $("#tracks-scroll");
      const rect = scrollEl.getBoundingClientRect();
      const x = clientX - rect.left + scrollEl.scrollLeft;
      const sec = clamp(x / state.pxPerSec, 0, getTotalDuration());
      state.playheadSec = sec;
      const hit = findShotAtTime(sec);
      if (hit) {
        const m = getShotMeta(hit.id);
        const local = Math.max(0, sec - m.start_sec);
        if (hit.id !== state.selectedShotId) {
          state.selectedShotId = hit.id;
          renderNleInspector();
          highlightSelectedTimelineClip();
          loadMonitorForShot(hit.id, local);
        } else if (!nleVideo.classList.contains("hidden")) {
          seekVideoSafely(nleVideo, state.monitorSource === "master" ? sec : local);
        }
      }
      updateTransportReadout();
    };

    const startScrub = (e) => {
      scrubbing = true;
      scrubToClientX(e.clientX);
    };
    $("#ruler-lane").addEventListener("mousedown", startScrub);
    $("#playhead-cap").addEventListener("mousedown", startScrub);
    window.addEventListener("mousemove", (e) => {
      if (scrubbing) scrubToClientX(e.clientX);
    });
    window.addEventListener("mouseup", () => { scrubbing = false; });

    $("#tl-zoom").addEventListener("input", (e) => {
      state.pxPerSec = Number(e.target.value) || 11;
      renderTimeline();
    });

    $("#btn-tl-fit").addEventListener("click", () => {
      const avail = Math.max(600, $("#tracks-scroll").clientWidth - 40);
      const total = Math.max(10, getTotalDuration());
      state.pxPerSec = clamp(Number((avail / total).toFixed(2)), 3.8, 34);
      $("#tl-zoom").value = String(Math.round(state.pxPerSec));
      renderTimeline();
    });
  }

  /* ==================== CTRL+J INLINE PLAYHEAD COMPOSER ==================== */
  function openCmdJModal() {
    const current = getShotById(state.selectedShotId) || getShots()[0];
    const nextNum = getShots().length + 1;
    let candidateId = `s${String(nextNum).padStart(2, "0")}`;
    while (getShotById(candidateId)) candidateId = `s${String(nextNum + Math.floor(Math.random() * 90)).padStart(2, "0")}`;

    $("#cmdj-shot-id").value = candidateId;
    $("#cmdj-shot-title").value = "";
    $("#cmdj-prompt").value = "";
    $("#cmdj-output-box").classList.add("hidden");
    $("#cmdj-context").textContent = current
      ? `Insert after ${current.id} · ${formatTimecode(state.playheadSec)} · Act ${current.act || 1}`
      : `Insert at ${formatTimecode(state.playheadSec)}`;

    // Pre-select first asset if available
    const assetKeys = Object.keys(state.assets);
    state.cmdj.refs = current && current.first_frame ? [current.first_frame] : (assetKeys.length ? [assetKeys[0]] : []);
    renderCmdJRefGrid();
    updateCmdJDurationReadout();

    $("#modal-cmdj").classList.remove("hidden");
    setTimeout(() => $("#cmdj-shot-title").focus(), 40);
  }

  function closeCmdJModal() {
    $("#modal-cmdj").classList.add("hidden");
  }

  function updateCmdJDurationReadout() {
    const dur = parseInt($("#cmdj-duration").value, 10) || 8;
    const ceil = SHOT_CEILING[dur] || 3;
    $("#cmdj-dur-readout").textContent = `${dur}s · Max ${ceil} internal cuts`;
  }

  function renderCmdJRefGrid() {
    const grid = $("#cmdj-ref-grid");
    grid.innerHTML = "";
    const keys = Object.keys(state.assets);
    if (!keys.length) {
      grid.innerHTML = `<span class="muted" style="grid-column:span 4;font-size:11px;">No declared project assets in manifest.assets</span>`;
      return;
    }
    for (const key of keys) {
      const asset = state.assets[key];
      const selIdx = state.cmdj.refs.indexOf(key);
      const card = document.createElement("div");
      card.className = `cmdj-ref-card ${selIdx >= 0 ? "selected" : ""}`;
      card.innerHTML = `
        ${asset.url ? `<img src="${asset.url}" alt="${key}" />` : ""}
        ${selIdx >= 0 ? `<span class="cmdj-ref-check">${selIdx === 0 ? "1ST" : `REF ${selIdx}`}</span>` : ""}
        <div class="cmdj-ref-name">${escapeHtml(key)}</div>
      `;
      card.onclick = () => {
        const idx = state.cmdj.refs.indexOf(key);
        if (idx >= 0) state.cmdj.refs.splice(idx, 1);
        else state.cmdj.refs.push(key);
        renderCmdJRefGrid();
      };
      grid.appendChild(card);
    }
    $("#cmdj-ref-summary").textContent = state.cmdj.refs.length
      ? `${state.cmdj.refs.length} selected (first_frame: ${state.cmdj.refs[0]})`
      : "None selected (will use t2va)";
  }

  async function submitCmdJ() {
    const btn = $("#btn-cmdj-submit");
    btn.disabled = true;
    btn.textContent = "Running...";
    const current = getShotById(state.selectedShotId);

    try {
      const payload = {
        shot_id: $("#cmdj-shot-id").value.trim(),
        insert_after: current ? current.id : null,
        title: $("#cmdj-shot-title").value.trim() || `Composed Beat ${$("#cmdj-shot-id").value.trim()}`,
        kind: state.cmdj.kind,
        mode: $("#cmdj-mode").value,
        duration: parseInt($("#cmdj-duration").value, 10) || 8,
        act: current ? Number(current.act || 1) : 1,
        camera_preset: state.cmdj.preset,
        prompt: $("#cmdj-prompt").value.trim(),
        reference_assets: [...state.cmdj.refs],
        first_frame: state.cmdj.refs[0] || null,
        dry_run: state.cmdj.dryRun,
      };

      const res = await apiJson("/api/generate-at-playhead", {
        method: "POST",
        body: JSON.stringify(payload),
      });

      $("#cmdj-output-box").classList.remove("hidden");
      $("#cmdj-output-cmd").textContent = res.command || "render_pipeline.py";
      $("#cmdj-output-badge").textContent = res.dry_run ? "DRY-RUN OK" : "RENDERED";
      $("#cmdj-output-pre").textContent = [res.note, res.stdout, res.stderr].filter(Boolean).join("\n");

      // Insert shot right after playhead shot
      if (res.shot) {
        const shots = getShots();
        const insertIdx = current ? shots.findIndex((s) => s.id === current.id) + 1 : shots.length;
        shots.splice(insertIdx, 0, res.shot);
        const ffUrl = res.shot.first_frame && state.assets[res.shot.first_frame] ? state.assets[res.shot.first_frame].url : null;
        state.shotsMetaById[res.shot.id] = {
          id: res.shot.id,
          rendered: !res.dry_run && res.shot.category !== "title_card",
          staged: false,
          video_url: null,
          thumb_url: ffUrl,
          first_frame_url: ffUrl,
          references: [],
          cues: [],
          has_dialogue: false,
          studio: { emotion: "Tension", intensity: 2, lens: "35mm", aperture: "f/2.8", camera_move: state.cmdj.preset, tempo: "Measured", notes: "" },
        };
        setDirty(true);
        renderAll();
        selectShot(res.shot.id, 0);
        toast(`Inserted ${res.shot.id} at playhead (${res.dry_run ? "dry-run verified" : "rendered"})`, "ok");
      }
    } catch (err) {
      $("#cmdj-output-box").classList.remove("hidden");
      $("#cmdj-output-badge").textContent = "ERROR";
      $("#cmdj-output-pre").textContent = err.message;
      toast(`Compose failed: ${err.message}`, "err");
    } finally {
      btn.disabled = false;
      btn.innerHTML = `Generate &amp; Insert <kbd>Ctrl+↵</kbd>`;
    }
  }

  /* ==================== TAB 2: STORYBOARD STUDIO ==================== */
  function renderStoryboard() {
    const grid = $("#sb-grid");
    grid.innerHTML = "";
    const q = state.sbSearch.trim().toLowerCase();

    const filtered = getShots().filter((s) => {
      if (state.sbActFilter !== "all" && String(s.act) !== state.sbActFilter) return false;
      if (state.sbCatFilter !== "all" && s.category !== state.sbCatFilter) return false;
      if (q) {
        const hay = `${s.id} ${s.title || ""} ${s.prompt || ""}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });

    $("#sb-count").textContent = `${filtered.length} shot${filtered.length === 1 ? "" : "s"}`;

    for (const shot of filtered) {
      const meta = getShotMeta(shot.id);
      const st = (meta && meta.studio) || {};
      const card = document.createElement("article");
      card.className = `sb-card cat-${shot.category || "cinematic"} ${shot.id === state.selectedShotId ? "selected" : ""}`;
      card.dataset.shotId = shot.id;

      const excerpt = shot.category === "title_card"
        ? ((shot.title_card && shot.title_card.headline) || shot.title || "")
        : extractPromptSummary(shot.prompt || "");

      card.innerHTML = `
        <div class="sb-card-thumb">
          <div class="sb-card-stripe"></div>
          ${meta && meta.thumb_url ? `<img src="${meta.thumb_url}" alt="${shot.id}" />` : ""}
          <div class="sb-thumb-badges">
            <span class="sb-pill">${shot.id} · ACT ${shot.act || 1}</span>
            <span class="sb-pill">${shot.duration_sec}s</span>
          </div>
        </div>
        <div class="sb-card-body">
          <div class="sb-card-title">${escapeHtml(shot.title || shot.id)}</div>
          <div class="sb-card-excerpt">${escapeHtml(excerpt)}</div>
          <div class="sb-card-footer">
            <span>${st.lens || "35mm"} · ${st.aperture || "f/2.8"}</span>
            <span class="sb-emotion-tag">${escapeHtml(st.emotion || "Tension")}</span>
          </div>
        </div>
      `;

      card.addEventListener("click", () => {
        state.selectedShotId = shot.id;
        $$(".sb-card").forEach((c) => c.classList.toggle("selected", c.dataset.shotId === shot.id));
        renderStoryboardInspector();
      });
      card.addEventListener("dblclick", () => {
        selectShot(shot.id, 0.8);
        switchTab("timeline");
      });
      grid.appendChild(card);
    }

    renderStoryboardInspector();
  }

  function extractPromptSummary(prompt) {
    if (!prompt) return "";
    const sumMatch = prompt.match(/summary:\s*(.+?)(?:\n\n|\n[a-z_]+:|$)/is);
    if (sumMatch) return sumMatch[1].replace(/\s+/g, " ").trim();
    const multiMatch = prompt.match(/(?:integrated_multimodal_description|detailed_description):\s*(?:\[Shot\s+1\]\s*)?(.+?)(?:\[Shot\s+2\]|overall_soundscape:|$)/is);
    if (multiMatch) return multiMatch[1].replace(/\s+/g, " ").trim();
    return prompt.replace(/\s+/g, " ").trim();
  }

  function renderStoryboardInspector() {
    const shot = getShotById(state.selectedShotId) || getShots()[0];
    if (!shot) return;
    const meta = getShotMeta(shot.id);
    const st = meta.studio || { emotion: "Tension", intensity: 2, lens: "35mm", aperture: "f/2.8", camera_move: "Dolly Push-In", tempo: "Measured" };

    $("#sb-insp-id").textContent = shot.id;
    $("#sb-insp-title").textContent = shot.title || shot.id;
    $("#sb-insp-sub").textContent = `Act ${shot.act || 1} · ${shot.duration_sec}s · ${shot.category} · ${shot.mode}`;
    if (meta.thumb_url) {
      $("#sb-insp-img").src = meta.thumb_url;
    }

    $("#emotion-readout").textContent = `${st.emotion} · ${INTENSITY_LABELS[st.intensity || 2]}`;
    $("#optics-summary").textContent = `${st.lens} · ${st.aperture} · ${st.tempo}`;

    renderEmotionWheel(st.emotion, st.intensity || 2);

    $$("#lens-picker .opt-pill").forEach((b) => b.classList.toggle("active", b.dataset.lens === st.lens));
    $$("#aperture-picker .opt-pill").forEach((b) => b.classList.toggle("active", b.dataset.ap === st.aperture));
    $$("#move-picker .opt-pill").forEach((b) => b.classList.toggle("active", b.dataset.move === st.camera_move));
    $$("#tempo-picker .opt-pill").forEach((b) => b.classList.toggle("active", b.dataset.tempo === st.tempo));

    // Reference plates strip
    const platesEl = $("#sb-ref-plates");
    platesEl.innerHTML = "";
    for (const [key, asset] of Object.entries(state.assets)) {
      const isFirst = shot.first_frame === key;
      const isRef = (shot.reference_images || []).includes(key);
      const bound = isFirst || isRef;
      const tile = document.createElement("div");
      tile.className = `plate-tile ${bound ? "bound" : ""}`;
      tile.innerHTML = `
        ${asset.url ? `<img src="${asset.url}" alt="${key}" />` : ""}
        ${bound ? `<span class="plate-bound-tag">${isFirst ? "1ST FRAME" : "REF"}</span>` : ""}
        <div class="plate-tile-label">${escapeHtml(key)}</div>
      `;
      tile.onclick = () => {
        if (isFirst) {
          delete shot.first_frame;
        } else if (isRef) {
          shot.reference_images = (shot.reference_images || []).filter((r) => r !== key);
        } else if (!shot.first_frame) {
          shot.first_frame = key;
        } else {
          shot.reference_images = [...(shot.reference_images || []), key];
        }
        setDirty(true);
        renderStoryboardInspector();
        renderNleInspector();
      };
      platesEl.appendChild(tile);
    }
  }

  function polarToCartesian(cx, cy, r, angleDeg) {
    const rad = ((angleDeg - 90) * Math.PI) / 180;
    return { x: cx + r * Math.cos(rad), y: cy + r * Math.sin(rad) };
  }

  function ringSectorPath(cx, cy, rIn, rOut, startDeg, endDeg) {
    const p1 = polarToCartesian(cx, cy, rOut, endDeg);
    const p2 = polarToCartesian(cx, cy, rOut, startDeg);
    const p3 = polarToCartesian(cx, cy, rIn, startDeg);
    const p4 = polarToCartesian(cx, cy, rIn, endDeg);
    const large = endDeg - startDeg <= 180 ? "0" : "1";
    return [
      `M ${p1.x.toFixed(1)} ${p1.y.toFixed(1)}`,
      `A ${rOut} ${rOut} 0 ${large} 0 ${p2.x.toFixed(1)} ${p2.y.toFixed(1)}`,
      `L ${p3.x.toFixed(1)} ${p3.y.toFixed(1)}`,
      `A ${rIn} ${rIn} 0 ${large} 1 ${p4.x.toFixed(1)} ${p4.y.toFixed(1)}`,
      "Z",
    ].join(" ");
  }

  function renderEmotionWheel(activeEmotion, activeIntensity) {
    const svg = $("#emotion-wheel-svg");
    const cx = 140;
    const cy = 140;
    const rings = [
      { level: 1, rIn: 24, rOut: 52 },
      { level: 2, rIn: 54, rOut: 82 },
      { level: 3, rIn: 84, rOut: 110 },
    ];
    const step = 360 / EMOTIONS.length;
    let markup = `<circle cx="${cx}" cy="${cy}" r="112" fill="#0a0c11" stroke="#252c3b" stroke-width="1" />`;

    let activeDot = null;
    EMOTIONS.forEach((em, idx) => {
      const startDeg = idx * step - step / 2;
      const endDeg = startDeg + step;
      const midDeg = idx * step;

      for (const ring of rings) {
        const isSelected = em.name === activeEmotion && ring.level <= activeIntensity;
        const isExact = em.name === activeEmotion && ring.level === activeIntensity;
        const fillOpacity = isExact ? 0.62 : isSelected ? 0.34 : 0.11;
        const stroke = isExact ? em.color : "#1e2432";
        const path = ringSectorPath(cx, cy, ring.rIn, ring.rOut, startDeg + 1.2, endDeg - 1.2);
        markup += `<path class="wheel-sector" d="${path}" fill="${em.color}" fill-opacity="${fillOpacity}" stroke="${stroke}" stroke-width="${isExact ? 1.6 : 0.8}" data-emotion="${em.name}" data-intensity="${ring.level}" />`;
        if (isExact) {
          activeDot = polarToCartesian(cx, cy, (ring.rIn + ring.rOut) / 2, midDeg);
        }
      }

      const lp = polarToCartesian(cx, cy, 126, midDeg);
      const isEm = em.name === activeEmotion;
      markup += `<text x="${lp.x.toFixed(1)}" y="${lp.y.toFixed(1)}" text-anchor="middle" dominant-baseline="middle" fill="${isEm ? em.color : "#9ea9be"}" font-family="JetBrains Mono, monospace" font-size="${isEm ? "9.5" : "8.5"}" font-weight="${isEm ? "700" : "600"}">${em.name.toUpperCase()}</text>`;
    });

    // Center hub
    markup += `<circle cx="${cx}" cy="${cy}" r="22" fill="#13161e" stroke="#2f3749" stroke-width="1.2" />`;
    markup += `<text x="${cx}" y="${cy - 2}" text-anchor="middle" fill="#edf1f7" font-family="JetBrains Mono, monospace" font-size="8.5" font-weight="700">${INTENSITY_LABELS[activeIntensity].toUpperCase()}</text>`;
    markup += `<text x="${cx}" y="${cy + 9}" text-anchor="middle" fill="#667085" font-family="JetBrains Mono, monospace" font-size="7">TONE</text>`;

    if (activeDot) {
      markup += `<circle cx="${activeDot.x.toFixed(1)}" cy="${activeDot.y.toFixed(1)}" r="4.5" fill="#ffffff" stroke="#0b0d11" stroke-width="1.5" pointer-events="none" />`;
    }

    svg.innerHTML = markup;
    svg.querySelectorAll(".wheel-sector").forEach((el) => {
      el.addEventListener("click", () => {
        updateSelectedShotStudio({
          emotion: el.dataset.emotion,
          intensity: parseInt(el.dataset.intensity, 10) || 2,
        });
      });
    });
  }

  function updateSelectedShotStudio(patch) {
    const shot = getShotById(state.selectedShotId);
    const meta = getShotMeta(state.selectedShotId);
    if (!shot || !meta) return;
    meta.studio = { ...(meta.studio || {}), ...patch };
    shot.studio = { ...meta.studio };
    setDirty(true);
    renderStoryboard();
    renderNleInspector();
  }

  /* ==================== TAB 3: EDITING ROOM (NON-DESTRUCTIVE V2V) ==================== */
  const erVideoBefore = $("#er-video-before");
  const erVideoAfter = $("#er-video-after");

  function getErShot() {
    if (!state.v2v || !state.v2v.shots || !state.v2v.shots.length) return null;
    return state.v2v.shots.find((s) => s.id === state.erSelectedShotId) || state.v2v.shots[0];
  }

  function renderEditingRoom() {
    if (!state.v2v) return;
    $("#er-session-mode").textContent =
      state.v2v.mode === "session_file"
        ? `Session: ${state.v2v.session_file}`
        : `Manifest-Linked V2V Workspace (${state.v2v.shots.length} shots)`;

    const strip = $("#er-shot-strip");
    strip.innerHTML = "";
    for (const s of state.v2v.shots || []) {
      const enabledCount = (s.layers || []).filter((l) => l.enabled !== false).length;
      const tile = document.createElement("div");
      tile.className = `er-strip-tile ${s.id === state.erSelectedShotId ? "selected" : ""}`;
      tile.innerHTML = `
        ${s.thumb_url ? `<img src="${s.thumb_url}" alt="${s.id}" />` : ""}
        <div class="er-strip-scrim"></div>
        <div class="er-strip-top">
          <span>${s.id}</span>
          ${enabledCount > 0 ? `<span class="er-layer-pill">${enabledCount} L</span>` : `<span class="muted">${Math.round(s.duration_sec)}s</span>`}
        </div>
        <div class="er-strip-title">${escapeHtml(s.title || s.id)}</div>
      `;
      tile.onclick = () => {
        state.erSelectedShotId = s.id;
        renderEditingRoom();
      };
      strip.appendChild(tile);
    }

    const active = getErShot();
    if (!active) return;

    $("#er-shot-badge").textContent = active.id;
    $("#er-shot-title").textContent = `${active.title || active.id} · ${active.duration_sec}s`;

    const layers = active.layers || [];
    const activeLayers = layers.filter((l) => l.enabled !== false);
    $("#er-layer-count").textContent = `${activeLayers.length}/${layers.length} active`;
    $("#er-label-after").textContent = activeLayers.length
      ? `AFTER · ${activeLayers.length} ACTIVE LAYER${activeLayers.length === 1 ? "" : "S"}`
      : "AFTER · UNTOUCHED SOURCE";

    // Sync before/after videos or posters
    const latestRendered = [...activeLayers].reverse().find((l) => l.status === "completed" && l.output_url);
    const afterVideoUrl = latestRendered ? latestRendered.output_url : active.video_url;

    if (active.video_url) {
      $("#er-fallback-before").classList.add("hidden");
      $("#er-fallback-after").classList.add("hidden");
      erVideoBefore.classList.remove("hidden");
      erVideoAfter.classList.remove("hidden");
      if (active.thumb_url) {
        erVideoBefore.poster = active.thumb_url;
        erVideoAfter.poster = active.thumb_url;
      }

      if (erVideoBefore.dataset.loadedSrc !== active.video_url) {
        erVideoBefore.dataset.loadedSrc = active.video_url;
        erVideoBefore.src = active.video_url;
        seekVideoSafely(erVideoBefore, Math.min(1.4, active.duration_sec * 0.35));
      }
      if (erVideoAfter.dataset.loadedSrc !== afterVideoUrl) {
        erVideoAfter.dataset.loadedSrc = afterVideoUrl;
        erVideoAfter.src = afterVideoUrl;
        seekVideoSafely(erVideoAfter, Math.min(1.4, active.duration_sec * 0.35));
      }
    } else if (active.thumb_url) {
      erVideoBefore.classList.add("hidden");
      erVideoAfter.classList.add("hidden");
      $("#er-fallback-before").src = active.thumb_url;
      $("#er-fallback-after").src = active.thumb_url;
      $("#er-fallback-before").classList.remove("hidden");
      $("#er-fallback-after").classList.remove("hidden");
    }

    // Visual treatment preview on the "After" side reflecting enabled layers
    applyAfterPreviewTreatment(activeLayers);
    applyErViewMode();
    renderErLayerList(active);
  }

  function applyAfterPreviewTreatment(activeLayers) {
    const grade = $("#er-after-grade");
    const hud = $("#er-stack-hud");
    hud.innerHTML = "";

    const ops = new Set(activeLayers.map((l) => l.op));
    const filters = [];
    if (ops.has("relight")) {
      filters.push("contrast(1.12)", "saturate(1.18)");
      grade.style.background = "linear-gradient(125deg, rgba(245, 158, 11, 0.14) 0%, rgba(56, 189, 248, 0.08) 100%)";
    } else {
      grade.style.background = "transparent";
    }
    if (ops.has("upscale")) filters.push("contrast(1.06)", "brightness(1.04)");
    if (ops.has("change_location")) filters.push("hue-rotate(-8deg)");

    erVideoAfter.style.filter = filters.join(" ");
    $("#er-fallback-after").style.filter = filters.join(" ");

    for (const [idx, layer] of activeLayers.entries()) {
      const tag = document.createElement("div");
      tag.className = "er-hud-tag";
      tag.textContent = `L${idx + 1} · ${layer.op} [${layer.backend}]`;
      hud.appendChild(tag);
    }
  }

  function applyErViewMode() {
    const afterLayer = $("#er-after-layer");
    const divider = $("#er-wipe-divider");
    if (state.erViewMode === "before") {
      afterLayer.style.clipPath = "inset(0 0 0 100%)";
      divider.classList.add("hidden");
    } else if (state.erViewMode === "after") {
      afterLayer.style.clipPath = "inset(0 0 0 0%)";
      divider.classList.add("hidden");
    } else {
      afterLayer.style.clipPath = `inset(0 0 0 ${state.erWipePct}%)`;
      divider.style.left = `${state.erWipePct}%`;
      divider.classList.remove("hidden");
    }
  }

  function renderErLayerList(shot) {
    const list = $("#er-layer-list");
    list.innerHTML = "";
    const layers = shot.layers || [];
    if (!layers.length) {
      list.innerHTML = `
        <div class="layer-empty">
          <strong>No V2V layers stacked on ${shot.id}</strong>
          <p style="margin:6px 0 0;font-size:11.5px;">Click any operation above (e.g. <span class="mono">relight</span>, <span class="mono">move_camera</span>, <span class="mono">swap_person</span>) to append a non-destructive edit layer.</p>
        </div>
      `;
      return;
    }

    const assetKeys = Object.keys(state.assets);
    layers.forEach((layer, idx) => {
      const enabled = layer.enabled !== false;
      const card = document.createElement("div");
      card.className = `layer-card ${enabled ? "" : "bypassed"}`;

      const statusCls = layer.status === "completed" ? "rendered" : layer.status === "dry-run" ? "dryrun" : "pending";
      const refOptions = [`<option value="">No ref plate</option>`]
        .concat(assetKeys.map((k) => `<option value="${k}" ${layer.ref === k ? "selected" : ""}>${k}</option>`))
        .join("");

      card.innerHTML = `
        <div class="layer-card-head">
          <div class="layer-card-title">
            <span class="layer-idx">L${idx + 1}</span>
            <span class="layer-op-name">${escapeHtml(layer.op)}</span>
            <span class="status-pill ${statusCls}">${escapeHtml(layer.status || "pending")}</span>
          </div>
          <div class="layer-controls">
            <button class="eye-btn ${enabled ? "" : "off"}" data-act="toggle" title="${enabled ? "Disable layer" : "Enable layer"}">${enabled ? "● ON" : "○ OFF"}</button>
            <button class="icon-btn" data-act="up" title="Move layer up" ${idx === 0 ? "disabled" : ""}>↑</button>
            <button class="icon-btn" data-act="down" title="Move layer down" ${idx === layers.length - 1 ? "disabled" : ""}>↓</button>
            <button class="icon-btn" data-act="delete" title="Delete layer">✕</button>
          </div>
        </div>
        <div class="layer-meta-row">
          <select class="select mono" data-field="backend" aria-label="Layer backend">
            <option value="api" ${layer.backend === "api" ? "selected" : ""}>backend: api (/v1/videos)</option>
            <option value="comfy" ${layer.backend === "comfy" ? "selected" : ""}>backend: comfy (local)</option>
          </select>
          <select class="select mono" data-field="ref" aria-label="Reference plate">${refOptions}</select>
        </div>
        <textarea class="textarea" rows="2" data-field="prompt" placeholder="V2V edit instruction...">${escapeHtml(layer.prompt || "")}</textarea>
      `;

      card.querySelector('[data-act="toggle"]').onclick = () => mutateErLayer({ action: "toggle", shot_id: shot.id, layer_id: layer.layer_id });
      card.querySelector('[data-act="up"]').onclick = () => mutateErLayer({ action: "reorder", shot_id: shot.id, layer_id: layer.layer_id, direction: "up" });
      card.querySelector('[data-act="down"]').onclick = () => mutateErLayer({ action: "reorder", shot_id: shot.id, layer_id: layer.layer_id, direction: "down" });
      card.querySelector('[data-act="delete"]').onclick = () => mutateErLayer({ action: "delete", shot_id: shot.id, layer_id: layer.layer_id });

      card.querySelector('[data-field="backend"]').onchange = (e) =>
        mutateErLayer({ action: "update", shot_id: shot.id, layer_id: layer.layer_id, backend: e.target.value });
      card.querySelector('[data-field="ref"]').onchange = (e) =>
        mutateErLayer({ action: "update", shot_id: shot.id, layer_id: layer.layer_id, ref: e.target.value || null });
      card.querySelector('[data-field="prompt"]').onchange = (e) =>
        mutateErLayer({ action: "update", shot_id: shot.id, layer_id: layer.layer_id, prompt: e.target.value });

      list.appendChild(card);
    });
  }

  async function mutateErLayer(body) {
    try {
      const res = await apiJson("/api/editing-room/layer", {
        method: "POST",
        body: JSON.stringify(body),
      });
      state.v2v = res.v2v_manifest;
      renderEditingRoom();
    } catch (err) {
      toast(`Layer update failed: ${err.message}`, "err");
    }
  }

  async function runErAction(action, dryRun = true) {
    const active = getErShot();
    $("#er-console-status").textContent = `Running ${action}...`;
    try {
      const res = await apiJson("/api/editing-room/action", {
        method: "POST",
        body: JSON.stringify({
          action,
          shot_id: action === "render" && active ? active.id : "",
          dry_run: dryRun,
        }),
      });
      if (res.v2v_manifest) state.v2v = res.v2v_manifest;
      $("#er-console-status").textContent = res.ok ? `OK (exit ${res.returncode})` : `EXIT ${res.returncode}`;
      $("#er-console-out").textContent = `$ ${res.command}\n${res.stdout || ""}${res.stderr ? "\n" + res.stderr : ""}`.trim();
      renderEditingRoom();
      toast(`Editing Room ${action} ${dryRun ? "(dry-run)" : ""} complete`, "ok");
    } catch (err) {
      $("#er-console-status").textContent = "ERROR";
      $("#er-console-out").textContent = err.message;
      toast(`Editing Room error: ${err.message}`, "err");
    }
  }

  function bindEditingRoomEvents() {
    $$("#er-op-grid .op-chip").forEach((chip) => {
      chip.addEventListener("click", () => {
        const active = getErShot();
        if (!active) return;
        const op = chip.dataset.op;
        const def = OP_DEFAULTS[op] || { backend: "api", prompt: `Apply ${op} layer.` };
        mutateErLayer({
          action: "add",
          shot_id: active.id,
          op,
          backend: def.backend,
          prompt: def.prompt,
        });
        toast(`Stacked ${op} layer on ${active.id}`, "info", 1800);
      });
    });

    $$("#er-view-mode .seg-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.erViewMode = btn.dataset.mode;
        $$("#er-view-mode .seg-btn").forEach((b) => b.classList.toggle("active", b === btn));
        applyErViewMode();
      });
    });

    // Interactive wipe divider drag
    let draggingWipe = false;
    const stage = $("#er-compare-stage");
    const updateWipe = (clientX) => {
      const rect = stage.getBoundingClientRect();
      state.erWipePct = clamp(((clientX - rect.left) / rect.width) * 100, 4, 96);
      applyErViewMode();
    };
    $("#er-wipe-divider").addEventListener("mousedown", (e) => {
      e.preventDefault();
      draggingWipe = true;
    });
    window.addEventListener("mousemove", (e) => {
      if (draggingWipe) updateWipe(e.clientX);
    });
    window.addEventListener("mouseup", () => { draggingWipe = false; });

    $("#er-btn-play").addEventListener("click", () => {
      if (erVideoBefore.paused) {
        erVideoBefore.play().catch(() => {});
        erVideoAfter.currentTime = erVideoBefore.currentTime;
        erVideoAfter.play().catch(() => {});
        $("#er-icon-play").classList.add("hidden");
        $("#er-icon-pause").classList.remove("hidden");
      } else {
        erVideoBefore.pause();
        erVideoAfter.pause();
        $("#er-icon-play").classList.remove("hidden");
        $("#er-icon-pause").classList.add("hidden");
      }
    });

    erVideoBefore.addEventListener("timeupdate", () => {
      const t = erVideoBefore.currentTime || 0;
      $("#er-timecode").textContent = formatTimecode(t);
      if (isFinite(erVideoBefore.duration) && erVideoBefore.duration > 0) {
        $("#er-scrubber").value = String(Math.round((t / erVideoBefore.duration) * 1000));
      }
    });

    $("#er-scrubber").addEventListener("input", (e) => {
      const frac = Number(e.target.value) / 1000;
      if (isFinite(erVideoBefore.duration) && erVideoBefore.duration > 0) {
        const t = frac * erVideoBefore.duration;
        seekVideoSafely(erVideoBefore, t);
        seekVideoSafely(erVideoAfter, t);
        $("#er-timecode").textContent = formatTimecode(t);
      }
    });

    $("#er-btn-dryrun").addEventListener("click", () => runErAction("render", true));
    $("#er-btn-reassemble").addEventListener("click", () => runErAction("reassemble", true));
  }

  /* ==================== GLOBAL CONTROLS & SHORTCUTS ==================== */
  function escapeHtml(str) {
    return String(str || "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function bindGlobalEvents() {
    $$(".tab-btn").forEach((btn) => {
      btn.addEventListener("click", () => switchTab(btn.dataset.tab));
    });

    // Monitor source toggle
    $$("#monitor-source-toggle .seg-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.monitorSource = btn.dataset.source;
        $$("#monitor-source-toggle .seg-btn").forEach((b) => b.classList.toggle("active", b === btn));
        loadMonitorForShot(state.selectedShotId, 0.5);
      });
    });

    $("#btn-toggle-guides").addEventListener("click", (e) => {
      state.showGuides = !state.showGuides;
      e.currentTarget.classList.toggle("active", state.showGuides);
      $("#safe-guides-overlay").classList.toggle("hidden", !state.showGuides);
    });

    $("#btn-toggle-hud").addEventListener("click", (e) => {
      state.showHud = !state.showHud;
      e.currentTarget.classList.toggle("active", state.showHud);
      $("#monitor-hud-overlay").classList.toggle("hidden", !state.showHud);
    });

    // Transport buttons
    $("#btn-play-pause").addEventListener("click", togglePlayPause);
    $("#btn-step-back").addEventListener("click", () => stepFrame(-1));
    $("#btn-step-fwd").addEventListener("click", () => stepFrame(1));
    $("#btn-prev-shot").addEventListener("click", () => jumpRelativeShot(-1));
    $("#btn-next-shot").addEventListener("click", () => jumpRelativeShot(1));

    $("#btn-mute").addEventListener("click", () => {
      nleVideo.muted = !nleVideo.muted;
      $("#icon-vol-on").classList.toggle("hidden", nleVideo.muted);
      $("#icon-vol-off").classList.toggle("hidden", !nleVideo.muted);
    });

    $("#clip-scrubber").addEventListener("input", (e) => {
      const meta = getShotMeta(state.selectedShotId);
      if (!meta) return;
      const local = (Number(e.target.value) / 1000) * meta.duration_sec;
      state.playheadSec = meta.start_sec + local;
      seekVideoSafely(nleVideo, state.monitorSource === "master" ? state.playheadSec : local);
      updateTransportReadout();
    });

    // Topbar actions
    $("#btn-open-cmdj").addEventListener("click", openCmdJModal);
    $("#btn-tl-cmdj").addEventListener("click", openCmdJModal);
    $("#btn-close-cmdj").addEventListener("click", closeCmdJModal);
    $("#btn-cmdj-cancel").addEventListener("click", closeCmdJModal);
    $("#btn-cmdj-submit").addEventListener("click", submitCmdJ);

    $("#modal-cmdj").addEventListener("click", (e) => {
      if (e.target.id === "modal-cmdj") closeCmdJModal();
    });

    $$("#cmdj-kind-toggle .kind-btn").forEach((b) => {
      b.addEventListener("click", () => {
        state.cmdj.kind = b.dataset.kind;
        $$("#cmdj-kind-toggle .kind-btn").forEach((x) => x.classList.toggle("active", x === b));
      });
    });

    $("#cmdj-duration").addEventListener("input", updateCmdJDurationReadout);

    $$("#cmdj-camera-presets .preset-chip").forEach((c) => {
      c.addEventListener("click", () => {
        state.cmdj.preset = c.dataset.preset;
        $$("#cmdj-camera-presets .preset-chip").forEach((x) => x.classList.toggle("active", x === c));
      });
    });

    $$("#cmdj-exec-toggle .seg-btn").forEach((b) => {
      b.addEventListener("click", () => {
        state.cmdj.dryRun = b.dataset.dry === "true";
        $$("#cmdj-exec-toggle .seg-btn").forEach((x) => x.classList.toggle("active", x === b));
      });
    });

    // Export OTIO
    $("#btn-export-otio").addEventListener("click", async () => {
      try {
        const res = await apiJson("/api/export-otio", {
          method: "POST",
          body: JSON.stringify({ no_missing_error: true }),
        });
        toast(`Exported ${res.filename} (${res.clip_count || 0} clips, ${res.size_kb || 0} KB)`, "ok", 4500);
      } catch (err) {
        toast(`OTIO export failed: ${err.message}`, "err");
      }
    });

    // Save Manifest (only when user explicitly clicks Save!)
    $("#btn-save-manifest").addEventListener("click", async () => {
      try {
        const res = await apiJson("/api/manifest", {
          method: "POST",
          body: JSON.stringify({ manifest: state.manifest }),
        });
        setDirty(false);
        const warnCount = (res.validation && res.validation.errors ? res.validation.errors.length : 0);
        toast(
          warnCount
            ? `Saved manifest (backup: ${res.backup}) with ${warnCount} schema note(s)`
            : `Saved manifest.json cleanly (backup: ${res.backup})`,
          warnCount ? "warn" : "ok"
        );
      } catch (err) {
        toast(`Save failed: ${err.message}`, "err");
      }
    });

    // Storyboard controls
    $$("#sb-cat-filters .seg-btn").forEach((b) => {
      b.addEventListener("click", () => {
        state.sbCatFilter = b.dataset.cat;
        $$("#sb-cat-filters .seg-btn").forEach((x) => x.classList.toggle("active", x === b));
        renderStoryboard();
      });
    });
    $("#sb-search").addEventListener("input", (e) => {
      state.sbSearch = e.target.value;
      renderStoryboard();
    });
    $("#btn-sb-open-nle").addEventListener("click", () => {
      selectShot(state.selectedShotId, 0.8);
      switchTab("timeline");
    });

    $$("#lens-picker .opt-pill").forEach((b) => b.addEventListener("click", () => updateSelectedShotStudio({ lens: b.dataset.lens })));
    $$("#aperture-picker .opt-pill").forEach((b) => b.addEventListener("click", () => updateSelectedShotStudio({ aperture: b.dataset.ap })));
    $$("#move-picker .opt-pill").forEach((b) => b.addEventListener("click", () => updateSelectedShotStudio({ camera_move: b.dataset.move })));
    $$("#tempo-picker .opt-pill").forEach((b) => b.addEventListener("click", () => updateSelectedShotStudio({ tempo: b.dataset.tempo })));

    // Keyboard shortcuts (Ctrl+J / Cmd+J, J/K/L, Space, Esc, 1/2/3, Arrows)
    window.addEventListener("keydown", (e) => {
      const key = e.key.toLowerCase();
      const inInput = ["INPUT", "TEXTAREA", "SELECT"].includes(document.activeElement.tagName);

      if ((e.ctrlKey || e.metaKey) && key === "j") {
        e.preventDefault();
        if ($("#modal-cmdj").classList.contains("hidden")) openCmdJModal();
        else closeCmdJModal();
        return;
      }

      if (key === "escape" && !$("#modal-cmdj").classList.contains("hidden")) {
        e.preventDefault();
        closeCmdJModal();
        return;
      }

      if ((e.ctrlKey || e.metaKey) && key === "enter" && !$("#modal-cmdj").classList.contains("hidden")) {
        e.preventDefault();
        submitCmdJ();
        return;
      }

      if (inInput) return;

      if (key === "1") switchTab("timeline");
      else if (key === "2") switchTab("storyboard");
      else if (key === "3") switchTab("editing-room");
      else if (key === " " || key === "k") {
        e.preventDefault();
        if (key === "k") {
          nleVideo.pause();
          state.shuttleRate = 1.0;
          $("#playback-rate").textContent = "1.0×";
          syncPlayButtons();
        } else {
          togglePlayPause();
        }
      } else if (key === "l") {
        state.shuttleRate = clamp(state.shuttleRate + 0.5, 0.5, 2.5);
        $("#playback-rate").textContent = `${state.shuttleRate.toFixed(1)}×`;
        nleVideo.playbackRate = state.shuttleRate;
        if (nleVideo.paused) nleVideo.play().catch(() => {});
      } else if (key === "j") {
        state.shuttleRate = clamp(state.shuttleRate - 0.5, 0.5, 2.5);
        $("#playback-rate").textContent = `${state.shuttleRate.toFixed(1)}×`;
        nleVideo.playbackRate = state.shuttleRate;
      } else if (key === "arrowleft") {
        e.preventDefault();
        stepFrame(-1);
      } else if (key === "arrowright") {
        e.preventDefault();
        stepFrame(1);
      } else if (key === "[") {
        jumpRelativeShot(-1);
      } else if (key === "]") {
        jumpRelativeShot(1);
      } else if (key === "m") {
        $("#btn-mute").click();
      }
    });
  }

  /* ==================== BOOT ==================== */
  document.addEventListener("DOMContentLoaded", () => {
    bindGlobalEvents();
    bindInspectorInputs();
    bindTimelineScrubbing();
    bindEditingRoomEvents();
    loadProject().catch((err) => {
      toast(`Failed to load studio project: ${err.message}`, "err", 6000);
    });
  });
})();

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
    savedManifestSnapshot: null,
    shotsMetaById: {},
    qcCache: {},
    assets: {},
    v2v: null,
    activeTab: "timeline",
    inspTab: "details",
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
      route: "cloud", // "cloud" | "local"
      cloudRate: 0.06,
    },
    erMask: {
      tool: "brush", // "brush" | "pos" | "neg"
      radius: 32,
      byShot: {},
    },
    sbAngle: { azimuth: 0, elevation: 10, zoom: 1.0 },
    erAngle: { azimuth: 45, elevation: 25, zoom: 1.4, open: false },
    dragShotId: null,
  };

  let sbAngleGizmo = null;
  let erAngleGizmo = null;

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
    state.qcCache = {};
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
    state.savedManifestSnapshot = JSON.parse(JSON.stringify(state.manifest));

    const shots = getShots();
    if (shots.length > 0) {
      state.selectedShotId = shots[0].id;
      state.playheadSec = 0;
    }
    if (state.v2v && state.v2v.shots && state.v2v.shots.length > 0) {
      state.erSelectedShotId = state.v2v.shots[0].id;
    }

    renderAll();
    updateTopbarComputePill();
    if (state.selectedShotId) {
      loadMonitorForShot(state.selectedShotId, 1.2);
    }
  }

  function renderAll() {
    recomputeTimelineLayout();
    state.savedManifestSnapshot = JSON.parse(JSON.stringify(state.manifest));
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
      if (sbAngleGizmo) requestAnimationFrame(() => sbAngleGizmo.render());
    } else if (tabName === "editing-room") {
      renderEditingRoom();
      requestAnimationFrame(() => {
        syncMaskCanvasSize();
        if (erAngleGizmo && state.erAngle.open) erAngleGizmo.render();
      });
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

    renderShotQcAndDiff();
  }

  function bindInspectorInputs() {
    const updateField = (fn) => {
      const shot = getShotById(state.selectedShotId);
      if (!shot) return;
      fn(shot);
      setDirty(true);
      recomputeTimelineLayout();
    state.savedManifestSnapshot = JSON.parse(JSON.stringify(state.manifest));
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
      updateDiffIndicatorOnly();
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
    updateCmdJCostEstimator();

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
    updateCmdJCostEstimator();
  }

  function updateCmdJCostEstimator() {
    const dur = parseInt($("#cmdj-duration").value, 10) || 8;
    const mode = ($("#cmdj-mode") && $("#cmdj-mode").value) || "i2va";
    const kind = state.cmdj.kind;
    let rate = state.cmdj.cloudRate;
    if (kind === "title_card") {
      rate = 0;
    } else if (mode === "full-reference" || mode === "fl2va") {
      rate = 0.08;
    }
    const cloudCost = dur * rate;
    const cloudStr = `$${cloudCost.toFixed(2)}`;

    const costEl = $("#cmdj-cloud-cost");
    const detailEl = $("#cmdj-cloud-detail");
    const savEl = $("#cmdj-local-savings");
    if (costEl) costEl.textContent = cloudStr;
    if (detailEl) {
      detailEl.textContent = kind === "title_card"
        ? "Local ffmpeg card · $0.00/s"
        : `${dur}s × $${rate.toFixed(2)}/s · ${mode}`;
    }
    if (savEl) {
      savEl.textContent = cloudCost > 0 ? `Save ${cloudStr}` : "Local $0.00";
    }

    const cloudCol = $(".cost-col.cost-cloud");
    const localCol = $("#cmdj-local-box");
    if (cloudCol && localCol) {
      const isLocal = state.cmdj.route === "local" || kind === "title_card";
      cloudCol.classList.toggle("active", !isLocal);
      localCol.classList.toggle("active", isLocal);
    }
    updateTopbarComputePill();
  }

  function updateTopbarComputePill() {
    const pill = $("#topbar-compute-pill");
    const label = $("#topbar-compute-label");
    if (!pill || !label) return;
    const totalSec = getTotalDuration();
    const projectCloudEst = (totalSec * state.cmdj.cloudRate).toFixed(2);
    const isLocal = state.cmdj.route === "local" || !(state.project && state.project.metrics && state.project.metrics.api_configured);
    pill.classList.toggle("local", isLocal);
    pill.classList.toggle("cloud", !isLocal);
    label.textContent = isLocal ? "LOCAL $0.00" : `CLOUD ~$${projectCloudEst}`;
    pill.title = `Timeline (${Math.round(totalSec)}s): Cloud API ref ~$${projectCloudEst} ($${state.cmdj.cloudRate.toFixed(2)}/s) vs $0.00 Local GPU (ComfyUI / Unified Memory). Click to open Composer.`;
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
        backend_route: state.cmdj.route,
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

    const ang = st.angle || { azimuth: 0, elevation: 10, zoom: 1.0 };
    state.sbAngle = {
      azimuth: Number(ang.azimuth ?? 0),
      elevation: Number(ang.elevation ?? 10),
      zoom: Number(ang.zoom ?? 1.0),
    };
    if (sbAngleGizmo) {
      sbAngleGizmo.setValues(state.sbAngle, false);
    }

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
    const maskCanvas = $("#er-mask-canvas");
    const maskToolbar = $("#er-mask-toolbar");
    const maskBadge = $("#er-mask-badge");
    const lblBefore = $(".er-label-before");
    const lblAfter = $("#er-label-after");

    const isMask = state.erViewMode === "mask";
    maskCanvas.classList.toggle("hidden", !isMask);
    maskToolbar.classList.toggle("hidden", !isMask);
    maskBadge.classList.toggle("hidden", !isMask);
    if (lblBefore) lblBefore.classList.toggle("hidden", isMask);
    if (lblAfter) lblAfter.classList.toggle("hidden", isMask);

    if (isMask) {
      afterLayer.style.clipPath = "inset(0 0 0 100%)";
      divider.classList.add("hidden");
      requestAnimationFrame(() => {
        syncMaskCanvasSize();
        redrawMaskCanvas();
      });
    } else if (state.erViewMode === "before") {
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

      const params = layer.params || {};
      let extraMetaHtml = "";
      if (layer.op === "inpaint" && (params.mask_png || params.coordinates_positive)) {
        const pCnt = (params.coordinates_positive || []).length;
        const nCnt = (params.coordinates_negative || []).length;
        extraMetaHtml = `
          <div class="layer-mask-meta">
            <span>SAM2 Mask · ${pCnt}+ / ${nCnt}− pts · video_inpaint_remove.json</span>
            <button class="btn btn-xs btn-ghost" data-act="edit-mask" style="height:18px;padding:0 5px;">Edit Mask</button>
          </div>
        `;
      } else if (layer.op === "change_angle" && params.azimuth !== undefined) {
        const azS = params.azimuth >= 0 ? `+${params.azimuth}°` : `${params.azimuth}°`;
        const elS = params.elevation >= 0 ? `+${params.elevation}°` : `${params.elevation}°`;
        extraMetaHtml = `
          <div class="layer-mask-meta" style="border-color:rgba(56,189,248,0.35);background:rgba(56,189,248,0.08);color:#bae6fd;">
            <span>Angles 2.0 · AZ ${azS} · EL ${elS} · ${Number(params.zoom || 1).toFixed(1)}×</span>
            <button class="btn btn-xs btn-ghost" data-act="edit-angle" style="height:18px;padding:0 5px;">3D Rig</button>
          </div>
        `;
      }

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
        ${extraMetaHtml}
        <div class="layer-meta-row">
          <select class="select mono" data-field="backend" aria-label="Layer backend">
            <option value="api" ${layer.backend === "api" ? "selected" : ""}>backend: api (/v1/videos)</option>
            <option value="comfy" ${layer.backend === "comfy" ? "selected" : ""}>backend: comfy (local)</option>
          </select>
          <select class="select mono" data-field="ref" aria-label="Reference plate">${refOptions}</select>
        </div>
        <textarea class="textarea" rows="2" data-field="prompt" placeholder="V2V edit instruction...">${escapeHtml(layer.prompt || "")}</textarea>
      `;

      const editMaskBtn = card.querySelector('[data-act="edit-mask"]');
      if (editMaskBtn) {
        editMaskBtn.onclick = () => setErViewMode("mask");
      }
      const editAngleBtn = card.querySelector('[data-act="edit-angle"]');
      if (editAngleBtn) {
        editAngleBtn.onclick = () => {
          toggleErAnglesDrawer(true);
          if (erAngleGizmo) {
            erAngleGizmo.setValues({
              azimuth: Number(params.azimuth ?? 45),
              elevation: Number(params.elevation ?? 25),
              zoom: Number(params.zoom ?? 1.4),
            });
          }
        };
      }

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
        if (op === "change_angle") {
          toggleErAnglesDrawer(true);
          return;
        }
        const def = OP_DEFAULTS[op] || { backend: "api", prompt: `Apply ${op} layer.` };
        mutateErLayer({
          action: "add",
          shot_id: active.id,
          op,
          backend: def.backend,
          prompt: def.prompt,
        });
        toast(`Stacked ${op} layer on ${active.id}`, "info", 1800);
        if (op === "inpaint") {
          setErViewMode("mask");
        }
      });
    });

    $$("#er-view-mode .seg-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        setErViewMode(btn.dataset.mode);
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
        updateCmdJCostEstimator();
      });
    });

    $("#cmdj-mode").addEventListener("change", updateCmdJCostEstimator);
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

    $$("#cmdj-route-toggle .seg-btn").forEach((b) => {
      b.addEventListener("click", () => {
        state.cmdj.route = b.dataset.route === "local" ? "local" : "cloud";
        $$("#cmdj-route-toggle .seg-btn").forEach((x) => x.classList.toggle("active", x === b));
        updateCmdJCostEstimator();
      });
    });

    $("#topbar-compute-pill").addEventListener("click", openCmdJModal);

    // 1-Click Export NLE Popover Menu
    const nleMenu = $("#nle-export-menu");
    const nleBtn = $("#btn-export-nle");
    const closeNleMenu = () => {
      nleMenu.classList.add("hidden");
      nleBtn.setAttribute("aria-expanded", "false");
    };
    nleBtn.addEventListener("click", (e) => {
      e.stopPropagation();
      const willOpen = nleMenu.classList.contains("hidden");
      nleMenu.classList.toggle("hidden", !willOpen);
      nleBtn.setAttribute("aria-expanded", willOpen ? "true" : "false");
    });
    document.addEventListener("click", (e) => {
      if (!nleMenu.classList.contains("hidden") && !$("#nle-export-dropdown").contains(e.target)) {
        closeNleMenu();
      }
    });
    $$("#nle-export-menu .export-item").forEach((item) => {
      item.addEventListener("click", async () => {
        const fmt = item.dataset.nleFormat;
        closeNleMenu();
        try {
          const res = await apiJson("/api/export-nle", {
            method: "POST",
            body: JSON.stringify({ format: fmt, no_missing_error: true }),
          });
          if (fmt === "resolve-import") {
            toast(
              res.note || `Sent ${res.filename} to DaVinci Resolve (${res.clip_count || 0} clips)`,
              res.fallback_mock ? "warn" : "ok",
              5600
            );
          } else {
            toast(
              `Exported ${res.filename} [${fmt.toUpperCase()}] (${res.clip_count || 0} clips, ${res.size_kb || 0} KB)`,
              "ok",
              4600
            );
          }
        } catch (err) {
          toast(`NLE export (${fmt}) failed: ${err.message}`, "err", 5000);
        }
      });
    });

    // Shot Inspector Details | QC & Diff Toggle
    $$("#insp-tab-toggle .seg-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.inspTab = btn.dataset.inspTab;
        $$("#insp-tab-toggle .seg-btn").forEach((b) => b.classList.toggle("active", b === btn));
        $("#insp-details-pane").classList.toggle("hidden", state.inspTab !== "details");
        $("#insp-qc-diff-pane").classList.toggle("hidden", state.inspTab !== "qc-diff");
        if (state.inspTab === "qc-diff") {
          renderShotQcAndDiff();
        }
      });
    });

    $("#btn-revert-shot").addEventListener("click", revertSelectedShot);

    // Save Manifest (only when user explicitly clicks Save!)
    $("#btn-save-manifest").addEventListener("click", async () => {
      try {
        const res = await apiJson("/api/manifest", {
          method: "POST",
          body: JSON.stringify({ manifest: state.manifest }),
        });
        state.savedManifestSnapshot = JSON.parse(JSON.stringify(state.manifest));
        setDirty(false);
        renderShotQcAndDiff();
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

      if (key === "escape") {
        if (!$("#nle-export-menu").classList.contains("hidden")) {
          $("#nle-export-menu").classList.add("hidden");
          $("#btn-export-nle").setAttribute("aria-expanded", "false");
          return;
        }
        if (!$("#modal-cmdj").classList.contains("hidden")) {
          e.preventDefault();
          closeCmdJModal();
          return;
        }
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

  /* ==================== V0.6: SHOT INSPECTOR QC & DIFF ==================== */
  function getSavedShotById(shotId) {
    if (!state.savedManifestSnapshot || !Array.isArray(state.savedManifestSnapshot.shots)) return null;
    return state.savedManifestSnapshot.shots.find((s) => s.id === shotId) || null;
  }

  function computeShotFieldDiffs(saved, current) {
    if (!saved) return [{ key: "shot", oldVal: "(new)", newVal: current.id }];
    const keys = ["title", "category", "mode", "duration_sec", "act", "first_frame"];
    const diffs = [];
    for (const k of keys) {
      const a = saved[k] ?? "";
      const b = current[k] ?? "";
      if (String(a) !== String(b)) {
        diffs.push({ key: k, oldVal: String(a || "—"), newVal: String(b || "—") });
      }
    }
    const sa = saved.studio || {};
    const sb = current.studio || {};
    for (const sk of ["emotion", "lens", "aperture", "camera_move", "tempo"]) {
      if (sa[sk] !== undefined && sb[sk] !== undefined && String(sa[sk]) !== String(sb[sk])) {
        diffs.push({ key: `studio.${sk}`, oldVal: String(sa[sk]), newVal: String(sb[sk]) });
      }
    }
    if (sb.angle && JSON.stringify(sa.angle || null) !== JSON.stringify(sb.angle)) {
      const fmtA = (g) => g ? `AZ ${g.azimuth >= 0 ? "+" : ""}${g.azimuth}° / EL ${g.elevation >= 0 ? "+" : ""}${g.elevation}° / ${Number(g.zoom).toFixed(1)}×` : "default";
      diffs.push({ key: "studio.angle", oldVal: fmtA(sa.angle), newVal: fmtA(sb.angle) });
    }
    return diffs;
  }

  function computeLineDiff(oldText, newText) {
    const a = String(oldText || "").split("\n");
    const b = String(newText || "").split("\n");
    if (oldText === newText) return [];
    const lines = [];
    const maxLen = Math.max(a.length, b.length);
    for (let i = 0; i < maxLen; i++) {
      const la = a[i];
      const lb = b[i];
      if (la === lb) {
        if (lines.length && lines[lines.length - 1].kind !== "ctx") {
          lines.push({ kind: "ctx", text: `  ${la}` });
        }
      } else {
        if (la !== undefined) lines.push({ kind: "del", text: `- ${la}` });
        if (lb !== undefined) lines.push({ kind: "add", text: `+ ${lb}` });
      }
    }
    return lines;
  }

  function updateDiffIndicatorOnly() {
    const shot = getShotById(state.selectedShotId);
    if (!shot) return;
    const saved = getSavedShotById(shot.id);
    const fDiffs = computeShotFieldDiffs(saved, shot);
    const oldPrompt = saved ? (saved.category === "title_card" ? JSON.stringify(saved.title_card || {}, null, 2) : (saved.prompt || "")) : "";
    const curPrompt = shot.category === "title_card" ? JSON.stringify(shot.title_card || {}, null, 2) : (shot.prompt || "");
    const hasChanges = fDiffs.length > 0 || oldPrompt !== curPrompt;
    $("#insp-diff-dot").classList.toggle("hidden", !hasChanges);
    if (state.inspTab === "qc-diff") {
      renderShotQcAndDiff();
    }
  }

  function renderShotQcAndDiff() {
    const shot = getShotById(state.selectedShotId);
    const meta = getShotMeta(state.selectedShotId);
    if (!shot || !meta) return;

    const saved = getSavedShotById(shot.id);
    const fDiffs = computeShotFieldDiffs(saved, shot);
    const oldPrompt = saved ? (saved.category === "title_card" ? JSON.stringify(saved.title_card || {}, null, 2) : (saved.prompt || "")) : "";
    const curPrompt = shot.category === "title_card" ? JSON.stringify(shot.title_card || {}, null, 2) : (shot.prompt || "");
    const pDiffs = computeLineDiff(oldPrompt, curPrompt);
    const hasChanges = fDiffs.length > 0 || pDiffs.length > 0;

    $("#insp-diff-dot").classList.toggle("hidden", !hasChanges);
    $("#insp-diff-status").textContent = hasChanges ? `${fDiffs.length + pDiffs.filter((l) => l.kind !== "ctx").length} change(s)` : "Clean";
    $("#btn-revert-shot").disabled = !hasChanges || !saved;

    // Fetch real ffprobe QC lazily if not cached
    const cachedQc = state.qcCache[shot.id];
    if (!cachedQc && state.inspTab === "qc-diff") {
      apiJson(`/api/shot-qc?shot_id=${encodeURIComponent(shot.id)}`)
        .then((qc) => {
          state.qcCache[shot.id] = qc;
          if (state.selectedShotId === shot.id && state.inspTab === "qc-diff") {
            renderShotQcGrid(shot, meta, qc);
          }
        })
        .catch(() => {});
    }
    renderShotQcGrid(shot, meta, cachedQc || null);

    // Render field diffs
    const fList = $("#insp-field-diffs");
    fList.innerHTML = "";
    for (const d of fDiffs) {
      const row = document.createElement("div");
      row.className = "field-diff-row";
      row.innerHTML = `<span class="field-diff-key">${escapeHtml(d.key)}</span><span><span class="field-diff-old">${escapeHtml(d.oldVal)}</span> → <span class="field-diff-new">${escapeHtml(d.newVal)}</span></span>`;
      fList.appendChild(row);
    }

    // Render prompt diff
    const pView = $("#insp-prompt-diff");
    pView.innerHTML = "";
    if (!hasChanges) {
      pView.innerHTML = `<div class="diff-clean-msg">✓ Matches last saved manifest.json</div>`;
    } else if (!pDiffs.length) {
      pView.innerHTML = `<div class="diff-clean-msg" style="color:#94a3b8;">Prompt text unchanged (metadata fields edited above)</div>`;
    } else {
      for (const ln of pDiffs.slice(0, 60)) {
        const div = document.createElement("div");
        div.className = `diff-line ${ln.kind}`;
        div.textContent = ln.text;
        pView.appendChild(div);
      }
    }
  }

  function renderShotQcGrid(shot, meta, qc) {
    const grid = $("#qc-metrics-grid");
    if (!grid) return;
    const defaults = (state.manifest && state.manifest.defaults) || {};
    const resStr = qc ? `${qc.width}×${qc.height}` : (defaults.output_size || "1344x768");
    const fpsStr = qc ? `${qc.fps}fps` : `${state.fps}fps`;
    const durExp = Number(shot.duration_sec || 0);
    const durAct = qc && qc.actual_duration_sec != null ? qc.actual_duration_sec : null;
    const durDrift = durAct != null ? Math.abs(durAct - durExp) : 0;
    const durOk = durAct == null || durDrift <= 0.6;

    const audioStr = qc
      ? (qc.has_audio ? `${Math.round((qc.sample_rate || 48000) / 1000)}kHz ${qc.channels === 1 ? "Mono" : "Stereo"}` : "No Audio Stream")
      : (shot.category === "title_card" ? "Silent / Title" : "48kHz Stereo");

    const statusStr = meta.staged ? "STAGED MP4" : meta.rendered ? "RAW MP4" : "UNRENDERED";
    const sizeSub = qc && qc.file_size_mb ? `${qc.file_size_mb} MB · ${qc.video_codec || "h264"}` : (meta.rendered ? "Click to probe" : "Awaiting render");

    const promptStr = shot.prompt || "";
    const words = promptStr.trim() ? promptStr.trim().split(/\s+/).length : 0;
    const cuts = (promptStr.match(/\[Shot\s+\d+\]/gi) || []).length || 1;
    const ceil = SHOT_CEILING[shot.duration_sec] || 4;
    const budgetOk = cuts <= ceil;

    const allPass = meta.rendered && durOk && budgetOk;
    const pill = $("#qc-pass-pill");
    pill.textContent = allPass ? "QC PASS" : (!meta.rendered ? "PENDING" : "CHECK");
    pill.className = `status-pill ${allPass ? "rendered" : "pending"}`;
    $("#insp-qc-summary-chip").textContent = `${resStr} · ${durExp}s · ${allPass ? "PASS" : "CHECK"}`;

    grid.innerHTML = `
      <div class="qc-stat">
        <span class="qc-stat-label">Resolution</span>
        <span class="qc-stat-val">${escapeHtml(resStr)}</span>
        <span class="qc-stat-sub">${escapeHtml(fpsStr)} · ${escapeHtml(defaults.aspect_ratio || "16:9")}</span>
      </div>
      <div class="qc-stat">
        <span class="qc-stat-label">Duration</span>
        <span class="qc-stat-val ${durOk ? "ok" : "warn"}">${durAct != null ? `${durAct.toFixed(2)}s` : `${durExp.toFixed(1)}s`}</span>
        <span class="qc-stat-sub">Target ${durExp}s ${durAct != null ? (durOk ? "· Sync OK" : `· Δ${durDrift.toFixed(1)}s`) : ""}</span>
      </div>
      <div class="qc-stat">
        <span class="qc-stat-label">Audio Track</span>
        <span class="qc-stat-val">${escapeHtml(audioStr)}</span>
        <span class="qc-stat-sub">${(meta.cues || []).length} dialogue/title cue(s)</span>
      </div>
      <div class="qc-stat">
        <span class="qc-stat-label">Clip Status</span>
        <span class="qc-stat-val ${meta.rendered ? "ok" : "warn"}">${escapeHtml(statusStr)}</span>
        <span class="qc-stat-sub">${escapeHtml(sizeSub)}</span>
      </div>
      <div class="qc-stat">
        <span class="qc-stat-label">H3 Cut Budget</span>
        <span class="qc-stat-val ${budgetOk ? "ok" : "warn"}">${cuts} / ${ceil} cuts</span>
        <span class="qc-stat-sub">${words} words · ${budgetOk ? "Compliant" : "Over ceiling"}</span>
      </div>
      <div class="qc-stat">
        <span class="qc-stat-label">Render Mode</span>
        <span class="qc-stat-val">${escapeHtml(shot.mode || "i2va")}</span>
        <span class="qc-stat-sub">Act ${shot.act || 1} · ${escapeHtml(shot.category || "cinematic")}</span>
      </div>
    `;
  }

  function revertSelectedShot() {
    const saved = getSavedShotById(state.selectedShotId);
    const shots = getShots();
    const idx = shots.findIndex((s) => s.id === state.selectedShotId);
    if (!saved || idx < 0) return;
    shots[idx] = JSON.parse(JSON.stringify(saved));
    renderAll();
    toast(`Reverted ${saved.id} to last saved manifest`, "info", 2400);
  }

  /* ==================== V0.6: ANGLES 2.0 3D CAMERA GIZMO ==================== */
  function buildAngleReprojectionPrompt({ azimuth, elevation, zoom }) {
    const az = Math.round(azimuth);
    const el = Math.round(elevation);
    const zm = Number(zoom).toFixed(1);

    let azDesc = "centered front-facing 0°";
    if (Math.abs(az) >= 170) azDesc = "180° reverse rear orbit";
    else if (az > 5) azDesc = `+${az}° orbit right`;
    else if (az < -5) azDesc = `${az}° orbit left`;

    let elDesc = "eye-level neutral elevation";
    if (el >= 55) elDesc = `+${el}° high overhead bird's-eye angle`;
    else if (el >= 18) elDesc = `+${el}° high three-quarter elevation`;
    else if (el >= 6) elDesc = `+${el}° slightly elevated angle`;
    else if (el <= -10) elDesc = `${el}° dramatic low hero worm's-eye angle`;
    else if (el <= -3) elDesc = `${el}° subtle low-angle tilt`;

    let zmDesc = `${zm}x medium framing`;
    const zf = Number(zoom);
    if (zf <= 0.75) zmDesc = `${zm}x ultra-wide establishing`;
    else if (zf <= 1.15) zmDesc = `${zm}x medium wide`;
    else if (zf <= 1.75) zmDesc = `${zm}x medium close-up`;
    else if (zf <= 2.45) zmDesc = `${zm}x tight close-up`;
    else zmDesc = `${zm}x telephoto macro close-up`;

    return `Camera rotated ${azDesc}, ${elDesc}, ${zmDesc}, preserving subject identity and lighting.`;
  }

  function createAngles3DGizmo(opts) {
    const {
      canvas,
      readoutEl,
      promptEl,
      azInput,
      elInput,
      zoomInput,
      azValEl,
      elValEl,
      zoomValEl,
      snapsContainer,
      initial,
      onChange,
    } = opts;

    const model = {
      azimuth: initial.azimuth ?? 0,
      elevation: initial.elevation ?? 10,
      zoom: initial.zoom ?? 1.0,
    };

    const ctx = canvas.getContext("2d");

    // 3D helper: rotate point into viewer isometric perspective & project
    function project3D(p, w, h) {
      const yaw = (-26 * Math.PI) / 180;
      const pitch = (25 * Math.PI) / 180;
      const cy = Math.cos(yaw), sy = Math.sin(yaw);
      const cp = Math.cos(pitch), sp = Math.sin(pitch);

      // Rotate around Y (yaw)
      const x1 = p.x * cy - p.z * sy;
      const z1 = p.x * sy + p.z * cy;
      const y1 = p.y;

      // Rotate around X (pitch)
      const y2 = y1 * cp - z1 * sp;
      const z2 = y1 * sp + z1 * cp;
      const x2 = x1;

      const camDist = 6.6;
      const fovScale = Math.min(w, h) * 1.15;
      const denom = Math.max(1.2, camDist - z2);
      return {
        x: w * 0.5 + (x2 * fovScale) / denom,
        y: h * 0.58 - (y2 * fovScale) / denom,
        z: z2,
      };
    }

    function drawSegment3D(a, b, w, h, stroke, width = 1, dash = []) {
      const pa = project3D(a, w, h);
      const pb = project3D(b, w, h);
      ctx.save();
      ctx.strokeStyle = stroke;
      ctx.lineWidth = width;
      ctx.setLineDash(dash);
      ctx.beginPath();
      ctx.moveTo(pa.x, pa.y);
      ctx.lineTo(pb.x, pb.y);
      ctx.stroke();
      ctx.restore();
    }

    function render() {
      if (!canvas) return;
      const rect = canvas.getBoundingClientRect();
      const w = Math.max(180, Math.round(rect.width || 340));
      const h = Math.max(120, Math.round(rect.height || 180));
      const dpr = window.devicePixelRatio || 1;
      if (canvas.width !== Math.round(w * dpr) || canvas.height !== Math.round(h * dpr)) {
        canvas.width = Math.round(w * dpr);
        canvas.height = Math.round(h * dpr);
      }
      ctx.save();
      ctx.scale(dpr, dpr);
      ctx.clearRect(0, 0, w, h);

      // 1. Wireframe ground grid (y = -0.35)
      const gy = -0.35;
      for (let g = -2; g <= 2; g += 0.5) {
        const isAxis = Math.abs(g) < 0.01;
        const col = isAxis ? "rgba(56, 189, 248, 0.22)" : "rgba(148, 163, 184, 0.11)";
        drawSegment3D({ x: g, y: gy, z: -2 }, { x: g, y: gy, z: 2 }, w, h, col, isAxis ? 1.1 : 0.75);
        drawSegment3D({ x: -2, y: gy, z: g }, { x: 2, y: gy, z: g }, w, h, col, isAxis ? 1.1 : 0.75);
      }

      // Cardinal markers (F = +Z, B = -Z, R = +X, L = -X)
      const cardinals = [
        { label: "FRONT", p: { x: 0, y: gy, z: 2.38 }, color: "#38bdf8" },
        { label: "BACK",  p: { x: 0, y: gy, z: -2.38 }, color: "#64748b" },
        { label: "R",     p: { x: 2.32, y: gy, z: 0 }, color: "#64748b" },
        { label: "L",     p: { x: -2.32, y: gy, z: 0 }, color: "#64748b" },
      ];
      ctx.font = "600 9px 'JetBrains Mono', monospace";
      ctx.textAlign = "center";
      ctx.textBaseline = "middle";
      for (const c of cardinals) {
        const pt = project3D(c.p, w, h);
        ctx.fillStyle = c.color;
        ctx.fillText(c.label, pt.x, pt.y);
      }

      // 2. Orbital camera ring (radius scaled by zoom)
      const orbitR = 2.18 - (clamp(model.zoom, 0.5, 3.0) - 0.5) * 0.34;
      const azRad = (model.azimuth * Math.PI) / 180;
      const elRad = (model.elevation * Math.PI) / 180;
      const target = { x: 0, y: 0.32, z: 0 };

      // Ground orbital reference circle
      ctx.beginPath();
      for (let i = 0; i <= 64; i++) {
        const a = (i / 64) * Math.PI * 2;
        const pt = project3D({ x: Math.sin(a) * orbitR, y: gy, z: Math.cos(a) * orbitR }, w, h);
        if (i === 0) ctx.moveTo(pt.x, pt.y);
        else ctx.lineTo(pt.x, pt.y);
      }
      ctx.strokeStyle = "rgba(56, 189, 248, 0.3)";
      ctx.lineWidth = 1.1;
      ctx.setLineDash([4, 3]);
      ctx.stroke();
      ctx.setLineDash([]);

      // Elevation meridian arc at current azimuth
      ctx.beginPath();
      for (let deg = -45; deg <= 80; deg += 4) {
        const rEl = (deg * Math.PI) / 180;
        const horiz = Math.cos(rEl) * orbitR;
        const px = target.x + Math.sin(azRad) * horiz;
        const py = target.y + Math.sin(rEl) * orbitR;
        const pz = target.z + Math.cos(azRad) * horiz;
        const pt = project3D({ x: px, y: py, z: pz }, w, h);
        if (deg === -45) ctx.moveTo(pt.x, pt.y);
        else ctx.lineTo(pt.x, pt.y);
      }
      ctx.strokeStyle = "rgba(245, 158, 11, 0.52)";
      ctx.lineWidth = 1.3;
      ctx.stroke();

      // 3. Centered Subject Prism / Cinematic Silhouette
      const drawWireBox = (cx, cy, cz, sx, sy, sz, stroke, fill) => {
        const hx = sx / 2, hy = sy / 2, hz = sz / 2;
        const verts = [
          { x: cx - hx, y: cy - hy, z: cz - hz },
          { x: cx + hx, y: cy - hy, z: cz - hz },
          { x: cx + hx, y: cy + hy, z: cz - hz },
          { x: cx - hx, y: cy + hy, z: cz - hz },
          { x: cx - hx, y: cy - hy, z: cz + hz },
          { x: cx + hx, y: cy - hy, z: cz + hz },
          { x: cx + hx, y: cy + hy, z: cz + hz },
          { x: cx - hx, y: cy + hy, z: cz + hz },
        ].map((v) => project3D(v, w, h));
        const faces = [
          [0, 1, 2, 3], [4, 5, 6, 7], [0, 1, 5, 4], [2, 3, 7, 6], [1, 2, 6, 5], [0, 3, 7, 4],
        ];
        faces.sort((fa, fb) => {
          const za = (verts[fa[0]].z + verts[fa[1]].z + verts[fa[2]].z + verts[fa[3]].z) / 4;
          const zb = (verts[fb[0]].z + verts[fb[1]].z + verts[fb[2]].z + verts[fb[3]].z) / 4;
          return za - zb;
        });
        for (const f of faces) {
          ctx.beginPath();
          ctx.moveTo(verts[f[0]].x, verts[f[0]].y);
          for (let k = 1; k < 4; k++) ctx.lineTo(verts[f[k]].x, verts[f[k]].y);
          ctx.closePath();
          ctx.fillStyle = fill;
          ctx.fill();
          ctx.strokeStyle = stroke;
          ctx.lineWidth = 1;
          ctx.stroke();
        }
      };

      // Subject pedestal, torso prism, head prism
      drawWireBox(0, gy + 0.08, 0, 0.72, 0.16, 0.72, "rgba(148, 163, 184, 0.45)", "rgba(30, 41, 59, 0.55)");
      drawWireBox(0, 0.15, 0, 0.44, 0.62, 0.28, "rgba(245, 158, 11, 0.72)", "rgba(245, 158, 11, 0.14)");
      drawWireBox(0, 0.63, 0, 0.24, 0.24, 0.24, "rgba(251, 191, 36, 0.88)", "rgba(245, 158, 11, 0.22)");
      // Subject front-gaze indicator chevron (+Z)
      drawSegment3D({ x: 0, y: 0.63, z: 0.12 }, { x: 0, y: 0.63, z: 0.45 }, w, h, "#10b981", 1.8);

      // 4. Virtual Camera Position & LookAt Basis
      const horizR = Math.cos(elRad) * orbitR;
      const camPos = {
        x: target.x + Math.sin(azRad) * horizR,
        y: target.y + Math.sin(elRad) * orbitR,
        z: target.z + Math.cos(azRad) * horizR,
      };

      const sub = (a, b) => ({ x: a.x - b.x, y: a.y - b.y, z: a.z - b.z });
      const norm = (v) => {
        const l = Math.hypot(v.x, v.y, v.z) || 1;
        return { x: v.x / l, y: v.y / l, z: v.z / l };
      };
      const cross = (a, b) => ({
        x: a.y * b.z - a.z * b.y,
        y: a.z * b.x - a.x * b.z,
        z: a.x * b.y - a.y * b.x,
      });
      const addScaled = (base, dir, s) => ({ x: base.x + dir.x * s, y: base.y + dir.y * s, z: base.z + dir.z * s });

      const fwd = norm(sub(target, camPos));
      const worldUp = Math.abs(fwd.y) > 0.96 ? { x: 0, y: 0, z: -1 } : { x: 0, y: 1, z: 0 };
      const right = norm(cross(fwd, worldUp));
      const up = norm(cross(right, fwd));

      // Drop line from camera to ground plane
      drawSegment3D(camPos, { x: camPos.x, y: gy, z: camPos.z }, w, h, "rgba(56, 189, 248, 0.28)", 1, [3, 3]);

      // Frustum Cone (narrows with zoom!)
      const nearD = 0.22;
      const farD = clamp(orbitR * 0.72, 0.72, 1.35);
      const halfHNear = 0.08;
      const halfWNear = 0.13;
      const fovFactor = 0.56 / clamp(model.zoom, 0.5, 3.0);
      const halfHFar = clamp(farD * fovFactor * 0.62, 0.14, 0.68);
      const halfWFar = halfHFar * (16 / 9);

      const makeQuad = (dist, hw, hh) => {
        const c = addScaled(camPos, fwd, dist);
        return [
          addScaled(addScaled(c, right, -hw), up, hh),
          addScaled(addScaled(c, right, hw), up, hh),
          addScaled(addScaled(c, right, hw), up, -hh),
          addScaled(addScaled(c, right, -hw), up, -hh),
        ].map((p) => project3D(p, w, h));
      };

      const nearQ = makeQuad(nearD, halfWNear, halfHNear);
      const farQ = makeQuad(farD, halfWFar, halfHFar);

      // Fill translucent frustum sides
      for (let i = 0; i < 4; i++) {
        const j = (i + 1) % 4;
        ctx.beginPath();
        ctx.moveTo(nearQ[i].x, nearQ[i].y);
        ctx.lineTo(nearQ[j].x, nearQ[j].y);
        ctx.lineTo(farQ[j].x, farQ[j].y);
        ctx.lineTo(farQ[i].x, farQ[i].y);
        ctx.closePath();
        ctx.fillStyle = "rgba(56, 189, 248, 0.11)";
        ctx.fill();
        ctx.strokeStyle = "rgba(56, 189, 248, 0.68)";
        ctx.lineWidth = 1.1;
        ctx.stroke();
      }

      // Far framing rectangle (bright cyan)
      ctx.beginPath();
      ctx.moveTo(farQ[0].x, farQ[0].y);
      for (let i = 1; i < 4; i++) ctx.lineTo(farQ[i].x, farQ[i].y);
      ctx.closePath();
      ctx.fillStyle = "rgba(56, 189, 248, 0.08)";
      ctx.fill();
      ctx.strokeStyle = "#38bdf8";
      ctx.lineWidth = 1.4;
      ctx.stroke();

      // Optical center ray
      drawSegment3D(camPos, target, w, h, "rgba(186, 230, 253, 0.45)", 1, [2, 3]);

      // Camera body marker node
      const pCam = project3D(camPos, w, h);
      ctx.beginPath();
      ctx.arc(pCam.x, pCam.y, 7.5, 0, Math.PI * 2);
      ctx.fillStyle = "#0b0d11";
      ctx.fill();
      ctx.lineWidth = 2;
      ctx.strokeStyle = "#38bdf8";
      ctx.stroke();
      ctx.beginPath();
      ctx.arc(pCam.x, pCam.y, 3, 0, Math.PI * 2);
      ctx.fillStyle = "#e0f2fe";
      ctx.fill();

      // Top-left live HUD stamp on canvas
      const azS = model.azimuth >= 0 ? `+${Math.round(model.azimuth)}°` : `${Math.round(model.azimuth)}°`;
      const elS = model.elevation >= 0 ? `+${Math.round(model.elevation)}°` : `${Math.round(model.elevation)}°`;
      const zmS = `${Number(model.zoom).toFixed(1)}×`;
      ctx.fillStyle = "rgba(9, 12, 18, 0.78)";
      ctx.fillRect(8, 8, 162, 20);
      ctx.strokeStyle = "rgba(56, 189, 248, 0.35)";
      ctx.lineWidth = 1;
      ctx.strokeRect(8, 8, 162, 20);
      ctx.fillStyle = "#bae6fd";
      ctx.font = "600 9.5px 'JetBrains Mono', monospace";
      ctx.textAlign = "left";
      ctx.fillText(`AZ ${azS}  EL ${elS}  ${zmS}`, 14, 18.5);

      ctx.restore();
    }

    function syncUI(notify = true) {
      const az = Math.round(model.azimuth);
      const el = Math.round(model.elevation);
      const zm = Number(Number(model.zoom).toFixed(1));
      const azS = az >= 0 ? `+${az}°` : `${az}°`;
      const elS = el >= 0 ? `+${el}°` : `${el}°`;
      const zmS = `${zm.toFixed(1)}×`;

      if (readoutEl) readoutEl.textContent = `${azS} · ${elS} · ${zmS}`;
      if (azInput) azInput.value = String(az);
      if (elInput) elInput.value = String(el);
      if (zoomInput) zoomInput.value = String(zm);
      if (azValEl) azValEl.textContent = azS;
      if (elValEl) elValEl.textContent = elS;
      if (zoomValEl) zoomValEl.textContent = zmS;
      if (promptEl) promptEl.textContent = buildAngleReprojectionPrompt(model);

      if (snapsContainer) {
        snapsContainer.querySelectorAll(".angle-snap-btn").forEach((btn) => {
          const match =
            Math.abs(Number(btn.dataset.az) - az) <= 2 &&
            Math.abs(Number(btn.dataset.el) - el) <= 2 &&
            Math.abs(Number(btn.dataset.zoom) - zm) <= 0.11;
          btn.classList.toggle("active", match);
        });
      }

      render();
      if (notify && typeof onChange === "function") {
        onChange({ azimuth: az, elevation: el, zoom: zm, prompt: buildAngleReprojectionPrompt(model) });
      }
    }

    // Pointer drag orbit & wheel zoom
    let dragging = false;
    let lastX = 0;
    let lastY = 0;
    canvas.addEventListener("pointerdown", (e) => {
      dragging = true;
      lastX = e.clientX;
      lastY = e.clientY;
      canvas.setPointerCapture(e.pointerId);
    });
    canvas.addEventListener("pointermove", (e) => {
      if (!dragging) return;
      const dx = e.clientX - lastX;
      const dy = e.clientY - lastY;
      lastX = e.clientX;
      lastY = e.clientY;
      let nextAz = model.azimuth + dx * 0.9;
      if (nextAz > 180) nextAz -= 360;
      if (nextAz < -180) nextAz += 360;
      model.azimuth = clamp(Math.round(nextAz), -180, 180);
      model.elevation = clamp(Math.round(model.elevation - dy * 0.65), -45, 80);
      syncUI(true);
    });
    const endDrag = () => { dragging = false; };
    canvas.addEventListener("pointerup", endDrag);
    canvas.addEventListener("pointercancel", endDrag);
    canvas.addEventListener("wheel", (e) => {
      e.preventDefault();
      const delta = e.deltaY > 0 ? -0.1 : 0.1;
      model.zoom = clamp(Number((model.zoom + delta).toFixed(1)), 0.5, 3.0);
      syncUI(true);
    }, { passive: false });

    if (azInput) azInput.addEventListener("input", () => { model.azimuth = Number(azInput.value); syncUI(true); });
    if (elInput) elInput.addEventListener("input", () => { model.elevation = Number(elInput.value); syncUI(true); });
    if (zoomInput) zoomInput.addEventListener("input", () => { model.zoom = Number(zoomInput.value); syncUI(true); });

    if (snapsContainer) {
      snapsContainer.querySelectorAll(".angle-snap-btn").forEach((btn) => {
        btn.addEventListener("click", () => {
          model.azimuth = Number(btn.dataset.az);
          model.elevation = Number(btn.dataset.el);
          model.zoom = Number(btn.dataset.zoom);
          syncUI(true);
        });
      });
    }

    syncUI(false);

    return {
      getValues: () => ({
        azimuth: Math.round(model.azimuth),
        elevation: Math.round(model.elevation),
        zoom: Number(Number(model.zoom).toFixed(1)),
        prompt: buildAngleReprojectionPrompt(model),
      }),
      setValues: (vals, notify = true) => {
        if (vals.azimuth !== undefined) model.azimuth = clamp(Number(vals.azimuth), -180, 180);
        if (vals.elevation !== undefined) model.elevation = clamp(Number(vals.elevation), -45, 80);
        if (vals.zoom !== undefined) model.zoom = clamp(Number(vals.zoom), 0.5, 3.0);
        syncUI(notify);
      },
      render,
    };
  }

  function initAnglesGizmos() {
    sbAngleGizmo = createAngles3DGizmo({
      canvas: $("#sb-angles-canvas"),
      readoutEl: $("#sb-angle-readout"),
      promptEl: $("#sb-angle-prompt"),
      azInput: $("#sb-angle-az"),
      elInput: $("#sb-angle-el"),
      zoomInput: $("#sb-angle-zoom"),
      azValEl: $("#sb-angle-az-val"),
      elValEl: $("#sb-angle-el-val"),
      zoomValEl: $("#sb-angle-zoom-val"),
      snapsContainer: $("#sb-angle-snaps"),
      initial: state.sbAngle,
      onChange: (vals) => {
        state.sbAngle = { azimuth: vals.azimuth, elevation: vals.elevation, zoom: vals.zoom };
      },
    });

    erAngleGizmo = createAngles3DGizmo({
      canvas: $("#er-angles-canvas"),
      readoutEl: $("#er-angle-readout"),
      promptEl: $("#er-angle-prompt"),
      azInput: $("#er-angle-az"),
      elInput: $("#er-angle-el"),
      zoomInput: $("#er-angle-zoom"),
      azValEl: $("#er-angle-az-val"),
      elValEl: $("#er-angle-el-val"),
      zoomValEl: $("#er-angle-zoom-val"),
      snapsContainer: $("#er-angle-snaps"),
      initial: state.erAngle,
      onChange: (vals) => {
        state.erAngle.azimuth = vals.azimuth;
        state.erAngle.elevation = vals.elevation;
        state.erAngle.zoom = vals.zoom;
      },
    });

    $("#btn-sb-apply-angle").addEventListener("click", () => {
      const vals = sbAngleGizmo.getValues();
      const shot = getShotById(state.selectedShotId);
      const meta = getShotMeta(state.selectedShotId);
      if (!shot || !meta) return;
      const st = {
        ...(meta.studio || {}),
        angle: { azimuth: vals.azimuth, elevation: vals.elevation, zoom: vals.zoom },
        notes: `${vals.azimuth >= 0 ? "+" : ""}${vals.azimuth}° AZ · ${vals.elevation >= 0 ? "+" : ""}${vals.elevation}° EL · ${vals.zoom.toFixed(1)}×`,
      };
      updateSelectedShotStudio(st);
      toast(`Applied Angles 2.0 (${st.notes}) to ${shot.id}`, "ok", 2800);
    });

    $("#btn-sb-add-angle-layer").addEventListener("click", async () => {
      const vals = sbAngleGizmo.getValues();
      const shot = getShotById(state.selectedShotId);
      if (!shot) return;
      await mutateErLayer({
        action: "add",
        shot_id: shot.id,
        op: "change_angle",
        backend: "api",
        prompt: vals.prompt,
        params: { azimuth: vals.azimuth, elevation: vals.elevation, zoom: vals.zoom },
      });
      toast(`Added change_angle V2V layer on ${shot.id}`, "ok", 3000);
    });

    $("#btn-er-toggle-angles").addEventListener("click", () => toggleErAnglesDrawer(!state.erAngle.open));
    $("#btn-er-close-angles").addEventListener("click", () => toggleErAnglesDrawer(false));

    $("#btn-er-apply-angle-layer").addEventListener("click", async () => {
      const active = getErShot();
      if (!active) return;
      const vals = erAngleGizmo.getValues();
      const existing = (active.layers || []).find((l) => l.op === "change_angle");
      if (existing) {
        await mutateErLayer({
          action: "update",
          shot_id: active.id,
          layer_id: existing.layer_id,
          prompt: vals.prompt,
          params: { ...(existing.params || {}), azimuth: vals.azimuth, elevation: vals.elevation, zoom: vals.zoom },
        });
        toast(`Updated ${existing.layer_id} (change_angle) on ${active.id}`, "ok", 2600);
      } else {
        await mutateErLayer({
          action: "add",
          shot_id: active.id,
          op: "change_angle",
          backend: "api",
          prompt: vals.prompt,
          params: { azimuth: vals.azimuth, elevation: vals.elevation, zoom: vals.zoom },
        });
        toast(`Added change_angle layer on ${active.id}`, "ok", 2600);
      }
    });
  }

  function toggleErAnglesDrawer(open) {
    state.erAngle.open = open;
    $("#er-angles-drawer").classList.toggle("hidden", !open);
    $("#btn-er-toggle-angles").classList.toggle("active", open);
    if (open && erAngleGizmo) {
      requestAnimationFrame(() => erAngleGizmo.render());
    }
  }

  /* ==================== V0.6: DRAW-TO-EDIT MASK & SAM2 CANVAS ==================== */
  function setErViewMode(mode) {
    state.erViewMode = mode;
    $$("#er-view-mode .seg-btn").forEach((b) => b.classList.toggle("active", b.dataset.mode === mode));
    applyErViewMode();
  }

  function getActiveMaskData() {
    const active = getErShot();
    const sid = active ? active.id : "_default";
    if (!state.erMask.byShot[sid]) {
      state.erMask.byShot[sid] = {
        strokes: [],   // [{ radiusNorm, points: [{nx, ny}] }]
        posPoints: [], // [{ nx, ny }]
        negPoints: [], // [{ nx, ny }]
        history: [],   // ["stroke" | "pos" | "neg"]
      };
    }
    return state.erMask.byShot[sid];
  }

  function syncMaskCanvasSize() {
    const canvas = $("#er-mask-canvas");
    const stage = $("#er-compare-stage");
    if (!canvas || !stage) return;
    const rect = stage.getBoundingClientRect();
    if (rect.width < 10 || rect.height < 10) return;
    const dpr = window.devicePixelRatio || 1;
    const targetW = Math.round(rect.width * dpr);
    const targetH = Math.round(rect.height * dpr);
    if (canvas.width !== targetW || canvas.height !== targetH) {
      canvas.width = targetW;
      canvas.height = targetH;
    }
    redrawMaskCanvas();
  }

  function redrawMaskCanvas() {
    const canvas = $("#er-mask-canvas");
    if (!canvas) return;
    const rect = canvas.getBoundingClientRect();
    const w = rect.width || 1;
    const h = rect.height || 1;
    const dpr = window.devicePixelRatio || 1;
    const ctx = canvas.getContext("2d");
    const data = getActiveMaskData();

    ctx.save();
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, w, h);

    // 1. Draw translucent crimson/cyan freehand brush strokes
    for (const st of data.strokes) {
      if (!st.points || !st.points.length) continue;
      const lineW = Math.max(4, st.radiusPx || state.erMask.radius);
      // Outer soft cyan edge halo
      ctx.beginPath();
      st.points.forEach((p, idx) => {
        const px = p.nx * w;
        const py = p.ny * h;
        if (idx === 0) ctx.moveTo(px, py);
        else ctx.lineTo(px, py);
      });
      if (st.points.length === 1) {
        ctx.lineTo(st.points[0].nx * w + 0.5, st.points[0].ny * h + 0.5);
      }
      ctx.lineCap = "round";
      ctx.lineJoin = "round";
      ctx.strokeStyle = "rgba(56, 189, 248, 0.42)";
      ctx.lineWidth = lineW + 4;
      ctx.stroke();

      // Main crimson translucent mask stroke
      ctx.strokeStyle = "rgba(244, 63, 94, 0.52)";
      ctx.lineWidth = lineW;
      ctx.stroke();
    }

    // 2. Draw SAM2 points (emerald + include, rose - exclude)
    const drawSamPoint = (pt, kind, idx) => {
      const x = pt.nx * w;
      const y = pt.ny * h;
      const isPos = kind === "pos";
      const fill = isPos ? "#10b981" : "#f43f5e";
      const glow = isPos ? "rgba(16, 185, 129, 0.42)" : "rgba(244, 63, 94, 0.45)";

      ctx.beginPath();
      ctx.arc(x, y, 14, 0, Math.PI * 2);
      ctx.fillStyle = glow;
      ctx.fill();

      ctx.beginPath();
      ctx.arc(x, y, 9.5, 0, Math.PI * 2);
      ctx.fillStyle = fill;
      ctx.fill();
      ctx.lineWidth = 2;
      ctx.strokeStyle = "#0b0d11";
      ctx.stroke();

      // Crisp + or - icon
      ctx.strokeStyle = "#ffffff";
      ctx.lineWidth = 2;
      ctx.beginPath();
      ctx.moveTo(x - 4.5, y);
      ctx.lineTo(x + 4.5, y);
      if (isPos) {
        ctx.moveTo(x, y - 4.5);
        ctx.lineTo(x, y + 4.5);
      }
      ctx.stroke();

      // Small tag pill
      const tag = `${isPos ? "P" : "N"}${idx + 1}`;
      ctx.font = "700 9.5px 'JetBrains Mono', monospace";
      const tw = ctx.measureText(tag).width + 8;
      ctx.fillStyle = "rgba(9, 11, 16, 0.86)";
      ctx.fillRect(x + 11, y - 9, tw, 16);
      ctx.strokeStyle = fill;
      ctx.lineWidth = 1;
      ctx.strokeRect(x + 11, y - 9, tw, 16);
      ctx.fillStyle = isPos ? "#a7f3d0" : "#fecdd3";
      ctx.textAlign = "left";
      ctx.textBaseline = "middle";
      ctx.fillText(tag, x + 15, y - 0.5);
    };

    data.posPoints.forEach((pt, idx) => drawSamPoint(pt, "pos", idx));
    data.negPoints.forEach((pt, idx) => drawSamPoint(pt, "neg", idx));

    ctx.restore();

    const badge = $("#er-mask-badge");
    if (badge) {
      badge.textContent = `DRAW-TO-EDIT MASK · ${data.strokes.length} STROKE${data.strokes.length === 1 ? "" : "S"} · ${data.posPoints.length}+ / ${data.negPoints.length}− SAM2 PTS`;
    }
  }

  function exportMaskPngAndPoints() {
    const data = getActiveMaskData();
    const src = (state.v2v && state.v2v.source) || {};
    const width = Number(src.width) || 1344;
    const height = Number(src.height) || 768;

    const off = document.createElement("canvas");
    off.width = width;
    off.height = height;
    const ctx = off.getContext("2d");
    ctx.fillStyle = "#000000";
    ctx.fillRect(0, 0, width, height);

    const stageRect = $("#er-mask-canvas").getBoundingClientRect();
    const scaleX = width / Math.max(1, stageRect.width || width);

    ctx.lineCap = "round";
    ctx.lineJoin = "round";
    ctx.strokeStyle = "#ffffff";
    for (const st of data.strokes) {
      if (!st.points || !st.points.length) continue;
      ctx.beginPath();
      st.points.forEach((p, idx) => {
        const px = p.nx * width;
        const py = p.ny * height;
        if (idx === 0) ctx.moveTo(px, py);
        else ctx.lineTo(px, py);
      });
      if (st.points.length === 1) {
        ctx.lineTo(st.points[0].nx * width + 1, st.points[0].ny * height + 1);
      }
      ctx.lineWidth = Math.max(8, (st.radiusPx || state.erMask.radius) * scaleX);
      ctx.stroke();
    }

    // If user clicked SAM2 positive points without brush strokes, also stamp clean seed circles
    if (!data.strokes.length && data.posPoints.length) {
      ctx.fillStyle = "#ffffff";
      for (const pt of data.posPoints) {
        ctx.beginPath();
        ctx.arc(pt.nx * width, pt.ny * height, 28, 0, Math.PI * 2);
        ctx.fill();
      }
    }

    const posPts = data.posPoints.map((p) => ({ x: Math.round(p.nx * width), y: Math.round(p.ny * height) }));
    const negPts = data.negPoints.map((p) => ({ x: Math.round(p.nx * width), y: Math.round(p.ny * height) }));

    return {
      width,
      height,
      mask_png_b64: off.toDataURL("image/png"),
      positive_points: posPts,
      negative_points: negPts,
    };
  }

  function bindMaskCanvasEvents() {
    const canvas = $("#er-mask-canvas");
    if (!canvas) return;

    let drawingStroke = null;

    const getNormCoords = (e) => {
      const rect = canvas.getBoundingClientRect();
      return {
        nx: clamp((e.clientX - rect.left) / Math.max(1, rect.width), 0, 1),
        ny: clamp((e.clientY - rect.top) / Math.max(1, rect.height), 0, 1),
      };
    };

    canvas.addEventListener("contextmenu", (e) => {
      e.preventDefault();
      if (state.erViewMode !== "mask") return;
      const data = getActiveMaskData();
      data.negPoints.push(getNormCoords(e));
      data.history.push("neg");
      redrawMaskCanvas();
    });

    canvas.addEventListener("pointerdown", (e) => {
      if (state.erViewMode !== "mask") return;
      if (e.button === 2) return; // handled by contextmenu for SAM2 negative point
      e.preventDefault();
      const pt = getNormCoords(e);
      const data = getActiveMaskData();

      if (state.erMask.tool === "brush") {
        drawingStroke = { radiusPx: state.erMask.radius, points: [pt] };
        data.strokes.push(drawingStroke);
        data.history.push("stroke");
        canvas.setPointerCapture(e.pointerId);
        redrawMaskCanvas();
      } else if (state.erMask.tool === "pos") {
        data.posPoints.push(pt);
        data.history.push("pos");
        redrawMaskCanvas();
      } else if (state.erMask.tool === "neg") {
        data.negPoints.push(pt);
        data.history.push("neg");
        redrawMaskCanvas();
      }
    });

    canvas.addEventListener("pointermove", (e) => {
      if (!drawingStroke) return;
      drawingStroke.points.push(getNormCoords(e));
      redrawMaskCanvas();
    });

    const stopStroke = () => { drawingStroke = null; };
    canvas.addEventListener("pointerup", stopStroke);
    canvas.addEventListener("pointercancel", stopStroke);

    $$("#er-mask-tool-toggle .mask-tool-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.erMask.tool = btn.dataset.tool;
        $$("#er-mask-tool-toggle .mask-tool-btn").forEach((b) => b.classList.toggle("active", b === btn));
        $("#er-mask-radius-wrap").classList.toggle("dimmed", state.erMask.tool !== "brush");
      });
    });

    $("#er-mask-radius").addEventListener("input", (e) => {
      state.erMask.radius = Number(e.target.value) || 32;
      $("#er-mask-radius-val").textContent = `${state.erMask.radius}px`;
    });

    $("#btn-mask-undo").addEventListener("click", () => {
      const data = getActiveMaskData();
      const last = data.history.pop();
      if (last === "stroke") data.strokes.pop();
      else if (last === "pos") data.posPoints.pop();
      else if (last === "neg") data.negPoints.pop();
      redrawMaskCanvas();
    });

    $("#btn-mask-clear").addEventListener("click", () => {
      const data = getActiveMaskData();
      data.strokes = [];
      data.posPoints = [];
      data.negPoints = [];
      data.history = [];
      redrawMaskCanvas();
    });

    $("#btn-mask-apply").addEventListener("click", async () => {
      const active = getErShot();
      if (!active) return;
      const data = getActiveMaskData();
      if (!data.strokes.length && !data.posPoints.length && !data.negPoints.length) {
        toast("Paint a mask stroke or place SAM2 +/- points first.", "warn");
        return;
      }
      const btn = $("#btn-mask-apply");
      btn.disabled = true;
      btn.textContent = "Saving Mask...";
      try {
        const exported = exportMaskPngAndPoints();
        const res = await apiJson("/api/editing-room/mask", {
          method: "POST",
          body: JSON.stringify({
            shot_id: active.id,
            ...exported,
            prompt: `Remove masked target cleanly using SAM2 (${exported.positive_points.length}+ / ${exported.negative_points.length}− pts) + ProPainter temporal fill.`,
          }),
        });
        if (res.v2v_manifest) state.v2v = res.v2v_manifest;
        renderEditingRoom();
        $("#er-console-status").textContent = `MASK SAVED (${res.layer_id})`;
        $("#er-console-out").textContent =
          `Saved mask PNG + SAM2 JSON for ${active.id} -> attached layer ${res.layer_id} (video_inpaint_remove.json)\n` +
          `  coordinates_positive: ${JSON.stringify(res.coordinates_positive)}\n` +
          `  coordinates_negative: ${JSON.stringify(res.coordinates_negative)}`;
        toast(`Applied Draw-to-Edit mask -> ${res.layer_id} (${res.coordinates_positive.length}+ / ${res.coordinates_negative.length}− pts)`, "ok", 4000);
      } catch (err) {
        toast(`Mask apply failed: ${err.message}`, "err");
      } finally {
        btn.disabled = false;
        btn.textContent = "Apply to Inpaint Layer";
      }
    });

    window.addEventListener("resize", () => {
      if (state.activeTab === "editing-room" && state.erViewMode === "mask") {
        syncMaskCanvasSize();
      }
      if (sbAngleGizmo && state.activeTab === "storyboard") sbAngleGizmo.render();
      if (erAngleGizmo && state.activeTab === "editing-room" && state.erAngle.open) erAngleGizmo.render();
    });
  }

  /* ==================== BOOT ==================== */
  document.addEventListener("DOMContentLoaded", () => {
    bindGlobalEvents();
    bindInspectorInputs();
    bindTimelineScrubbing();
    bindEditingRoomEvents();
    bindMaskCanvasEvents();
    initAnglesGizmos();
    loadProject().catch((err) => {
      toast(`Failed to load studio project: ${err.message}`, "err", 6000);
    });
  });
})();

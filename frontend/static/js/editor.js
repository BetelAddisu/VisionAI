/* VisionAI timeline editor: live player, track view, clip editing, clean-up, exact preview.
   Mounted by app.js on the Timeline page: VisionEditor.mount(root, options). */
const VisionEditor = (() => {
  "use strict";

  const h = (tag, props = {}, ...children) => {
    const el = document.createElement(tag);
    for (const [k, v] of Object.entries(props || {})) {
      if (v == null) continue;
      if (k === "class") el.className = v;
      else if (k.startsWith("on") && typeof v === "function") el.addEventListener(k.slice(2).toLowerCase(), v);
      else if (k === "attrs") for (const [a, av] of Object.entries(v)) el.setAttribute(a, av);
      else el[k] = v;
    }
    for (const c of children.flat()) {
      if (c == null || c === false) continue;
      el.append(typeof c === "string" || typeof c === "number" ? document.createTextNode(String(c)) : c);
    }
    return el;
  };
  const t2 = (s) => {
    s = Math.max(0, s || 0);
    const m = Math.floor(s / 60), sec = s - m * 60;
    return `${m}:${sec.toFixed(1).padStart(4, "0")}`;
  };
  const round = (x) => Math.round(x * 1000) / 1000;
  const VERTICAL = ["tiktok", "instagram", "instagram_reels", "reels", "youtube_shorts", "shorts"];
  const KIND = { bad_take: "Bad take", filler: "Filler word", repeat: "Repeated words", pause: "Long pause" };

  function mount(root, opts) {
    const { pid, tid, toast } = opts;
    let record = opts.record;
    let videos = {};
    let main = [], overlays = [], undo = [], dirty = false;
    let selected = null;            // {kind: "main"|"broll", index}
    let t = 0, playing = false, raf = null, mode = "live";

    // ---- model -------------------------------------------------------------
    function loadFrom(rec) {
      record = rec;
      const tj = rec.timeline || {};
      const clips = tj.clips || [];
      main = clips.filter(c => c.track === "V1").sort((a, b) => a.timeline_start - b.timeline_start)
        .map(c => ({ id: c.id, video_id: c.video_id, filename: c.filename, label: c.label || "",
          source_start: c.source_start, source_end: c.source_end }));
      overlays = clips.filter(c => c.track !== "V1" && c.track.startsWith("V"))
        .sort((a, b) => a.timeline_start - b.timeline_start)
        .map(c => ({ id: c.id, video_id: c.video_id, filename: c.filename, label: c.label || "",
          source_start: c.source_start, source_end: c.source_end, timeline_start: c.timeline_start }));
      undo = []; dirty = false; selected = null;
    }
    const platform = () => (record.timeline || {}).platform || "youtube";
    const vertical = () => VERTICAL.includes(platform());
    function layout() {     // same rules as the server (backend/timeline/editing.py)
      let cur = 0;
      const m = main.map(c => {
        const d = Math.max(0, c.source_end - c.source_start);
        const out = { ...c, timeline_start: cur, timeline_end: cur + d };
        cur += d;
        return out;
      });
      let placed = 0;
      const o = [];
      overlays.forEach((c, i) => {
        const start = Math.max(c.timeline_start, placed, 0);
        const len = Math.min(c.source_end - c.source_start, cur - start);
        if (len >= 0.5) { o.push({ ...c, index: i, timeline_start: start, timeline_end: start + len }); placed = start + len; }
      });
      return { main: m, overlays: o, duration: cur };
    }
    function change(fn) {
      undo.push(JSON.stringify({ main, overlays }));
      if (undo.length > 50) undo.shift();
      fn();
      overlays.sort((a, b) => a.timeline_start - b.timeline_start);
      dirty = true;
      draw();
    }

    // ---- elements ----------------------------------------------------------
    const vMain = h("video", { class: "ed-video", playsInline: true, preload: "auto" });
    const vBroll = h("video", { class: "ed-video ed-broll", playsInline: true, muted: true, preload: "auto" });
    const vPreview = h("video", { class: "ed-video", controls: true, playsInline: true, style: "display:none" });
    const caption = h("div", { class: "ed-caption" });
    const notice = h("div", { class: "ed-notice", style: "display:none" });
    const screen = h("div", { class: "ed-screen" }, vMain, vBroll, vPreview, caption, notice);
    const playBtn = h("button", { class: "btn btn-sm", onclick: () => (playing ? pause() : play()) }, "▶ Play");
    const timeLbl = h("span", { class: "help ed-time" }, "0:00.0");
    const seekBar = h("input", { type: "range", min: "0", max: "1000", value: "0", class: "ed-seek",
      oninput: () => seek((seekBar.value / 1000) * layout().duration) });
    const styleSel = h("select", { class: "select ed-style", title: "Caption style for the exact preview and renders" });
    const tracks = h("div", { class: "ed-tracks", onclick: (ev) => {
      if (ev.target.closest(".ed-block")) return;
      const r = tracks.getBoundingClientRect();
      seek(((ev.clientX - r.left - 44) / Math.max(1, r.width - 44)) * layout().duration);
    } });
    const playhead = h("div", { class: "ed-playhead" });
    const list = h("div", {});
    const side = h("div", {});
    const status = h("div", { class: "help mb-8" });

    root.append(
      h("div", { class: "card" },
        h("div", { class: "flex justify-between items-center mb-8" },
          h("div", { class: "card-title", style: "margin:0" }, "Preview & edit"),
          status),
        h("div", { class: "ed-layout" },
          h("div", { class: `ed-player ${vertical() ? "is-vertical" : ""}` }, screen,
            h("div", { class: "btn-row ed-controls" }, playBtn, timeLbl, seekBar)),
          h("div", { class: "ed-side" },
            h("div", { class: "help mb-8" },
              "The live player plays your original clips (fast). ",
              h("b", {}, "Exact preview"), " makes a quick small render with the saved grade and captions — like the final video (music is added when you render)."),
            h("div", { class: "field" }, h("label", {}, "Caption style"), styleSel),
            h("div", { class: "btn-row" },
              h("button", { class: "btn btn-sm btn-secondary", onclick: exactPreview }, "Exact preview"),
              h("button", { class: "btn btn-sm btn-ghost", onclick: backToLive }, "Live player")),
            side)),
        tracks),
      h("div", { class: "card" },
        h("div", { class: "flex justify-between items-center mb-8" },
          h("div", { class: "card-title", style: "margin:0" }, "Clips"),
          h("div", { class: "btn-row" },
            h("button", { class: "btn btn-sm btn-ghost", onclick: doUndo, title: "Undo the last change" }, "↶ Undo"),
            h("button", { class: "btn btn-sm btn-secondary", onclick: () => openFinder("add") }, "+ Add clip"),
            h("button", { class: "btn btn-sm btn-secondary", onclick: openCleanup }, "✨ Clean up"),
            h("button", { class: "btn btn-sm btn-ghost", onclick: doReset, title: "Go back to the edit VisionAI made" }, "Reset to AI edit"),
            h("button", { class: "btn btn-sm", onclick: doSave }, "Save changes"))),
        list),
    );

    // ---- player ----------------------------------------------------------------
    const mediaReady = (el) => new Promise(res => {
      if (el.readyState >= 1) return res();
      el.addEventListener("loadedmetadata", () => res(), { once: true });
      el.addEventListener("error", () => res(), { once: true });
    });
    async function setSource(el, videoId) {
      if (el.dataset.vid === videoId) return;
      el.dataset.vid = videoId;
      el.src = API.mediaUrl(pid, videoId);
      await mediaReady(el);
    }
    function showNotice(text) { notice.textContent = text; notice.style.display = text ? "flex" : "none"; }
    vMain.addEventListener("error", () => {
      const v = videos[vMain.dataset.vid] || {};
      showNotice(`Your browser can't play "${v.filename || "this file"}" directly (${v.codec || "unknown"} format). Use Exact preview to watch the edit.`);
      pause();
    });
    async function seek(time, keepPlaying = playing) {
      const L = layout();
      t = Math.max(0, Math.min(time, Math.max(0, L.duration - 0.01)));
      const c = L.main.find(c => t >= c.timeline_start && t < c.timeline_end) || L.main[L.main.length - 1];
      if (!c) return;
      showNotice("");
      await setSource(vMain, c.video_id);
      vMain.currentTime = c.source_start + (t - c.timeline_start);
      vMain.dataset.clip = c.timeline_start;
      syncBroll(L);
      updateUi(L);
      if (keepPlaying) vMain.play().catch(() => {});
    }
    function syncBroll(L) {
      const o = L.overlays.find(o => t >= o.timeline_start && t < o.timeline_end);
      if (!o) { vBroll.style.display = "none"; if (!vBroll.paused) vBroll.pause(); return; }
      const want = o.source_start + (t - o.timeline_start);
      const go = () => {
        if (Math.abs(vBroll.currentTime - want) > 0.35) vBroll.currentTime = want;
        vBroll.style.display = "block";
        if (playing && vBroll.paused) vBroll.play().catch(() => {});
        if (!playing && !vBroll.paused) vBroll.pause();
      };
      if (vBroll.dataset.vid !== o.video_id) setSource(vBroll, o.video_id).then(go); else go();
    }
    function captionAt(time) {
      if (dirty) return null;
      return ((record.timeline || {}).subtitles || []).find(s => time >= s.start && time < s.end) || null;
    }
    function updateUi(L) {
      timeLbl.textContent = `${t2(t)} / ${t2(L.duration)}`;
      seekBar.value = L.duration ? String(Math.round((t / L.duration) * 1000)) : "0";
      playhead.style.left = `calc(44px + (100% - 44px) * ${L.duration ? t / L.duration : 0})`;
      const cue = captionAt(t);
      caption.innerHTML = "";
      if (cue) {
        const words = cue.words && cue.words.length ? cue.words : null;
        if (words) {
          // Show a short window of words around the one being spoken (long sentences).
          const per = vertical() ? 4 : 8;
          let k = words.findIndex(w => t < w.e + 0.05);
          if (k < 0) k = words.length - 1;
          const from = Math.floor(k / per) * per;
          words.slice(from, from + per).forEach(w =>
            caption.append(h("span", { class: t >= w.s && t < w.e + 0.05 ? "on" : "" }, w.w + " ")));
        } else caption.textContent = cue.text;
      }
      caption.style.display = cue ? "block" : "none";
    }
    function loop() {
      if (!playing) return;
      const L = layout();
      const start = parseFloat(vMain.dataset.clip || "0");
      const c = L.main.find(c => Math.abs(c.timeline_start - start) < 1e-6);
      if (c) {
        t = c.timeline_start + (vMain.currentTime - c.source_start);
        if (vMain.currentTime >= c.source_end - 0.04 || vMain.ended) {
          const next = L.main.find(x => x.timeline_start >= c.timeline_end - 1e-6);
          if (next) { seek(next.timeline_start, true); }
          else { pause(); t = L.duration; }
        }
      }
      syncBroll(L);
      updateUi(L);
      raf = requestAnimationFrame(loop);
    }
    function play() {
      if (mode !== "live") return vPreview.play();
      const L = layout();
      if (!L.main.length) return;
      if (t >= L.duration - 0.05) t = 0;
      playing = true;
      playBtn.textContent = "❚❚ Pause";
      seek(t, true).then(() => { cancelAnimationFrame(raf); raf = requestAnimationFrame(loop); });
    }
    function pause() {
      playing = false;
      playBtn.textContent = "▶ Play";
      vMain.pause(); vBroll.pause();
      cancelAnimationFrame(raf);
    }

    async function exactPreview() {
      if (dirty) { toast("Save your changes first — the preview renders the saved edit.", "error"); return; }
      pause();
      try {
        const r = await API.previewRender(pid, tid, { caption_style: styleSel.value });
        status.textContent = "Making the exact preview… (small and fast, usually under a minute for a short edit; it waits if a video is being analysed)";
        let done = false;
        for (let i = 0; i < 2400 && !done; i++) {
          await new Promise(res => setTimeout(res, 1500));
          if (!document.body.contains(root)) return;
          const j = await API.getJob(pid, r.job_id);
          if (j.status === "completed") done = true;
          else if (j.status === "failed" || j.status === "cancelled") throw new Error(j.error || "Preview failed");
        }
        if (!done) throw new Error("The preview is still waiting in the queue (another job is running). Try again later.");
        status.textContent = "";
        mode = "preview";
        [vMain, vBroll, caption].forEach(el => (el.style.display = "none"));
        showNotice("");
        vPreview.style.display = "block";
        vPreview.src = API.previewFileUrl(pid, tid);
        vPreview.play().catch(() => {});
      } catch (e) { status.textContent = ""; toast(e.message, "error"); }
    }
    function backToLive() {
      mode = "live";
      vPreview.pause(); vPreview.style.display = "none";
      vMain.style.display = "block";
      seek(t, false);
    }

    // ---- tracks + list -------------------------------------------------------------
    function block(c, L, kind, index) {
      const left = L.duration ? (c.timeline_start / L.duration) * 100 : 0;
      const width = L.duration ? ((c.timeline_end - c.timeline_start) / L.duration) * 100 : 10;
      const sel = selected && selected.kind === kind && selected.index === index;
      return h("div", { class: `ed-block ${kind === "broll" ? "is-broll" : ""} ${sel ? "is-selected" : ""}`,
        style: `left:${left}%;width:${Math.max(width, 0.8)}%`,
        title: `${c.filename} ${t2(c.source_start)}→${t2(c.source_end)}`,
        onclick: () => { selected = { kind, index }; seek(c.timeline_start, false); draw(); } },
      kind === "broll" ? c.filename : (c.label || c.filename));
    }
    function num(value, onchange, max) {
      return h("input", { class: "input ed-num", type: "number", step: "0.1", min: "0", max: max != null ? String(max) : null,
        value: value.toFixed(1), onchange: (ev) => {
          const v = parseFloat(ev.target.value);
          if (!Number.isFinite(v)) { ev.target.value = value.toFixed(1); return; }  // empty / invalid: keep the old value
          onchange(v);
        } });
    }
    function draw() {
      const L = layout();
      tracks.innerHTML = "";
      const row = (label, blocks) => h("div", { class: "ed-track" },
        h("div", { class: "ed-track-label" }, label), h("div", { class: "ed-track-clips" }, blocks));
      tracks.append(
        row("V2", L.overlays.map(o => block(o, L, "broll", o.index))),
        row("V1", L.main.map((c, i) => block(c, L, "main", i))),
        playhead);
      list.innerHTML = "";
      list.append(h("div", { class: "help mb-8" }, dirty
        ? "Unsaved changes — captions update when you save."
        : `${L.main.length} main clip(s), ${L.overlays.length} B-roll shot(s), ${t2(L.duration)} in total.` +
          ((record.timeline || {}).edited ? " (edited by you)" : "")));
      list.append(h("div", { class: "stat-label mb-8" }, "Main track (V1) — plays in this order"));
      main.forEach((c, i) => {
        const dur = (videos[c.video_id] || {}).duration || c.source_end;
        const sel = selected && selected.kind === "main" && selected.index === i;
        list.append(h("div", { class: `list-row ed-row ${sel ? "is-selected" : ""}` },
          h("div", { class: "ed-row-main" },
            h("div", { class: "primary" }, `${i + 1}. ${c.filename}`, c.label ? h("span", { class: "badge badge-gray", style: "margin-left:6px" }, c.label) : null),
            h("div", { class: "secondary ed-trim" },
              "from ", num(c.source_start, v => change(() => { c.source_start = Math.max(0, Math.min(v, c.source_end - 0.2)); })),
              " to ", num(c.source_end, v => change(() => { c.source_end = Math.min(dur, Math.max(v, c.source_start + 0.2)); }), dur),
              ` s · ${(c.source_end - c.source_start).toFixed(1)} s`)),
          h("div", { class: "btn-row" },
            h("button", { class: "btn btn-sm btn-ghost", title: "Play from here", onclick: () => { selected = { kind: "main", index: i }; seek(L.main[i].timeline_start, false).then(play); } }, "▶"),
            h("button", { class: "btn btn-sm btn-ghost", title: "Move earlier", disabled: i === 0, onclick: () => change(() => { [main[i - 1], main[i]] = [main[i], main[i - 1]]; }) }, "▲"),
            h("button", { class: "btn btn-sm btn-ghost", title: "Move later", disabled: i === main.length - 1, onclick: () => change(() => { [main[i + 1], main[i]] = [main[i], main[i + 1]]; }) }, "▼"),
            h("button", { class: "btn btn-sm btn-ghost", title: "Remove from the edit", onclick: () => {
              if (main.length === 1) return toast("The edit needs at least one main clip.", "error");
              change(() => main.splice(i, 1));
            } }, "✕"))));
      });
      if (overlays.length) list.append(h("div", { class: "stat-label mb-8 mt-8" }, "B-roll (V2) — shown on top, the main clip's sound continues"));
      overlays.forEach((o, i) => {
        const dur = (videos[o.video_id] || {}).duration || o.source_end;
        const placed = L.overlays.find(x => x.index === i);
        list.append(h("div", { class: `list-row ed-row ${placed ? "" : "is-dropped"}` },
          h("div", { class: "ed-row-main" },
            h("div", { class: "primary" }, `B-roll: ${o.filename}`, placed ? null : h("span", { class: "badge badge-amber", style: "margin-left:6px" }, "outside the edit — will be dropped")),
            h("div", { class: "secondary ed-trim" },
              "at ", num(o.timeline_start, v => change(() => { o.timeline_start = Math.max(0, v); })),
              " s for ", num(o.source_end - o.source_start, v => change(() => { o.source_end = Math.min(dur, o.source_start + Math.max(0.5, v)); }), dur),
              " s · source from ", num(o.source_start, v => change(() => { const len = o.source_end - o.source_start; o.source_start = Math.max(0, Math.min(v, dur - 0.5)); o.source_end = Math.min(dur, o.source_start + len); }), dur), " s")),
          h("div", { class: "btn-row" },
            h("button", { class: "btn btn-sm btn-ghost", title: "Show", onclick: () => seek(o.timeline_start, false) }, "▶"),
            h("button", { class: "btn btn-sm btn-ghost", onclick: () => openFinder("replace", i) }, "Replace"),
            h("button", { class: "btn btn-sm btn-ghost", title: "Remove", onclick: () => change(() => overlays.splice(i, 1)) }, "✕"))));
      });
      updateUi(L);
    }

    // ---- actions -----------------------------------------------------------------
    function doUndo() {
      if (!undo.length) return toast("Nothing to undo.", "");
      const s = JSON.parse(undo.pop());
      main = s.main; overlays = s.overlays; dirty = undo.length > 0;
      draw();
    }
    async function doSave() {
      if (!dirty) return toast("No changes to save.", "");
      try {
        const rec = await API.saveEdit(pid, tid,
          main.map(c => ({ id: c.id, video_id: c.video_id, source_start: round(c.source_start), source_end: round(c.source_end), label: c.label })),
          overlays.map(o => ({ id: o.id, video_id: o.video_id, source_start: round(o.source_start), source_end: round(o.source_end), timeline_start: round(o.timeline_start), label: o.label })));
        loadFrom(rec); draw(); seek(Math.min(t, layout().duration), false);
        toast("Edit saved", "success");
        opts.onSaved && opts.onSaved(rec);
      } catch (e) { toast(e.message, "error"); }
    }
    async function doReset() {
      if (!(record.timeline || {}).original && !dirty) return toast("This is already the edit VisionAI made.", "");
      if (!confirm("Go back to the edit VisionAI made? Your changes to this timeline are discarded.")) return;
      try {
        const rec = (record.timeline || {}).original ? await API.resetTimeline(pid, tid) : record;
        loadFrom(rec); draw(); seek(0, false);
        toast("Back to the AI edit", "success");
        opts.onSaved && opts.onSaved(rec);
      } catch (e) { toast(e.message, "error"); }
    }

    function openFinder(purpose, index) {
      side.innerHTML = "";
      const q = h("input", { class: "input", placeholder: purpose === "replace" ? "Describe the shot, e.g. 'city at night'" : "e.g. 'where I talk about pricing' or 'sunset'" });
      const out = h("div", { class: "mt-8" });
      const run = async () => {
        out.innerHTML = "";
        out.append(h("div", { class: "help" }, "Searching…"));
        try {
          const r = await API.search(pid, q.value.trim(), {}, 12);
          out.innerHTML = "";
          if (!r.results.length) out.append(h("div", { class: "help" }, "Nothing found. Try other words."));
          r.results.forEach(res => {
            const len = Math.max(0.5, res.end_time - res.start_time);
            const label = res.source === "visual" ? (res.description || "on screen") : `“${(res.transcript_snippet || "").slice(0, 80)}”`;
            const useBroll = (at) => ({ video_id: res.video_id, filename: res.filename, label: "broll",
              source_start: res.start_time, source_end: res.start_time + Math.min(len, 4), timeline_start: at });
            const buttons = purpose === "replace"
              ? [h("button", { class: "btn btn-sm", onclick: () => change(() => {
                  const old = overlays[index];
                  const n = useBroll(old.timeline_start);
                  n.source_end = n.source_start + Math.min(len, old.source_end - old.source_start);
                  overlays[index] = { ...n, id: old.id };
                }) }, "Use this")]
              : [h("button", { class: "btn btn-sm", onclick: () => change(() => main.push({ video_id: res.video_id, filename: res.filename, label: "",
                    source_start: res.start_time, source_end: res.end_time })) }, "Add to the end"),
                 h("button", { class: "btn btn-sm btn-secondary", onclick: () => change(() => overlays.push(useBroll(t))) }, "B-roll at playhead")];
            out.append(h("div", { class: "list-row" },
              h("div", {}, h("div", { class: "primary" }, `${res.filename} · ${t2(res.start_time)}–${t2(res.end_time)}`),
                h("div", { class: "secondary" }, `${res.source === "visual" ? "on screen" : "spoken"}: ${label}`)),
              h("div", { class: "btn-row" }, buttons)));
          });
        } catch (e) { out.innerHTML = ""; toast(e.message, "error"); }
      };
      q.addEventListener("keydown", ev => { if (ev.key === "Enter") run(); });
      side.append(h("div", { class: "ed-panel" },
        h("div", { class: "flex justify-between items-center" },
          h("div", { class: "primary", style: "font-weight:600" }, purpose === "replace" ? "Replace this B-roll shot" : "Add a clip from your footage"),
          h("button", { class: "btn btn-sm btn-ghost", onclick: () => (side.innerHTML = "") }, "✕")),
        h("div", { class: "btn-row mt-8" }, q, h("button", { class: "btn btn-sm", onclick: run }, "Search")), out));
      q.focus();
    }

    function openCleanup() {
      if (dirty) return toast("Save your changes first, then clean up.", "error");
      side.innerHTML = "";
      const pauseIn = h("input", { type: "range", min: "40", max: "150", value: "60", style: "width:100%" });
      const pauseLbl = h("span", {}, "0.6 s");
      pauseIn.addEventListener("input", () => (pauseLbl.textContent = `${(pauseIn.value / 100).toFixed(1)} s`));
      const strong = h("input", { type: "checkbox" });
      const out = h("div", { class: "mt-8" });
      const optsNow = () => ({ pause: pauseIn.value / 100, strong: strong.checked });
      const find = async () => {
        out.innerHTML = "";
        out.append(h("div", { class: "help" }, "Looking for bad takes, filler words and long pauses…"));
        const used = optsNow();   // Apply must use the same settings: cut ids depend on them
        try {
          const r = await API.cleanupFind(pid, tid, used);
          out.innerHTML = "";
          if (r.note) out.append(h("div", { class: "help mb-8" }, "ℹ " + r.note));
          if (!r.cuts.length) { out.append(h("div", { class: "help" }, "Nothing to clean up — nice!")); return; }
          const s = r.summary;
          out.append(h("div", { class: "help mb-8" },
            `Found ${s.bad_take} bad take(s), ${s.filler} filler word(s), ${s.repeat} repeat(s), ${s.pause} long pause(s) — about ${r.seconds_saved} s shorter. Untick anything you want to keep.`));
          const boxes = r.cuts.map(c => {
            const box = h("input", { type: "checkbox", checked: true });
            out.append(h("label", { class: "list-row ed-cut" },
              h("div", { class: "flex items-center", style: "gap:8px" }, box,
                h("div", {}, h("div", { class: "primary" }, `${KIND[c.kind] || c.kind} · ${t2(c.timeline_start)}`),
                  h("div", { class: "secondary" }, c.text))),
              h("button", { class: "btn btn-sm btn-ghost", title: "Listen", onclick: (ev) => { ev.preventDefault(); seek(Math.max(0, c.timeline_start - 1.5), false).then(play); } }, "▶")));
            return [c.id, box];
          });
          out.append(h("div", { class: "btn-row mt-8" },
            h("button", { class: "btn btn-sm", onclick: async () => {
              const ids = boxes.filter(([, b]) => b.checked).map(([id]) => id);
              if (!ids.length) return toast("Nothing ticked.", "");
              try {
                const res = await API.cleanupApply(pid, tid, used, ids);
                loadFrom(res.timeline); draw(); seek(0, false);
                side.innerHTML = "";
                toast(`Cleaned up: ${res.applied} cut(s). Undo with “Reset to AI edit” or edit the clips.`, "success");
                opts.onSaved && opts.onSaved(res.timeline);
              } catch (e) { toast(e.message, "error"); }
            } }, "Apply ticked cuts")));
        } catch (e) { out.innerHTML = ""; toast(e.message, "error"); }
      };
      side.append(h("div", { class: "ed-panel" },
        h("div", { class: "flex justify-between items-center" },
          h("div", { class: "primary", style: "font-weight:600" }, "Clean up the talking"),
          h("button", { class: "btn btn-sm btn-ghost", onclick: () => (side.innerHTML = "") }, "✕")),
        h("div", { class: "help" }, "Removes bad takes (keeps the last one), “um/uh”, repeated words and long pauses from the edit. Your files are not changed."),
        h("div", { class: "field mt-8" }, h("label", {}, "Shorten pauses longer than ", pauseLbl), pauseIn),
        h("label", { class: "checkbox" }, strong, "Also remove “like”, “you know”, “I mean”… (check the list — sometimes they are real words)"),
        h("div", { class: "btn-row mt-8" }, h("button", { class: "btn btn-sm", onclick: find }, "Find what to cut")),
        out));
    }

    // ---- start ---------------------------------------------------------------------
    loadFrom(record);
    draw();
    API.captionStyles().then(list => {
      const cur = ((record.timeline || {}).hints || {}).caption_style || "classic";
      list.forEach(s => styleSel.append(h("option", { value: s.id, selected: s.id === cur }, s.label)));
    }).catch(() => styleSel.append(h("option", { value: "classic" }, "Classic")));
    API.listVideos(pid).then(vs => {
      vs.forEach(v => (videos[v.id] = v));
      const bad = [...new Set(main.map(c => c.video_id))].filter(id => videos[id] && videos[id].playable === false);
      if (bad.length) showNotice(`Some clips (${bad.map(id => videos[id].filename).join(", ")}) use a format your browser may not play. If the picture stays black, use Exact preview.`);
      draw();
      seek(0, false);
    }).catch(() => seek(0, false));
    return { isDirty: () => dirty, stop: () => { pause(); cancelAnimationFrame(raf); [vMain, vBroll, vPreview].forEach(v => v.pause()); } };
  }

  return { mount };
})();

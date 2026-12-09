/* VisionAI frontend — single-file SPA, no build step. */
(() => {
  "use strict";

  const state = {
    view: "dashboard",
    project: null,        // selected project object
    projects: [],
    videos: [],
    jobs: [],
    pollTimer: null,
  };

  const view = document.getElementById("view");
  const viewTitle = document.getElementById("view-title");
  const activeProjectEl = document.getElementById("active-project");
  const statusBar = document.getElementById("status-bar");

  // ---- helpers ----
  const h = (tag, props = {}, ...children) => {
    const el = document.createElement(tag);
    for (const [k, v] of Object.entries(props)) {
      if (k === "class") el.className = v;
      else if (k === "html") el.innerHTML = v;
      else if (k.startsWith("on") && typeof v === "function")
        el.addEventListener(k.slice(2).toLowerCase(), v);
      else if (k === "attrs") for (const [a, av] of Object.entries(v)) el.setAttribute(a, av);
      else el[k] = v;
    }
    for (const c of children) {
      if (c == null) continue;
      el.append(typeof c === "string" ? document.createTextNode(c) : c);
    }
    return el;
  };

  const fmtTime = (s) => {
    if (!s || s < 0) return "0:00";
    const m = Math.floor(s / 60), sec = Math.floor(s % 60);
    return `${m}:${sec.toString().padStart(2, "0")}`;
  };
  const fmtDur = (s) => {
    if (!s) return "—";
    const hr = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), sec = Math.floor(s % 60);
    return hr ? `${hr}h ${m}m` : m ? `${m}m ${sec}s` : `${sec}s`;
  };
  const fmtSize = (b) => {
    if (!b) return "—";
    const u = ["B", "KB", "MB", "GB"];
    let i = 0; let n = b;
    while (n >= 1024 && i < u.length - 1) { n /= 1024; i++; }
    return `${n.toFixed(1)} ${u[i]}`;
  };

  const toast = (msg, type = "") => {
    const t = h("div", { class: `toast ${type}` }, msg);
    document.body.append(t);
    setTimeout(() => t.remove(), 3500);
  };

  const badge = (text, type) => h("span", { class: `badge badge-${type}` }, text);
  const stageBadge = (status) => {
    const map = {
      completed: ["green", "✓ done"], running: ["blue", "running"],
      failed: ["red", "✗ failed"], pending: ["gray", "pending"],
      skipped: ["gray", "skipped"], queued: ["amber", "queued"],
    };
    const [type, label] = map[status] || ["gray", status];
    return badge(label, type);
  };

  const empty = (icon, msg) =>
    h("div", { class: "empty" },
      h("div", { class: "empty-icon" }, icon),
      h("div", {}, msg));

  // ---- navigation ----
  document.querySelectorAll(".nav-item").forEach(btn =>
    btn.addEventListener("click", () => navigate(btn.dataset.view)));

  function navigate(v) {
    if (state._editor) {
      if (state._editor.isDirty() && !confirm("You have unsaved changes in the timeline editor. Leave without saving?")) return;
      state._editor.stop();
      state._editor = null;
    }
    state.view = v;
    document.querySelectorAll(".nav-item").forEach(b =>
      b.classList.toggle("active", b.dataset.view === v));
    const titles = {
      dashboard: "Dashboard", projects: "Projects", media: "Media Library",
      search: "Search Footage", planner: "AI Planner", timeline: "Timeline",
      export: "Export & Render", settings: "Settings", story: "Story & Virality",
      thumbnails: "Thumbnails", inspiration: "Inspiration & Shorts", post: "Post your videos",
    };
    viewTitle.textContent = titles[v] || v;
    render();
  }

  function requireProject() {
    if (!state.project) {
      view.append(empty("📂", "Select or create a project first."));
      return false;
    }
    return true;
  }

  async function refreshProjects() {
    try { state.projects = await API.listProjects(); } catch (e) { state.projects = []; }
    updateActiveProject();
  }

  function updateActiveProject() {
    if (state.project) {
      activeProjectEl.innerHTML =
        `<strong>Active project</strong>${escapeHtml(state.project.name)}`;
    } else {
      activeProjectEl.innerHTML = `<strong>No project selected</strong>Choose one in Projects`;
    }
  }

  const escapeHtml = (s) =>
    (s || "").replace(/[&<>"']/g, c => ({
      "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
    })[c]);

  // ---- render dispatcher ----
  async function render() {
    view.innerHTML = "";
    stopPolling();
    try {
      switch (state.view) {
        case "dashboard": await renderDashboard(); break;
        case "projects": await renderProjects(); break;
        case "media": await renderMedia(); break;
        case "search": renderSearch(); break;
        case "planner": await renderPlanner(); break;
        case "timeline": await renderTimeline(); break;
        case "export": await renderExport(); break;
        case "settings": await renderSettings(); break;
        case "story": renderStory(); break;
        case "thumbnails": renderThumbnails(); break;
        case "inspiration": await renderInspiration(); break;
        case "post": await renderPost(); break;
      }
    } catch (e) {
      view.append(h("div", { class: "card" },
        h("div", { class: "badge badge-red", style: "margin-bottom:8px" }, "error"),
        h("div", {}, e.message || String(e))));
    }
  }

  // ---- DASHBOARD ----
  async function renderDashboard() {
    if (!requireProject()) return;
    const pid = state.project.id;
    let videoCount = 0, analyzed = 0, jobs = [];
    try {
      state.videos = await API.listVideos(pid);
      videoCount = state.videos.length;
      analyzed = state.videos.filter(v => v.analyzed).length;
      jobs = await API.listJobs(pid);
    } catch (e) { /* ignore */ }

    const running = jobs.filter(j => j.status === "running" || j.status === "pending");
    const recentJobs = jobs.slice(0, 5);

    view.append(
      h("div", { class: "grid grid-4 mb-16" },
        statCard(videoCount, "Videos indexed"),
        statCard(analyzed, "Fully analyzed"),
        statCard(jobs.length, "Total jobs"),
        statCard(running.length, "Active jobs"),
      ),
      h("div", { class: "card" },
        h("div", { class: "card-title" }, "Workflow"),
        h("div", { class: "muted" },
          "Create project → Index footage → Run analysis → Search → AI plan → Build timeline → Export to DaVinci."),
        h("div", { class: "btn-row mt-16" },
          h("button", { class: "btn btn-sm", onclick: () => navigate("media") }, "Open Media"),
          h("button", { class: "btn btn-sm btn-secondary", onclick: () => navigate("search") }, "Search"),
          h("button", { class: "btn btn-sm btn-secondary", onclick: () => navigate("planner") }, "AI Planner"),
        ),
      ),
      h("div", { class: "card" },
        h("div", { class: "card-title" }, "Recent jobs"),
        recentJobs.length
          ? h("div", { class: "list" }, ...recentJobs.map(jobRow))
          : empty("✓", "No jobs yet. Index your footage to get started."),
      ),
    );
  }

  const statCard = (val, label) =>
    h("div", { class: "card" },
      h("div", { class: "stat" },
        h("div", { class: "stat-value" }, String(val)),
        h("div", { class: "stat-label" }, label)));

  const jobRow = (j) =>
    h("div", { class: "list-row" },
      h("div", {},
        h("div", { class: "primary" }, j.job_type.replace(/_/g, " ")),
        h("div", { class: "secondary" }, (j.video_id ? `video ${j.video_id.slice(0, 8)}…` : "project-wide") +
          (j.status === "failed" && j.error ? ` — ${j.error.slice(0, 160)}` : "")),
      ),
      h("div", { class: "flex items-center gap-12" },
        j.status === "failed" && j.job_type === "analyze_video" && j.video_id && state.project
          ? h("button", { class: "btn btn-sm btn-secondary", onclick: async () => {
              try { await API.retryVideo(state.project.id, j.video_id, false); toast("Retrying in the background", "success");
                if (state.view === "media") renderMedia(); } catch (e) { toast(e.message, "error"); }
            } }, "Retry") : null,
        stageBadge(j.status),
        j.progress ? h("div", { class: "progress", style: "width:80px" },
          h("div", { class: "progress-fill", style: `width:${Math.round(j.progress * 100)}%` })) : null,
      ),
    );

  // ---- PROJECTS ----
  async function renderProjects() {
    await refreshProjects();
    const form = h("div", { class: "card" },
      h("div", { class: "card-title" }, "Create new project"),
      h("div", { class: "field" },
        h("label", {}, "Project name"),
        h("input", { class: "input", id: "p-name", placeholder: "My YouTube channel" }),
      ),
      h("div", { class: "field" },
        h("label", {}, "Video folder path"),
        h("input", { class: "input", id: "p-folder", placeholder: "C:\\Users\\you\\Videos\\My footage   (tip: in File Explorer use “Copy path”)" }),
      ),
      h("button", { class: "btn", onclick: async () => {
        const name = document.getElementById("p-name").value.trim();
        const folder = document.getElementById("p-folder").value.trim().replace(/^"(.*)"$/, "$1");
        if (!name || !folder) return toast("Name and folder are required", "error");
        try {
          const p = await API.createProject(name, folder);
          toast("Project created — finding your videos…", "success");
          state.project = p; updateActiveProject();
          try { await API.indexProject(p.id, true); } catch (e) { toast(e.message, "error"); }
          await refreshProjects();
          return navigate("media");
        } catch (e) { toast(e.message, "error"); }
      } }, "Create project"),
    );

    const list = h("div", { class: "card" },
      h("div", { class: "card-title" }, "Your projects"),
      state.projects.length
        ? h("div", { class: "list" }, ...state.projects.map(p =>
            h("div", { class: "list-row" },
              h("div", {},
                h("div", { class: "primary" }, p.name),
                h("div", { class: "secondary" }, p.folder_path || "—"),
              ),
              h("div", { class: "btn-row" },
                h("button", { class: "btn btn-sm", onclick: () => {
                  state.project = p; updateActiveProject(); navigate("media");
                } }, "Open"),
                h("button", { class: "btn btn-sm btn-danger", onclick: async () => {
                  if (!confirm(`Delete project "${p.name}"? This removes all data.`)) return;
                  try { await API.deleteProject(p.id); toast("Deleted", "success");
                    if (state.project && state.project.id === p.id) state.project = null;
                    await refreshProjects(); render();
                  } catch (e) { toast(e.message, "error"); }
                } }, "Delete"),
              ),
            )))
        : empty("📂", "No projects yet. Create one above."),
    );

    view.append(form, list);
  }

  // ---- MEDIA ----
  async function renderMedia() {
    if (!requireProject()) return;
    const pid = state.project.id;
    const myRender = (state._mediaRender = (state._mediaRender || 0) + 1);
    const stillHere = () => state.view === "media" && state._mediaRender === myRender;
    const scrollBefore = view.scrollTop;
    view.innerHTML = "";

    view.append(
      h("div", { class: "card" },
        h("div", { class: "flex justify-between items-center" },
          h("div", { class: "card-title", style: "margin:0" }, "Index & analyze footage"),
          h("div", { class: "btn-row" },
            h("button", { class: "btn btn-sm", onclick: () => doIndex(pid) }, "Index footage"),
            h("button", { class: "btn btn-sm btn-secondary", onclick: () => doRunJobs(pid) }, "Run analysis jobs"),
          ),
        ),
        h("div", { class: "muted mt-8" },
          `Folder: ${state.project.folder_path || ""} — every video in this folder and its subfolders is included. `,
          "Indexing finds the videos (it starts by itself for a new project); analysis then runs in the background: scenes, speech, what is on screen."),
        h("div", { id: "media-progress", class: "help mt-8" }),
      ),
    );

    const videosCard = h("div", { class: "card" }, h("div", { class: "card-title" }, "Videos"));
    try {
      state.videos = await API.listVideos(pid);
    } catch (e) { state.videos = []; }
    try { state.jobs = await API.listJobs(pid); } catch (e) { state.jobs = []; }
    if (!stillHere()) return;   // the user moved to another page meanwhile
    const active = state.jobs.filter(j => j.status === "pending" || j.status === "running");
    const analyses = state.jobs.filter(j => j.job_type === "analyze_video");
    const done = analyses.filter(j => j.status === "completed").length;
    const failed = state.jobs.filter(j => j.status === "failed");
    const prog = document.getElementById("media-progress");
    if (prog) {
      prog.textContent = active.length
        ? (active.some(j => j.job_type === "index") ? "Finding videos in the folder…"
          : `Analyzing: ${done} of ${analyses.length} video(s) done. The first analysis also downloads the free offline AI models once (~640 MB), so it can take a while.`)
        : (analyses.length ? `All ${done} video(s) analyzed.` + (failed.length ? ` ${failed.length} job(s) failed — see below.` : "") : "");
    }
    if (active.length) startPolling(() => { if (state.view === "media") renderMedia(); else stopPolling(); });
    else stopPolling();

    if (!state.videos.length) {
      // A project that was never indexed: start it now (once).
      if (!state.jobs.length && !state._autoIndexed?.[pid]) {
        state._autoIndexed = { ...(state._autoIndexed || {}), [pid]: true };
        try { await API.indexProject(pid, true); startPolling(() => renderMedia()); } catch (e) { /* shown below */ }
        videosCard.append(empty("🔎", "Finding videos in the folder…"));
      } else if (active.length) {
        videosCard.append(empty("🔎", "Finding videos in the folder…"));
      } else {
        const lastIndex = state.jobs.find(j => j.job_type === "index");
        videosCard.append(empty("🎞", lastIndex && lastIndex.status === "failed"
          ? `Indexing failed: ${lastIndex.error || "unknown error"}`
          : "No videos found in this folder (supported: mp4, mov, mkv, webm, avi, m4v, flv). Check the folder path, then click “Index footage”."));
      }
      view.append(videosCard);
      return;
    }

    const grid = h("div", { class: "media-grid" });
    for (const v of state.videos) {
      const thumb = v.thumbnail_path
        ? h("img", { class: "media-thumb", src: API.thumbnailUrl(pid, v.id) })
        : h("div", { class: "media-thumb placeholder" }, "no thumbnail");
      grid.append(
        h("div", { class: "media-card", onclick: () => showVideoDetail(pid, v) },
          thumb,
          h("div", { class: "media-body" },
            h("div", { class: "media-title", title: v.filename }, v.filename),
            h("div", { class: "media-meta" },
              h("span", {}, fmtDur(v.duration)),
              h("span", {}, `${v.width || 0}×${v.height || 0}`),
              v.has_audio ? badge("audio", "green") : null,
              v.available ? badge("available", "blue") : badge("missing", "red"),
            ),
          ),
        ),
      );
    }
    videosCard.append(grid);
    view.append(videosCard);
    view.scrollTop = scrollBefore;   // keep the place while the page refreshes

    if (state.jobs.length) {
      view.append(h("div", { class: "card" },
        h("div", { class: "card-title" }, "Jobs"),
        h("div", { class: "list" }, ...state.jobs.slice(0, 30).map(jobRow)),
      ));
    }
  }

  async function doIndex(pid) {
    try {
      toast("Indexing…", "");
      await API.indexProject(pid, true);
      toast("Indexing started", "success");
      renderMedia();
    } catch (e) { toast(e.message, "error"); }
  }

  async function doRunJobs(pid) {
    try {
      const r = await API.runJobs(pid);
      toast(r.queued ? `${r.queued} job(s) queued — working in the background` : "No jobs waiting", "success");
      renderMedia();
    } catch (e) { toast(e.message, "error"); }
  }

  function showVideoDetail(pid, v) {
    view.innerHTML = "";
    view.append(
      h("div", { class: "btn-row mb-16" },
        h("button", { class: "btn btn-sm btn-ghost", onclick: () => renderMedia() }, "← Back to media"),
        h("button", { class: "btn btn-sm btn-secondary", title: "Finishes or retries the analysis in the background", onclick: async () => {
          try { await API.retryVideo(pid, v.id, false);
            toast("Analysis queued — it runs in the background (see Media)", "success");
          } catch (e) { toast(e.message, "error"); }
        } }, "Analyze / retry"),
        h("button", { class: "btn btn-sm btn-ghost", title: "Redo every step, e.g. to get word timings for clean-up and animated captions", onclick: async () => {
          if (!confirm("Analyse this video again from scratch? It can take a while.")) return;
          try { await API.retryVideo(pid, v.id, true);
            toast("Full re-analysis queued — it runs in the background", "success");
          } catch (e) { toast(e.message, "error"); }
        } }, "Analyze again from scratch"),
      ),
      h("div", { class: "card" },
        h("div", { class: "card-title" }, v.filename),
        h("div", { class: "grid grid-3" },
          metaRow("Duration", fmtDur(v.duration)),
          metaRow("Resolution", `${v.width || 0} × ${v.height || 0}`),
          metaRow("FPS", v.fps ? v.fps.toFixed(2) : "—"),
          metaRow("Codec", v.codec || "—"),
          metaRow("Audio", v.has_audio ? v.audio_codec || "yes" : "none"),
          metaRow("Size", fmtSize(v.file_size)),
          metaRow("Category", v.media_category || "raw"),
          metaRow("Hash", v.hash ? v.hash.slice(0, 12) + "…" : "—"),
          metaRow("Available", v.available ? "yes" : "no"),
        ),
      ),
    );
    // Load analysis state + transcript.
    (async () => {
      try {
        const detail = await API.getVideo(pid, v.id);
        if (detail.analysis_state && detail.analysis_state.length) {
          view.append(h("div", { class: "card" },
            h("div", { class: "card-title" }, "Analysis stages"),
            h("div", { class: "stage-list" },
              ...detail.analysis_state.map(s =>
                h("div", { class: "stage-row" },
                  h("span", { class: "stage-name" }, s.stage),
                  stageBadge(s.status),
                ))),
          ));
        }
        try {
          const visual = await API.getVisual(pid, v.id);
          if (visual.length) {
            view.append(h("div", { class: "card" },
              h("div", { class: "card-title" }, `What VisionAI sees (${visual.length} shots)`),
              h("div", { class: "kf-grid" }, ...visual.map(seg =>
                h("div", { class: "kf-card" },
                  seg.has_keyframe ? h("img", { src: API.keyframeUrl(pid, seg.id), loading: "lazy", alt: "" }) : null,
                  h("div", {}, `${fmtTime(seg.start_time)}–${fmtTime(seg.end_time)} · ${seg.description || "(no description)"}`),
                ))),
            ));
          }
        } catch (e) { /* ignore */ }
        if (detail.transcript && detail.transcript.length) {
          view.append(h("div", { class: "card" },
            h("div", { class: "card-title" }, `Transcript (${detail.transcript.length} segments)`),
            ...detail.transcript.map(seg =>
              h("div", { class: "result-snippet" },
                h("span", { class: "result-time" }, `${fmtTime(seg.start_time)} → ${fmtTime(seg.end_time)}`),
                h("div", { class: "mt-8" }, seg.text),
              )),
          ));
        }
      } catch (e) { /* ignore */ }
    })();
  }

  const metaRow = (label, value) =>
    h("div", {}, h("div", { class: "stat-label" }, label), h("div", { style: "font-weight:600" }, value));

  // ---- SEARCH ----
  function renderSearch() {
    if (!requireProject()) return;
    const pid = state.project.id;
    const resultsDiv = h("div", { id: "search-results" });

    view.append(
      h("div", { class: "card" },
        h("div", { class: "card-title" }, "Search your footage"),
        h("div", { class: "field" },
          h("label", {}, "Natural-language query"),
          h("input", { class: "input", id: "search-q",
            placeholder: "e.g. 'where I explain pricing' or 'sunset over the city'" }),
        ),
        h("div", { class: "grid grid-3" },
          h("div", { class: "field" },
            h("label", {}, "Category"), categorySelect("search-cat")),
          h("div", { class: "field" },
            h("label", {}, "Min duration (s)"),
            h("input", { class: "input", id: "search-min-dur", type: "number", placeholder: "0" })),
          h("div", { class: "field" },
            h("label", {}, "Max results"),
            h("input", { class: "input", id: "search-limit", type: "number", value: "20" })),
        ),
        h("button", { class: "btn", onclick: () => doSearch(pid, resultsDiv) }, "Search"),
        h("div", { class: "muted mt-8" },
          "Finds what is said (speech) and what is on screen (B-roll), by meaning, not just exact words. Results are always real clips from your footage."),
      ),
      resultsDiv,
    );
  }

  const categorySelect = (id) => {
    const sel = h("select", { class: "select", id });
    ["", "raw", "broll", "podcast", "interview", "archive", "audio"].forEach(c =>
      sel.append(h("option", { value: c }, c || "any")));
    return sel;
  };

  async function doSearch(pid, container) {
    const query = document.getElementById("search-q").value.trim();
    if (!query) return toast("Enter a search query", "error");
    const cat = document.getElementById("search-cat").value;
    const minDur = parseFloat(document.getElementById("search-min-dur").value) || null;
    const limit = parseInt(document.getElementById("search-limit").value) || 20;
    container.innerHTML = "";
    container.append(h("div", { class: "muted" }, "Searching…"));
    try {
      const filters = {};
      if (cat) filters.category = cat;
      if (minDur) filters.min_duration = minDur;
      const res = await API.search(pid, query, filters, limit);
      container.innerHTML = "";
      if (!res.results.length) {
        container.append(empty("🔍", "No matching clips found."));
        return;
      }
      container.append(h("div", { class: "muted mb-16" },
        `${res.count} result(s) for “${res.query}”`));
      for (const r of res.results) {
        container.append(
          h("div", { class: "search-result" },
            h("div", { class: "result-head" },
              h("div", {},
                h("div", { class: "result-file" }, r.filename || r.video_id.slice(0, 8)),
                h("div", { class: "result-time" },
                  `${fmtTime(r.start_time)} → ${fmtTime(r.end_time)} (${fmtDur(r.end_time - r.start_time)})`),
              ),
              h("div", { style: "text-align:right" },
                badge(`score ${(r.score * 100).toFixed(0)}%`, "green"),
                h("div", { class: "score-bar" },
                  h("div", { class: "score-fill", style: `width:${Math.round(r.score * 100)}%` })),
              ),
            ),
            h("div", { class: "result-body" },
              r.has_keyframe
                ? h("img", { class: "kf-thumb", src: API.keyframeUrl(pid, r.segment_id), loading: "lazy", alt: "" })
                : null,
              h("div", {},
                badge(r.source === "visual" ? "on screen" : "spoken", r.source === "visual" ? "amber" : "blue"),
                r.transcript_snippet
                  ? h("div", { class: "result-snippet" }, r.transcript_snippet)
                  : null,
                r.reason ? h("div", { class: "result-reason" }, `Why: ${r.reason}`) : null,
              ),
            ),
          ),
        );
      }
    } catch (e) {
      container.innerHTML = "";
      container.append(h("div", { class: "card" }, `Search failed: ${e.message}`));
    }
  }

  // ---- PLANNER ----
  async function renderPlanner() {
    if (!requireProject()) return;
    const pid = state.project.id;

    view.append(
      h("div", { class: "card" },
        h("div", { class: "card-title" }, "Create an editing plan"),
        h("div", { class: "field" },
          h("label", {}, "Brief / story idea"),
          h("textarea", { class: "textarea", id: "pl-brief",
            placeholder: "A 60-second tutorial about deploying an app to AWS cloud" }),
        ),
        h("div", { class: "field" },
          h("label", {}, "Your story / script (optional — the edit follows it beat by beat)"),
          h("textarea", { class: "textarea", id: "pl-script",
            placeholder: "A rocket blasts off. An astronaut floats in space. Back home, the cat waits…" }),
        ),
        h("div", { class: "grid grid-3" },
          h("div", { class: "field" },
            h("label", {}, "Platform"),
            platformSelect("pl-platform")),
          h("div", { class: "field" },
            h("label", {}, "Target length"),
            h("input", { class: "input", id: "pl-length", placeholder: "e.g. 30s, 1:30, 8 minutes (blank = platform default)" })),
          h("div", { class: "field" },
            h("label", {}, "Edit style"),
            h("select", { class: "select", id: "pl-style" }, h("option", { value: "" }, "Platform default"))),
        ),
        h("button", { class: "btn", onclick: () => doPlan(pid) }, "Generate plan"),
        h("div", { class: "muted mt-8" },
          "The planner searches your footage (speech and visuals) and builds the edit from real clips. Parts with no matching footage are listed, never invented."),
      ),
    );
    fillStyleSelect(pid, "pl-style", state._styleChoice);
    state._styleChoice = null;
    if (state._storyDraft) {
      const d = state._storyDraft; state._storyDraft = null;
      document.getElementById("pl-brief").value = d.brief || "";
      document.getElementById("pl-script").value = d.story || "";
      document.getElementById("pl-platform").value = d.platform || "youtube";
    }

    // List existing plans.
    try {
      const plans = await API.listPlans(pid);
      if (plans.length) {
        view.append(h("div", { class: "card" },
          h("div", { class: "card-title" }, "Saved plans"),
          h("div", { class: "list" }, ...plans.map(p =>
            h("div", { class: "list-row" },
              h("div", {},
                h("div", { class: "primary" }, p.brief.slice(0, 60) || "Untitled"),
                h("div", { class: "secondary" },
                  `${p.platform} · ${p.status} · ${p.created_at || ""}`),
              ),
              h("button", { class: "btn btn-sm btn-secondary", onclick: () => showPlan(pid, p.id) }, "View"),
            ))),
        ));
      }
    } catch (e) { /* ignore */ }
  }

  const PLATFORMS = [
    ["youtube", "YouTube (long video)"], ["youtube_shorts", "YouTube Shorts"],
    ["instagram_reels", "Instagram Reels"], ["tiktok", "TikTok"],
  ];
  const platformSelect = (id, value) => {
    const sel = h("select", { class: "select", id });
    PLATFORMS.forEach(([v, label]) => sel.append(h("option", { value: v }, label)));
    if (value) sel.value = value;
    return sel;
  };
  const lengthSelect = (id) => {
    const sel = h("select", { class: "select", id });
    ["", "short", "medium", "long"].forEach(l =>
      sel.append(h("option", { value: l }, l || "auto")));
    return sel;
  };

  async function doPlan(pid) {
    const brief = document.getElementById("pl-brief").value.trim();
    if (!brief) return toast("Enter a brief", "error");
    const body = {
      brief,
      script: document.getElementById("pl-script").value.trim(),
      platform: document.getElementById("pl-platform").value,
      target_length: document.getElementById("pl-length").value,
      style_id: document.getElementById("pl-style").value,
      audience: (document.getElementById("pl-audience") || { value: "" }).value.trim(),
    };
    toast("Generating plan…", "");
    try {
      const res = await API.createPlan(pid, body);
      toast("Plan generated", "success");
      showPlan(pid, res.session_id, res.plan);
    } catch (e) { toast(e.message, "error"); }
  }

  async function showPlan(pid, sessionId, plan) {
    if (!plan) {
      try { const s = await API.getPlan(pid, sessionId); plan = s.plan; }
      catch (e) { return toast(e.message, "error"); }
    }
    view.innerHTML = "";
    view.append(
      h("div", { class: "btn-row mb-16" },
        h("button", { class: "btn btn-sm btn-ghost", onclick: () => renderPlanner() }, "← Back to planner"),
        h("button", { class: "btn btn-sm", onclick: () => {
          state._pendingSession = sessionId;
          state._pendingPlan = plan;
          navigate("timeline");
        } }, "Build timeline →"),
      ),
      h("div", { class: "card" },
        h("div", { class: "card-title" }, plan.title || "Editing plan"),
        h("div", { class: "grid grid-3 mb-16" },
          metaRow("Platform", plan.platform),
          metaRow("Length", plan.target_length || "auto"),
          metaRow("Sections", String(plan.sections?.length || 0)),
        ),
        plan.unresolved && plan.unresolved.length
          ? h("div", {},
              h("div", { class: "badge badge-amber", style: "margin-bottom:6px" },
                `${plan.unresolved.length} note(s) about missing footage`),
              ...plan.unresolved.slice(0, 8).map(u => h("div", { class: "help" }, "• " + u)))
          : null,
      ),
    );

    if (plan.sections) {
      const card = h("div", { class: "card" }, h("div", { class: "card-title" }, "Story structure"));
      for (const s of plan.sections) {
        card.append(
          h("div", { class: "plan-section" },
            h("div", { class: "sec-type" }, s.type),
            h("div", { class: "sec-label" }, s.label || s.type),
            s.target_duration ? h("div", { class: "muted" },
              `~ ${fmtDur(s.target_duration)} at ${fmtTime(s.target_start)}`) : null,
            s.clips && s.clips.length
              ? h("div", { class: "plan-clips" }, ...s.clips.map(c =>
                  h("div", { class: "plan-clip" },
                    (c.purpose || "").toLowerCase().startsWith("b-roll") ? "B-roll over: " : "",
                    `${c.filename || "clip"} · ${fmtTime(c.source_start)}→${fmtTime(c.source_end)}`,
                    c.reason && c.reason.startsWith("Filler") ? " · filler" : "")))
              : h("div", { class: "plan-clip muted" }, "no clip (unresolved)"),
          ),
        );
      }
      view.append(card);
    }

    if (plan.recommendations && plan.recommendations.length) {
      const recs = h("div", { class: "card" }, h("div", { class: "card-title" }, "Recommendations"));
      for (const r of plan.recommendations) {
        recs.append(h("div", { class: "result-snippet" }, r));
      }
      view.append(recs);
    }

    const colorRec = plan.color_recommendation;
    const musicRec = plan.music_recommendation;
    if ((colorRec && Object.keys(colorRec).length) || (musicRec && Object.keys(musicRec).length)) {
      view.append(h("div", { class: "card" },
        h("div", { class: "card-title" }, "Color & audio direction"),
        colorRec && colorRec.recommendation
          ? h("div", { class: "mb-8" }, h("strong", {}, "Colour grade (applied by default, change it in Export & Render): "),
              colorRec.recommendation,
              ...(colorRec.reasons || []).map(r => h("div", { class: "help" }, "• " + r)))
          : null,
        musicRec
          ? h("div", {}, h("strong", {}, "Music: "),
              `${musicRec.music_style || ""} · ${musicRec.energy || ""} · ${musicRec.ducking || ""}`)
          : null,
      ));
    }
  }

  // ---- TIMELINE ----
  async function renderTimeline() {
    if (!requireProject()) return;
    const pid = state.project.id;

    // If coming from planner with a pending session.
    if (state._pendingSession) {
      const sid = state._pendingSession;
      state._pendingSession = null;
      view.append(
        h("div", { class: "card" },
          h("div", { class: "card-title" }, "Build timeline from plan"),
          h("div", { class: "field" },
            h("label", {}, "Timeline name"),
            h("input", { class: "input", id: "tl-name", value: `Draft ${new Date().toLocaleDateString()}` })),
          h("button", { class: "btn", onclick: async () => {
            try {
              const name = document.getElementById("tl-name").value.trim();
              const r = await API.buildTimeline(pid, sid, name);
              toast("Timeline built", "success");
              showTimeline(pid, r.timeline_id, r.timeline);
            } catch (e) { toast(e.message, "error"); }
          } }, "Build timeline"),
        ),
      );
      return;
    }

    try {
      const timelines = await API.listTimelines(pid);
      view.append(h("div", { class: "card" },
        h("div", { class: "card-title" }, "Timelines"),
        timelines.length
          ? h("div", { class: "list" }, ...timelines.map(t =>
              h("div", { class: "list-row" },
                h("div", {},
                  h("div", { class: "primary" }, t.name),
                  h("div", { class: "secondary" },
                    `${fmtDur(t.duration)} · ${t.exported ? "exported" : "not exported"}`)),
                h("button", { class: "btn btn-sm btn-secondary", onclick: () => showTimeline(pid, t.id) }, "View"),
              )))
          : empty("🗂", "No timelines yet. Generate a plan first, then build a timeline."),
      ));
    } catch (e) { view.append(h("div", { class: "card" }, e.message)); }
  }

  async function showTimeline(pid, tid, preloaded) {
    let tl = preloaded;
    if (!tl) {
      try { tl = await API.getTimeline(pid, tid); }
      catch (e) { return toast(e.message, "error"); }
    }
    view.innerHTML = "";
    const tlJson = tl.timeline || tl || { clips: [] };
    const clips = tlJson.clips || tl.clips || [];
    const duration = tl.duration || tlJson.duration || 0;

    view.append(
      h("div", { class: "btn-row mb-16" },
        h("button", { class: "btn btn-sm btn-ghost", onclick: () => renderTimeline() }, "← Back"),
        h("button", { class: "btn btn-sm btn-secondary", onclick: () => showEditReport(pid, tid || tl.id) },
          "Check virality of this edit"),
        h("button", { class: "btn btn-sm btn-secondary", onclick: () => showPublishKit(pid, tid || tl.id) },
          "Publishing kit"),
        h("button", { class: "btn btn-sm", onclick: () => {
          state._lastTimeline = tl; navigate("export");
        } }, "Export & render →"),
      ),
      h("div", { id: "edit-report" }),
      h("div", { class: "card" },
        h("div", { class: "flex justify-between items-center" },
          h("div", { class: "card-title", style: "margin:0" }, tl.name),
          h("span", { id: "tl-clip-count" }, badge(`${clips.length} clips`, "blue")),
        ),
        h("div", { class: "muted mt-8", id: "tl-summary" },
          `Duration: ${fmtDur(duration)} · ${tl.fps || 30} fps · ${platformLabel(tlJson.platform)}`),
      ),
    );

    // Player + editor (editor.js). Needs the full record (with timeline JSON).
    const editorRoot = h("div", {});
    view.append(editorRoot);
    let record = tl.timeline ? tl : null;
    if (!record) {
      try { record = await API.getTimeline(pid, tid || tl.timeline_id || tl.id); } catch (e) { record = null; }
    }
    if (record && clips.length) {
      state._editor = VisionEditor.mount(editorRoot, { pid, tid: record.id, record, toast,
        onSaved: (rec) => {
          state._lastTimeline = rec;
          const tj = rec.timeline || {};
          const sum = document.getElementById("tl-summary"), cnt = document.getElementById("tl-clip-count");
          if (sum) sum.textContent = `Duration: ${fmtDur(tj.duration || rec.duration)} · ${rec.fps || 30} fps · ${platformLabel(tj.platform)}`;
          if (cnt) { cnt.innerHTML = ""; cnt.append(badge(`${(tj.clips || []).length} clips`, "blue")); }
        } });
    }
  }

  // ---- EXPORT & RENDER ----
  const platformLabel = (id) => (PLATFORMS.find(p => p[0] === id) || [id, id || "YouTube"])[1];

  async function renderExport() {
    if (!requireProject()) return;
    const pid = state.project.id;
    let timelines = [];
    try { timelines = await API.listTimelines(pid); } catch (e) {}

    view.append(h("div", { class: "card" },
      h("div", { class: "card-title" }, "Get your edit out"),
      h("div", { class: "help" },
        "Render MP4 = a finished video for TikTok / Reels / Shorts / YouTube (also the easiest way into CapCut). ",
        "DaVinci XML = open and fine-tune the edit in DaVinci Resolve (File → Import → Timeline). ",
        "CapCut pack = trimmed clips in order + subtitles, to rebuild and style the edit in CapCut."),
    ));

    if (!timelines.length) {
      view.append(h("div", { class: "card" }, empty("🗂", "No timelines yet. Make a plan, then build a timeline.")));
      return;
    }
    for (const t of timelines) {
      let tj = t.timeline || {};
      if (!t.timeline && t.timeline_json) { try { tj = JSON.parse(t.timeline_json); } catch (e) {} }
      const tlPlatform = tj.platform || "youtube";
      const selId = `rp-${t.id}`, subId = `rs-${t.id}`, musId = `rm-${t.id}`;
      const hints = tj.hints || {};
      const musicSel = h("select", { class: "select", id: musId }, h("option", { value: "" }, "No music"));
      API.listMusic(pid).then(list => list.forEach(m => musicSel.append(h("option", { value: m }, m)))).catch(() => {});
      view.append(h("div", { class: "card" },
        h("div", { class: "flex justify-between items-center mb-16" },
          h("div", {},
            h("div", { class: "primary", style: "font-weight:600" }, t.name),
            h("div", { class: "secondary help" }, `${fmtDur(t.duration)} · made for ${platformLabel(tlPlatform)}`)),
          t.exported ? badge("exported", "green") : badge("not exported", "gray"),
        ),
        h("div", { class: "grid grid-3" },
          h("div", { class: "field" }, h("label", {}, "Render for"), platformSelect(selId, tlPlatform)),
          h("div", { class: "field" }, h("label", {}, "Quality"),
            h("label", { class: "checkbox" }, h("input", { type: "checkbox", id: `rq-${t.id}` }),
              "Best quality for uploading (bigger file, slower)")),
          h("div", { class: "field" }, h("label", {}, "Subtitles"),
            h("label", { class: "checkbox" },
              h("input", { type: "checkbox", id: subId, checked: hints.burn_subtitles !== false }), "Burn subtitles into the video")),
          h("div", { class: "field" }, h("label", {}, "Caption style"), (() => {
            const sel = h("select", { class: "select", id: `rcs-${t.id}` });
            API.captionStyles().then(list => list.forEach(st => sel.append(
              h("option", { value: st.id, selected: st.id === (hints.caption_style || "classic") }, st.label)))).catch(() => {});
            return sel;
          })()),
          h("div", { class: "field" }, h("label", {}, "Background music (your own file, quieter under speech)"),
            musicSel,
            h("input", { type: "file", accept: "audio/*", class: "help mt-8", onchange: async (ev) => {
              const f = ev.target.files[0]; if (!f) return;
              try { const r = await API.uploadMusic(pid, f); musicSel.append(h("option", { value: r.name }, r.name));
                musicSel.value = r.name; toast("Music added", "success"); } catch (e) { toast(e.message, "error"); }
            } })),
        ),
        colorPanel(pid, t.id),
        h("div", { class: "btn-row" },
          h("button", { class: "btn btn-sm", onclick: async () => {
            try {
              await API.renderTimeline(pid, t.id, document.getElementById(selId).value,
                document.getElementById(subId).checked, document.getElementById(musId).value,
                readGrade(t.id), document.getElementById(`rq-${t.id}`).checked ? "master" : "standard",
                (document.getElementById(`rcs-${t.id}`) || {}).value);
              toast("Rendering started — it appears below when done", "success");
              watchJobs(pid);
            } catch (e) { toast(e.message, "error"); }
          } }, "Render MP4"),
          h("button", { class: "btn btn-sm btn-secondary", onclick: async () => {
            try { const g = readGrade(t.id); if (g) await API.setGrade(pid, t.id, g);
              const r = await API.exportTimeline(pid, t.id);
              toast("DaVinci XML saved" + (r.srt ? " (+ subtitles)" : ""), "success"); loadExports(pid);
            } catch (e) { toast(e.message, "error"); }
          } }, "DaVinci XML"),
          h("button", { class: "btn btn-sm btn-secondary", onclick: async () => {
            try { const g = readGrade(t.id); if (g) await API.setGrade(pid, t.id, g);
              await API.capcutPack(pid, t.id); toast("Making CapCut pack…", "success"); watchJobs(pid); }
            catch (e) { toast(e.message, "error"); }
          } }, "CapCut pack"),
          h("button", { class: "btn btn-sm btn-ghost", onclick: async () => {
            try { const r = await API.exportSrt(pid, t.id);
              toast(r.srt ? "Subtitles saved" : "No subtitles in this edit", r.srt ? "success" : ""); loadExports(pid);
            } catch (e) { toast(e.message, "error"); }
          } }, "Subtitles (.srt)"),
        ),
      ));
    }
    view.append(h("div", { class: "card" },
      h("div", { class: "card-title" }, "Your files"),
      h("div", { id: "job-status", class: "help mb-8" }),
      h("div", { id: "exports-list" }, h("div", { class: "muted" }, "Loading…"))));
    loadExports(pid);
    watchJobs(pid);
  }

  // ---- COLOUR GRADING ----
  const GRADE_SLIDERS = [["exposure", "Exposure"], ["contrast", "Contrast"],
    ["saturation", "Saturation"], ["warmth", "Warmth (blue ↔ orange)"]];

  function readGrade(tid) {
    const el = (k) => document.getElementById(`cg-${k}-${tid}`);
    // Until the panel has loaded the saved grade, don't overwrite it.
    if (!el("look") || el("look").dataset.ready !== "1") return null;
    const g = { look: el("look").value, intensity: parseFloat(el("intensity").value) / 100,
      match: el("match").checked, lut: el("lut").value || null };
    GRADE_SLIDERS.forEach(([k]) => { g[k] = parseFloat(el(k).value) / 100; });
    return g;
  }

  function writeGrade(tid, g) {
    const el = (k) => document.getElementById(`cg-${k}-${tid}`);
    if (!el("look") || !g) return;
    el("look").value = g.look || "none";
    el("intensity").value = Math.round((g.intensity ?? 0.7) * 100);
    GRADE_SLIDERS.forEach(([k]) => { el(k).value = Math.round((g[k] || 0) * 100); });
    el("match").checked = g.match !== false;
    el("lut").value = g.lut || "";
  }

  function colorPanel(pid, tid) {
    const id = (k) => `cg-${k}-${tid}`;
    const lookSel = h("select", { class: "select", id: id("look") });
    const lutSel = h("select", { class: "select", id: id("lut") }, h("option", { value: "" }, "No LUT"));
    const recBox = h("div", { class: "help mb-8" }, "Loading colour suggestion…");
    const previewImg = h("img", { style: "width:100%;border-radius:6px;display:none;margin-top:10px", alt: "before and after" });
    const slider = (k, label, min, max) => h("div", { class: "field" },
      h("label", {}, label), h("input", { type: "range", min: String(min), max: String(max),
        value: k === "intensity" ? "70" : "0", id: id(k), style: "width:100%" }));
    const panel = h("details", { class: "mb-16" },
      h("summary", { style: "cursor:pointer;font-weight:600;margin-bottom:10px" }, "Colour grading"),
      recBox,
      h("div", { class: "grid grid-3" },
        h("div", { class: "field" }, h("label", {}, "Look"), lookSel),
        slider("intensity", "Look strength", 0, 100),
        h("div", { class: "field" }, h("label", {}, "Your LUT (.cube, optional)"), lutSel,
          h("input", { type: "file", accept: ".cube", class: "help mt-8", onchange: async (ev) => {
            const f = ev.target.files[0]; if (!f) return;
            try { const r = await API.uploadLut(pid, f); lutSel.append(h("option", { value: r.name }, r.name));
              lutSel.value = r.name; toast("LUT added", "success"); } catch (e) { toast(e.message, "error"); }
          } })),
        ...GRADE_SLIDERS.map(([k, label]) => slider(k, label, -100, 100)),
        h("div", { class: "field" }, h("label", {}, "Match clips"),
          h("label", { class: "checkbox" }, h("input", { type: "checkbox", id: id("match"), checked: true }),
            "Even out brightness and colour between clips")),
      ),
      h("div", { class: "btn-row" },
        h("button", { class: "btn btn-sm btn-secondary", onclick: async () => {
          try { const r = await API.recommendGrade(pid, tid); writeGrade(tid, r.recommended);
            recBox.textContent = `Suggested: ${r.description}. ` + (r.recommended.reasons || []).join(" ");
            toast("Suggestion applied — press Preview", "success"); } catch (e) { toast(e.message, "error"); }
        } }, "Suggest a grade"),
        h("button", { class: "btn btn-sm btn-secondary", onclick: async () => {
          try { toast("Making preview…", ""); previewImg.src = await API.previewGrade(pid, tid, readGrade(tid));
            previewImg.style.display = "block"; } catch (e) { toast(e.message, "error"); }
        } }, "Preview before / after"),
        h("button", { class: "btn btn-sm btn-secondary", onclick: async () => {
          try { const r = await API.setGrade(pid, tid, readGrade(tid)); toast(`Saved: ${r.description}`, "success"); }
          catch (e) { toast(e.message, "error"); }
        } }, "Save grade"),
        h("button", { class: "btn btn-sm btn-ghost", onclick: async () => {
          try { const r = await API.exportLut(pid, tid, readGrade(tid));
            window.location.href = API.downloadUrl(pid, r.export_path); loadExports(pid);
          } catch (e) { toast(e.message, "error"); }
        } }, "Download LUT for Resolve / CapCut"),
      ),
      previewImg,
    );
    (async () => {
      try {
        const [looks, luts, cur] = await Promise.all([API.looks(), API.listLuts(pid), API.getGrade(pid, tid)]);
        looks.forEach(l => lookSel.append(h("option", { value: l.id, title: l.about }, l.label)));
        luts.forEach(n => lutSel.append(h("option", { value: n }, n)));
        writeGrade(tid, cur.grade);
        lookSel.dataset.ready = "1";
        const rec = cur.recommended;
        recBox.textContent = `Current: ${cur.description}.` +
          (rec ? ` Suggested: ${(rec.reasons || []).join(" ")}` : " Press “Suggest a grade” for a recommendation.");
      } catch (e) { recBox.textContent = e.message; }
    })();
    return panel;
  }

  async function loadExports(pid) {
    const el = document.getElementById("exports-list");
    if (!el) return;
    try {
      const files = await API.listExports(pid);
      el.innerHTML = "";
      if (!files.length) { el.append(h("div", { class: "muted" }, "Nothing exported yet.")); return; }
      el.append(h("div", { class: "list" }, ...files.slice(0, 60).map(f =>
        h("div", { class: "list-row" },
          h("div", {},
            h("div", { class: "primary" }, f.name),
            h("div", { class: "secondary", title: f.full_path },
              `${f.folder} · ${fmtSize(f.size)} · ${new Date(f.modified * 1000).toLocaleString()}`)),
          h("a", { class: "btn btn-sm btn-secondary", href: API.downloadUrl(pid, f.path),
            attrs: { download: f.name } }, "Download"),
        ))),
        h("div", { class: "help mt-8" }, "Files are also saved on this computer in the project's exports folder."));
    } catch (e) { el.textContent = e.message; }
  }

  function watchJobs(pid) {
    const tick = async () => {
      const el = document.getElementById("job-status");
      if (!el) return stopPolling();
      try {
        const jobs = await API.listJobs(pid);
        const active = jobs.filter(j => ["render", "capcut"].includes(j.job_type) &&
          ["pending", "running"].includes(j.status));
        const failed = jobs.filter(j => ["render", "capcut"].includes(j.job_type) && j.status === "failed").slice(0, 1);
        el.textContent = active.length
          ? `Working on ${active.length} export(s)… (rendering can take a few minutes)`
          : failed.length ? `Last export failed: ${failed[0].error || "unknown error"}` : "";
        if (!active.length) { stopPolling(); loadExports(pid); }
      } catch (e) { stopPolling(); }
    };
    startPolling(tick);
    tick();
  }

  // ---- VIRALITY REPORTS ----
  function reportCard(r, title) {
    const color = r.score >= 80 ? "var(--green)" : r.score >= 60 ? "var(--accent)" : r.score >= 45 ? "var(--amber)" : "var(--red)";
    const card = h("div", { class: "card" },
      h("div", { class: "card-title" }, title),
      h("div", { class: "score-ring mb-16" },
        h("div", { class: "score-big", style: `color:${color}` }, String(r.score)),
        h("div", {},
          h("div", { style: "font-weight:600" }, r.verdict),
          h("div", { class: "help" },
            `Rule checks: ${r.rule_score}` + (r.ai_score != null ? ` · AI review: ${r.ai_score} (${r.ai.engine || "AI"})` : "") +
            ` · ${platformLabel(r.platform)}`))),
      ...r.criteria.map(c => h("div", { class: "crit-row" },
        h("div", {}, h("div", { style: "font-weight:600" }, c.label), h("div", { class: "help" }, c.finding)),
        h("div", { class: "score-bar", style: "width:100%" },
          h("div", { class: "score-fill", style: `width:${c.score * 10}%;background:${c.score >= 7 ? "var(--green)" : c.score >= 5 ? "var(--amber)" : "var(--red)"}` })),
        h("div", { style: "text-align:right;font-weight:600" }, c.score.toFixed(1)),
        c.tip ? h("div", { class: "crit-tip" }, "→ " + c.tip) : null,
      )),
    );
    const ai = r.ai || {};
    const list = (label, items) => items && items.length
      ? h("div", { class: "mt-8" }, h("div", { class: "stat-label mb-8" }, label),
          ...items.map(x => h("span", { class: "chip" }, String(x))))
      : null;
    card.append(
      list("Stronger opening lines", ai.better_hooks),
      list("Title / caption ideas", ai.titles),
      list("Hashtags", ai.hashtags),
      list("Thumbnail text", ai.thumbnail_text),
      list("B-roll shots to add", ai.shot_ideas),
      list("Strengths", ai.strengths),
      list("Weak spots", ai.weaknesses),
      ...(r.notes || []).map(n => h("div", { class: "help mt-8" }, n)),
    );
    return card;
  }

  async function showEditReport(pid, tid) {
    const el = document.getElementById("edit-report");
    el.innerHTML = "";
    el.append(h("div", { class: "muted mb-16" }, "Checking…"));
    try {
      const r = await API.analyzeEdit(pid, tid);
      el.innerHTML = "";
      el.append(reportCard(r, "Edit check"));
    } catch (e) { el.innerHTML = ""; toast(e.message, "error"); }
  }

  // ---- STYLES / INSPIRATION / SHORTS ----
  async function fillStyleSelect(pid, id, selected) {
    const sel = document.getElementById(id);
    if (!sel) return;
    try {
      const st = await API.listStyles(pid);
      const g1 = h("optgroup", { label: "Your inspirations" });
      st.inspirations.forEach(t => g1.append(h("option", { value: t.id }, `${t.name} (${t.summary})`)));
      const g2 = h("optgroup", { label: "Director presets" });
      st.presets.forEach(t => g2.append(h("option", { value: t.id }, t.name)));
      if (st.inspirations.length) sel.append(g1);
      sel.append(g2);
      if (selected) sel.value = selected;
    } catch (e) { /* ignore */ }
  }

  async function renderInspiration() {
    if (!requireProject()) return;
    const pid = state.project.id;
    const list = h("div", { id: "insp-list" });
    view.append(
      h("div", { class: "card" },
        h("div", { class: "card-title" }, "Learn a style from a video you like"),
        h("div", { class: "field" }, h("label", {}, "Inspiration video file (saved from TikTok, Instagram, Telegram, YouTube…)"),
          h("input", { class: "input", id: "in-file", type: "file", accept: "video/*" })),
        h("div", { class: "field" }, h("label", {}, "…or a YouTube link (needs a Gemini key)"),
          h("input", { class: "input", id: "in-url", placeholder: "https://www.youtube.com/watch?v=…" })),
        h("div", { class: "field" }, h("label", {}, "Name (optional)"),
          h("input", { class: "input", id: "in-name", placeholder: "e.g. Coffee creator TikTok" })),
        h("button", { class: "btn", onclick: async () => {
          const fd = new FormData();
          const f = document.getElementById("in-file").files[0];
          if (f) fd.append("video", f);
          fd.append("youtube_url", document.getElementById("in-url").value.trim());
          fd.append("name", document.getElementById("in-name").value.trim());
          if (!f && !document.getElementById("in-url").value.trim()) return toast("Choose a video or paste a YouTube link", "error");
          toast("Studying the video… (up to a minute)", "");
          try { await API.addInspiration(pid, fd); toast("Style saved", "success"); loadStyles(pid); }
          catch (e) { toast(e.message, "error"); }
        } }, "Learn this style"),
        h("div", { class: "help mt-8" },
          "Only the style is learned (rhythm, hook speed, length, captions, structure, mood). The video itself is deleted after analysis and never used in your edits. ",
          "TikTok, Instagram and Telegram links can't be read directly — save the video and upload the file."),
      ),
      list,
      h("div", { class: "card" },
        h("div", { class: "card-title" }, "Automatic Shorts from your long videos"),
        h("div", { class: "grid grid-3" },
          h("div", { class: "field" }, h("label", {}, "Platform"), platformSelect("sh-platform", "tiktok")),
          h("div", { class: "field" }, h("label", {}, "Length of each short (seconds)"),
            h("input", { class: "input", id: "sh-len", type: "number", value: "30", min: "8" })),
          h("div", { class: "field" }, h("label", {}, "How many"),
            h("input", { class: "input", id: "sh-count", type: "number", value: "3", min: "1", max: "10" })),
        ),
        h("button", { class: "btn", onclick: async () => {
          const out = document.getElementById("sh-out");
          out.innerHTML = ""; out.append(h("div", { class: "muted" }, "Finding the strongest moments…"));
          try {
            const r = await API.makeShorts(pid, { platform: document.getElementById("sh-platform").value,
              length: parseFloat(document.getElementById("sh-len").value) || 30,
              count: parseInt(document.getElementById("sh-count").value) || 3 });
            out.innerHTML = "";
            out.append(h("div", { class: "list" }, ...r.shorts.map(s => h("div", { class: "list-row" },
              h("div", {}, h("div", { class: "primary" }, `${s.title}`),
                h("div", { class: "secondary" }, `${s.video} ${fmtTime(s.start)}–${fmtTime(s.end)} · ${s.duration}s · score ${s.score}`),
                h("div", { class: "help" }, s.why || s.text)),
              h("button", { class: "btn btn-sm", onclick: () => showTimeline(pid, s.timeline_id) }, "Open")))),
              h("div", { class: "help mt-8" }, "Each short is a normal timeline: open it, check it, then Export & Render."));
          } catch (e) { out.innerHTML = ""; toast(e.message, "error"); }
        } }, "Make shorts"),
        h("div", { class: "help mt-8" }, "Picks moments with a strong first line, curiosity, emotion and a payoff; adds B-roll, removes pauses, captions on. With a free AI key the AI picks and titles them."),
        h("div", { id: "sh-out", class: "mt-8" }),
      ),
    );
    loadStyles(pid);
  }

  async function loadStyles(pid) {
    const el = document.getElementById("insp-list");
    if (!el) return;
    try {
      const st = await API.listStyles(pid);
      el.innerHTML = "";
      const card = h("div", { class: "card" }, h("div", { class: "card-title" }, "Your styles"));
      const row = (t, removable) => {
        const ai = t.ai || {};
        return h("div", { class: "list-row" },
          h("div", {},
            h("div", { class: "primary" }, t.name),
            h("div", { class: "secondary" }, t.summary || ""),
            ai.why_it_works ? h("div", { class: "help" }, "Why it works: " + ai.why_it_works) : null,
            ai.hook_technique ? h("div", { class: "help" }, "Hook: " + ai.hook_technique) : null),
          h("div", { class: "btn-row" },
            h("button", { class: "btn btn-sm", onclick: () => { state._styleChoice = t.id; navigate("planner"); } }, "Use in planner"),
            removable ? h("button", { class: "btn btn-sm btn-ghost", onclick: async () => {
              await API.deleteStyle(pid, t.id); loadStyles(pid); } }, "Delete") : null));
      };
      card.append(h("div", { class: "list" },
        ...st.inspirations.map(t => row(t, true)),
        ...st.presets.map(t => row(t, false))));
      el.append(card);
    } catch (e) { el.textContent = e.message; }
  }

  async function showPublishKit(pid, tid) {
    const el = document.getElementById("edit-report");
    el.innerHTML = ""; el.append(h("div", { class: "muted mb-16" }, "Writing…"));
    try {
      const k = await API.publishKit(pid, tid);
      el.innerHTML = "";
      const copyBox = (label, text) => h("div", { class: "field" }, h("label", {}, label),
        h("textarea", { class: "textarea", style: "min-height:70px", value: text, readOnly: true }));
      el.append(h("div", { class: "card" },
        h("div", { class: "card-title" }, `Publishing kit — ${platformLabel(k.platform)}`),
        h("div", { class: "stat-label mb-8" }, "Title ideas"),
        ...k.titles.map(t => h("span", { class: "chip" }, t)),
        copyBox("Description", k.description),
        copyBox("Hashtags", (k.hashtags || []).join(" ")),
        copyBox("Pinned comment", k.pinned_comment),
        ...(k.notes || []).map(n => h("div", { class: "help" }, n)),
        h("div", { class: "help mt-8" }, `Written by: ${k.engine}`)));
    } catch (e) { el.innerHTML = ""; toast(e.message, "error"); }
  }

  // ---- POST ----
  const DEST_ORDER = ["youtube", "youtube_shorts", "tiktok", "instagram", "facebook"];
  const DEST_FILE_MATCH = {
    youtube: n => /_youtube(_\d+)?\.(mp4|mov)$/i.test(n),
    youtube_shorts: n => n.includes("_youtube_shorts"), tiktok: n => n.includes("_tiktok"),
    instagram: n => n.includes("_instagram_reels"), facebook: n => n.includes("_instagram_reels") || n.includes("_facebook") };
  const ACCOUNT_TYPE = { youtube: "channel", youtube_shorts: "channel", tiktok: "tiktok",
    instagram: "instagram_professional", facebook: "facebook_page" };

  async function renderPost() {
    if (!requireProject()) return;
    const pid = state.project.id;
    let st, files = [], timelines = [];
    try { [st, files, timelines] = await Promise.all([API.publishStatus(), API.listExports(pid), API.listTimelines(pid)]); }
    catch (e) { view.append(h("div", { class: "card" }, e.message)); return; }
    const videos = files.filter(f => /\.(mp4|mov)$/i.test(f.name) && f.folder === "video");
    const thumbs = files.filter(f => /\.(jpg|jpeg|png)$/i.test(f.name) && f.folder === "thumbnails");
    if (!videos.length) {
      view.append(h("div", { class: "card" }, empty("🎬", "Render a video first (Export & Render → Render MP4), then come back to post it.")));
      return;
    }
    const conn = st.platforms;
    const tlSel = h("select", { class: "select", id: "po-tl" }, h("option", { value: "" }, "—"),
      ...timelines.map(t => h("option", { value: t.id }, t.name)));
    const titleIn = h("input", { class: "input", id: "po-title", placeholder: "Title (YouTube) / first line" });
    const capIn = h("textarea", { class: "textarea", id: "po-caption", placeholder: "Description / caption with #hashtags" });
    const thumbSel = h("select", { class: "select", id: "po-thumb" }, h("option", { value: "" }, "No custom thumbnail"),
      ...thumbs.map(f => h("option", { value: f.path }, f.name)));
    const rows = DEST_ORDER.map(dest => {
      const d = st.destinations[dest];
      const platform = d.connect;
      const accounts = (conn[platform].accounts || []).filter(a => a.type === ACCOUNT_TYPE[dest]);
      const fileSel = h("select", { class: "select", id: `po-file-${dest}` },
        ...videos.map(f => h("option", { value: f.path }, f.name)));
      const match = videos.find(f => DEST_FILE_MATCH[dest](f.name));
      if (match) fileSel.value = match.path;
      const modeSel = h("select", { class: "select", id: `po-mode-${dest}` },
        ...accounts.map(a => h("option", { value: "api:" + a.id }, `${a.name} (connected)`)),
        h("option", { value: "assisted" }, accounts.length ? "Another / personal account (open upload page)"
          : (dest === "instagram" || dest === "facebook" ? "Personal account (open upload page)" : "Not connected — open upload page")));
      const visSel = h("select", { class: "select", id: `po-vis-${dest}` },
        ...d.visibility.map(v => h("option", { value: v.id }, v.label)));
      const note = h("div", { class: "help" });
      const updateNote = () => {
        const assisted = modeSel.value === "assisted";
        visSel.disabled = assisted;
        note.textContent = assisted ? "Copies your caption, opens the upload page and shows the file — you choose who sees it there."
          : dest === "instagram" ? "Instagram posts follow your account's privacy (professional accounts are public)."
          : (dest.startsWith("youtube") && visSel.value !== "private") ? "Until your Google project passes Google's free API audit, YouTube locks these uploads to Private (you can't switch them to Public). After the audit, uploads can be public."
          : (dest === "tiktok" && visSel.value !== "drafts") ? "Until TikTok audits your app, direct posts must be 'Only me' on a private account. Drafts always work."
          : "";
      };
      modeSel.onchange = updateNote; visSel.onchange = updateNote; updateNote();
      return { dest, el: h("div", { class: "list-row", style: "display:block" },
        h("label", { class: "checkbox", style: "font-weight:600;color:var(--text)" },
          h("input", { type: "checkbox", id: `po-on-${dest}` }), d.label),
        h("div", { class: "grid grid-3 mt-8" },
          h("div", { class: "field" }, h("label", {}, "Video file"), fileSel),
          h("div", { class: "field" }, h("label", {}, "Account"), modeSel),
          h("div", { class: "field" }, h("label", {}, "Who can see it"), visSel)),
        note) };
    });
    const out = h("div", { id: "po-out" });
    view.append(
      h("div", { class: "card" },
        h("div", { class: "card-title" }, "Post your finished videos"),
        h("div", { class: "help mb-16" },
          "VisionAI uploads the rendered file itself — no extra compression. Tip: render with “Best quality for uploading”. ",
          "Connect accounts once in Settings → Posting accounts. Personal Instagram/Facebook accounts can't be posted to by any app, so VisionAI opens the upload page for you."),
        h("div", { class: "grid grid-3" },
          h("div", { class: "field" }, h("label", {}, "Fill text from the publishing kit of"), tlSel),
          h("div", { class: "field" }, h("label", {}, "Thumbnail (YouTube)"), thumbSel)),
        h("div", { class: "field" }, h("label", {}, "Title"), titleIn),
        h("div", { class: "field" }, h("label", {}, "Description / caption"), capIn),
        h("div", { class: "list" }, ...rows.map(r => r.el)),
        h("div", { class: "grid grid-3 mt-8" },
          h("div", { class: "field" }, h("label", {}, "When"),
            h("select", { class: "select", id: "po-when", onchange: (ev) => {
              document.getElementById("po-at").style.display = ev.target.value === "later" ? "block" : "none";
              document.getElementById("po-when-help").style.display = ev.target.value === "later" ? "block" : "none";
            } }, h("option", { value: "now" }, "Post now"), h("option", { value: "later" }, "Schedule for later"))),
          h("div", { class: "field" }, h("label", {}, " "),
            h("input", { class: "input", type: "datetime-local", id: "po-at", style: "display:none" }))),
        h("div", { class: "help", id: "po-when-help", style: "display:none" },
          "YouTube posts set to Public are uploaded now and YouTube makes them public at that time by itself — your computer can be off. ",
          "Everything else waits in VisionAI and goes out at that time if VisionAI is running (keep the black window open). ",
          "If VisionAI is closed then, the post goes out the next time you open it. Personal-account posting (upload page) can't be scheduled."),
        h("button", { class: "btn mt-8", onclick: () => doPost(pid, rows) }, "Post selected"),
      ),
      out,
      h("div", { class: "card" }, h("div", { class: "card-title" }, "Scheduled posts"), h("div", { id: "po-scheduled" })),
      h("div", { class: "card" }, h("div", { class: "card-title" }, "Posting history"),
        h("div", { class: "help mb-8" }, "For YouTube uploads, “Results” reads the views and where viewers stopped watching, and shows what was on screen at that moment."),
        h("div", { id: "po-history" })),
    );
    tlSel.onchange = async () => {
      if (!tlSel.value) return;
      try {
        const k = await API.publishKit(pid, tlSel.value);
        titleIn.value = k.titles[0] || ""; capIn.value = `${k.description}\n\n${(k.hashtags || []).join(" ")}`.trim();
        toast("Text filled in — edit it as you like", "success");
      } catch (e) { toast(e.message, "error"); }
    };
    loadPostHistory(pid);
    loadScheduled(pid);
  }

  async function loadScheduled(pid) {
    const el = document.getElementById("po-scheduled");
    if (!el) return;
    try {
      const list = await API.publishScheduled(pid);
      el.innerHTML = "";
      if (!list.length) { el.append(h("div", { class: "muted" }, "Nothing scheduled.")); return; }
      el.append(h("div", { class: "list" }, ...list.map(s => h("div", { class: "list-row" },
        h("div", {}, h("div", { class: "primary" }, `${s.destination} · ${s.title || s.file}`),
          h("div", { class: "secondary" }, `Goes out ${new Date(s.run_after).toLocaleString()} (${s.visibility}) — VisionAI must be running then`)),
        h("button", { class: "btn btn-sm btn-ghost", onclick: async () => {
          if (!confirm("Cancel this scheduled post?")) return;
          try { await API.cancelJob(pid, s.job_id); toast("Scheduled post cancelled", "success"); loadScheduled(pid); }
          catch (e) { toast(e.message, "error"); }
        } }, "Cancel")))));
    } catch (e) { el.textContent = e.message; }
  }

  function retentionChart(r) {
    const W = 560, H = 160, pad = 28;
    const pts = r.curve || [];
    if (!pts.length) return h("div", { class: "help" }, r.note || "No retention data yet.");
    const max = Math.max(1, ...pts.map(p => p.watch));
    const xy = pts.map(p => [pad + p.ratio * (W - pad - 8), H - pad - (p.watch / max) * (H - pad - 8)]);
    const ns = "http://www.w3.org/2000/svg";
    const svg = document.createElementNS(ns, "svg");
    svg.setAttribute("viewBox", `0 0 ${W} ${H}`); svg.setAttribute("style", "width:100%;max-width:640px");
    const mk = (tag, attrs) => { const e = document.createElementNS(ns, tag); Object.entries(attrs).forEach(([k, v]) => e.setAttribute(k, v)); svg.append(e); return e; };
    mk("line", { x1: pad, y1: H - pad, x2: W - 8, y2: H - pad, stroke: "#555" });
    mk("line", { x1: pad, y1: 8, x2: pad, y2: H - pad, stroke: "#555" });
    mk("polyline", { points: xy.map(p => p.join(",")).join(" "), fill: "none", stroke: "#4f9cf9", "stroke-width": 2 });
    const lbl = (x, y, t, anchor = "middle") => { const e = mk("text", { x, y, fill: "#9aa3b2", "font-size": 10, "text-anchor": anchor }); e.textContent = t; };
    lbl(pad - 4, 12, `${Math.round(max * 100)}%`, "end"); lbl(pad - 4, H - pad, "0%", "end");
    lbl(pad, H - 10, "0:00"); lbl(W - 12, H - 10, fmtTime(r.duration || 0));
    (r.biggest_drops || []).forEach(d => {
      const x = pad + (r.duration ? d.time / r.duration : 0) * (W - pad - 8);
      mk("line", { x1: x, y1: 8, x2: x, y2: H - pad, stroke: "#ef4444", "stroke-dasharray": "3 3" });
    });
    return svg;
  }

  async function showResults(pid, p, box) {
    box.innerHTML = ""; box.append(h("div", { class: "help" }, "Reading results from YouTube…"));
    try {
      const r = await API.publishResults(pid, p.id);
      box.innerHTML = "";
      const stat = (label, v, unit = "") => h("div", {}, h("div", { class: "stat-label" }, label),
        h("div", { style: "font-weight:600" }, v == null ? "—" : `${v}${unit}`));
      box.append(
        h("div", { class: "grid grid-4 mb-8" },
          stat("Views", r.views), stat("Average watched", r.average_view_percent, "%"),
          stat("Still watching after 3 s", r.kept_after_3s, "%"), stat("After 30 s", r.kept_after_30s, "%")),
        retentionChart(r),
        ...(r.biggest_drops || []).map(d => h("div", { class: "help mt-8" },
          `▼ ${d.lost}% left around ${fmtTime(d.time)}`,
          d.on_screen && d.on_screen.section ? ` (${d.on_screen.section})` : "",
          d.on_screen && d.on_screen.main ? ` — on screen: ${d.on_screen.broll ? d.on_screen.broll + " (B-roll) over " : ""}${d.on_screen.main}` : "",
          d.on_screen && d.on_screen.saying ? ` — saying: “${d.on_screen.saying}”` : "")),
        r.matched_edit ? null : h("div", { class: "help mt-8" }, "This file wasn't matched to an edit (rendered before VisionAI kept that link), so drops can't show what was on screen."),
        r.note ? h("div", { class: "help mt-8" }, r.note) : null);
    } catch (e) { box.innerHTML = ""; box.append(h("div", { class: "help", style: "color:var(--red)" }, e.message)); }
  }

  async function doPost(pid, rows) {
    const title = document.getElementById("po-title").value.trim();
    const caption = document.getElementById("po-caption").value.trim();
    const thumb = document.getElementById("po-thumb").value;
    const tags = (caption.match(/#[\p{L}\p{N}_]+/gu) || []).map(t => t.slice(1));
    const chosen = rows.filter(r => document.getElementById(`po-on-${r.dest}`).checked);
    if (!chosen.length) return toast("Tick at least one platform", "error");
    const modeOf = (r) => document.getElementById(`po-mode-${r.dest}`).value;
    const visOf = (r) => document.getElementById(`po-vis-${r.dest}`).value;
    let scheduleAt = "";
    if (document.getElementById("po-when").value === "later") {
      const v = document.getElementById("po-at").value;
      if (!v) return toast("Choose the date and time to post", "error");
      const when = new Date(v);
      if (isNaN(when) || when < new Date(Date.now() + 2 * 60000)) return toast("Choose a time at least a few minutes from now", "error");
      scheduleAt = when.toISOString();
      if (chosen.some(r => modeOf(r) === "assisted")) {
        toast("Personal-account posting opens the upload page, so it can't be scheduled — those rows are skipped.", "");
      }
    }
    const goingPublic = chosen.filter(r => modeOf(r) !== "assisted" && visOf(r) === "public").map(r => r.dest);
    if (goingPublic.length && !confirm(`This will post PUBLICLY to: ${goingPublic.join(", ")}${scheduleAt ? ` on ${new Date(scheduleAt).toLocaleString()}` : ""}.\n\nContinue?`)) return;
    // Everything that needs the click itself happens first, before any waiting:
    const assistedRows = scheduleAt ? [] : chosen.filter(r => modeOf(r) === "assisted");
    const fullCaption = [title, caption].filter(Boolean).join("\n\n");
    let copied = false;
    if (assistedRows.length) {
      try { await navigator.clipboard.writeText(fullCaption); copied = true; } catch (e) { copied = false; }
    }
    const tabs = assistedRows.map(() => window.open("about:blank", "_blank"));
    let queued = 0;
    for (const [i, r] of assistedRows.entries()) {
      const win = tabs[i];
      try {
        const a = await API.publishAssisted(pid, { destination: r.dest, export_path: document.getElementById(`po-file-${r.dest}`).value, caption: fullCaption });
        if (win) win.location = a.upload_url;
        toast(`${r.dest}: ${copied ? "caption copied" : "copy the caption from the box (clipboard was blocked)"}; `
          + (win ? "upload page opened" : `pop-up blocked — open ${a.upload_url}`)
          + (a.revealed ? "; the file is shown in File Explorer. " : ". ") + a.how, win && copied ? "success" : "");
      } catch (e) { if (win) win.close(); toast(e.message, "error"); }
    }
    for (const r of chosen) {
      const mode = modeOf(r);
      const file = document.getElementById(`po-file-${r.dest}`).value;
      if (mode === "assisted") continue;
      try {
        await API.publishPost(pid, { destination: r.dest, export_path: file, title, caption, tags,
          visibility: document.getElementById(`po-vis-${r.dest}`).value,
          account_id: mode.replace(/^api:/, ""), thumbnail_export_path: r.dest.startsWith("youtube") ? thumb : "",
          schedule_at: scheduleAt });
        queued++;
      } catch (e) { toast(`${r.dest}: ${e.message}`, "error"); }
    }
    if (queued) {
      toast(scheduleAt ? `Scheduled ${queued} post(s) for ${new Date(scheduleAt).toLocaleString()}` : `Uploading to ${queued} platform(s) in the background…`, "success");
      watchPosts(pid);
    }
    loadPostHistory(pid);
    loadScheduled(pid);
  }

  function watchPosts(pid) {
    const tick = async () => {
      if (!document.getElementById("po-history")) return stopPolling();
      try {
        const jobs = await API.listJobs(pid);
        const nowIso = new Date().toISOString();
        const active = jobs.filter(j => j.job_type === "publish" && (j.status === "running" ||
          (j.status === "pending" && (!j.run_after || j.run_after <= nowIso))));
        const out = document.getElementById("po-out");
        if (out) out.textContent = active.length ? `Uploading… ${active.length} post(s) in progress (big files take a while).` : "";
        loadPostHistory(pid);
        if (!active.length) stopPolling();
      } catch (e) { stopPolling(); }
    };
    startPolling(tick); tick();
  }

  async function loadPostHistory(pid) {
    const el = document.getElementById("po-history");
    if (!el) return;
    try {
      const hist = await API.publishHistory(pid);
      el.innerHTML = "";
      if (!hist.length) { el.append(h("div", { class: "muted" }, "Nothing posted yet.")); return; }
      el.append(h("div", { class: "list" }, ...hist.map(p => h("div", { class: "list-row" },
        h("div", {},
          h("div", { class: "primary" }, `${p.destination} · ${p.file_path.split(/[\\/]/).pop()}`),
          h("div", { class: "secondary" }, `${new Date(p.created_at).toLocaleString()} · ${p.message || ""}`)),
        h("div", { class: "btn-row" },
          badge(p.status.replace(/_/g, " "), p.status === "failed" ? "red" : p.status === "published" ? "green" : "amber"),
          p.remote_id && /^youtube/.test(p.destination) ? h("button", { class: "btn btn-sm btn-secondary", onclick: (ev) => {
            const row = ev.target.closest(".list-row");
            let box = row.nextElementSibling;
            if (!box || !box.classList.contains("results-box")) { box = h("div", { class: "results-box card" }); row.after(box); }
            showResults(pid, p, box);
          } }, "Results") : null,
          p.url ? h("a", { class: "btn btn-sm btn-secondary", href: p.url, target: "_blank", rel: "noopener" }, "Open") : null)))));
    } catch (e) { el.textContent = e.message; }
  }

  // ---- STORY & VIRALITY ----
  function renderStory() {
    if (!requireProject()) return;
    const pid = state.project.id;
    const out = h("div", { id: "story-report" });
    view.append(
      h("div", { class: "card" },
        h("div", { class: "card-title" }, "Test your idea before you film or edit"),
        h("div", { class: "field" }, h("label", {}, "Brief (what is the video about?)"),
          h("input", { class: "input", id: "st-brief", placeholder: "Why home coffee tastes bitter" })),
        h("div", { class: "field" }, h("label", {}, "Your story / script"),
          h("textarea", { class: "textarea", id: "st-story", style: "min-height:160px",
            placeholder: "Nobody tells you why your coffee tastes bitter. I wasted 3 years learning this…" })),
        h("div", { class: "grid grid-3" },
          h("div", { class: "field" }, h("label", {}, "Platform"), platformSelect("st-platform", "tiktok"))),
        h("div", { class: "btn-row" },
          h("button", { class: "btn", onclick: async () => {
            const body = { brief: document.getElementById("st-brief").value.trim(),
              story: document.getElementById("st-story").value.trim(),
              platform: document.getElementById("st-platform").value };
            if (!body.brief && !body.story) return toast("Write your story first", "error");
            out.innerHTML = ""; out.append(h("div", { class: "muted" }, "Analyzing…"));
            try { const r = await API.analyzeStory(pid, body); out.innerHTML = ""; out.append(reportCard(r, "Virality estimate")); }
            catch (e) { out.innerHTML = ""; toast(e.message, "error"); }
          } }, "Score my story"),
          h("button", { class: "btn btn-secondary", onclick: () => {
            state._storyDraft = { brief: document.getElementById("st-brief").value.trim(),
              story: document.getElementById("st-story").value.trim(),
              platform: document.getElementById("st-platform").value };
            navigate("planner");
          } }, "Plan an edit from this story →"),
        ),
        h("div", { class: "help mt-8" },
          "Scores hook, curiosity, emotion, clarity, details, payoff and length for the platform. ",
          "With a free Gemini or Groq key (Settings), an AI review adds better hooks, titles and hashtags. ",
          "It is an estimate, not a guarantee."),
      ),
      out,
    );
  }

  // ---- THUMBNAILS ----
  function renderThumbnails() {
    if (!requireProject()) return;
    const pid = state.project.id;
    const out = h("div", { id: "thumb-out" });
    view.append(
      h("div", { class: "card" },
        h("div", { class: "card-title" }, "Make thumbnails from your footage"),
        h("div", { class: "field" }, h("label", {}, "Video title"),
          h("input", { class: "input", id: "th-title", placeholder: "I tried space coffee for 30 days" })),
        h("div", { class: "grid grid-3" },
          h("div", { class: "field" }, h("label", {}, "Thumbnail text (optional, 2-4 words)"),
            h("input", { class: "input", id: "th-text", placeholder: "auto from title" })),
          h("div", { class: "field" }, h("label", {}, "Platform"), platformSelect("th-platform", "youtube")),
          h("div", { class: "field" }, h("label", {}, "How many"),
            h("input", { class: "input", id: "th-count", type: "number", value: "3", min: "1", max: "6" })),
        ),
        h("div", { class: "field" }, h("label", {}, "Inspiration thumbnail (optional — its layout and colours are copied)"),
          h("input", { class: "input", id: "th-inspo", type: "file", accept: "image/*" })),
        h("button", { class: "btn", onclick: async () => {
          const fd = new FormData();
          fd.append("title", document.getElementById("th-title").value.trim());
          fd.append("text", document.getElementById("th-text").value.trim());
          fd.append("platform", document.getElementById("th-platform").value);
          fd.append("count", document.getElementById("th-count").value || "3");
          const f = document.getElementById("th-inspo").files[0];
          if (f) fd.append("inspo", f);
          out.innerHTML = ""; out.append(h("div", { class: "muted" }, "Picking your best frames…"));
          try {
            const r = await API.makeThumbnails(pid, fd);
            out.innerHTML = "";
            const vertical = r.size && r.size[1] > r.size[0];
            out.append(h("div", { class: "card" },
              h("div", { class: "card-title" }, `Thumbnails — “${r.text}”`),
              h("div", { class: "help mb-16" }, `Frames chosen for: ${r.why}. Style: ${r.style.source}` +
                (r.style.why_it_works ? ` — ${r.style.why_it_works}` : "")),
              h("div", { class: "thumb-grid" + (vertical ? " vertical" : "") }, ...r.thumbnails.map(t =>
                h("div", {},
                  h("img", { src: API.downloadUrl(pid, t.export_path) + `&t=${Date.now()}`, alt: t.name }),
                  h("div", { class: "help mt-8" }, `${t.source} at ${fmtTime(t.time)} · `,
                    h("a", { href: API.downloadUrl(pid, t.export_path), attrs: { download: t.name } }, "download")))))));
          } catch (e) { out.innerHTML = ""; toast(e.message, "error"); }
        } }, "Make thumbnails"),
        h("div", { class: "help mt-8" }, "Uses only real frames from your videos: sharp, well-lit, faces first. ",
          "With a Gemini key, AI picks the most clickable frames and reads your inspiration's style."),
      ),
      out,
    );
  }

  // ---- SETTINGS ----
  async function renderSettings() {
    let appCfg = {};
    try { appCfg = await API.appSettings(); } catch (e) {}
    let keys = {}, providers = {};
    try { keys = await API.keyStatus(); } catch (e) {}
    try { providers = await API.providers(); } catch (e) {}

    const keyRow = (name, label, link, help) => {
      const input = h("input", { class: "input", type: "password", id: `key-${name}`,
        placeholder: keys[name] && keys[name].set ? "saved ✓ (paste a new key to replace)" : "paste your key here" });
      return h("div", {},
        h("div", { class: "key-row" },
          h("div", { style: "font-weight:600" }, label),
          input,
          h("button", { class: "btn btn-sm", onclick: async () => {
            try { await API.setKey(name, input.value.trim()); input.value = "";
              toast(`${label} key saved on this computer`, "success"); render();
            } catch (e) { toast(e.message, "error"); }
          } }, "Save"),
          h("button", { class: "btn btn-sm btn-secondary", onclick: async () => {
            const r = await API.testKey(name); toast(r.message, r.ok ? "success" : "error");
          } }, "Test"),
        ),
        h("div", { class: "help mb-16" }, help, " Get a free key: ",
          h("a", { href: link, target: "_blank", rel: "noopener" }, link.replace("https://", ""))),
      );
    };
    const postingCard = await postingAccountsCard();
    view.append(h("div", { class: "card" },
      h("div", { class: "card-title" }, "Free AI services (optional)"),
      h("div", { class: "help mb-16" },
        "Without keys everything still works offline on this computer. Keys make it smarter and faster. ",
        "Keys are stored only on this computer (data/secrets.json) and never shown again."),
      keyRow("gemini", "Google Gemini", "https://aistudio.google.com/apikey",
        "Describes your B-roll, reviews stories, writes titles, reads inspiration thumbnails. Frames you analyze are sent to Google."),
      keyRow("groq", "Groq", "https://console.groq.com/keys",
        "Fast, accurate speech-to-text (Whisper large-v3) and a backup AI assistant. Audio is sent to Groq."),
      h("div", { class: "card-title mt-8" }, "What each feature uses right now"),
      ...Object.entries(providers).map(([k, v]) => h("div", { class: "stage-row" },
        h("span", { class: "stage-name" }, k.replace("_", " ")),
        h("span", {}, v.available ? badge(v.engine, "green") : badge(`${v.engine} (off)`, "gray")))),
    ));
    view.append(postingCard);

    view.append(
      h("div", { class: "card" },
        h("div", { class: "card-title" }, "Application configuration"),
        h("div", { class: "muted mb-16" },
          "These reflect the loaded config/default.yaml. AI providers default to local/offline; no cloud key is required."),
        h("div", { class: "grid grid-2" },
          cfgRow("App", appCfg.app),
          cfgRow("Indexing", appCfg.indexing),
          cfgRow("Pipeline", appCfg.pipeline),
          cfgRow("Proxy", appCfg.proxy),
        ),
      ),
    );

    if (state.project) {
      let settings = {};
      try { settings = await API.projectSettings(state.project.id); } catch (e) {}
      const card = h("div", { class: "card" },
        h("div", { class: "card-title" }, `Project settings — ${state.project.name}`),
      );
      const entries = Object.entries(settings);
      if (entries.length) {
        const list = h("div", { class: "list" });
        for (const [k, v] of entries) {
          list.append(h("div", { class: "list-row" },
            h("div", { class: "primary" }, k),
            h("div", { class: "secondary" }, String(v)),
          ));
        }
        card.append(list);
      } else {
        card.append(h("div", { class: "muted" }, "No project-specific settings set."));
      }
      view.append(card);
    }
  }

  async function postingAccountsCard() {
    let st;
    try { st = await API.publishStatus(); } catch (e) { return h("div", {}); }
    const P = [
      ["youtube", "YouTube (long videos + Shorts)", [["youtube_client_id", "Client ID"], ["youtube_client_secret", "Client secret"]], "console.cloud.google.com"],
      ["meta", "Instagram + Facebook (one Meta app)", [["meta_app_id", "App ID"], ["meta_app_secret", "App secret"], ["meta_config_id", "Configuration ID (only for Facebook Login for Business)"]], "developers.facebook.com"],
      ["tiktok", "TikTok", [["tiktok_client_key", "Client key"], ["tiktok_client_secret", "Client secret"]], "developers.tiktok.com"],
    ];
    const card = h("div", { class: "card" },
      h("div", { class: "card-title" }, "Posting accounts"),
      h("div", { class: "help mb-16" },
        "One-time setup per platform (free): create a developer app, paste its keys here, add the address below to the app, then click Connect. ",
        h("a", { href: "https://github.com/BetelAddisu/VisionAI/blob/main/docs/POSTING_SETUP.md", target: "_blank", rel: "noopener" }, "Step-by-step guide"),
        st.port_ok ? "" : " ⚠ Posting sign-in needs VisionAI on port 12000 — close other copies and restart it."));
    for (const [id, label, keys, site] of P) {
      const s = st.platforms[id];
      const inputs = keys.map(([k, l]) => h("input", { class: "input", type: "password", id: `pk-${k}`, placeholder: `${l}${s.app_keys ? " (saved ✓)" : ""}` }));
      card.append(h("div", { class: "list-row", style: "display:block" },
        h("div", { class: "flex justify-between items-center" },
          h("div", { style: "font-weight:600" }, label),
          s.connected ? badge(`connected${s.name ? ": " + s.name : ""}`, "green") : badge("not connected", "gray")),
        s.accounts && s.accounts.length ? h("div", { class: "help" }, "Can post to: " + s.accounts.map(a => a.name).join(", ")) : null,
        h("div", { class: "grid grid-2 mt-8" }, ...inputs),
        h("div", { class: "help" }, `Address to add to your ${site} app: `, h("code", {}, s.redirect_uri)),
        h("div", { class: "btn-row mt-8" },
          h("button", { class: "btn btn-sm btn-secondary", onclick: async () => {
            try { for (const [k] of keys) { const v = document.getElementById(`pk-${k}`).value.trim(); if (v) await API.setKey(k, v); }
              toast("App keys saved on this computer", "success"); render(); } catch (e) { toast(e.message, "error"); }
          } }, "Save keys"),
          h("button", { class: "btn btn-sm", onclick: () => {
            if (!s.app_keys) return toast("Save the app keys first", "error");
            window.open(`/api/publish/connect/${id}`, "_blank");
            toast("Sign in in the new tab, then come back and refresh this page", "");
          } }, s.connected ? "Reconnect" : "Connect"),
          s.connected ? h("button", { class: "btn btn-sm btn-ghost", onclick: async () => {
            await API.publishDisconnect(id); toast("Disconnected", "success"); render(); } }, "Disconnect") : null,
          h("button", { class: "btn btn-sm btn-ghost", onclick: () => { navigator.clipboard?.writeText(s.redirect_uri); toast("Address copied", "success"); } }, "Copy address"))));
    }
    return card;
  }

  const cfgRow = (title, obj) => {
    if (!obj) return h("div", {});
    const items = Object.entries(obj).map(([k, v]) =>
      h("div", { class: "stage-row" },
        h("span", { class: "stage-name" }, k),
        h("span", { class: "dim" }, typeof v === "object" ? JSON.stringify(v) : String(v)),
      ));
    return h("div", {},
      h("div", { class: "card-title", style: "font-size:12px;text-transform:uppercase;color:var(--text-muted)" }, title),
      ...items);
  };

  // ---- polling ----
  function startPolling(cb) {
    stopPolling();
    state.pollTimer = setInterval(cb, 4000);
  }
  function stopPolling() {
    if (state.pollTimer) { clearInterval(state.pollTimer); state.pollTimer = null; }
  }

  // ---- init ----
  (async () => {
    try {
      const h = await API.health();
      statusBar.textContent = `● online · v${h.version}`;
    } catch (e) {
      statusBar.textContent = "● offline";
    }
    await refreshProjects();
    navigate("dashboard");
  })();
})();

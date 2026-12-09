/* API client for the VisionAI backend. All calls go to /api. */
const API = (() => {
  const base = "/api";

  async function req(path, options = {}) {
    const opts = {
      headers: { "Content-Type": "application/json" },
      ...options,
    };
    if (opts.body && typeof opts.body !== "string") {
      opts.body = JSON.stringify(opts.body);
    }
    const res = await fetch(base + path, opts);
    if (!res.ok) {
      let detail = res.statusText;
      try { const j = await res.json(); detail = j.detail || detail; } catch (e) {}
      throw new Error(detail);
    }
    if (res.status === 204) return null;
    return res.json();
  }

  return {
    // Health
    health: () => fetch("/health").then(r => r.json()),

    // Projects
    listProjects: () => req("/projects"),
    getProject: (id) => req(`/projects/${id}`),
    createProject: (name, folder_path) =>
      req("/projects", { method: "POST", body: { name, folder_path } }),
    deleteProject: (id) => req(`/projects/${id}`, { method: "DELETE" }),
    indexProject: (id, run_async = true) =>
      req(`/projects/${id}/index?run_async=${run_async}`, { method: "POST" }),

    // Videos
    listVideos: (pid) => req(`/projects/${pid}/videos`),
    getVideo: (pid, vid) => req(`/projects/${pid}/videos/${vid}`),
    analyzeVideo: (pid, vid, force = false) =>
      req(`/projects/${pid}/videos/${vid}/analyze?force=${force}`, { method: "POST" }),
    getTranscript: (pid, vid) => req(`/projects/${pid}/videos/${vid}/transcript`),
    getScenes: (pid, vid) => req(`/projects/${pid}/videos/${vid}/scenes`),
    thumbnailUrl: (pid, vid) => `/api/projects/${pid}/videos/${vid}/thumbnail`,

    // Jobs
    listJobs: (pid, status) =>
      req(`/projects/${pid}/jobs${status ? `?status=${status}` : ""}`),
    getJob: (pid, jid) => req(`/projects/${pid}/jobs/${jid}`),
    runJobs: (pid) => req(`/projects/${pid}/jobs/run`, { method: "POST" }),
    cancelJob: (pid, jid) => req(`/projects/${pid}/jobs/${jid}/cancel`, { method: "POST" }),

    // Search
    search: (pid, query, filters = {}, limit = 20) =>
      req(`/projects/${pid}/search`, { method: "POST", body: { query, limit, ...filters } }),

    // Planner
    createPlan: (pid, body) => req(`/projects/${pid}/plan`, { method: "POST", body }),
    listPlans: (pid) => req(`/projects/${pid}/plans`),
    getPlan: (pid, sid) => req(`/projects/${pid}/plans/${sid}`),

    // Timeline
    buildTimeline: (pid, session_id, name) =>
      req(`/projects/${pid}/timelines`, { method: "POST", body: { session_id, name } }),
    listTimelines: (pid) => req(`/projects/${pid}/timelines`),
    getTimeline: (pid, tid) => req(`/projects/${pid}/timelines/${tid}`),
    exportTimeline: (pid, tid, version = 1) =>
      req(`/projects/${pid}/timelines/${tid}/export?version=${version}`, { method: "POST" }),
    exportSrt: (pid, tid) =>
      req(`/projects/${pid}/timelines/${tid}/export-srt`, { method: "POST" }),

    // Settings
    appSettings: () => req("/settings/app"),
    keyStatus: () => req("/settings/keys"),
    setKey: (name, value) => req("/settings/keys", { method: "PUT", body: { name, value } }),
    testKey: (name) => req(`/settings/keys/${name}/test`, { method: "POST" }),
    providers: () => req("/settings/providers"),
    platforms: () => req("/platforms"),

    // Visual understanding
    getVisual: (pid, vid) => req(`/projects/${pid}/videos/${vid}/visual`),
    keyframeUrl: (pid, sid) => `/api/projects/${pid}/visual/${sid}/keyframe`,

    // Render / CapCut / exports
    renderTimeline: (pid, tid, platform, burn_subtitles, music, grade, quality, caption_style) =>
      req(`/projects/${pid}/timelines/${tid}/render`, { method: "POST", body: { platform, burn_subtitles, music: music || null, grade: grade || null, quality: quality || "standard", caption_style: caption_style || null } }),

    // Editor / clean-up / preview (PRD 08)
    saveEdit: (pid, tid, main, overlays) =>
      req(`/projects/${pid}/timelines/${tid}/edit`, { method: "PUT", body: { main, overlays } }),
    resetTimeline: (pid, tid) => req(`/projects/${pid}/timelines/${tid}/reset`, { method: "POST" }),
    cleanupFind: (pid, tid, opts) =>
      req(`/projects/${pid}/timelines/${tid}/cleanup`, { method: "POST", body: opts || {} }),
    cleanupApply: (pid, tid, opts, cut_ids) =>
      req(`/projects/${pid}/timelines/${tid}/cleanup/apply`, { method: "POST", body: { ...(opts || {}), cut_ids } }),
    previewRender: (pid, tid, body) =>
      req(`/projects/${pid}/timelines/${tid}/preview`, { method: "POST", body: body || {} }),
    previewFileUrl: (pid, tid) => `/api/projects/${pid}/timelines/${tid}/preview-file?t=${Date.now()}`,
    mediaUrl: (pid, vid) => `/api/projects/${pid}/videos/${vid}/media`,
    captionStyles: () => req("/caption-styles"),
    retryVideo: (pid, vid, force = false) =>
      req(`/projects/${pid}/videos/${vid}/retry?force=${force}`, { method: "POST" }),
    capcutPack: (pid, tid) => req(`/projects/${pid}/timelines/${tid}/capcut`, { method: "POST" }),
    listExports: (pid) => req(`/projects/${pid}/exports`),
    downloadUrl: (pid, path) => `/api/projects/${pid}/exports/download?path=${encodeURIComponent(path)}`,

    // Inspiration / styles / shorts / publishing / music
    listStyles: (pid) => req(`/projects/${pid}/styles`),
    deleteStyle: (pid, id) => req(`/projects/${pid}/styles/${id}`, { method: "DELETE" }),
    addInspiration: async (pid, formData) => {
      const res = await fetch(`/api/projects/${pid}/inspiration`, { method: "POST", body: formData });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(data.detail || `HTTP ${res.status}`);
      return data;
    },
    makeShorts: (pid, body) => req(`/projects/${pid}/shorts`, { method: "POST", body }),
    publishKit: (pid, tid) => req(`/projects/${pid}/timelines/${tid}/publish-kit`, { method: "POST" }),
    listMusic: (pid) => req(`/projects/${pid}/music`),
    uploadMusic: async (pid, file) => {
      const fd = new FormData(); fd.append("music", file);
      const res = await fetch(`/api/projects/${pid}/music`, { method: "POST", body: fd });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(data.detail || `HTTP ${res.status}`);
      return data;
    },

    // Posting
    publishStatus: () => req("/publish/status"),
    publishDisconnect: (platform) => req(`/publish/disconnect/${platform}`, { method: "POST" }),
    publishPost: (pid, body) => req(`/projects/${pid}/publish`, { method: "POST", body }),
    publishAssisted: (pid, body) => req(`/projects/${pid}/publish/assisted`, { method: "POST", body }),
    publishHistory: (pid) => req(`/projects/${pid}/publish/history`),
    publishScheduled: (pid) => req(`/projects/${pid}/publish/scheduled`),
    publishResults: (pid, publishId) => req(`/projects/${pid}/publish/${publishId}/results`, { method: "POST" }),

    // Colour grading
    looks: () => req("/color/looks"),
    listLuts: (pid) => req(`/projects/${pid}/luts`),
    uploadLut: async (pid, file) => {
      const fd = new FormData(); fd.append("lut", file);
      const res = await fetch(`/api/projects/${pid}/luts`, { method: "POST", body: fd });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(data.detail || `HTTP ${res.status}`);
      return data;
    },
    getGrade: (pid, tid) => req(`/projects/${pid}/timelines/${tid}/grade`),
    setGrade: (pid, tid, grade) => req(`/projects/${pid}/timelines/${tid}/grade`, { method: "PUT", body: { grade } }),
    recommendGrade: (pid, tid) => req(`/projects/${pid}/timelines/${tid}/color/recommend`, { method: "POST" }),
    previewGrade: async (pid, tid, grade) => {
      const res = await fetch(`/api/projects/${pid}/timelines/${tid}/color/preview`, {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ grade }) });
      if (!res.ok) { const d = await res.json().catch(() => ({})); throw new Error(d.detail || `HTTP ${res.status}`); }
      return URL.createObjectURL(await res.blob());
    },
    exportLut: (pid, tid, grade) => req(`/projects/${pid}/timelines/${tid}/color/lut`, { method: "POST", body: { grade } }),

    // Creative
    analyzeStory: (pid, body) => req(`/projects/${pid}/story/analyze`, { method: "POST", body }),
    analyzeEdit: (pid, tid) => req(`/projects/${pid}/timelines/${tid}/analyze`, { method: "POST" }),
    makeThumbnails: async (pid, formData) => {
      const res = await fetch(`/api/projects/${pid}/thumbnails`, { method: "POST", body: formData });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(data.detail || `HTTP ${res.status}`);
      return data;
    },
    projectSettings: (pid) => req(`/projects/${pid}/settings`),
    setSetting: (pid, key, value) =>
      req(`/projects/${pid}/settings`, { method: "PUT", body: { key, value } }),
  };
})();

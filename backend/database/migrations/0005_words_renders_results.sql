-- PRD 08: word timings, scheduled jobs, render -> edit link, posted-video results.
ALTER TABLE transcript_segments ADD COLUMN words TEXT DEFAULT '';
ALTER TABLE jobs ADD COLUMN run_after TEXT;

CREATE TABLE IF NOT EXISTS renders (
    id TEXT PRIMARY KEY,
    path TEXT NOT NULL,              -- relative to the project's exports folder
    timeline_id TEXT NOT NULL,
    platform TEXT DEFAULT '',
    timeline_json TEXT NOT NULL,     -- snapshot of the edit as rendered
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_renders_path ON renders(path);

CREATE TABLE IF NOT EXISTS video_results (
    id TEXT PRIMARY KEY,
    publish_id TEXT NOT NULL,        -- publish_history.id
    destination TEXT NOT NULL,
    remote_id TEXT NOT NULL,
    fetched_at TEXT NOT NULL,
    data_json TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_results_publish ON video_results(publish_id);

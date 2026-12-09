-- Every post VisionAI made (or prepared), with where it went and the result.
CREATE TABLE IF NOT EXISTS publish_history (
    id TEXT PRIMARY KEY,
    destination TEXT NOT NULL,
    file_path TEXT NOT NULL,
    account TEXT DEFAULT '',
    visibility TEXT DEFAULT '',
    status TEXT NOT NULL,
    url TEXT DEFAULT '',
    remote_id TEXT DEFAULT '',
    message TEXT DEFAULT '',
    job_id TEXT DEFAULT '',
    created_at TEXT NOT NULL
);

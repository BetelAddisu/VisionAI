-- Visual understanding: footage without speech becomes searchable.
-- A visual segment is a short window (<= ~8 s) inside a detected scene with
-- one keyframe. Descriptions come from Gemini or offline CLIP tags; CLIP
-- image vectors are stored in embeddings with source_type = 'visual'.
CREATE TABLE IF NOT EXISTS visual_segments (
    id TEXT PRIMARY KEY,
    video_id TEXT NOT NULL REFERENCES videos(id) ON DELETE CASCADE,
    scene_number INTEGER DEFAULT 0,
    start_time REAL NOT NULL,
    end_time REAL NOT NULL,
    keyframe_path TEXT,
    description TEXT DEFAULT '',
    tags TEXT DEFAULT '',
    setting TEXT DEFAULT '',
    shot_type TEXT DEFAULT '',
    lighting TEXT DEFAULT '',
    mood TEXT DEFAULT '',
    people INTEGER DEFAULT 0,
    broll_score REAL DEFAULT 0.5,
    sharpness REAL DEFAULT 0,
    provider TEXT DEFAULT '',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_visual_segments_video ON visual_segments(video_id);

CREATE VIRTUAL TABLE IF NOT EXISTS visual_fts USING fts5(
    segment_id UNINDEXED,
    video_id UNINDEXED,
    text,
    tokenize='porter unicode61'
);

-- Cache of cloud vision answers keyed by keyframe content hash, so the same
-- footage is never sent (and never costs free quota) twice.
CREATE TABLE IF NOT EXISTS vision_cache (
    image_hash TEXT NOT NULL,
    provider TEXT NOT NULL,
    result_json TEXT NOT NULL,
    created_at TEXT NOT NULL,
    PRIMARY KEY (image_hash, provider)
);

-- Style templates learned from inspiration videos (presets live in code).
CREATE TABLE IF NOT EXISTS style_templates (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    source TEXT NOT NULL,
    template_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);

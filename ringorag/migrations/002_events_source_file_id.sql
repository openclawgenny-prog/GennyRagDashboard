-- Migration 002: Add source_file_id to events
ALTER TABLE ringorag.events
  ADD COLUMN IF NOT EXISTS source_file_id INTEGER REFERENCES ringorag.source_files(id) ON DELETE SET NULL;
CREATE INDEX IF NOT EXISTS idx_events_source_file ON ringorag.events(source_file_id);

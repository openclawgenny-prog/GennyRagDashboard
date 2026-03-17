-- Migration 003: Add updated_at to tasks
ALTER TABLE ringorag.tasks ADD COLUMN IF NOT EXISTS updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP;

CREATE OR REPLACE FUNCTION ringorag.set_updated_at()
RETURNS TRIGGER AS $$
BEGIN NEW.updated_at = CURRENT_TIMESTAMP; RETURN NEW; END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_tasks_updated_at ON ringorag.tasks;
CREATE TRIGGER trg_tasks_updated_at
  BEFORE UPDATE ON ringorag.tasks
  FOR EACH ROW EXECUTE FUNCTION ringorag.set_updated_at();

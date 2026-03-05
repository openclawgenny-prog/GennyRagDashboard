-- migrate_v2.sql
-- Migration to support many-to-many relationships between projects and groups,
-- add users and user-group assignments, and preserve existing data.
-- Target DB: Postgres

BEGIN;

-- 1. Add rag_users table
CREATE TABLE IF NOT EXISTS rag_users (
  id SERIAL PRIMARY KEY,
  username TEXT UNIQUE NOT NULL,
  password_hash TEXT,
  is_admin BOOLEAN NOT NULL DEFAULT false,
  created TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- 2. Create rag_project_groups join table
CREATE TABLE IF NOT EXISTS rag_project_groups (
  project_id INT NOT NULL,
  group_id INT NOT NULL,
  PRIMARY KEY (project_id, group_id),
  CONSTRAINT rpg_project_fk FOREIGN KEY (project_id) REFERENCES rag_projects(id) ON DELETE CASCADE,
  CONSTRAINT rpg_group_fk FOREIGN KEY (group_id) REFERENCES rag_groups(id) ON DELETE CASCADE
);

-- 3. Migrate existing rag_projects.group_id values into rag_project_groups
-- Only do this if rag_projects currently has a group_id column
DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM information_schema.columns WHERE table_name='rag_projects' AND column_name='group_id') THEN
    -- Insert distinct mappings, avoid duplicates
    INSERT INTO rag_project_groups(project_id, group_id)
    SELECT id AS project_id, group_id
    FROM rag_projects
    WHERE group_id IS NOT NULL
    ON CONFLICT DO NOTHING;
  END IF;
END$$;

-- 4. Remove group_id column from rag_projects (if present)
DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM information_schema.columns WHERE table_name='rag_projects' AND column_name='group_id') THEN
    ALTER TABLE rag_projects DROP COLUMN group_id;
  END IF;
END$$;

-- 5. Create rag_user_groups join table
CREATE TABLE IF NOT EXISTS rag_user_groups (
  user_id INT NOT NULL,
  group_id INT NOT NULL,
  PRIMARY KEY (user_id, group_id),
  CONSTRAINT rug_user_fk FOREIGN KEY (user_id) REFERENCES rag_users(id) ON DELETE CASCADE,
  CONSTRAINT rug_group_fk FOREIGN KEY (group_id) REFERENCES rag_groups(id) ON DELETE CASCADE
);

-- 6. Insert default admin user with placeholder password_hash
-- NOTE: Replace the placeholder password hash at application startup from config.json.
INSERT INTO rag_users (username, password_hash, is_admin)
VALUES ('admin', '<PLACEHOLDER_ADMIN_PASSWORD_HASH>', true)
ON CONFLICT (username) DO NOTHING;

-- 7. Optional: ensure indexes on join tables for faster lookups
CREATE INDEX IF NOT EXISTS idx_rpg_group_id ON rag_project_groups (group_id);
CREATE INDEX IF NOT EXISTS idx_rpg_project_id ON rag_project_groups (project_id);
CREATE INDEX IF NOT EXISTS idx_rug_user_id ON rag_user_groups (user_id);
CREATE INDEX IF NOT EXISTS idx_rug_group_id ON rag_user_groups (group_id);

COMMIT;

-- End of migrate_v2.sql

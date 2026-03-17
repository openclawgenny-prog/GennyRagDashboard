-- Migration 006: Create roles table and migrate FK references
-- Replaces text-based permission_level / relationship columns with FK integer IDs.

-- ─────────────────────────────────────────────────────────────────────────────
-- 1. Create roles lookup table
-- ─────────────────────────────────────────────────────────────────────────────
CREATE TABLE ringorag.roles (
    id          SERIAL PRIMARY KEY,
    name        VARCHAR(50) NOT NULL UNIQUE,
    description TEXT,
    created_at  TIMESTAMP DEFAULT NOW()
);

INSERT INTO ringorag.roles (name, description) VALUES
  ('admin',  'Full access to all projects implicitly; can manage everything'),
  ('member', 'Ingest, tasks, events, query, classify — assigned projects only'),
  ('viewer', 'Read/query only — assigned projects only'),
  ('client', 'Query own project only — assigned projects only');

-- ─────────────────────────────────────────────────────────────────────────────
-- 2. Add FK columns
-- ─────────────────────────────────────────────────────────────────────────────
ALTER TABLE ringorag.stakeholders
    ADD COLUMN permission_role_id INTEGER REFERENCES ringorag.roles(id);

ALTER TABLE ringorag.stakeholder_projects
    ADD COLUMN role_id INTEGER REFERENCES ringorag.roles(id);

-- ─────────────────────────────────────────────────────────────────────────────
-- 3. Populate FK columns from existing text values
-- ─────────────────────────────────────────────────────────────────────────────
UPDATE ringorag.stakeholders s
SET permission_role_id = r.id
FROM ringorag.roles r
WHERE r.name = s.permission_level;

UPDATE ringorag.stakeholder_projects sp
SET role_id = r.id
FROM ringorag.roles r
WHERE r.name = sp.relationship;

-- ─────────────────────────────────────────────────────────────────────────────
-- 4. Drop dependent views before dropping columns
-- ─────────────────────────────────────────────────────────────────────────────
DROP VIEW IF EXISTS ringorag.v_stakeholder_roles CASCADE;
DROP VIEW IF EXISTS ringorag.v_stakeholder_projects CASCADE;
DROP VIEW IF EXISTS ringorag.v_project_access CASCADE;
DROP VIEW IF EXISTS ringorag.stakeholder_project_count CASCADE;

-- Drop old text columns + constraints
ALTER TABLE ringorag.stakeholders
    DROP CONSTRAINT IF EXISTS chk_s_permission_level;
ALTER TABLE ringorag.stakeholders
    DROP COLUMN permission_level;

ALTER TABLE ringorag.stakeholder_projects
    DROP CONSTRAINT IF EXISTS chk_sp_relationship;
ALTER TABLE ringorag.stakeholder_projects
    DROP COLUMN relationship;

-- ─────────────────────────────────────────────────────────────────────────────
-- 5. Add NOT NULL on role_id (stakeholder_projects only)
-- ─────────────────────────────────────────────────────────────────────────────
ALTER TABLE ringorag.stakeholder_projects
    ALTER COLUMN role_id SET NOT NULL;

-- ─────────────────────────────────────────────────────────────────────────────
-- 6. Rebuild views to JOIN ringorag.roles
-- ─────────────────────────────────────────────────────────────────────────────

-- v_stakeholder_roles: summary with global role names
CREATE OR REPLACE VIEW ringorag.v_stakeholder_roles AS
SELECT
    s.id                                        AS stakeholder_id,
    s.name,
    COALESCE(r.name, 'member')                  AS global_role,
    r.id                                        AS global_role_id,
    COUNT(sp.project_id)                        AS assigned_project_count,
    COALESCE(r.name, 'member') = 'admin'        AS has_implicit_access
FROM ringorag.stakeholders s
LEFT JOIN ringorag.roles r ON r.id = s.permission_role_id
LEFT JOIN ringorag.stakeholder_projects sp ON sp.stakeholder_id = s.id
GROUP BY s.id, s.name, r.name, r.id
ORDER BY s.name;

-- v_stakeholder_projects: who has access to what project
CREATE OR REPLACE VIEW ringorag.v_stakeholder_projects AS
-- Admins: implicit access to all projects
SELECT
    s.id                                    AS stakeholder_id,
    s.name                                  AS stakeholder_name,
    COALESCE(r.name, 'member')              AS global_role,
    r.id                                    AS global_role_id,
    rp.id                                   AS project_id,
    rp.name                                 AS project_name,
    'admin'::text                           AS project_role,
    (SELECT id FROM ringorag.roles WHERE name = 'admin') AS project_role_id,
    'implicit'::text                        AS assignment
FROM ringorag.stakeholders s
LEFT JOIN ringorag.roles r ON r.id = s.permission_role_id
CROSS JOIN public.rag_projects rp
WHERE COALESCE(r.name, 'member') = 'admin'

UNION ALL

-- Others: only explicitly assigned projects
SELECT
    s.id                                    AS stakeholder_id,
    s.name                                  AS stakeholder_name,
    COALESCE(r.name, 'member')              AS global_role,
    r.id                                    AS global_role_id,
    rp.id                                   AS project_id,
    rp.name                                 AS project_name,
    pr.name                                 AS project_role,
    pr.id                                   AS project_role_id,
    'explicit'::text                        AS assignment
FROM ringorag.stakeholders s
LEFT JOIN ringorag.roles r ON r.id = s.permission_role_id
JOIN ringorag.stakeholder_projects sp ON sp.stakeholder_id = s.id
JOIN public.rag_projects rp ON rp.id = sp.project_id
JOIN ringorag.roles pr ON pr.id = sp.role_id
WHERE COALESCE(r.name, 'member') <> 'admin'

ORDER BY stakeholder_name, project_name;

-- v_project_access: per-project access list
CREATE OR REPLACE VIEW ringorag.v_project_access AS
-- Admins: implicit access to all projects
SELECT
    rp.id                                   AS project_id,
    rp.name                                 AS project_name,
    s.id                                    AS stakeholder_id,
    s.name                                  AS stakeholder_name,
    COALESCE(r.name, 'member')              AS global_role,
    'admin'::text                           AS role,
    (SELECT id FROM ringorag.roles WHERE name = 'admin') AS role_id,
    'implicit'::text                        AS assignment
FROM public.rag_projects rp
CROSS JOIN ringorag.stakeholders s
LEFT JOIN ringorag.roles r ON r.id = s.permission_role_id
WHERE COALESCE(r.name, 'member') = 'admin'

UNION ALL

-- Explicit assignments for non-admins
SELECT
    rp.id                                   AS project_id,
    rp.name                                 AS project_name,
    s.id                                    AS stakeholder_id,
    s.name                                  AS stakeholder_name,
    COALESCE(r.name, 'member')              AS global_role,
    pr.name                                 AS role,
    pr.id                                   AS role_id,
    'explicit'::text                        AS assignment
FROM ringorag.stakeholder_projects sp
JOIN ringorag.stakeholders s ON s.id = sp.stakeholder_id
LEFT JOIN ringorag.roles r ON r.id = s.permission_role_id
JOIN public.rag_projects rp ON rp.id = sp.project_id
JOIN ringorag.roles pr ON pr.id = sp.role_id
WHERE COALESCE(r.name, 'member') <> 'admin'

ORDER BY project_name, stakeholder_name;

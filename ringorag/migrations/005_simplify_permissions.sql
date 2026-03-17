-- Migration 005: Simplify permissions to role-based model only
-- Drops granular permission_code tables, adds role constraints, creates new views.

-- ─────────────────────────────────────────────────────────────────────────────
-- 1. Drop old granular permissions tables
-- ─────────────────────────────────────────────────────────────────────────────
DROP TABLE IF EXISTS ringorag.stakeholder_permissions CASCADE;
DROP TABLE IF EXISTS ringorag.permissions CASCADE;

-- ─────────────────────────────────────────────────────────────────────────────
-- 2. Normalise stakeholder_projects.relationship to new role values
-- ─────────────────────────────────────────────────────────────────────────────
-- Drop old constraint first so UPDATEs can run
ALTER TABLE ringorag.stakeholder_projects
  DROP CONSTRAINT IF EXISTS chk_relationship;
ALTER TABLE ringorag.stakeholder_projects
  DROP CONSTRAINT IF EXISTS chk_sp_relationship;

UPDATE ringorag.stakeholder_projects SET relationship = 'viewer' WHERE relationship = 'observer';
UPDATE ringorag.stakeholder_projects SET relationship = 'member' WHERE relationship IS NULL;
ALTER TABLE ringorag.stakeholder_projects
  ADD CONSTRAINT chk_sp_relationship
  CHECK (relationship IN ('admin', 'member', 'viewer', 'client'));

-- ─────────────────────────────────────────────────────────────────────────────
-- 3. Normalise stakeholders.permission_level to new role values
-- ─────────────────────────────────────────────────────────────────────────────
ALTER TABLE ringorag.stakeholders
  DROP CONSTRAINT IF EXISTS chk_s_permission_level;
ALTER TABLE ringorag.stakeholders
  ADD CONSTRAINT chk_s_permission_level
  CHECK (permission_level IN ('admin', 'member', 'viewer', 'client'));

-- ─────────────────────────────────────────────────────────────────────────────
-- 4. Drop old views
-- ─────────────────────────────────────────────────────────────────────────────
DROP VIEW IF EXISTS ringorag.v_stakeholder_permissions CASCADE;
DROP VIEW IF EXISTS ringorag.v_project_stakeholder_permissions CASCADE;

-- ─────────────────────────────────────────────────────────────────────────────
-- 5. New view: ringorag.v_stakeholder_projects
-- Who is assigned to what project with what role
-- Admins get ALL projects implicitly; others only their assigned ones.
-- ─────────────────────────────────────────────────────────────────────────────
CREATE OR REPLACE VIEW ringorag.v_stakeholder_projects AS
-- Admins: implicit access to all projects
SELECT
  s.id            AS stakeholder_id,
  s.name          AS stakeholder_name,
  s.permission_level AS global_role,
  rp.id           AS project_id,
  rp.name         AS project_name,
  'admin'::text   AS project_role
FROM ringorag.stakeholders s
CROSS JOIN public.rag_projects rp
WHERE s.permission_level = 'admin'

UNION ALL

-- Others: only assigned projects
SELECT
  s.id            AS stakeholder_id,
  s.name          AS stakeholder_name,
  s.permission_level AS global_role,
  rp.id           AS project_id,
  rp.name         AS project_name,
  sp.relationship AS project_role
FROM ringorag.stakeholders s
JOIN ringorag.stakeholder_projects sp ON sp.stakeholder_id = s.id
JOIN public.rag_projects rp ON rp.id = sp.project_id
WHERE s.permission_level <> 'admin'

ORDER BY stakeholder_name, project_name;

-- ─────────────────────────────────────────────────────────────────────────────
-- 6. New view: ringorag.v_project_access
-- Per-project: who has access and at what role
-- ─────────────────────────────────────────────────────────────────────────────
CREATE OR REPLACE VIEW ringorag.v_project_access AS
-- Admins: implicit access to all projects
SELECT
  rp.id            AS project_id,
  rp.name          AS project_name,
  s.id             AS stakeholder_id,
  s.name           AS stakeholder_name,
  'admin'::text    AS role,
  'implicit'::text AS assignment
FROM public.rag_projects rp
CROSS JOIN ringorag.stakeholders s
WHERE s.permission_level = 'admin'

UNION ALL

-- Explicit assignments for non-admins
SELECT
  rp.id              AS project_id,
  rp.name            AS project_name,
  s.id               AS stakeholder_id,
  s.name             AS stakeholder_name,
  sp.relationship    AS role,
  'explicit'::text   AS assignment
FROM ringorag.stakeholder_projects sp
JOIN ringorag.stakeholders s ON s.id = sp.stakeholder_id
JOIN public.rag_projects rp ON rp.id = sp.project_id
WHERE s.permission_level <> 'admin'

ORDER BY project_name, stakeholder_name;

-- ─────────────────────────────────────────────────────────────────────────────
-- 7. New view: ringorag.v_stakeholder_roles
-- Summary: each stakeholder's global role + assigned project count
-- ─────────────────────────────────────────────────────────────────────────────
CREATE OR REPLACE VIEW ringorag.v_stakeholder_roles AS
SELECT
  s.id                AS stakeholder_id,
  s.name,
  s.permission_level  AS global_role,
  COUNT(sp.project_id) AS assigned_project_count,
  (s.permission_level = 'admin') AS has_implicit_access
FROM ringorag.stakeholders s
LEFT JOIN ringorag.stakeholder_projects sp ON sp.stakeholder_id = s.id
GROUP BY s.id, s.name, s.permission_level
ORDER BY s.name;

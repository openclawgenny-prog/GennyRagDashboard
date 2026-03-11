-- Migration 004: Create unified permissions views
-- v_stakeholder_permissions: effective permissions per stakeholder (role defaults + explicit grants)
-- v_project_stakeholder_permissions: per-project stakeholder permissions

-- ─────────────────────────────────────────────────────────────────────────────
-- View 1: ringorag.v_stakeholder_permissions
-- Each row: stakeholder_id, name, role, permission_code, permission_description, source
-- ─────────────────────────────────────────────────────────────────────────────

DROP VIEW IF EXISTS ringorag.v_stakeholder_permissions;

CREATE VIEW ringorag.v_stakeholder_permissions AS
WITH
-- Role → permission mapping encoded as a VALUES CTE
role_perm_map (role, permission_code) AS (
  VALUES
    -- viewer
    ('viewer', 'QUERY_PROJECT'),
    ('viewer', 'QUERY_CROSS_PROJECT'),
    -- member (includes viewer)
    ('member', 'QUERY_PROJECT'),
    ('member', 'QUERY_CROSS_PROJECT'),
    ('member', 'INGEST_TEXT'),
    ('member', 'INGEST_FILE'),
    ('member', 'TASK_CREATE'),
    ('member', 'TASK_UPDATE_STATUS'),
    ('member', 'TASK_UPDATE_ANY'),
    ('member', 'TASK_ASSIGN_OWNER'),
    ('member', 'EVENT_CREATE'),
    ('member', 'EVENT_UPDATE'),
    ('member', 'STAKEHOLDER_CREATE'),
    ('member', 'STAKEHOLDER_UPDATE'),
    ('member', 'STAKEHOLDER_RELATE'),
    ('member', 'STAKEHOLDER_UNRELATE'),
    ('member', 'CLASSIFY_RESOLVE'),
    ('member', 'CLASSIFY_RECLASSIFY'),
    ('member', 'NOTIFY_BRIEFING'),
    ('member', 'NOTIFY_ALERTS'),
    ('member', 'STANDUP_RECEIVE'),
    ('member', 'STANDUP_SUBMIT'),
    ('member', 'STANDUP_VIEW_SUMMARY'),
    ('member', 'EMAIL_INGEST'),
    -- admin (includes member)
    ('admin', 'QUERY_PROJECT'),
    ('admin', 'QUERY_CROSS_PROJECT'),
    ('admin', 'INGEST_TEXT'),
    ('admin', 'INGEST_FILE'),
    ('admin', 'TASK_CREATE'),
    ('admin', 'TASK_UPDATE_STATUS'),
    ('admin', 'TASK_UPDATE_ANY'),
    ('admin', 'TASK_ASSIGN_OWNER'),
    ('admin', 'EVENT_CREATE'),
    ('admin', 'EVENT_UPDATE'),
    ('admin', 'STAKEHOLDER_CREATE'),
    ('admin', 'STAKEHOLDER_UPDATE'),
    ('admin', 'STAKEHOLDER_RELATE'),
    ('admin', 'STAKEHOLDER_UNRELATE'),
    ('admin', 'CLASSIFY_RESOLVE'),
    ('admin', 'CLASSIFY_RECLASSIFY'),
    ('admin', 'NOTIFY_BRIEFING'),
    ('admin', 'NOTIFY_ALERTS'),
    ('admin', 'STANDUP_RECEIVE'),
    ('admin', 'STANDUP_SUBMIT'),
    ('admin', 'STANDUP_VIEW_SUMMARY'),
    ('admin', 'EMAIL_INGEST'),
    ('admin', 'STANDUP_FACILITATE'),
    ('admin', 'PROJECT_CREATE'),
    ('admin', 'PROJECT_UPDATE_DESC'),
    ('admin', 'MAINTENANCE_RESYNTHESIZE'),
    ('admin', 'MAINTENANCE_MERGE'),
    ('admin', 'MAINTENANCE_ARCHIVE'),
    ('admin', 'MAINTENANCE_AUDIT'),
    ('admin', 'PERMISSION_CREATE')
),

-- Stakeholders with coalesced role (default to 'viewer' if NULL)
stk AS (
  SELECT id, name, COALESCE(permission_level, 'viewer') AS role
  FROM ringorag.stakeholders
),

-- Role-derived permissions
role_rows AS (
  SELECT s.id AS stakeholder_id, s.name, s.role,
         rpm.permission_code, 'role'::text AS source
  FROM stk s
  JOIN role_perm_map rpm ON rpm.role = s.role
),

-- Explicit permission grants
explicit_rows AS (
  SELECT s.id AS stakeholder_id, s.name, s.role,
         p.code AS permission_code, 'explicit'::text AS source
  FROM stk s
  JOIN ringorag.stakeholder_permissions sp ON sp.stakeholder_id = s.id
  JOIN ringorag.permissions p ON p.id = sp.permission_id
),

-- Union, preferring 'role' over 'explicit' when both exist
unioned AS (
  SELECT * FROM role_rows
  UNION
  SELECT * FROM explicit_rows
)

SELECT
  u.stakeholder_id,
  u.name,
  u.role,
  u.permission_code,
  p.description AS permission_description,
  -- If covered by role, mark as 'role' even if also explicitly granted
  CASE WHEN r.permission_code IS NOT NULL THEN 'role' ELSE 'explicit' END AS source
FROM unioned u
LEFT JOIN ringorag.permissions p ON p.code = u.permission_code
LEFT JOIN role_perm_map r
  ON r.role = u.role AND r.permission_code = u.permission_code
ORDER BY u.name, u.permission_code;


-- ─────────────────────────────────────────────────────────────────────────────
-- View 2: ringorag.v_project_stakeholder_permissions
-- Each row: project_id, project_name, stakeholder_id, stakeholder_name, role, permission_code, source
-- ─────────────────────────────────────────────────────────────────────────────

DROP VIEW IF EXISTS ringorag.v_project_stakeholder_permissions;

CREATE VIEW ringorag.v_project_stakeholder_permissions AS
WITH
role_perm_map (role, permission_code) AS (
  VALUES
    ('viewer', 'QUERY_PROJECT'),
    ('viewer', 'QUERY_CROSS_PROJECT'),
    ('member', 'QUERY_PROJECT'),
    ('member', 'QUERY_CROSS_PROJECT'),
    ('member', 'INGEST_TEXT'),
    ('member', 'INGEST_FILE'),
    ('member', 'TASK_CREATE'),
    ('member', 'TASK_UPDATE_STATUS'),
    ('member', 'TASK_UPDATE_ANY'),
    ('member', 'TASK_ASSIGN_OWNER'),
    ('member', 'EVENT_CREATE'),
    ('member', 'EVENT_UPDATE'),
    ('member', 'STAKEHOLDER_CREATE'),
    ('member', 'STAKEHOLDER_UPDATE'),
    ('member', 'STAKEHOLDER_RELATE'),
    ('member', 'STAKEHOLDER_UNRELATE'),
    ('member', 'CLASSIFY_RESOLVE'),
    ('member', 'CLASSIFY_RECLASSIFY'),
    ('member', 'NOTIFY_BRIEFING'),
    ('member', 'NOTIFY_ALERTS'),
    ('member', 'STANDUP_RECEIVE'),
    ('member', 'STANDUP_SUBMIT'),
    ('member', 'STANDUP_VIEW_SUMMARY'),
    ('member', 'EMAIL_INGEST'),
    ('admin', 'QUERY_PROJECT'),
    ('admin', 'QUERY_CROSS_PROJECT'),
    ('admin', 'INGEST_TEXT'),
    ('admin', 'INGEST_FILE'),
    ('admin', 'TASK_CREATE'),
    ('admin', 'TASK_UPDATE_STATUS'),
    ('admin', 'TASK_UPDATE_ANY'),
    ('admin', 'TASK_ASSIGN_OWNER'),
    ('admin', 'EVENT_CREATE'),
    ('admin', 'EVENT_UPDATE'),
    ('admin', 'STAKEHOLDER_CREATE'),
    ('admin', 'STAKEHOLDER_UPDATE'),
    ('admin', 'STAKEHOLDER_RELATE'),
    ('admin', 'STAKEHOLDER_UNRELATE'),
    ('admin', 'CLASSIFY_RESOLVE'),
    ('admin', 'CLASSIFY_RECLASSIFY'),
    ('admin', 'NOTIFY_BRIEFING'),
    ('admin', 'NOTIFY_ALERTS'),
    ('admin', 'STANDUP_RECEIVE'),
    ('admin', 'STANDUP_SUBMIT'),
    ('admin', 'STANDUP_VIEW_SUMMARY'),
    ('admin', 'EMAIL_INGEST'),
    ('admin', 'STANDUP_FACILITATE'),
    ('admin', 'PROJECT_CREATE'),
    ('admin', 'PROJECT_UPDATE_DESC'),
    ('admin', 'MAINTENANCE_RESYNTHESIZE'),
    ('admin', 'MAINTENANCE_MERGE'),
    ('admin', 'MAINTENANCE_ARCHIVE'),
    ('admin', 'MAINTENANCE_AUDIT'),
    ('admin', 'PERMISSION_CREATE')
),

stk AS (
  SELECT id, name, COALESCE(permission_level, 'viewer') AS role
  FROM ringorag.stakeholders
),

role_rows AS (
  SELECT sp.project_id, s.id AS stakeholder_id, s.name, s.role,
         rpm.permission_code, 'role'::text AS source
  FROM ringorag.stakeholder_projects sp
  JOIN stk s ON s.id = sp.stakeholder_id
  JOIN role_perm_map rpm ON rpm.role = s.role
),

explicit_rows AS (
  SELECT sp.project_id, s.id AS stakeholder_id, s.name, s.role,
         p.code AS permission_code, 'explicit'::text AS source
  FROM ringorag.stakeholder_projects sp
  JOIN stk s ON s.id = sp.stakeholder_id
  JOIN ringorag.stakeholder_permissions spp ON spp.stakeholder_id = s.id
  JOIN ringorag.permissions p ON p.id = spp.permission_id
),

unioned AS (
  SELECT * FROM role_rows
  UNION
  SELECT * FROM explicit_rows
)

SELECT
  rp.id   AS project_id,
  rp.name AS project_name,
  u.stakeholder_id,
  u.name  AS stakeholder_name,
  u.role,
  u.permission_code,
  CASE WHEN rpm.permission_code IS NOT NULL THEN 'role' ELSE 'explicit' END AS source
FROM unioned u
JOIN public.rag_projects rp ON rp.id = u.project_id
LEFT JOIN role_perm_map rpm ON rpm.role = u.role AND rpm.permission_code = u.permission_code
ORDER BY rp.name, u.name, u.permission_code;

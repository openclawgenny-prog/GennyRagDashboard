-- Migration 007: stakeholders cleanup
-- Drop redundant contact columns, rename role → job_title, add v_stakeholder_contacts view

-- Step 1: Drop leftover permission_level column if it exists
ALTER TABLE ringorag.stakeholders DROP COLUMN IF EXISTS permission_level;

-- Step 2: Rename role → job_title (preserves "CTO", "Lead Engineer", etc.)
ALTER TABLE ringorag.stakeholders RENAME COLUMN role TO job_title;

-- Step 3: Migrate inline contact fields → stakeholder_identities (no-op if already present)
INSERT INTO ringorag.stakeholder_identities (stakeholder_id, channel, identifier, confidence)
SELECT id, 'email', email, 0.90
FROM ringorag.stakeholders
WHERE email IS NOT NULL
  AND NOT EXISTS (
    SELECT 1 FROM ringorag.stakeholder_identities si
    WHERE si.stakeholder_id = ringorag.stakeholders.id
      AND si.channel = 'email'
      AND si.identifier = ringorag.stakeholders.email
  );

INSERT INTO ringorag.stakeholder_identities (stakeholder_id, channel, identifier, confidence)
SELECT id, 'telegram', telegram, 0.90
FROM ringorag.stakeholders
WHERE telegram IS NOT NULL
  AND NOT EXISTS (
    SELECT 1 FROM ringorag.stakeholder_identities si
    WHERE si.stakeholder_id = ringorag.stakeholders.id
      AND si.channel = 'telegram'
      AND si.identifier = ringorag.stakeholders.telegram
  );

INSERT INTO ringorag.stakeholder_identities (stakeholder_id, channel, identifier, confidence)
SELECT id, 'phone', phone, 0.90
FROM ringorag.stakeholders
WHERE phone IS NOT NULL
  AND NOT EXISTS (
    SELECT 1 FROM ringorag.stakeholder_identities si
    WHERE si.stakeholder_id = ringorag.stakeholders.id
      AND si.channel = 'phone'
      AND si.identifier = ringorag.stakeholders.phone
  );

-- Drop the now-redundant columns
ALTER TABLE ringorag.stakeholders DROP COLUMN email;
ALTER TABLE ringorag.stakeholders DROP COLUMN telegram;
ALTER TABLE ringorag.stakeholders DROP COLUMN phone;

-- Step 4: Add v_stakeholder_contacts view
CREATE OR REPLACE VIEW ringorag.v_stakeholder_contacts AS
SELECT s.id,
       s.name,
       s.job_title,
       s.organization,
       si.channel,
       si.identifier,
       si.confidence
FROM ringorag.stakeholders s
LEFT JOIN ringorag.stakeholder_identities si ON si.stakeholder_id = s.id
ORDER BY s.name, si.channel;

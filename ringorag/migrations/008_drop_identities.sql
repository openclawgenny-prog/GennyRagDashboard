-- Migration 008: Drop stakeholder_identities, restore email/telegram/phone inline
-- Reverses migration 007: bring contact fields back into stakeholders table

-- Step 1: Add columns back to stakeholders
ALTER TABLE ringorag.stakeholders
  ADD COLUMN IF NOT EXISTS email TEXT,
  ADD COLUMN IF NOT EXISTS telegram TEXT,
  ADD COLUMN IF NOT EXISTS phone TEXT;

-- Step 2: Migrate primary contact per channel (highest confidence)
UPDATE ringorag.stakeholders s
SET email = si.identifier
FROM (
  SELECT DISTINCT ON (stakeholder_id) stakeholder_id, identifier
  FROM ringorag.stakeholder_identities
  WHERE channel = 'email'
  ORDER BY stakeholder_id, confidence DESC
) si
WHERE s.id = si.stakeholder_id AND s.email IS NULL;

UPDATE ringorag.stakeholders s
SET telegram = si.identifier
FROM (
  SELECT DISTINCT ON (stakeholder_id) stakeholder_id, identifier
  FROM ringorag.stakeholder_identities
  WHERE channel = 'telegram'
  ORDER BY stakeholder_id, confidence DESC
) si
WHERE s.id = si.stakeholder_id AND s.telegram IS NULL;

UPDATE ringorag.stakeholders s
SET phone = si.identifier
FROM (
  SELECT DISTINCT ON (stakeholder_id) stakeholder_id, identifier
  FROM ringorag.stakeholder_identities
  WHERE channel = 'phone'
  ORDER BY stakeholder_id, confidence DESC
) si
WHERE s.id = si.stakeholder_id AND s.phone IS NULL;

-- Step 3: Drop view and table
DROP VIEW IF EXISTS ringorag.v_stakeholder_contacts;
DROP TABLE IF EXISTS ringorag.stakeholder_identities CASCADE;

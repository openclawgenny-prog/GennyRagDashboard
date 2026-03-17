-- Standup Session tables migration
-- Safe to run multiple times (idempotent)

CREATE TABLE IF NOT EXISTS ringorag.standup_sessions (
    id          SERIAL PRIMARY KEY,
    date        DATE NOT NULL UNIQUE,
    status      TEXT NOT NULL DEFAULT 'collecting'
                    CHECK (status IN ('collecting','generating','review','broadcast','processed')),
    sent_at     TIMESTAMPTZ,
    report_draft TEXT,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS ringorag.standup_replies (
    id              SERIAL PRIMARY KEY,
    session_id      INTEGER NOT NULL REFERENCES ringorag.standup_sessions(id),
    stakeholder_id  INTEGER NOT NULL REFERENCES ringorag.stakeholders(id),
    raw_text        TEXT,
    channel         TEXT NOT NULL CHECK (channel IN ('email','telegram')),
    received_at     TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    processed       BOOLEAN NOT NULL DEFAULT FALSE
);

-- Indexes for common lookups
CREATE INDEX IF NOT EXISTS idx_standup_replies_session ON ringorag.standup_replies(session_id);
CREATE INDEX IF NOT EXISTS idx_standup_replies_stakeholder ON ringorag.standup_replies(stakeholder_id);

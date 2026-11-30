-- 0003: the multi-user core. Purely additive: new tables only, no existing table is touched, so no backup gate is needed.
-- Identifiers are application-generated: users 'u_' + 32 hex, workspaces 'w_' + 32 hex. The reserved workspace 'w_' + 32 zeros is the LEGACY
-- workspace: it holds everything that existed before workspaces (created by 0004). Timestamps are ISO-8601 UTC text, like created_at elsewhere.
CREATE TABLE IF NOT EXISTS users (
    user_id TEXT PRIMARY KEY CHECK (user_id ~ '^u_[0-9a-f]{32}$'),
    email TEXT NOT NULL CHECK (email = lower(email) AND length(email) BETWEEN 3 AND 254),
    display_name TEXT NOT NULL DEFAULT '',
    role TEXT NOT NULL DEFAULT 'member' CHECK (role IN ('member', 'admin')),
    password_hash TEXT NOT NULL,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    failed_logins INTEGER NOT NULL DEFAULT 0 CHECK (failed_logins >= 0),
    locked_until TEXT,
    last_login_at TEXT,
    created_at TEXT NOT NULL);
CREATE UNIQUE INDEX IF NOT EXISTS users_email_key ON users (email);

CREATE TABLE IF NOT EXISTS workspaces (
    workspace_id TEXT PRIMARY KEY CHECK (workspace_id ~ '^w_[0-9a-f]{32}$'),
    owner_user_id TEXT UNIQUE REFERENCES users (user_id) ON DELETE CASCADE,
    kind TEXT NOT NULL CHECK (kind IN ('personal', 'legacy')),
    created_at TEXT NOT NULL,
    CHECK (kind = 'legacy' OR owner_user_id IS NOT NULL),
    CHECK (kind <> 'legacy' OR workspace_id = 'w_00000000000000000000000000000000'));

CREATE TABLE IF NOT EXISTS sessions (
    token_hash TEXT PRIMARY KEY CHECK (token_hash ~ '^[0-9a-f]{64}$'),
    user_id TEXT NOT NULL REFERENCES users (user_id) ON DELETE CASCADE,
    created_at TEXT NOT NULL, last_seen_at TEXT NOT NULL, expires_at TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS sessions_user_idx ON sessions (user_id);

CREATE TABLE IF NOT EXISTS invites (
    invite_id TEXT PRIMARY KEY,
    token_hash TEXT NOT NULL UNIQUE CHECK (token_hash ~ '^[0-9a-f]{64}$'),
    purpose TEXT NOT NULL DEFAULT 'invite' CHECK (purpose IN ('invite', 'reset')),
    email TEXT NOT NULL CHECK (email = lower(email)),
    role TEXT NOT NULL DEFAULT 'member' CHECK (role IN ('member', 'admin')),
    created_by TEXT REFERENCES users (user_id) ON DELETE SET NULL,
    created_at TEXT NOT NULL, expires_at TEXT NOT NULL,
    used_at TEXT, used_by TEXT REFERENCES users (user_id) ON DELETE SET NULL);

-- Append-only record of security events. Deliberately NO foreign keys and no content: it must survive a user purge and never holds documents or questions.
CREATE TABLE IF NOT EXISTS audit_log (
    audit_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    ts TEXT NOT NULL, event TEXT NOT NULL, user_id TEXT, workspace_id TEXT, ip TEXT, detail TEXT NOT NULL DEFAULT '');

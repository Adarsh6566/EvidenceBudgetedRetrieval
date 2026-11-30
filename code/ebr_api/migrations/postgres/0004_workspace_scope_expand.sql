-- gate: backup-verified
-- 0004 (expand): scope documents, chunks and queries to a workspace and record which documents each query used.
-- Every existing row lands in the reserved LEGACY workspace through a column DEFAULT (a constant default is a metadata-only change), and so does any
-- row an old backend inserts before it is replaced. 0005 (contract) removes the default once the new code runs.
INSERT INTO workspaces (workspace_id, owner_user_id, kind, created_at)
VALUES ('w_00000000000000000000000000000000', NULL, 'legacy', '1970-01-01T00:00:00+00:00') ON CONFLICT (workspace_id) DO NOTHING;

ALTER TABLE documents ADD COLUMN IF NOT EXISTS workspace_id TEXT NOT NULL DEFAULT 'w_00000000000000000000000000000000';
ALTER TABLE chunks ADD COLUMN IF NOT EXISTS workspace_id TEXT NOT NULL DEFAULT 'w_00000000000000000000000000000000';
ALTER TABLE queries ADD COLUMN IF NOT EXISTS workspace_id TEXT NOT NULL DEFAULT 'w_00000000000000000000000000000000';
ALTER TABLE queries ADD COLUMN IF NOT EXISTS user_id TEXT REFERENCES users (user_id) ON DELETE SET NULL;

-- query_id is already unique; the pair is what query_sources references so that a source row can never point into another workspace.
ALTER TABLE queries ADD CONSTRAINT queries_workspace_query_key UNIQUE (workspace_id, query_id);

-- DELETION-SAFE: no foreign key to documents. doc_id is a recorded reference, so deleting a document never erases the knowledge of which answers used it.
CREATE TABLE IF NOT EXISTS query_sources (
    workspace_id TEXT NOT NULL CHECK (workspace_id ~ '^w_[0-9a-f]{32}$'),
    query_id BIGINT NOT NULL,
    doc_id TEXT NOT NULL CHECK (doc_id ~ '^d_[0-9a-f]{12}$'),
    PRIMARY KEY (workspace_id, query_id, doc_id),
    FOREIGN KEY (workspace_id, query_id) REFERENCES queries (workspace_id, query_id) ON DELETE CASCADE);
CREATE INDEX IF NOT EXISTS query_sources_doc_idx ON query_sources (workspace_id, doc_id);

-- Backfill from the stored records: the documents cited AND every document whose text was considered (both appear in the stored snapshot).
-- Unparseable or unexpected JSON is skipped, never an error; such queries simply have no source rows.
WITH parsed AS MATERIALIZED (
    SELECT workspace_id, query_id, CASE WHEN response_json IS JSON OBJECT THEN response_json::jsonb ELSE '{}'::jsonb END AS j FROM queries),
refs AS (
    SELECT workspace_id, query_id, jsonb_array_elements(CASE WHEN jsonb_typeof(j -> 'citations') = 'array' THEN j -> 'citations' ELSE '[]'::jsonb END) AS e FROM parsed
    UNION ALL
    SELECT workspace_id, query_id, jsonb_array_elements(CASE WHEN jsonb_typeof(j -> 'evidence_considered') = 'array' THEN j -> 'evidence_considered' ELSE '[]'::jsonb END) FROM parsed)
INSERT INTO query_sources (workspace_id, query_id, doc_id)
SELECT DISTINCT workspace_id, query_id, e ->> 'doc_id' FROM refs
WHERE jsonb_typeof(e) = 'object' AND (e ->> 'doc_id') ~ '^d_[0-9a-f]{12}$'
ON CONFLICT DO NOTHING;

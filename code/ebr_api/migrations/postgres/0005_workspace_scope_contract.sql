-- gate: backup-verified
-- 0005 (contract): documents, chunks and queries belong to exactly one workspace, enforced by the database.
-- Primary keys become composite, so the same public id (d_..., c_...) may exist in two workspaces without colliding, and a chunk can only ever
-- reference a document of its own workspace. Existing ids are untouched. The default added by 0004 is removed: every insert must name its workspace.
ALTER TABLE documents ALTER COLUMN workspace_id DROP DEFAULT;
ALTER TABLE chunks ALTER COLUMN workspace_id DROP DEFAULT;
ALTER TABLE queries ALTER COLUMN workspace_id DROP DEFAULT;

ALTER TABLE documents ADD CONSTRAINT documents_workspace_fkey FOREIGN KEY (workspace_id) REFERENCES workspaces (workspace_id) ON DELETE CASCADE;
ALTER TABLE chunks ADD CONSTRAINT chunks_workspace_fkey FOREIGN KEY (workspace_id) REFERENCES workspaces (workspace_id) ON DELETE CASCADE;
ALTER TABLE queries ADD CONSTRAINT queries_workspace_fkey FOREIGN KEY (workspace_id) REFERENCES workspaces (workspace_id) ON DELETE CASCADE;
ALTER TABLE query_sources ADD CONSTRAINT query_sources_workspace_fkey FOREIGN KEY (workspace_id) REFERENCES workspaces (workspace_id) ON DELETE CASCADE;
ALTER TABLE documents ADD CONSTRAINT documents_workspace_id_check CHECK (workspace_id ~ '^w_[0-9a-f]{32}$');
ALTER TABLE chunks ADD CONSTRAINT chunks_workspace_id_check CHECK (workspace_id ~ '^w_[0-9a-f]{32}$');
ALTER TABLE queries ADD CONSTRAINT queries_workspace_id_check CHECK (workspace_id ~ '^w_[0-9a-f]{32}$');

ALTER TABLE chunks DROP CONSTRAINT IF EXISTS chunks_doc_id_fkey;
ALTER TABLE documents DROP CONSTRAINT documents_pkey;
ALTER TABLE documents ADD PRIMARY KEY (workspace_id, doc_id);
ALTER TABLE chunks DROP CONSTRAINT chunks_pkey;
ALTER TABLE chunks ADD PRIMARY KEY (workspace_id, chunk_id);
ALTER TABLE chunks ADD CONSTRAINT chunks_document_fkey FOREIGN KEY (workspace_id, doc_id) REFERENCES documents (workspace_id, doc_id) ON DELETE CASCADE;

DROP INDEX IF EXISTS chunks_doc_id_idx;
CREATE INDEX IF NOT EXISTS chunks_workspace_doc_idx ON chunks (workspace_id, doc_id);
CREATE INDEX IF NOT EXISTS queries_workspace_created_idx ON queries (workspace_id, created_at);

-- 0002: an index on the foreign key. Deleting a document and counting a document's chunks look chunks up by doc_id; without an index
-- PostgreSQL scans the whole table for each. No data or behaviour changes.
CREATE INDEX IF NOT EXISTS chunks_doc_id_idx ON chunks (doc_id);

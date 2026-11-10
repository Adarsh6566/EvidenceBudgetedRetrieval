-- 0001: the initial schema (documents, chunks, queries). Identical to what the first PostgreSQL store created by itself, and written with
-- IF NOT EXISTS, so applying it to a database that already has these tables simply adopts them.
CREATE TABLE IF NOT EXISTS documents (
    doc_id TEXT PRIMARY KEY, source TEXT NOT NULL, title TEXT NOT NULL, visible_date TEXT NOT NULL,
    text TEXT NOT NULL, text_sha256 TEXT NOT NULL, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS chunks (
    chunk_id TEXT PRIMARY KEY, doc_id TEXT NOT NULL REFERENCES documents(doc_id) ON DELETE CASCADE, ordinal INTEGER NOT NULL,
    source TEXT NOT NULL, header TEXT NOT NULL, text TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS queries (
    query_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY, created_at TEXT NOT NULL, question TEXT NOT NULL, policy TEXT NOT NULL,
    corpus_version TEXT NOT NULL, model_config TEXT NOT NULL, response_type TEXT NOT NULL, abstention_category TEXT,
    response_json TEXT NOT NULL);

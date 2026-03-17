-- Migration 001: Add UNIQUE constraint to embeddings_log
ALTER TABLE ringorag.embeddings_log
  ADD CONSTRAINT uq_embeddings_log_source UNIQUE (source_type, source_id, content_hash);

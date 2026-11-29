-- Migration: 007_embedding_cache.sql
-- Description: Global embedding cache to deduplicate embedding calls across chunks

CREATE TABLE IF NOT EXISTS llm_embedding_cache (
    content_hash CHARACTER(64) PRIMARY KEY,
    embedding vector(1024) NOT NULL,
    created_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_llm_embedding_cache_created ON llm_embedding_cache (created_at DESC);

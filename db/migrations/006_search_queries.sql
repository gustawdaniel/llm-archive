-- Migration: 006_search_queries.sql
-- Description: Saved search queries for quick recall & graph linking

CREATE TABLE IF NOT EXISTS llm_search_queries (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    query_text TEXT NOT NULL UNIQUE,
    short_title TEXT NOT NULL,
    embedding vector(1024),
    execution_count INTEGER DEFAULT 1,
    last_executed_at TIMESTAMPTZ DEFAULT NOW(),
    created_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_search_queries_last_exec ON llm_search_queries (last_executed_at DESC);

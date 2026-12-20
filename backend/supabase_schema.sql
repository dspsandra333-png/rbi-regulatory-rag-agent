-- Enable pgvector extension for vector similarity search
create extension if not exists vector;

-- Document chunks table storing text, metadata, generated FTS tsvector, and 768-dim embeddings
create table if not exists documents (
  id bigserial primary key,
  content text not null,
  metadata jsonb not null default '{}'::jsonb,
  fts tsvector generated always as (to_tsvector('english', content)) stored,
  embedding vector(768) not null
);

-- GIN index for fast full-text keyword search
create index if not exists documents_fts_idx
  on documents
  using gin (fts);

-- HNSW index for fast cosine similarity search
create index if not exists documents_embedding_idx
  on documents
  using hnsw (embedding vector_cosine_ops);

-- Query execution and observability logs
create table if not exists query_logs (
  id uuid primary key default gen_random_uuid(),
  question text not null,
  rewritten_query text,
  answer text not null,
  citations jsonb not null default '[]'::jsonb,
  trace jsonb not null default '[]'::jsonb,
  latency_ms integer not null,
  created_at timestamptz not null default now()
);

-- Hybrid search combining full-text search and vector cosine similarity via Reciprocal Rank Fusion (RRF)
create or replace function hybrid_search(
  query_text text,
  query_embedding vector(768),
  match_count int default 5,
  full_text_weight float default 1.0,
  semantic_weight float default 1.0,
  rrf_k int default 50
)
returns table (
  id bigint,
  content text,
  metadata jsonb,
  score float
)
language sql
as $$
with full_text as (
  select
    d.id,
    row_number() over (order by ts_rank_cd(d.fts, q.ts_query) desc) as rank_ix
  from documents d
  cross join lateral (select websearch_to_tsquery('english', query_text) as ts_query) q
  where d.fts @@ q.ts_query
  order by ts_rank_cd(d.fts, q.ts_query) desc
  limit greatest(match_count, 1) * 2
),
semantic as (
  select
    d.id,
    row_number() over (order by d.embedding <=> query_embedding) as rank_ix
  from (
    select id, embedding
    from documents
    order by embedding <=> query_embedding
    limit greatest(match_count, 1) * 2
  ) d
)
select
  documents.id,
  documents.content,
  documents.metadata,
  (
    coalesce(1.0 / (rrf_k + full_text.rank_ix), 0.0) * full_text_weight +
    coalesce(1.0 / (rrf_k + semantic.rank_ix), 0.0) * semantic_weight
  )::float as score
from full_text
full outer join semantic
  on full_text.id = semantic.id
join documents
  on coalesce(full_text.id, semantic.id) = documents.id
order by score desc
limit greatest(match_count, 1);
$$;

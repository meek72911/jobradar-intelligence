-- 003_pgvector.sql — indexes only (extensions live in 000_extensions.sql).
create index if not exists postings_embedding_idx on postings using ivfflat (embedding vector_cosine_ops) with (lists = 100);
create index if not exists profiles_embedding_idx on profiles using ivfflat (embedding vector_cosine_ops) with (lists = 10);

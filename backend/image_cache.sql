-- Existing ReverseMenu databases only. Included in migration.sql for new installs.
create table if not exists image_cache (id text primary key,created_at timestamptz default current_timestamp,data jsonb not null,asset bytea);
alter table image_cache enable row level security;
revoke all on image_cache from anon, authenticated;

create table if not exists favorite_folders (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references auth.users(id) on delete cascade,
  name text not null check (char_length(btrim(name)) between 1 and 60),
  created_at timestamptz not null default now()
);

create unique index if not exists favorite_folders_user_name_idx
  on favorite_folders (user_id, lower(name));

alter table favorite_folders enable row level security;
drop policy if exists "own favorite folders" on favorite_folders;
create policy "own favorite folders" on favorite_folders for all
  using (auth.uid() = user_id)
  with check (auth.uid() = user_id);

alter table favorites
  add column if not exists folder_id uuid references favorite_folders(id) on delete set null;

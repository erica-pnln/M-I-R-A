drop policy if exists "own profile" on profiles;
create policy "own profile" on profiles for all
  using (auth.uid() = id)
  with check (auth.uid() = id);

drop policy if exists "own favorites" on favorites;
create policy "own favorites" on favorites for all
  using (auth.uid() = user_id)
  with check (auth.uid() = user_id);

drop policy if exists "own history" on reading_history;
create policy "own history" on reading_history for all
  using (auth.uid() = user_id)
  with check (auth.uid() = user_id);

drop policy if exists "own search history" on search_history;
create policy "own search history" on search_history for all
  using (auth.uid() = user_id)
  with check (auth.uid() = user_id);

drop policy if exists "own projects" on projects;
create policy "own projects" on projects for all
  using (auth.uid() = user_id)
  with check (auth.uid() = user_id);

drop policy if exists "own conversations" on conversations;
create policy "own conversations" on conversations for all
  using (auth.uid() = user_id)
  with check (auth.uid() = user_id);

drop policy if exists "own messages" on messages;
create policy "own messages" on messages for all
  using (
    exists (select 1 from conversations c where c.id = conversation_id and c.user_id = auth.uid())
  )
  with check (
    exists (select 1 from conversations c where c.id = conversation_id and c.user_id = auth.uid())
  );

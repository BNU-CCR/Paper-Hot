-- Paper HOT group edits: method / topic tags / shared note / 精读 per paper.
-- Run once in the Supabase SQL editor. Safe to re-run.
--
-- Access model: only GitHub accounts listed in public.members (BNU-CCR org
-- members, imported with supabase/members.sh) can read or write edits.
-- Visitors and other signed-in accounts get nothing. Who/when columns are
-- stamped by a trigger, so clients cannot forge them.

create table if not exists public.members (
  github_id bigint primary key,
  github_login text not null
);

create table if not exists public.paper_edits (
  doi text primary key check (doi <> '' and doi = lower(doi)),
  method text check (method in ('质性分析', '量化分析', '理论分析', '综述', '计算传播学')),
  method_by text,
  method_at timestamptz,
  tags text[],
  tags_by text,
  tags_at timestamptz,
  note text,
  note_by text,
  note_at timestamptz
);

-- 精读 list on journal pages. reading null means the AI default (a published
-- High paper is 精读); reading_rank orders the list within its journal.
alter table public.paper_edits add column if not exists reading boolean;
alter table public.paper_edits add column if not exists reading_rank integer check (reading_rank > 0);
alter table public.paper_edits add column if not exists reading_by text;
alter table public.paper_edits add column if not exists reading_at timestamptz;

-- GitHub numeric user id of the caller. auth.identities is written by Supabase
-- Auth, unlike user_metadata, which users can change themselves.
create or replace function public.current_github_id() returns bigint
language sql stable security definer set search_path = '' as $$
  select i.provider_id::bigint
  from auth.identities i
  where i.user_id = auth.uid() and i.provider = 'github'
  limit 1
$$;

create or replace function public.is_member() returns boolean
language sql stable security definer set search_path = '' as $$
  select exists (select 1 from public.members m where m.github_id = public.current_github_id())
$$;

create or replace function public.stamp_paper_edit() returns trigger
language plpgsql security definer set search_path = '' as $$
declare
  who text := (select m.github_login from public.members m where m.github_id = public.current_github_id());
  changed_method boolean := case when tg_op = 'INSERT' then new.method is not null else new.method is distinct from old.method end;
  changed_tags boolean := case when tg_op = 'INSERT' then new.tags is not null else new.tags is distinct from old.tags end;
  changed_note boolean := case when tg_op = 'INSERT' then new.note is not null else new.note is distinct from old.note end;
  changed_reading boolean := case when tg_op = 'INSERT' then new.reading is not null or new.reading_rank is not null
    else (new.reading, new.reading_rank) is distinct from (old.reading, old.reading_rank) end;
begin
  if changed_method then new.method_by := who; new.method_at := now();
  elsif tg_op = 'INSERT' then new.method_by := null; new.method_at := null;
  else new.method_by := old.method_by; new.method_at := old.method_at; end if;

  if changed_tags then new.tags_by := who; new.tags_at := now();
  elsif tg_op = 'INSERT' then new.tags_by := null; new.tags_at := null;
  else new.tags_by := old.tags_by; new.tags_at := old.tags_at; end if;

  if changed_note then new.note_by := who; new.note_at := now();
  elsif tg_op = 'INSERT' then new.note_by := null; new.note_at := null;
  else new.note_by := old.note_by; new.note_at := old.note_at; end if;

  if changed_reading then new.reading_by := who; new.reading_at := now();
  elsif tg_op = 'INSERT' then new.reading_by := null; new.reading_at := null;
  else new.reading_by := old.reading_by; new.reading_at := old.reading_at; end if;

  return new;
end
$$;

drop trigger if exists stamp_paper_edit on public.paper_edits;
create trigger stamp_paper_edit before insert or update on public.paper_edits
for each row execute function public.stamp_paper_edit();

alter table public.members enable row level security;
alter table public.paper_edits enable row level security;

-- members has no policies: not readable or writable through the API at all.
revoke all on public.members from anon, authenticated;
revoke all on public.paper_edits from anon;
-- Supabase grants API roles everything by default; keep only what the site uses.
-- TRUNCATE in particular would bypass RLS. RLS below limits the rest to members.
revoke delete, truncate, references, trigger on public.paper_edits from authenticated;
grant select, insert, update on public.paper_edits to authenticated;

drop policy if exists "members read edits" on public.paper_edits;
create policy "members read edits" on public.paper_edits
  for select to authenticated using (public.is_member());

drop policy if exists "members insert edits" on public.paper_edits;
create policy "members insert edits" on public.paper_edits
  for insert to authenticated with check (public.is_member());

drop policy if exists "members update edits" on public.paper_edits;
create policy "members update edits" on public.paper_edits
  for update to authenticated using (public.is_member()) with check (public.is_member());

-- Internal helpers are not part of the API; is_member is what the site calls.
revoke execute on function public.current_github_id() from public, anon, authenticated;
revoke execute on function public.stamp_paper_edit() from public, anon, authenticated;
revoke execute on function public.is_member() from public, anon;
grant execute on function public.is_member() to authenticated;

-- Keep-alive probe for the scheduled workflow: proves the database answered
-- without exposing any data.
create or replace function public.ping() returns boolean
language sql stable as $$ select true $$;
grant execute on function public.ping() to anon;

-- ============================================================================
--  우리 둘 · 커플 다이어리 v1.0 — Supabase 설정 SQL
--  Supabase 대시보드 → SQL Editor 에 통째로 붙여넣고 Run 하세요.
--  (여러 번 실행해도 안전합니다)
-- ============================================================================
--
--  구조
--   couple_state  : 커플 방 하나의 앱 상태 전체(data jsonb) + 버전(rev)
--   couple_rooms  : 6자리 초대 코드 → 방 ID
--   couple_members: (선택) 나중에 Supabase Auth를 켤 때 쓰는 멤버 표
--
--  앱은 Supabase Auth 로그인 없이 anon(publishable) 키로 접속합니다.
--  아래 기본 정책은 설정을 간단히 하기 위해 anon 키로 couple_state를
--  읽고 쓰게 합니다. 즉 **Supabase URL과 anon 키를 아는 사람**은 이 표를
--  조회할 수 있습니다. 두 값은 앱 설정과 초대 링크에만 담기므로,
--  초대 링크를 공개하지 말고 이 프로젝트에 다른 민감한 데이터를 두지 마세요.
--  더 강한 잠금이 필요하면 파일 맨 아래 [선택] Supabase Auth 잠금을 보세요.
-- ============================================================================

create extension if not exists pgcrypto;

-- ---------------------------------------------------------------- 상태 저장
create table if not exists public.couple_state (
  couple_id  uuid primary key,
  data       jsonb not null default '{}'::jsonb,
  rev        bigint not null default 0,
  updated_at timestamptz not null default now()
);

create index if not exists couple_state_updated_at_idx
  on public.couple_state (updated_at desc);

-- ---------------------------------------------------------------- 초대 코드
create table if not exists public.couple_rooms (
  code       text primary key,
  couple_id  uuid not null references public.couple_state(couple_id) on delete cascade,
  created_at timestamptz not null default now(),
  constraint couple_rooms_code_len check (char_length(code) between 4 and 12)
);

create index if not exists couple_rooms_couple_idx
  on public.couple_rooms (couple_id);

-- ---------------------------------------------------------------- 멤버(선택)
create table if not exists public.couple_members (
  couple_id  uuid not null references public.couple_state(couple_id) on delete cascade,
  user_id    uuid,
  role       text not null default 'partner',
  joined_at  timestamptz not null default now(),
  primary key (couple_id, user_id)
);

-- ---------------------------------------------------------------- RLS
alter table public.couple_state   enable row level security;
alter table public.couple_rooms   enable row level security;
alter table public.couple_members enable row level security;

-- anon 키로 쓰는 기본 정책: 방 ID(추측 불가능한 UUID)를 아는 기기만 접근.
drop policy if exists "couple_state_select" on public.couple_state;
drop policy if exists "couple_state_insert" on public.couple_state;
drop policy if exists "couple_state_update" on public.couple_state;
drop policy if exists "couple_state_delete" on public.couple_state;
create policy "couple_state_select" on public.couple_state
  for select to anon, authenticated using (true);
create policy "couple_state_insert" on public.couple_state
  for insert to anon, authenticated with check (true);
create policy "couple_state_update" on public.couple_state
  for update to anon, authenticated using (true) with check (true);

drop policy if exists "couple_rooms_select" on public.couple_rooms;
drop policy if exists "couple_rooms_insert" on public.couple_rooms;
drop policy if exists "couple_rooms_update" on public.couple_rooms;
drop policy if exists "couple_rooms_delete" on public.couple_rooms;
create policy "couple_rooms_select" on public.couple_rooms
  for select to anon, authenticated using (true);
create policy "couple_rooms_insert" on public.couple_rooms
  for insert to anon, authenticated with check (true);

drop policy if exists "couple_members_select" on public.couple_members;
drop policy if exists "couple_members_insert" on public.couple_members;
create policy "couple_members_select" on public.couple_members
  for select to authenticated using (user_id = auth.uid());
create policy "couple_members_insert" on public.couple_members
  for insert to authenticated with check (user_id = auth.uid());

-- ---------------------------------------------------------------- 권한
-- RLS 정책과 별개로 anon/authenticated 역할에 표 권한을 명시합니다.
grant usage on schema public to anon, authenticated;
grant select, insert, update on public.couple_state to anon, authenticated;
grant select, insert on public.couple_rooms to anon, authenticated;
grant select, insert on public.couple_members to authenticated;

-- ---------------------------------------------------------------- Realtime
-- couple_state 행이 바뀌면 두 사람의 앱에 즉시 전달됩니다.
do $$
begin
  if not exists (
    select 1 from pg_publication_tables
    where pubname = 'supabase_realtime'
      and schemaname = 'public'
      and tablename = 'couple_state'
  ) then
    alter publication supabase_realtime add table public.couple_state;
  end if;
end $$;

-- ---------------------------------------------------------------- 확인용
-- select couple_id, rev, updated_at, jsonb_array_length(data->'events') as events
--   from public.couple_state order by updated_at desc;

-- ============================================================================
--  [선택] Supabase Auth 로그인을 켰을 때의 강한 잠금
--  앱은 현재 Auth 로그인 없이 동작하므로 아래 정책은 그대로 켜면 안 됩니다.
--  Auth로 옮길 때 위의 anon 정책을 지우고 아래를 실행하세요.
--  (Realtime까지 Auth 사용자 기준으로 동작하려면 Supabase Realtime 권한 설정도 필요합니다.)
-- ============================================================================
-- create policy "couple_state_member_select" on public.couple_state
--   for select to authenticated using (
--     exists (select 1 from public.couple_members m
--             where m.couple_id = couple_state.couple_id and m.user_id = auth.uid())
--   );
-- create policy "couple_state_member_update" on public.couple_state
--   for update to authenticated using (
--     exists (select 1 from public.couple_members m
--             where m.couple_id = couple_state.couple_id and m.user_id = auth.uid())
--   ) with check (
--     exists (select 1 from public.couple_members m
--             where m.couple_id = couple_state.couple_id and m.user_id = auth.uid())
--   );
-- create policy "couple_members_read" on public.couple_members
--   for select to authenticated using (
--     exists (select 1 from public.couple_members m
--             where m.couple_id = couple_members.couple_id and m.user_id = auth.uid())
--   );

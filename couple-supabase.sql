-- =============================================================================
-- 우리 둘 · 커플 다이어리 v1.1.0 — Supabase 스키마
--   서버: https://ltksbnrgvqwjfqdrcmjf.supabase.co  (couple-diary 전용 프로젝트)
--   실행: Supabase 대시보드 → SQL Editor → 전체 붙여넣기 → Run (한 번만)
--
--   v1.0.2의 익명(anon) 방식(couple_rooms · couple_data · 초대 코드)을 없애고,
--   Supabase Auth 로 로그인한 계정(user_id)마다 couple_state 한 줄을 쓴다.
--   두 기기가 같은 계정으로 로그인하므로 한 줄을 함께 편집한다.
--   · Auth 설정: Authentication → Providers → Email 의 "Confirm email" 은 OFF
--     (가입 즉시 로그인 세션을 받아 바로 동기화하기 위함)
--   · 이 SQL은 이미 있는 표를 지우지 않는다. v1.0.2 스키마가 남아 있으면
--     public.couple_state_legacy 로 이름만 바꿔 보존하고 API에서는 숨긴다.
-- =============================================================================

-- 0) v1.0.2의 익명 테이블 정리 (있으면 지운다)
drop table if exists public.couple_data cascade;
drop table if exists public.couple_rooms cascade;

-- 0-1) 이전 스키마(couple_id · rev)의 couple_state 가 남아 있으면 데이터를 보존한 채 물러나게 한다.
do $$
declare
  legacy text := 'couple_state_legacy';
begin
  if exists (
    select 1 from information_schema.columns
    where table_schema = 'public' and table_name = 'couple_state' and column_name = 'couple_id'
  ) and not exists (
    select 1 from information_schema.columns
    where table_schema = 'public' and table_name = 'couple_state' and column_name = 'user_id'
  ) then
    if exists (select 1 from pg_tables where schemaname = 'public' and tablename = legacy) then
      legacy := 'couple_state_legacy_' || to_char(now(), 'YYYYMMDD_HH24MISS');
    end if;
    execute format('alter table public.couple_state rename to %I', legacy);
    begin
      execute format('alter publication supabase_realtime drop table public.%I', legacy);
    exception when undefined_object then null;
    end;
    execute format('alter table public.%I enable row level security', legacy);
    execute format('revoke all on public.%I from anon, authenticated', legacy);
    raise notice 'v1.0.2 테이블을 public.% 로 보존했습니다 (API에서는 숨김).', legacy;
  end if;
end $$;

-- 1) 상태 테이블 — 계정 1개당 1줄
create table if not exists public.couple_state (
  user_id    uuid primary key references auth.users(id) on delete cascade,
  data       jsonb       not null default '{}'::jsonb,
  updated_at timestamptz not null default now()
);

comment on table  public.couple_state is '우리 둘 v1.1.0 — 로그인 계정별 커플 다이어리 상태(JSON)';
comment on column public.couple_state.data is '앱 상태 전체(일정·할일·위시·리뷰·메모·사진 정보·설정·tombstones). 기기별 설정(테마·나는 누구)은 저장하지 않는다.';
comment on column public.couple_state.updated_at is '마지막 저장 시각 (트리거가 자동 갱신)';

-- 2) updated_at 자동 갱신
create or replace function public.touch_couple_state()
returns trigger
language plpgsql
as $$
begin
  new.updated_at := now();
  return new;
end;
$$;

drop trigger if exists trg_couple_state_touch on public.couple_state;
create trigger trg_couple_state_touch
  before insert or update on public.couple_state
  for each row execute function public.touch_couple_state();

-- 3) RLS — 로그인한 본인(공용 계정)의 한 줄만 읽고 쓸 수 있다
alter table public.couple_state enable row level security;

drop policy if exists "couple_state_own_row" on public.couple_state;
create policy "couple_state_own_row"
  on public.couple_state
  for all
  to authenticated
  using (auth.uid() = user_id)
  with check (auth.uid() = user_id);

-- 익명 키로는 아예 접근하지 못하게 막는다 (RLS와 별개로 한 겹 더)
revoke all on public.couple_state from anon;
grant select, insert, update, delete on public.couple_state to authenticated;

-- 4) Realtime — 두 기기가 몇 초 안에 서로의 저장을 받는다
alter table public.couple_state replica identity full;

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
exception
  when undefined_object then null;   -- supabase_realtime publication 이 없는 프로젝트
end $$;

-- 5) 확인 (Run 후 결과가 나오면 정상)
--    rls_enabled = true, 정책 1개, realtime 등록 1건이면 된다.
select c.relname as table_name,
       c.relrowsecurity as rls_enabled,
       (select count(*) from pg_policies p
         where p.schemaname = 'public' and p.tablename = 'couple_state') as policy_count,
       (select count(*) from pg_publication_tables t
         where t.pubname = 'supabase_realtime'
           and t.schemaname = 'public' and t.tablename = 'couple_state') as realtime_ok
from pg_class c
join pg_namespace n on n.oid = c.relnamespace
where n.nspname = 'public' and c.relname = 'couple_state';

-- 6) (선택) v1.0.2에 쓰던 기록을 새 계정으로 가져오기
--    위에서 보존한 public.couple_state_legacy 의 data 를 로그인 계정(user_id)의 한 줄로 옮긴다.
--    아래 이메일을 실제 로그인 이메일로 바꾼 뒤 주석을 풀고 실행하세요.
--    (보존 이름이 couple_state_legacy_20261206_2100 처럼 바뀌었다면 표 이름도 맞춰 주세요.)
--
-- insert into public.couple_state (user_id, data)
-- select u.id, l.data
-- from public.couple_state_legacy l
-- cross join auth.users u
-- where lower(u.email) = lower('you@example.com')
-- order by l.updated_at desc
-- limit 1
-- on conflict (user_id) do update set data = excluded.data, updated_at = now();

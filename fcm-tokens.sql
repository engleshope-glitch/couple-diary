-- ============================================================================
--  우리 둘 · 상대방 업데이트 푸시 알림 — FCM 토큰 표 (v1.1.8)
--
--  Supabase SQL Editor 에 통째로 붙여넣고 Run 하면 됩니다(한 번만).
--  기존 `couple_state` 표는 건드리지 않습니다 — 표를 새로 하나 더 만듭니다.
--
--  쓰는 곳
--    · Android 앱(v1.1.11)  : 로그인·알림 켜기 때 자기 FCM 토큰을 여기에 올린다(upsert).
--    · Edge Function        : `send-fcm-push` 가 이 표에서 **발신 기기를 뺀** 활성 토큰을 골라 푸시한다.
--
--  앱을 여러 개 붙일 수 있게 `app_id` 로 나눕니다(지금은 'couple-diary' 하나).
--  `user_id` 는 로그인 계정(auth.users) — 같은 서버를 다른 계정이 써도 서로의 기기로 가지 않는다.
-- ============================================================================

create extension if not exists pgcrypto;

create table if not exists public.fcm_tokens (
  id          uuid primary key default gen_random_uuid(),
  app_id      text        not null default 'couple-diary',
  user_id     uuid        not null references auth.users (id) on delete cascade,
  device_id   text        not null,
  device_name text        not null default '',
  platform    text        not null default 'android',
  fcm_token   text        not null,
  enabled     boolean     not null default true,
  created_at  timestamptz not null default now(),
  updated_at  timestamptz not null default now(),
  -- 한 기기(device_id)당 한 줄 — 앱이 다시 올리면 이 키로 덮어쓴다(on_conflict).
  unique (app_id, device_id)
);

create index if not exists fcm_tokens_lookup_idx
  on public.fcm_tokens (app_id, user_id)
  where enabled;

create index if not exists fcm_tokens_token_idx
  on public.fcm_tokens (fcm_token);

-- ------------------------------------------------------------------ RLS
alter table public.fcm_tokens enable row level security;

drop policy if exists fcm_tokens_select on public.fcm_tokens;
create policy fcm_tokens_select on public.fcm_tokens
  for select to authenticated
  using (user_id = auth.uid());

drop policy if exists fcm_tokens_insert on public.fcm_tokens;
create policy fcm_tokens_insert on public.fcm_tokens
  for insert to authenticated
  with check (user_id = auth.uid());

drop policy if exists fcm_tokens_update on public.fcm_tokens;
create policy fcm_tokens_update on public.fcm_tokens
  for update to authenticated
  using (user_id = auth.uid())
  with check (user_id = auth.uid());

drop policy if exists fcm_tokens_delete on public.fcm_tokens;
create policy fcm_tokens_delete on public.fcm_tokens
  for delete to authenticated
  using (user_id = auth.uid());

-- Edge Function 은 service_role 키로 읽는다(RLS 우회). 앱은 로그인 토큰으로 자기 줄만 쓴다.
grant select, insert, update, delete on public.fcm_tokens to authenticated;
grant all on public.fcm_tokens to service_role;

-- ------------------------------------------------------- updated_at 자동 갱신
create or replace function public.touch_fcm_tokens()
returns trigger
language plpgsql
as $$
begin
  new.updated_at := now();
  return new;
end;
$$;

drop trigger if exists fcm_tokens_touch on public.fcm_tokens;
create trigger fcm_tokens_touch
  before update on public.fcm_tokens
  for each row execute function public.touch_fcm_tokens();

-- ------------------------------------------------------------------ 확인
-- select app_id, device_id, device_name, enabled, updated_at from public.fcm_tokens order by updated_at desc;

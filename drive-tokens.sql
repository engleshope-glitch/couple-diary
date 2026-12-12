-- =============================================================================
-- 우리 둘 · 커플 다이어리 v1.1.9 — Google Drive Refresh Token 저장소
--   서버: https://ltksbnrgvqwjfqdrcmjf.supabase.co  (couple-diary 전용 프로젝트)
--   실행: Supabase 대시보드 → SQL Editor → 전체 붙여넣기 → Run (한 번만)
--
--   왜 필요한가
--   · 지금까지 웹/앱은 Google OAuth **Implicit Flow**(response_type=token)로 60분짜리
--     Access Token 만 받아 썼다. 60분이 지나면 다시 'Google 연결'을 눌러야 했고,
--     OAuth 동의 화면이 '테스트' 상태면 Refresh Token 도 7일 만료됐다.
--   · v1.1.9 부터는 **Authorization Code Flow**(access_type=offline)로 Refresh Token 을
--     받아 이 표에 두고, Supabase Edge Function `google-drive-oauth` 가 필요할 때마다
--     Access Token 을 새로 받아 앱에 내려 준다. 앱에는 Refresh Token 이 절대 내려가지 않는다.
--
--   두 기기(둘의 폰)가 함께 쓰는 방법
--   · 두 기기는 **같은 계정(같은 이메일)으로 로그인**한다(couple_state 와 같은 방식).
--     그래서 이 표도 user_id 하나에 Refresh Token 한 벌 — 한 기기에서 한 번 연결하면
--     다른 기기도 같은 줄을 통해 자동 갱신된 Access Token 을 받는다.
--
--   보안
--   · Refresh Token 은 Edge Function 이 AES-GCM 으로 **암호화해서** 넣는다(평문 저장 안 함).
--   · RLS 를 켜고 **정책을 하나도 두지 않는다** → anon/authenticated 키로는 읽을 수 없고,
--     service_role 키를 쓰는 Edge Function 만 접근한다. 브라우저·앱에 비밀이 내려가지 않는다.
--
--   이 SQL 은 기존 표(couple_state · fcm_tokens)를 건드리지 않는다. 새 표 하나만 더한다.
-- =============================================================================

-- 1) 표 — 계정 1개(둘의 공용 계정)당 1줄
create table if not exists public.google_drive_tokens (
  user_id          uuid primary key references auth.users(id) on delete cascade,
  refresh_token    text,                                    -- AES-GCM 암호문 (v1.iv.ct)
  access_token     text,                                    -- AES-GCM 암호문 (짧게 캐시)
  access_expires_at timestamptz,                            -- 캐시한 Access Token 만료 시각
  email            text,                                    -- 연결한 Google 계정(화면 표시용)
  scope            text,
  needs_reconnect  boolean     not null default false,       -- 구글이 refresh 를 거절(invalid_grant)
  last_error       text,
  connected_at     timestamptz not null default now(),
  updated_at       timestamptz not null default now()
);

comment on table  public.google_drive_tokens is '우리 둘 v1.1.9 — Google Drive OAuth Refresh Token(암호화) · 계정 1개당 1줄';
comment on column public.google_drive_tokens.refresh_token is 'Edge Function 만 읽는다. AES-GCM 암호문이라 표를 봐도 토큰 값은 알 수 없다.';
comment on column public.google_drive_tokens.needs_reconnect is 'true 면 다시 Google 연결이 필요하다(사용자가 액세스를 취소했거나 6개월 이상 미사용 등).';

-- 2) updated_at 자동 갱신
create or replace function public.touch_google_drive_tokens()
returns trigger
language plpgsql
as $$
begin
  new.updated_at := now();
  return new;
end;
$$;

drop trigger if exists trg_google_drive_tokens_touch on public.google_drive_tokens;
create trigger trg_google_drive_tokens_touch
  before insert or update on public.google_drive_tokens
  for each row execute function public.touch_google_drive_tokens();

-- 3) RLS — 정책 없음 = 클라이언트(anon·authenticated)는 아예 못 본다.
--    Edge Function 은 service_role 키를 쓰므로 RLS 를 통과한다.
alter table public.google_drive_tokens enable row level security;

revoke all on public.google_drive_tokens from anon;
revoke all on public.google_drive_tokens from authenticated;

-- 만약 예전에 이 이름의 표를 만들어 두었다면 위 create 는 건너뛰고 아래가 그대로 적용된다.
-- (컬럼이 빠져 있으면 오류가 나므로, 그때는 표를 지우고 다시 실행하세요.)

-- 4) 확인 — rls_enabled = true, policy_count = 0 이면 정상
select c.relname                       as table_name,
       c.relrowsecurity                as rls_enabled,
       (select count(*) from pg_policies p
         where p.schemaname = 'public' and p.tablename = 'google_drive_tokens') as policy_count,
       (select count(*) from information_schema.columns
         where table_schema = 'public' and table_name = 'google_drive_tokens')        as column_count
from pg_class c
join pg_namespace n on n.oid = c.relnamespace
where n.nspname = 'public' and c.relname = 'google_drive_tokens';

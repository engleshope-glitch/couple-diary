# Google Drive 자동 갱신 — 1회 설정 가이드

우리 둘 **v1.1.9(웹) / v1.1.12(앱)** 부터 사진(Google Drive) 연결이 **한 번만 하면 계속** 됩니다.

- 예전: 60분마다 다시 ‘Google 연결’을 눌러야 했고, OAuth 동의 화면이 **테스트** 상태면 Refresh Token 이 **7일**마다 만료됐습니다.
- 지금: **Authorization Code Flow**(`access_type=offline`)로 받은 **Refresh Token** 을 전용 Supabase(`ltksbnrgvqwjfqdrcmjf`)의 `google_drive_tokens` 표에 **암호화해서** 두고, 필요할 때마다 **Edge Function `google-drive-oauth`** 가 Access Token 을 새로 받아 앱에 내려 줍니다.
- Refresh Token·`GOOGLE_CLIENT_SECRET` 은 **브라우저/앱으로 절대 내려가지 않습니다.** 앱이 받는 것은 60분짜리 Access Token 과 연결 상태(이메일·만료 시각)뿐입니다.
- **둘의 폰 두 대가 같은 계정으로 로그인**해 있으므로, **한 사람이 한 번만 연결**하면 두 기기 모두 자동 갱신됩니다.

아래 세 단계만 하면 끝입니다. (한 번만 · 약 15분)

| 단계 | 하는 곳 | 해야 할 일 |
| --- | --- | --- |
| ① | Google Cloud Console | 승인된 리디렉션 URI 2개 추가 + OAuth 동의 화면 **프로덕션 게시** |
| ② | Supabase (SQL Editor) | `drive-tokens.sql` 실행 (표 하나 추가) |
| ③ | Supabase (Secrets · Edge Functions) | `GOOGLE_CLIENT_ID` · `GOOGLE_CLIENT_SECRET` 등록, `google-drive-oauth` 배포 |

---

## ① Google Cloud Console

### 1-1. OAuth 클라이언트에 리디렉션 URI 추가

앱에 들어 있는 기본 클라이언트 ID 는 **일정수첩·가계부와 같은 웹 애플리케이션 클라이언트**입니다.

```
1035873579295-r59plmgjokvp48kdruqh8a7lnkckb58h.apps.googleusercontent.com
```

1. <https://console.cloud.google.com/apis/credentials> → 위 클라이언트 ID 를 클릭 (없으면 같은 프로젝트에서 **사용자 인증 정보 만들기 → OAuth 클라이언트 ID → 웹 애플리케이션**)
2. **승인된 리디렉션 URI** 에 아래 **두 줄을 그대로** 추가하고 **저장**

```
https://engleshope-glitch.github.io/couple-diary/
http://127.0.0.1:8765/oauth2redirect
```

- 첫 줄 = **웹(PC·폰 브라우저·홈 화면 앱)** 이 돌아오는 주소
- 둘째 줄 = **Android 앱** 이 돌아오는 주소 (앱 안의 작은 로컬 서버. v1.1.12 가 씁니다)
- 로컬에서 시험해 볼 때만 `http://localhost:8000/` 처럼 포트가 다른 주소를 하나 더 넣어도 됩니다.
  (Edge Function 은 `localhost`·`127.0.0.1` 은 포트와 상관없이 허용합니다.)
- 주소는 **끝의 `/` 까지** 정확히 같아야 합니다. `…/couple-diary` 처럼 `/` 를 빼면 `redirect_uri_mismatch` 가 납니다.

### 1-2. OAuth 동의 화면을 ‘프로덕션’으로 게시 (7일 만료 없애기)

1. <https://console.cloud.google.com/apis/credentials/consent>
2. **게시 상태**가 `테스트` 로 보이면 → **앱 게시(Publish)** → 확인
3. 상태가 `프로덕션` 이 되면 Refresh Token 이 7일마다 만료되지 않습니다.

> - Drive 범위(`…/auth/drive`)는 Google 이 **민감/제한 범위**로 분류합니다. 게시하면 사용자에게 “확인되지 않은 앱” 경고가 한 번 뜰 수 있습니다(고급 → 계속). 우리 둘처럼 소수만 쓰는 앱은 그대로 써도 되고, 경고를 없애려면 Google 의 **앱 확인(App verification)** 을 신청하면 됩니다(필수 아님).
> - **테스트** 상태로 두면 새로 연결해도 Refresh Token 이 **7일 뒤**에 죽습니다. 그러면 앱이 “Google 다시 연결”을 안내합니다.
> - 한 번 연결한 뒤 6개월 넘게 쓰지 않거나, Google 계정 보안 설정에서 액세스를 취소하면 Refresh Token 은 폐기됩니다(이때도 앱이 다시 연결을 안내합니다).

- 선택: 프로젝트에서 **Google Drive API** 가 사용 설정돼 있어야 합니다 → <https://console.cloud.google.com/apis/library/drive.googleapis.com>

---

## ② Supabase — 표 만들기 (SQL 한 번)

1. <https://supabase.com/dashboard/project/ltksbnrgvqwjfqdrcmjf/sql/new>
2. 이 폴더의 **`drive-tokens.sql`** 전체를 붙여넣고 **Run**
3. 맨 아래 결과가 `google_drive_tokens | true | 0 | 13` 처럼 나오면 정상
   (`rls_enabled = true`, `policy_count = 0` — 정책이 없는 것이 의도된 상태입니다. service_role 키를 쓰는 Edge Function 만 접근)

만든 표:

| 컬럼 | 뜻 |
| --- | --- |
| `user_id` | 둘의 공용 계정(로그인 계정) 1개당 1줄 |
| `refresh_token` | AES-GCM 암호문(`v1.…`) — 평문 아님 |
| `access_token` · `access_expires_at` | 짧게 캐시하는 Access Token (역시 암호문) |
| `email` | 연결한 Google 계정(화면 표시용) |
| `needs_reconnect` | 구글이 갱신을 거절한 상태 → 앱이 ‘다시 연결’ 안내 |

---

## ③ Supabase — Secrets 등록 + Edge Function 배포

### 3-1. Secrets

**Dashboard 로 하기**

<https://supabase.com/dashboard/project/ltksbnrgvqwjfqdrcmjf/functions/secrets> →
**Add new secret** 로 아래를 넣습니다.

| 이름 | 값 |
| --- | --- |
| `GOOGLE_CLIENT_ID` | `1035873579295-r59plmgjokvp48kdruqh8a7lnkckb58h.apps.googleusercontent.com` |
| `GOOGLE_CLIENT_SECRET` | Google Cloud Console → 같은 OAuth 클라이언트의 **클라이언트 보안 비밀번호** |

선택(안 넣어도 됩니다):

| 이름 | 값 |
| --- | --- |
| `DRIVE_REDIRECT_URIS` | 추가로 허용할 리디렉션 주소(쉼표 구분). 기본값은 `https://engleshope-glitch.github.io/couple-diary/` 이고 localhost 는 항상 허용 |
| `DRIVE_TOKEN_ENC_KEY` | 토큰 암호화 키. 비우면 `SERVICE_ROLE_KEY` 에서 유도합니다 |
| `DRIVE_ALLOWED_ORIGINS` | CORS 허용 출처. 기본 `*` |

**CLI 로 하기** (Supabase CLI 가 있을 때)

```bash
supabase login
supabase secrets set \
  GOOGLE_CLIENT_ID=1035873579295-r59plmgjokvp48kdruqh8a7lnkckb58h.apps.googleusercontent.com \
  GOOGLE_CLIENT_SECRET=여기에_클라이언트_보안_비밀번호 \
  --project-ref ltksbnrgvqwjfqdrcmjf
```

### 3-2. Edge Function 배포

**CLI (권장)**

```bash
# 이 폴더(couple-diary)에서 — supabase/functions/google-drive-oauth/index.ts 가 그대로 올라갑니다
supabase functions deploy google-drive-oauth --project-ref ltksbnrgvqwjfqdrcmjf
```

**Dashboard 로 하기** (CLI 없이)

1. <https://supabase.com/dashboard/project/ltksbnrgvqwjfqdrcmjf/functions> → **Deploy a new function**
2. 이름을 정확히 **`google-drive-oauth`** 로
3. `supabase/functions/google-drive-oauth/index.ts` 내용을 그대로 붙여넣고 **Deploy**
   (`index_test.ts` 는 올리지 않아도 됩니다)

### 3-3. 배포 확인

브라우저에서 아래 주소를 열면 **`{"ok":true,"service":"google-drive-oauth","version":"1.1.9"}`** 가 보여야 합니다.

```
https://ltksbnrgvqwjfqdrcmjf.supabase.co/functions/v1/google-drive-oauth
```

이어서 앱에서 확인:

1. **설정 → 📸 사진 · Google Drive** → `Google 연결` (한 번)
2. Google 계정 선택 → **허용** (Drive 액세스 동의)
3. 앱으로 돌아오면 상태가 **`Google 연결됨 · 자동 갱신 · 두사람@gmail.com`** 으로 바뀝니다
4. 다른 기기(같은 계정으로 로그인한 폰)에서 앱을 열면 **연결 버튼을 누르지 않아도** 사진이 보입니다

> v1.1.9 이전에 연결해 둔 기기는 60분짜리 토큰만 있어서 서버에 Refresh Token 이 없습니다.
> **한 번만** ‘Google 연결’을 다시 눌러 주세요(그 뒤로는 자동).

---

## 문제가 생기면

| 화면에 보이는 것 | 원인 | 해결 |
| --- | --- | --- |
| `redirect_uri_mismatch` | ①-1 의 리디렉션 URI 가 빠졌거나 끝 `/` 가 다름 | 콘솔에 두 주소를 **똑같이** 넣고 저장. 반영에 몇 분 걸릴 수 있음 |
| `서버 설정 필요 — Drive-자동갱신-설정.md` | Secrets 없음 / 함수 미배포 / `drive-tokens.sql` 미실행 | ②③ 을 차례로 확인. 함수 주소를 열어 `not_configured` 메시지를 읽으면 어느 단계인지 나옵니다 |
| `둘의 동기화(이메일 로그인)를 먼저 해 주세요` | 앱에 로그인하지 않음 | 설정 → 💑 둘의 실시간 동기화 에서 로그인 (두 기기 같은 계정) |
| `invalid_client` / `unauthorized_client` | `GOOGLE_CLIENT_SECRET` 값이 틀림 | 콘솔에서 보안 비밀번호를 다시 복사해 Secret 갱신 |
| `Google 연결이 만료되었습니다 · 다시 연결` | 사용자가 액세스를 취소했거나 6개월 미사용, 또는 테스트 상태 7일 만료 | 사진 화면에서 **Google 다시 연결** (프로덕션 게시하면 7일 만료는 사라집니다) |
| 7일마다 다시 연결하라고 함 | 동의 화면이 아직 `테스트` | ①-2 **앱 게시** |
| 사진이 안 보이고 ‘Drive 연결’만 보임 | 로그인은 됐는데 서버 연결이 없음 | 사진 탭 → **Google 연결** 한 번 |

## 참고 — 무엇이 어디에 저장되나

- **Refresh Token**: Supabase `google_drive_tokens.refresh_token` (AES-GCM 암호문) — Edge Function 만 읽음
- **Access Token(60분)**: 기기의 `sessionStorage` 에만. 앱을 닫으면 사라지고, 다시 열면 서버가 새로 발급
- **`GOOGLE_CLIENT_SECRET`**: Supabase Secrets (서버 환경변수) — 브라우저·APK 어디에도 없음
- **사진 파일**: 지금처럼 Google Drive 의 커플 공유 폴더 (용량·소유권 그대로)

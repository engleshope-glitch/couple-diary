# 🔔 상대방 업데이트 푸시(FCM) 설정 — 한 번만 하면 됩니다

우리 둘 v1.1.8(웹) · v1.1.11(앱)부터는 **상대가 저장하면 Firebase 푸시(FCM)** 로 폰에 바로 알림이 옵니다.
15분마다 폰이 서버를 들여다보던 방식(WorkManager)은 쓰지 않습니다.

```
[웹/앱에서 저장] → couple_state(저장) → Edge Function `send-fcm-push`
        → Firebase Cloud Messaging(HTTP v1) → 상대 폰(발신 기기 제외)
```

준비물은 네 가지입니다.

| # | 무엇 | 어디서 |
| --- | --- | --- |
| 1 | Firebase 프로젝트 + Android 앱 등록 → `google-services.json` | Firebase 콘솔 |
| 2 | `fcm_tokens` 표 (SQL) | Supabase SQL Editor |
| 3 | 서비스 계정 키 JSON → Secret `FCM_SERVICE_ACCOUNT` | Firebase 콘솔 → Supabase |
| 4 | Edge Function `send-fcm-push` 배포 | Supabase |

---

## 1. Firebase 프로젝트 · `google-services.json`

1. <https://console.firebase.google.com> → **프로젝트 추가**(이름 예: `our-two`).
2. 프로젝트 안에서 **앱 추가 → Android**
   - **Android 패키지 이름: `com.couplediary.ourtwo`** (정확히 이 값)
   - 앱 닉네임(선택): `우리 둘`
   - 디버그 서명 인증서 SHA-1 은 넣지 않아도 됩니다(로그인·전화 인증을 쓰지 않아요).
3. **`google-services.json` 다운로드** → `deliverables/couple-diary-app/app/google-services.json` 에 넣습니다.
   - 이 파일이 있어야 Gradle 이 Firebase 플러그인을 켜고 APK 에 FCM 설정이 들어갑니다.
   - 파일이 없으면 빌드는 되지만 **푸시를 받지 못합니다**(앱의 나머지 기능은 그대로).
4. Firebase 콘솔 → **빌드 → Cloud Messaging** 에서 **Firebase Cloud Messaging API (V1)** 가 사용 설정됐는지 확인.
   (새 프로젝트는 기본 사용 설정입니다. 꺼져 있으면 `사용 설정` 을 누릅니다.)

## 2. `fcm_tokens` 표 만들기

Supabase 대시보드 → **SQL Editor** → `deliverables/couple-diary/fcm-tokens.sql` 전체를 붙여넣고 **Run**.

- 표 하나(`public.fcm_tokens`)를 새로 만듭니다. **기존 `couple_state` 는 건드리지 않습니다.**
- `app_id` 로 앱을 나눠 두었으니, 나중에 다른 앱도 같은 표·같은 함수를 쓸 수 있습니다.
- RLS: 로그인한 사용자는 **자기 줄만** 읽고 씁니다. Edge Function 은 service_role 키로 읽습니다.

## 3. 서비스 계정 키 → Secret

1. Firebase 콘솔 → ⚙ **프로젝트 설정 → 서비스 계정** → **새 비공개 키 생성** → JSON 파일 저장.
2. Supabase 대시보드 → **Project Settings → Edge Functions → Secrets**(또는 CLI)에 넣습니다.

```bash
# Supabase CLI 를 쓸 때
supabase secrets set FCM_SERVICE_ACCOUNT="$(cat path/to/service-account.json)"
```

대시보드에서 직접 넣을 때는 **JSON 파일 내용 전체를 한 줄 그대로** `FCM_SERVICE_ACCOUNT` 값에 붙여넣으면 됩니다.
(`private_key` 의 `\n` 이 문자로 남아도 함수가 알아서 고칩니다.)

> 이 키는 푸시를 보낼 수 있는 비밀 값입니다. 저장소에 올리지 마세요.

## 4. Edge Function 배포

```bash
# 저장소 루트에서 (Supabase CLI 로그인·프로젝트 연결 후)
supabase functions deploy send-fcm-push
```

- 함수는 `deliverables/couple-diary/supabase/functions/send-fcm-push/index.ts` 입니다.
- 기본값 그대로 **JWT 검증 ON**(로그인한 사용자만 호출)으로 두세요. 웹앱이 로그인 토큰을 달고 부릅니다.
- 배포 주소: `https://ltksbnrgvqwjfqdrcmjf.supabase.co/functions/v1/send-fcm-push`

## 5. 확인

1. 폰에 새 APK(v1.1.11) 설치 → 같은 계정으로 로그인.
2. 앱 ⚙ 설정 → **🔔 상대방 업데이트 알림** 이 **켜짐** 인지 확인(처음엔 알림 권한을 물어봅니다).
3. Supabase → Table editor → `fcm_tokens` 에 그 폰의 줄이 생겼는지 확인(`enabled = true`).
4. **다른 기기**(PC 웹 등)에서 일정 하나를 추가/수정 → 몇 초 안에 폰 상단에
   `💑 새 업데이트 · {기기}에서 일정 '…' 추가` 알림이 옵니다.
5. 같은 폰 앱 안에서 저장한 것은 알림이 오지 않아야 정상입니다(발신 `device_id` 제외).

### 잘 안 될 때

| 증상 | 확인 |
| --- | --- |
| 알림이 전혀 없음 | `fcm_tokens` 에 줄이 있나 · `enabled=true` 인가 · 알림 권한 허용됐나 |
| 함수가 503 `FCM_SERVICE_ACCOUNT Secret 이 없어요` | 3번 Secret 이름·값 확인 후 함수 재배포 |
| 함수가 401 | 웹앱에서 로그아웃/로그인 후 다시 저장(토큰 만료) |
| `UNREGISTERED` 로 실패 | 앱 재설치로 토큰이 바뀐 것 — 그 줄은 자동으로 `enabled=false` 가 됩니다. 앱을 열면 새 토큰이 다시 올라갑니다 |
| 저장은 되는데 함수 호출이 안 보임 | 함수 미배포여도 **저장은 정상**입니다(웹은 조용히 넘어감). 4번 배포 확인 |

## 웹만 쓰는 경우

브라우저는 FCM 토큰을 등록하지 않습니다(폰 앱만 알림을 받습니다).
웹은 **저장할 때 함수를 부르는 쪽**이고, 함수가 없거나 실패해도 저장은 절대 실패하지 않습니다.

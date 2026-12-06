# 💑 우리 둘 · 커플 다이어리 v1.0

김진현 님과 여자친구분이 함께 쓰는 **일정 · 할일/위시 · 숙소·장소 리뷰 · 사진 · 메모** 앱입니다.
`index.html` 한 파일로 동작하고, 빌드 과정이 없습니다. GitHub Pages에 올리면 폰 홈 화면에 설치해 앱처럼 쓸 수 있습니다.

- 앱: `index.html`
- 배포 예: `https://engleshope-glitch.github.io/couple-diary/`
- 저장: 이 기기 `localStorage`(`jinhyun.couple.v1`) + (선택) Supabase 실시간 동기화
- 사진: Google Drive의 커플 공유 폴더

---

## 1. 5분 설정

### ① GitHub Pages에 올리기

이 폴더(`couple-diary/`)의 파일을 그대로 저장소 루트에 올리고 **Settings → Pages → Deploy from a branch → main / (root)** 로 지정합니다.
`index.html` · `manifest.webmanifest` · `sw.js` · `icons/` 가 같은 위치에 있으면 됩니다.

> `file://`로 열면 Google 로그인·서비스 워커가 동작하지 않습니다. `https://…github.io/…/` 또는 `http://localhost:…/`로 열어 주세요.

### ② Supabase (둘의 실시간 동기화)

1. [supabase.com](https://supabase.com)에서 새 프로젝트를 만듭니다.
2. **SQL Editor**에 `couple-supabase.sql` 전체를 붙여넣고 **Run**.
3. **Project Settings → API**에서 `Project URL`과 `anon public` 키를 복사합니다.
4. 앱 → ⚙️ 설정 → **둘의 실시간 동기화**에 두 값을 넣고 **새 방 만들기**.
5. 6자리 초대 코드가 생기면 **초대 링크 복사**로 상대에게 보냅니다.
   상대는 링크를 열고 **연결 / 저장**만 누르면 같은 방에 들어옵니다.

- 두 사람이 같은 방을 쓰면 일정·할일·위시·리뷰·메모·사진 설명·D-day·일정 분류·공유 폴더 ID가 함께 보입니다.
- Realtime WebSocket이 막히는 환경에서는 20초 폴링 + 화면 복귀/포커스 시 동기화로 자동 대체됩니다.
- 저장은 0.9초 디바운스, 항목별 `updatedAt` 병합 + 삭제 tombstone으로 서로 덮어쓰는 일을 줄였습니다.

> **보안 메모**: 앱은 Supabase Auth 로그인 없이 `anon` 키로 접속합니다. 기본 SQL은 설정을 간단히 하기 위해 anon 키로 표를 읽고 쓰게 하므로, **Supabase URL과 anon 키를 아는 사람**은 이 방의 데이터를 조회할 수 있습니다. 두 값은 앱 설정과 초대 링크에만 담기니, **초대 링크를 공개 게시하지 말고** 이 Supabase 프로젝트에 다른 민감한 데이터를 두지 마세요. 더 강한 잠금이 필요하면 SQL 아래쪽의 `[선택] Supabase Auth 잠금` 주석을 참고하세요.

> 설정 → **이 기기에서 나는** 에서 각자 자기 이름을 골라 두세요. 사진 “올린 사람”과 새 리뷰 작성자가 그 이름으로 기록됩니다(이 값은 기기마다 따로 저장).

### ③ Google Drive 사진 폴더

1. Google Drive에서 폴더를 하나 만들고 이름을 `우리 둘 사진` 등으로 정합니다.
2. 폴더를 오른쪽 클릭 → **공유** → 상대 Gmail을 **편집자**로 추가합니다.
3. 폴더를 열고 주소창의 `https://drive.google.com/drive/folders/…` 주소를 복사합니다.
4. 앱 → 📸 사진 → **📁 폴더** → 주소를 붙여넣거나 **📂 내 폴더에서 고르기**로 선택하고 저장.
5. **Google 연결**을 눌러 각자 자기 Google 계정으로 로그인합니다.
   (로그인 팝업은 **버튼을 눌렀을 때만** 열립니다. 앱을 열 때 자동으로 뜨지 않습니다.)
6. 폴더 ID는 Supabase로 상대에게도 전달되므로, 한 사람만 폴더를 정해도 됩니다.

#### Google Cloud 설정 (한 번만)

기본 클라이언트 ID는 일정수첩에서 쓰는
`1035873579295-r59plmgjokvp48kdruqh8a7lnkckb58h.apps.googleusercontent.com` 입니다.
이 클라이언트를 그대로 쓰려면 Google Cloud 콘솔에서 아래를 확인하세요.

- **API 및 서비스 → 라이브러리 → Google Drive API** 사용 설정
- **OAuth 동의 화면 → 범위**에 `https://www.googleapis.com/auth/drive` 추가
  (사진 읽기·업로드·휴지통 이동에 필요합니다. `drive.file`만으로는 상대가 올린 파일이 보이지 않을 수 있습니다.)
- **사용자 인증 정보 → OAuth 클라이언트 → 승인된 리디렉션 URI**에
  - `https://engleshope-glitch.github.io/couple-diary/`
  - 필요하면 `http://localhost:8000/`
- 동의 화면이 **테스트** 상태라면 두 사람의 Gmail을 **테스트 사용자**에 추가

다른 클라이언트를 쓰려면 앱 → 설정 → 사진 → **고급 · Google OAuth 클라이언트 ID**에서 바꿀 수 있습니다.

> Google 로그인 토큰은 약 1시간 유효합니다. 만료되면 사진 화면의 **Google 다시 연결**을 한 번 눌러 주세요(자동 팝업 없음).

---

## 2. 화면

| 탭 | 내용 |
| --- | --- |
| 📅 일정 | 월간 달력, **날짜 칸 더블터치/더블클릭 → 그 날짜로 일정 추가**, `< 연월 >` + **[오늘날짜] 네모 버튼**, 오늘 칸 파스텔 강조, **여러 날 일정 연속 막대**, 분류·참여자 필터, 그날 일정 목록, 다가오는 아이들 일정·데이트 |
| ✅ 할일·위시 | 진행률, 빠른 추가, 완료 체크, 담당자 필터 / 위시리스트 → **다녀왔어요 → 리뷰 쓰기** |
| 🏨 장소 리뷰 | 숙소·맛집·카페·나들이 기록. 검색, 종류 필터, 별점·재방문·방문일·지역·메모·작성자 |
| 📸 사진 | Google Drive 공유 폴더의 사진 그리드, **멀티 업로드(진행률)**, 썸네일, **크게 보기(라이트박스)·다운로드·설명·삭제(휴지통)**, 올린 사람 필터 |
| 📝 메모 | 파스텔 카드(피치·라벤더·민트·버터), 📌 고정, 검색, 수정·삭제 |
| ⚙️ 설정 | 이름·호칭, 일정 분류 관리, D-day, 테마, 사진 화질, Google/Drive, Supabase 동기화, JSON 백업, 홈 화면 추가 |

- 상단 **D-day 배너**: 사귄 날(D+n)·여행·생일(D-n)을 여러 개 등록, 📌 고정, 폰은 옆으로 넘김 / PC는 4개까지.
- 처음 열면 **예시 데이터**(일정 6 · 할일 5 · 위시 4 · 리뷰 4 · 메모 4 · D-day 3)가 채워집니다. 설정 → **전부 비우기**로 지웁니다.
- **🔍 전체 검색**(상단 돋보기): 일정·D-day·할일·위시·리뷰·메모·사진(파일명/설명)을 한 번에. 종류 칩으로 좁힐 수 있습니다.
- **일정 분류**: 설정에서 이름·아이콘·색을 바꾸고 새 분류를 만들 수 있어요(최대 12개). 분류를 지우면 그 일정은 **기타**로 이동합니다.
- **다일 일정**: 일정 수정 → 종료일을 넣으면 달력에 이어지는 막대로 표시됩니다. 주가 바뀌어도 잘린 막대가 이어집니다.

### 달력 조작

- **한 번 터치** = 날짜 선택
- **같은 날짜를 380ms 안에 두 번 터치/클릭** = 그 날짜로 일정 추가
- **두 손가락 핀치 줌** = 그대로 유지됩니다. 날짜 칸에만 `touch-action: manipulation`을 적용했고,
  `user-scalable=no` · `maximum-scale=1`은 **쓰지 않았습니다.**

---

## 3. 저장·백업

```js
{
  version: 2,
  meta: { createdAt, updatedAt, settingsUpdatedAt, sample, welcome, rev },
  settings: {
    title, personA, personB, personTogether, personKids, me,
    theme, hideDone, photoQuality,
    googleClientId,
    driveFolder: { id, name, url },
    supabase: { url, anonKey, coupleId, code, shareFolder }
  },
  cats: [{ key, label, emoji, color }],
  ddays: [{ id, emoji, label, date, mode, repeat, pinned, note, createdAt, updatedAt }],
  events: [{ id, date, end, time, title, cat, who, memo, createdAt, updatedAt }],
  todos, wishes, reviews, notes,
  photos: [{ id, fileId, name, mime, size, w, h, desc, by, takenAt, createdAt, updatedAt }],
  tombstones: { [id]: "삭제시각" }
}
```

- `events.end`이 비어 있으면 하루 일정, 값이 있으면 그날까지 이어지는 일정입니다.
- 사진 **파일 자체는 Drive**에 있고, 앱에는 목록·설명·올린이만 저장됩니다. JSON 백업에도 설명만 들어갑니다.
- 백업: 설정 → **JSON 내보내기**. 불러오기: **불러오기**(v0.1 백업도 자동으로 v2로 변환).
- 저장 키를 v0.1과 같은 `jinhyun.couple.v1`로 유지해, 기존 초안 데이터가 그대로 올라옵니다.

---

## 4. 오프라인 · 설치

- `sw.js`가 앱 셸(`./`, `index.html`, manifest, 아이콘)을 캐시합니다.
- 비행기 모드/오프라인에서도 앱이 열리고, 편집 내용은 이 기기에 저장됩니다.
- 인터넷이 돌아오면 Supabase와 다시 맞춥니다.
- 폰 브라우저 메뉴 → **홈 화면에 추가** (Chrome·삼성 인터넷). PC Chrome은 주소창의 설치 아이콘.

---

## 5. 파일

```
couple-diary/
├─ index.html              앱 전체 (HTML/CSS/JS, 외부 라이브러리 없음)
├─ manifest.webmanifest    PWA 매니페스트
├─ sw.js                   오프라인 캐시 (상대 경로 ./)
├─ couple-supabase.sql     테이블·RLS·Realtime·초대 코드 SQL
├─ icons/
│  ├─ icon.svg
│  ├─ icon-192.png · icon-512.png
│  ├─ icon-maskable-512.png
│  └─ apple-touch-icon.png
├─ README.md
├─ 변경사항-v1.0.md
└─ qa/
   ├─ run_qa.py            Chromium E2E (137개 검사)
   ├─ 결과.md              최근 실행 결과
   └─ screenshots/         390/360/1024 · 라이트/다크 · 사진/검색/설정
```

---

## 6. 검사

```bash
cd couple-diary
python3 -m pip install playwright pillow
python3 -m playwright install chromium
python3 -u qa/run_qa.py
```

- 390/360 모바일, 1024 PC, 라이트/다크, 사진 탭, Google 팝업 자동 미실행, 폴더 URL 파싱,
  Supabase 모킹 동기화(Realtime·폴링·병합), 달력 더블터치·핀치 메타·`[오늘]`·오늘 강조·다일 막대·분류 관리,
  5종 통합 검색, 검색창 높이 고정, PWA 정합성, 오프라인, XSS, 콘솔 오류 0건을 확인합니다.
- Google Drive·Supabase는 실제 키 대신 네트워크 모킹으로 **코드 경로**를 검증했습니다.
  실제 Google 로그인·Drive 업로드·Supabase 저장은 위 설정을 마친 뒤 실기기에서 한 번 확인해 주세요.

---

## 7. 알려진 제약

- Google 로그인은 implicit(팝업) 방식이라 **1시간마다 다시 연결**해야 합니다(자동 팝업 금지 요구에 맞춘 선택).
- Drive 썸네일 `<img>`는 그 브라우저가 Google에 로그인되어 있어야 보입니다. 안 보이면 🖼️ 자리표시자가 나오고, 앱 기능은 그대로 동작합니다.
- 상대가 올린 사진의 **올린 사람**은 그 사람 기기에서 메타데이터가 동기화된 뒤 정확히 표시됩니다.
- iOS 홈 화면 앱은 백그라운드 동기화가 제한적이라, 앱을 다시 열 때 최신 상태를 받습니다.
- Supabase 기본 RLS는 “URL과 anon 키를 아는 사람만” 접근하는 방식입니다. 초대 링크를 공개 게시하지 마세요.

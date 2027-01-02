/* 우리 둘 · 커플 다이어리 — 오프라인 우선 서비스 워커 (상대 경로 ./)
   v1.2.4 — 지출 카테고리 아이콘(이모지) 변경·추가: 카테고리 관리의 추가·수정 모달에 큰 미리보기 · 추천 이모지 40개 그리드 · 직접 입력칸 · 빠른 입력 칩·수정 모달·목록·요약 카드에 바로 반영 · 캐시 갱신.
   v1.2.3 — 공용 지출 「누가 냈나요?」 버튼·힌트·요약 배지의 「나 / 상대」를 두 사람 이름(진현 · 희연)으로 표시 · 캐시 갱신.
   v1.2.2 — 뒤로가기 2번 종료 가드: 페이지 로드 때 pushState 금지 · 실제 사용자 입력(e.isTrusted)에서만 { __dbExit: 1, t: 1 } 가드를 새로 쌓음(삼성 인터넷·Android Chrome 의 skippable 히스토리 엔트리 대응) · 캐시 갱신.
   v1.2.1 — 뒤로가기 2번 종료 가드 공통 사양 정비: 첫 뒤로가기에 가드 { __dbExit: 1 } 재설치 + 토스트 '한 번 더 누르면 종료됩니다'(2초) · 2초 안 두 번째 뒤로가기는 history.back() 으로 종료 · 캐시 갱신.
   v1.2.0 — PC(≥900px) 전용 2열 대시보드: 셸 최대 1160px · 공용 지출 왼쪽(정산 요약·카테고리 비중)/오른쪽(빠른 입력·검색/필터 내역·월별 추이) · 모바일(<900px)은 v1.1.28 그대로.
   v1.1.28 — 빠른 지출 입력 금액칸에서 ₩ 접두어를 빼고 placeholder 「금액」 하나만 보이게 정리 · 일반 입력칸과 같은 좌우 패딩(14px).
   v1.1.27 — 빠른 지출 입력 디자인 개편: 금액·항목명·날짜 한 줄(모바일 금액+날짜/항목명) · 카테고리 이중 점 제거 · 관리 라벨 우측 · 4버튼 세그먼트(44px) · 모드별 짧은 힌트 · 메모+기록하기 하단 줄.
   v1.1.26 — 공용 지출 「누가 냈나요?」 4버튼(반반 · 나 · 상대 · 특정 금액)만 · 낸 사람 선택칸 제거 · 특정 금액은 내가 낸 금액 입력 · 정산 줄 제거.
   v1.1.25 — 공용 지출 정산 4종(반반 · 나 · 상대 · 특정 금액) · 총 지출·각자 낸 금액 한눈에.
   v1.1.24 — 공용 지출 카테고리 관리(추가·이름/색 변경·삭제 → 기타로 이동) · expenseCategories 를 couple_state.data 에 함께 저장.
   v1.1.23 — 공용 지출 탭(월간 마감 카드·빠른 입력·이번 달 목록·월별 추이) · expenses 를 couple_state.data 에 함께 저장.
   v1.1.22 — D-day 카드와 '다가오는 기념일' 나란히(2열) · 달력 한 달 전체가 폰 한 화면에.
   v1.1.21 — Pretendard Variable 자가호스팅: fonts/pretendard-variable.css 를 미리 받고,
   woff2 조각은 화면에 나온 글자의 범위(unicode-range)만 브라우저가 요청할 때마다 아래 fetch 핸들러가 캐시한다. */
const CACHE = 'couple-diary-v1.2.4';
const ASSETS = [
  './',
  './index.html',
  './manifest.webmanifest',
  './fonts/pretendard-variable.css',
  './icons/icon.svg',
  './icons/icon-192.png',
  './icons/icon-512.png',
  './icons/icon-maskable-512.png',
  './icons/apple-touch-icon.png'
];

self.addEventListener('install', (event) => {
  event.waitUntil(
    caches.open(CACHE)
      .then((cache) => cache.addAll(ASSETS))
      .catch(() => {})
      .then(() => self.skipWaiting())
  );
});

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches.keys()
      .then((keys) => Promise.all(keys.filter((k) => k !== CACHE).map((k) => caches.delete(k))))
      .then(() => self.clients.claim())
  );
});

self.addEventListener('fetch', (event) => {
  const req = event.request;
  if (req.method !== 'GET') return;
  let url;
  try { url = new URL(req.url); } catch (e) { return; }
  if (url.origin !== self.location.origin) return;

  if (req.mode === 'navigate') {
    event.respondWith(
      fetch(req)
        .then((res) => {
          if (res && res.ok) {
            const copy = res.clone();
            caches.open(CACHE).then((c) => c.put('./index.html', copy)).catch(() => {});
          }
          return res;
        })
        .catch(() => caches.match('./index.html').then((hit) => hit || caches.match('./')))
    );
    return;
  }

  event.respondWith(
    caches.match(req).then((hit) => {
      if (hit) return hit;
      return fetch(req).then((res) => {
        if (res && res.ok) {
          const copy = res.clone();
          caches.open(CACHE).then((c) => c.put(req, copy)).catch(() => {});
        }
        return res;
      });
    })
  );
});

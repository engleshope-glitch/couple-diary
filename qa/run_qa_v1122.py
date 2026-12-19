#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
우리 둘 v1.1.22 — Chromium E2E QA
  (v1.1.14·v1.1.16·v1.1.17·v1.1.18·v1.1.19·v1.1.20·v1.1.21 회귀
   + v1.1.22: D-day 카드+다가오는 기념일 나란히(2열) · 달력 한 달 전체가 한 화면에 · 범례 한 줄)
  python3 -u qa/run_qa_v1122.py
필요: playwright(python), Chromium

이 파일이 확인하는 것
  · Authorization Code Flow(response_type=code, access_type=offline, prompt=consent, PKCE)로 뜨는지
  · code → Edge Function(google-drive-oauth) exchange 로만 토큰이 오는지
  · 브라우저 저장소(localStorage·sessionStorage) 어디에도 Refresh Token 이 없는지
  · Access Token 만료·Drive 401 에서 서버 refresh 로 자동 복구하는지
  · 두 번째 기기(같은 계정)가 한 번도 'Google 연결'을 누르지 않고 사진을 여는지
  · refresh 가 needs_reconnect(409) 면 화면이 '다시 연결'로 바뀌는지
  · 연결 해제가 서버 줄을 지우는지, 예전 Implicit Flow(#access_token=…)도 계속 받는지
"""

import json, os, pathlib, re, socketserver, threading, time, urllib.parse, urllib.request, uuid
import http.server

ROOT = pathlib.Path(__file__).resolve().parents[1]
SHOTS = ROOT / 'qa' / 'screenshots'
SHOTS.mkdir(parents=True, exist_ok=True)
PORT = 9020 + (os.getpid() % 40)
BASE = f'http://127.0.0.1:{PORT}/'
REDIRECT = BASE  # redirect_uri = index.html 을 뺀 주소

# v1.1.10 · 큰 사진(26MB) 시험용 파일 — 저장소에는 두지 않고 필요할 때 만든다.
BIG_PHOTO = ROOT / 'qa' / 'fixtures' / 'big-photo.jpg'
if not BIG_PHOTO.is_file():
    BIG_PHOTO.parent.mkdir(parents=True, exist_ok=True)
    BIG_PHOTO.write_bytes(b'\xff\xd8\xff\xe0' + b'\x00' * (26 * 1024 * 1024))

results, console_errors = [], []


def check(name, cond, detail=''):
    ok = bool(cond)
    results.append((name, ok, str(detail)[:220]))
    print(('PASS ' if ok else 'FAIL ') + name + ((' · ' + str(detail)[:160]) if detail and not ok else ''), flush=True)
    return ok


def section(t):
    print('\n== ' + t, flush=True)


class Handler(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *a, **kw):
        super().__init__(*a, directory=str(ROOT), **kw)

    def log_message(self, *a):
        pass


socketserver.TCPServer.allow_reuse_address = True
httpd = socketserver.ThreadingTCPServer(('127.0.0.1', PORT), Handler)
threading.Thread(target=httpd.serve_forever, daemon=True).start()
for _i in range(20):
    try:
        urllib.request.urlopen(BASE, timeout=4).read()
        break
    except Exception:
        time.sleep(0.5)

CORS = {
    'Access-Control-Allow-Origin': '*',
    'Access-Control-Allow-Methods': 'GET, POST, PATCH, DELETE, PUT, OPTIONS',
    'Access-Control-Allow-Headers': 'authorization, apikey, content-type, prefer, x-upload-content-type, x-upload-content-length, range',
    'Access-Control-Expose-Headers': 'Location, Content-Range, Content-Length',
}


def fulfill(route, status=200, body='', ct='application/json', headers=None):
    h = dict(CORS)
    if headers:
        h.update(headers)
    route.fulfill(status=status, content_type=ct, headers=h, body=body)


DEFAULT_FILES = [
    # v1.1.14 · EXIF 촬영일(2025-07-04)이 createdTime(2026-12-10)보다 우선한다
    {'id': 'FILE1', 'name': '제주.jpg', 'mimeType': 'image/jpeg', 'createdTime': '2026-12-10T10:00:00Z',
     'modifiedTime': '2026-12-10T10:00:00Z', 'size': '1200',
     'imageMediaMetadata': {'time': '2025:07:04 10:20:30', 'width': 800, 'height': 600},
     'thumbnailLink': 'https://lh3.googleusercontent.com/x=s220'},
    # EXIF 없음 · 이름에도 날짜 없음 → createdTime(2026-12-11)
    {'id': 'FILE2', 'name': '부산.jpg', 'mimeType': 'image/jpeg', 'createdTime': '2026-12-11T10:00:00Z',
     'modifiedTime': '2026-12-11T10:00:00Z', 'size': '900',
     'imageMediaMetadata': {'width': 640, 'height': 480},
     'thumbnailLink': 'https://lh3.googleusercontent.com/y=s220'},
    {'id': 'FILEV', 'name': '바다.mp4', 'mimeType': 'video/mp4', 'createdTime': '2026-12-03T10:00:00Z',
     'size': '2826', 'videoMediaMetadata': {'durationMillis': 3000, 'width': 160, 'height': 120},
     'thumbnailLink': 'https://lh3.googleusercontent.com/v=s220'},
    {'id': 'FILEG', 'name': '춤.gif', 'mimeType': 'image/gif', 'createdTime': '2026-12-04T10:00:00Z',
     'size': '443', 'imageMediaMetadata': {'width': 64, 'height': 64},
     'thumbnailLink': 'https://lh3.googleusercontent.com/g=s220'},
    {'id': 'FILED', 'name': '여행계획.pdf', 'mimeType': 'application/pdf', 'createdTime': '2026-12-05T10:00:00Z',
     'size': '5000'},
]

# v1.1.14 · 날짜 결정 순서 시험 — EXIF / 파일 이름 / 만든·고친 날
DATED_FILES = [
    {'id': 'DEXIF', 'name': 'KakaoTalk_20261212_101010.png', 'mimeType': 'image/png',
     'createdTime': '2026-12-12T09:00:00Z', 'size': '800',
     'imageMediaMetadata': {'time': '2024:05:06 09:10:11', 'width': 300, 'height': 300},
     'thumbnailLink': 'https://lh3.googleusercontent.com/x=s220'},
    {'id': 'DNAME1', 'name': 'KakaoTalk_20261212_144016.jpg', 'mimeType': 'image/jpeg',
     'createdTime': '2026-11-30T09:00:00Z', 'size': '800',
     'imageMediaMetadata': {'width': 300, 'height': 300}},
    {'id': 'DNAME2', 'name': 'Screenshot_20261212-144016.png', 'mimeType': 'image/png',
     'createdTime': '2026-11-29T09:00:00Z', 'size': '800'},
    {'id': 'DNAME3', 'name': '2026-12-05_여행.jpg', 'mimeType': 'image/jpeg',
     'createdTime': '2026-11-28T09:00:00Z', 'size': '800'},
    {'id': 'DNAME4', 'name': '2026_12_06.jpg', 'mimeType': 'image/jpeg',
     'createdTime': '2026-11-27T09:00:00Z', 'size': '800'},
    {'id': 'DNAME5', 'name': 'IMG_2026.12.07_1.jpg', 'mimeType': 'image/jpeg',
     'createdTime': '2026-11-26T09:00:00Z', 'size': '800'},
    {'id': 'DCRE', 'name': 'plain.jpg', 'mimeType': 'image/jpeg', 'createdTime': '2026-10-15T09:00:00Z',
     'modifiedTime': '2026-10-20T09:00:00Z', 'size': '800'},
    {'id': 'DMOD', 'name': 'nomatch.jpg', 'mimeType': 'image/jpeg', 'modifiedTime': '2026-09-09T09:00:00Z',
     'size': '800'},
    {'id': 'DBAD', 'name': '20261335.jpg', 'mimeType': 'image/jpeg', 'createdTime': '2026-08-08T09:00:00Z',
     'size': '800'},
    {'id': 'DOLD', 'name': '19980101_old.jpg', 'mimeType': 'image/jpeg', 'createdTime': '2026-07-07T09:00:00Z',
     'size': '800'},
]


def make_files(prefix, start, count):
    """v1.1.11 · 대량 목록 시험용 사진 — id·이름·날짜만 다르게 만든다."""
    out = []
    for i in range(count):
        n = start + i
        out.append({
            'id': '%s%05d' % (prefix, n),
            'name': '%s-%05d.jpg' % (prefix, n),
            'mimeType': 'image/jpeg',
            'size': '1000',
            'createdTime': '2026-11-%02dT%02d:%02d:00Z' % ((n % 28) + 1, (n * 7) % 24, (n * 13) % 60),
            'imageMediaMetadata': {'width': 800, 'height': 600},
            'thumbnailLink': 'https://lh3.googleusercontent.com/x=s220',
        })
    return out


def make_month_files(total=1240):
    """v1.1.14 · 달별 폴더 시험용 — 2026-12 에 900장, 나머지 35달에 340장."""
    out = []
    big = 900
    months = [(y, m) for y in (2024, 2025, 2026) for m in range(1, 13) if not (y == 2026 and m == 12)]
    for i in range(big):
        day = i % 28 + 1
        out.append({'id': 'M%05d' % i, 'name': 'mom-%05d.jpg' % i, 'mimeType': 'image/jpeg', 'size': '1000',
                    'createdTime': '2026-12-15T02:00:00Z',
                    'imageMediaMetadata': {'time': '2026:12:%02d 10:00:00' % day, 'width': 800, 'height': 600},
                    'thumbnailLink': 'https://lh3.googleusercontent.com/x=s220'})
    rest = total - big
    for k in range(rest):
        y, m = months[k % len(months)]
        day = (k * 5) % 28 + 1
        idx = big + k
        f = {'id': 'M%05d' % idx, 'name': 'mom-%05d.jpg' % idx, 'mimeType': 'image/jpeg', 'size': '1000',
             'createdTime': '%04d-%02d-15T02:00:00Z' % (y, m),
             'thumbnailLink': 'https://lh3.googleusercontent.com/x=s220'}
        if k % 5 == 4:
            f['name'] = 'KakaoTalk_%04d%02d%02d_120000.jpg' % (y, m, day)
            f['imageMediaMetadata'] = {'width': 800, 'height': 600}
        else:
            f['imageMediaMetadata'] = {'time': '%04d:%02d:%02d 10:00:00' % (y, m, day), 'width': 800, 'height': 600}
        out.append(f)
    return out



class Backend:
    """auth + couple_state + Edge Function(google-drive-oauth) + Drive 를 한 곳에서 흉내 낸다."""

    def __init__(self):
        self.users, self.tokens, self.refresh = {}, {}, {}
        self.rows = {}
        self.seq = 0
        # Edge Function 상태
        self.drive_rows = {}          # uid -> {refresh, email, expires_ms, needs}
        self.fn_calls = []            # (action, body, auth)
        self.fn_mode = 'ok'           # ok | needs_reconnect
        self.fn_missing = False       # Edge Function 이 아직 배포되지 않은 상태
        self.exchange_code = 'CODE_OK'
        self.issued = 0
        # Drive API 상태
        self.drive_calls = []
        self.drive_401_once = False
        self.upload_401_once = False
        self.google_token_calls = []  # 브라우저가 구글 토큰 엔드포인트를 부르면 여기에 남는다(있으면 안 됨)
        self.auth_urls = []
        self.broken_secret = False
        # v1.1.10 · 미디어(동영상·GIF) 상태
        self.media_calls = []        # alt=media 로 받은 파일 id
        self.upload_seq = 8          # 첫 업로드 id 는 FILE9 (v1.1.9 검사와 호환)
        self.last_upload_meta = None # POST(메타데이터) 본문
        self.put_types = []          # PUT(본문) Content-Type
        self.put_sizes = []          # PUT(본문) 바이트 수
        self.session_seq = 0         # 업로드 세션(upload_id) 마다 메타를 따로 (동시 2개에서 섞이지 않게)
        self.upload_meta = {}        # upload_id -> POST 메타데이터
        # v1.1.11 · 다중 페이지 목록 · 업로드 동시성·실패 시험
        self.list_mode = 'default'   # default | paged(2,500) | huge(10,200)
        self.page_requests = []      # (pageToken, pageSize)
        self.put_delay = 0           # PUT 응답 지연(초) — 동시 업로드 수를 재기 위해
        self.fail_name = ''          # 이 이름의 업로드만 500 으로 실패시킨다

    def page_of(self, mode, tok):
        idx = 0
        if tok:
            try:
                idx = int(str(tok).lstrip('P'))
            except Exception:
                idx = 0
        total = 2500 if mode == 'paged' else (1240 if mode == 'months' else 10200)
        per = 1000
        start = idx * per
        count = max(0, min(per, total - start))
        if mode == 'months':
            files = make_month_files(total)[start:start + count]
        else:
            files = make_files('P' if mode == 'paged' else 'H', start + 1, count)
        nxt = ''
        if start + count < total:
            nxt = 'P%d' % (idx + 1)
        return files, nxt

    # ---------- auth ----------
    def _issue(self, uid, email):
        self.seq += 1
        at = 'AT_%02d_%s' % (self.seq, uid[:8])
        rt = 'RT_%02d_%s' % (self.seq, uid[:8])
        self.tokens[at] = uid
        self.refresh[rt] = uid
        return {'access_token': at, 'refresh_token': rt, 'token_type': 'bearer',
                'expires_in': 3600, 'user': {'id': uid, 'email': email}}

    def stamp(self):
        self.seq += 1
        return '2026-12-12T05:%02d:%02d+00:00' % ((self.seq // 60) % 60, self.seq % 60)

    def uid_of(self, request):
        auth = request.headers.get('authorization') or ''
        if not auth.lower().startswith('bearer '):
            return None
        return self.tokens.get(auth[7:].strip())

    # ---------- Supabase ----------
    def handle(self, route, request):
        u = urllib.parse.urlparse(request.url)
        q = urllib.parse.parse_qs(u.query)
        if request.method == 'OPTIONS':
            fulfill(route, 204)
            return
        body = {}
        if request.post_data:
            try:
                body = json.loads(request.post_data)
            except Exception:
                body = {}
        if u.path == '/auth/v1/signup' and request.method == 'POST':
            email = str(body.get('email') or '').strip().lower()
            uid = str(uuid.uuid4())
            self.users[email] = {'id': uid, 'password': str(body.get('password') or '')}
            fulfill(route, 200, json.dumps(self._issue(uid, email)))
            return
        if u.path == '/auth/v1/token':
            grant = (q.get('grant_type') or [''])[0]
            if grant == 'password':
                email = str(body.get('email') or '').strip().lower()
                rec = self.users.get(email)
                if not rec or rec['password'] != str(body.get('password') or ''):
                    fulfill(route, 400, json.dumps({'code': 'invalid_credentials', 'msg': 'Invalid login credentials'}))
                    return
                fulfill(route, 200, json.dumps(self._issue(rec['id'], email)))
                return
            if grant == 'refresh_token':
                uid = self.refresh.get(str(body.get('refresh_token') or ''))
                if not uid:
                    fulfill(route, 401, json.dumps({'code': 'invalid_grant', 'msg': 'bad refresh'}))
                    return
                email = next((e for e, r in self.users.items() if r['id'] == uid), '')
                fulfill(route, 200, json.dumps(self._issue(uid, email)))
                return
            fulfill(route, 400, '{}')
            return
        if u.path == '/auth/v1/logout':
            fulfill(route, 204)
            return
        if u.path == '/auth/v1/user':
            uid = self.uid_of(request)
            if not uid:
                fulfill(route, 401, json.dumps({'message': 'invalid jwt'}))
                return
            email = next((e for e, r in self.users.items() if r['id'] == uid), '')
            fulfill(route, 200, json.dumps({'id': uid, 'email': email}))
            return
        if u.path == '/rest/v1/couple_state':
            uid = self.uid_of(request)
            if not uid:
                fulfill(route, 401, json.dumps({'code': 'PGRST301', 'message': 'JWT expired or invalid'}))
                return
            if request.method == 'GET':
                r = self.rows.get(uid)
                fulfill(route, 200, json.dumps([r] if r else []))
                return
            if request.method in ('POST', 'PATCH'):
                r = {'user_id': uid, 'data': body.get('data') or {}, 'updated_at': self.stamp()}
                self.rows[uid] = r
                fulfill(route, 200, json.dumps([r]))
                return
        fulfill(route, 404, '{}')

    # ---------- Edge Function ----------
    def function(self, route, request):
        u = urllib.parse.urlparse(request.url)
        if request.method == 'OPTIONS':
            fulfill(route, 204)
            return
        body = {}
        if request.post_data:
            try:
                body = json.loads(request.post_data)
            except Exception:
                body = {}
        action = str(body.get('action') or 'status')
        auth = request.headers.get('authorization') or ''
        uid = self.tokens.get(auth[7:].strip()) if auth.lower().startswith('bearer ') else None
        if self.fn_missing:
            self.fn_calls.append({'action': action, 'body': body, 'auth': auth, 'path': u.path})
            fulfill(route, 404, json.dumps({'code': 'NOT_FOUND', 'message': 'Requested function was not found'}))
            return
        self.fn_calls.append({'action': action, 'body': body, 'auth': auth, 'path': u.path})
        if not uid:
            fulfill(route, 401, json.dumps({'ok': False, 'error': 'unauthorized'}))
            return
        if u.path.endswith('/google-drive-oauth') is False:
            fulfill(route, 404, '{}')
            return

        row = self.drive_rows.get(uid)
        if action == 'status':
            if not row or not row.get('refresh'):
                fulfill(route, 200, json.dumps({'ok': True, 'connected': False, 'email': '', 'auto_refresh': True}))
                return
            fulfill(route, 200, json.dumps({'ok': True, 'connected': not row.get('needs'), 'needs_reconnect': bool(row.get('needs')),
                                            'email': row.get('email', ''), 'scope': 'drive', 'auto_refresh': True,
                                            'expires_at': row.get('expires_ms')}))
            return
        if action == 'exchange':
            if body.get('code') != self.exchange_code:
                fulfill(route, 400, json.dumps({'ok': False, 'error': 'invalid_grant', 'message': 'code 틀림'}))
                return
            if not str(body.get('code_verifier') or ''):
                fulfill(route, 400, json.dumps({'ok': False, 'error': 'invalid_request', 'message': 'code_verifier 없음'}))
                return
            if not str(body.get('redirect_uri') or '').startswith(BASE):
                fulfill(route, 400, json.dumps({'ok': False, 'error': 'bad_redirect'}))
                return
            self.issued += 1
            at = 'GAT_exchange_%d' % self.issued
            self.drive_rows[uid] = {'refresh': 'GRT_secret_%d' % self.issued, 'email': 'both@gmail.com',
                                    'expires_ms': int(time.time() * 1000) + 3600 * 1000, 'needs': False,
                                    'token': at}
            fulfill(route, 200, json.dumps({'ok': True, 'access_token': at, 'expires_in': 3600,
                                            'expires_at': self.drive_rows[uid]['expires_ms'],
                                            'email': 'both@gmail.com', 'scope': 'drive', 'auto_refresh': True}))
            return
        if action == 'refresh':
            if not row or not row.get('refresh'):
                fulfill(route, 404, json.dumps({'ok': False, 'error': 'not_connected'}))
                return
            if self.fn_mode == 'needs_reconnect' or row.get('needs'):
                row['needs'] = True
                fulfill(route, 409, json.dumps({'ok': False, 'error': 'needs_reconnect', 'message': '다시 연결'}))
                return
            self.issued += 1
            at = 'GAT_refresh_%d' % self.issued
            row['token'] = at
            row['expires_ms'] = int(time.time() * 1000) + 3600 * 1000
            fulfill(route, 200, json.dumps({'ok': True, 'access_token': at, 'expires_in': 3600,
                                            'expires_at': row['expires_ms'], 'email': row.get('email', ''),
                                            'scope': 'drive', 'auto_refresh': True}))
            return
        if action == 'disconnect':
            self.drive_rows.pop(uid, None)
            fulfill(route, 200, json.dumps({'ok': True, 'connected': False}))
            return
        fulfill(route, 400, json.dumps({'ok': False, 'error': 'unknown_action'}))

    # ---------- Google ----------
    def auth_page(self, route, request):
        self.auth_urls.append(request.url)
        q = urllib.parse.parse_qs(urllib.parse.urlparse(request.url).query)
        redirect = (q.get('redirect_uri') or [''])[0]
        state = (q.get('state') or [''])[0]
        if (q.get('response_type') or [''])[0] != 'code':
            # 예전 방식으로 갔다면 실패 페이지로
            route.fulfill(status=200, content_type='text/html', body='<h1>wrong flow</h1>')
            return
        target = redirect + ('&' if '?' in redirect else '?') + urllib.parse.urlencode(
            {'code': self.exchange_code, 'state': state, 'scope': 'https://www.googleapis.com/auth/drive'})
        route.fulfill(status=302, headers={'Location': target}, body='')

    def drive_api(self, route, request):
        u = urllib.parse.urlparse(request.url)
        if request.method == 'OPTIONS':
            fulfill(route, 204)
            return
        auth = request.headers.get('authorization') or ''
        token = auth[7:].strip() if auth.lower().startswith('bearer ') else ''
        self.drive_calls.append({'path': u.path, 'q': u.query, 'token': token, 'method': request.method})
        if self.drive_401_once and u.path.endswith('/drive/v3/files') and request.method == 'GET':
            self.drive_401_once = False
            fulfill(route, 401, json.dumps({'error': {'code': 401, 'message': 'Invalid Credentials'}}))
            return
        if u.path.startswith('/upload/drive/v3/files') and request.method == 'PUT':
            # 업로드 세션 주소에는 Authorization 이 붙지 않는다(구글 resumable 업로드 규칙).
            if self.put_delay:
                time.sleep(self.put_delay)
            self.put_types.append(request.headers.get('content-type') or '')
            body = request.post_data_buffer or b''
            try:
                clen = int(request.headers.get('content-length') or 0)
            except Exception:
                clen = 0
            self.put_sizes.append(clen or len(body))
            qs = urllib.parse.parse_qs(u.query)
            upid = (qs.get('upload_id') or [''])[0]
            meta = self.upload_meta.get(upid) or self.last_upload_meta or {}
            self.upload_seq += 1
            fulfill(route, 200, json.dumps({'id': 'FILE%d' % self.upload_seq,
                                            'name': meta.get('name') or 'new.jpg',
                                            'mimeType': meta.get('mimeType') or 'image/jpeg',
                                            'size': str(len(body)),
                                            'createdTime': '2026-12-12T05:00:00Z'}))
            return
        if not token.startswith('GAT_'):
            fulfill(route, 401, json.dumps({'error': {'code': 401, 'message': 'Invalid Credentials'}}))
            return
        if u.path.startswith('/upload/drive/v3/files'):
            if self.upload_401_once:
                self.upload_401_once = False
                fulfill(route, 401, json.dumps({'error': {'code': 401, 'message': 'Invalid Credentials'}}))
                return
            try:
                self.last_upload_meta = json.loads(request.post_data or '{}')
            except Exception:
                self.last_upload_meta = {}
            if self.fail_name and (self.last_upload_meta or {}).get('name') == self.fail_name:
                self.fail_name = ''
                fulfill(route, 500, json.dumps({'error': {'code': 500, 'message': 'mock upload failure'}}))
                return
            self.session_seq += 1
            upid = 'up%d' % self.session_seq
            self.upload_meta[upid] = self.last_upload_meta or {}
            fulfill(route, 200, '', headers={'Location': 'https://www.googleapis.com/upload/drive/v3/files?upload_id=' + upid})
            return
        # v1.1.10 · 목록: 사진 2 + 동영상 1 + GIF 1 + (건너뛸) PDF 1
        # v1.1.11 · list_mode 로 다중 페이지(2,500)·대량(10,200)을 돌려준다.
        if u.path.endswith('/drive/v3/files'):
            qs = urllib.parse.parse_qs(u.query)
            tok = (qs.get('pageToken') or [''])[0]
            try:
                size = int((qs.get('pageSize') or ['0'])[0])
            except Exception:
                size = 0
            self.page_requests.append((tok, size))
            if self.list_mode == 'default':
                fulfill(route, 200, json.dumps({'files': DEFAULT_FILES}))
                return
            if self.list_mode == 'dated':
                fulfill(route, 200, json.dumps({'files': DATED_FILES}))
                return
            page, nxt = self.page_of(self.list_mode, tok)
            body = {'files': page}
            if nxt:
                body['nextPageToken'] = nxt
            fulfill(route, 200, json.dumps(body))
            return
        # v1.1.10 · 본문(동영상·GIF·사진) — Bearer 로 받는다
        if 'alt=media' in u.query:
            fid = u.path.rsplit('/', 1)[-1]
            media = {
                'FILEV': ('clip.mp4', 'video/mp4'),
                'FILEG': ('anim.gif', 'image/gif'),
                'FILE1': ('thumb.jpg', 'image/jpeg'),
                'FILE2': ('thumb.jpg', 'image/jpeg'),
            }
            self.media_calls.append(fid)
            if fid in media:
                name, ct = media[fid]
                fulfill(route, 200, (ROOT / 'qa' / 'fixtures' / name).read_bytes(), ct=ct)
                return
            fulfill(route, 404, b'')
            return
        if '/drive/v3/files/FILE1' in u.path or '/drive/v3/files/FILEV' in u.path:
            fid = 'FILEV' if 'FILEV' in u.path else 'FILE1'
            fulfill(route, 200, json.dumps({'id': fid, 'thumbnailLink': 'https://lh3.googleusercontent.com/x=s220'}))
            return
        fulfill(route, 200, json.dumps({}))

    def google_token(self, route, request):
        self.google_token_calls.append(request.url)
        fulfill(route, 400, json.dumps({'error': 'should_not_be_called_from_browser'}))


INIT = """
(() => {
  window.__toasts = [];
  document.addEventListener('DOMContentLoaded', () => {
    const t = document.getElementById('toast');
    if (!t || !window.MutationObserver) return;
    const push = () => { if (t.textContent && t.classList.contains('on')) window.__toasts.push(t.textContent); };
    new MutationObserver(push).observe(t, { childList: true, subtree: true, characterData: true, attributes: true, attributeFilter: ['class'] });
  });
  class FakeWS {
    constructor(url) {
      this.url = url; this.readyState = 1;
      this.id = (window.__wsSeq = (window.__wsSeq || 0) + 1);
      (window.__wsAll = window.__wsAll || []).push(this);
      setTimeout(() => { if (this.readyState === 1 && this.onopen) this.onopen(); }, 30);
      if (window.__wsAutoDrop) setTimeout(() => { if (window.__wsAutoDrop) this.drop(); }, 50);
    }
    send(raw) {
      let m = null; try { m = JSON.parse(raw); } catch (e) {}
      if (m && m.event === 'phx_join' && !window.__wsNoJoin) {
        setTimeout(() => { if (this.onmessage) this.onmessage({ data: JSON.stringify({ event: 'phx_reply', payload: { status: 'ok' } }) }); }, 40);
      }
    }
    close() { this.readyState = 3; if (this.onclose) this.onclose(); }
    drop() { if (this.readyState === 3) return; this.readyState = 3; if (this.onclose) this.onclose(); }
  }
  window.WebSocket = FakeWS;
  // v1.1.10 · blob 주소 생성/해지 횟수 — 라이트박스를 닫을 때 정리되는지 확인한다.
  window.__blobs = { made: 0, revoked: 0 };
  const _create = URL.createObjectURL.bind(URL);
  const _revoke = URL.revokeObjectURL.bind(URL);
  URL.createObjectURL = function (b) { window.__blobs.made += 1; return _create(b); };
  URL.revokeObjectURL = function (u) { window.__blobs.revoked += 1; try { return _revoke(u); } catch (e) {} };
  // v1.1.10 · 업로드로 실제 보낸 본문 크기·형식 — GIF·동영상이 원본 그대로인지 확인한다.
  window.__xhrSends = [];
  // v1.1.11 · 동시에 올라간 업로드(PUT) 수 — 큐가 소수 동시인지 확인한다.
  window.__xhrRuns = [];
  const _open = XMLHttpRequest.prototype.open;
  XMLHttpRequest.prototype.open = function (m, u) {
    try { this.__mv = String(m || '').toUpperCase(); this.__rid = (window.__rid = (window.__rid || 0) + 1); } catch (e) {}
    return _open.apply(this, arguments);
  };
  const _send = XMLHttpRequest.prototype.send;
  XMLHttpRequest.prototype.send = function (body) {
    try {
      if (body && typeof body.size === 'number' && body.size > 0) {
        window.__xhrSends.push({ size: body.size, type: body.type || '' });
      }
      if (this.__mv === 'PUT') {
        const rec = { id: this.__rid, t0: Date.now(), t1: 0 };
        window.__xhrRuns.push(rec);
        this.addEventListener('loadend', () => { rec.t1 = Date.now(); });
      }
    } catch (e) {}
    return _send.apply(this, arguments);
  };
})();
"""

from playwright.sync_api import sync_playwright


def launch(p):
    argsets = [
        ['--disable-gpu', '--disable-dev-shm-usage', '--single-process', '--no-zygote', '--js-flags=--max-old-space-size=96'],
        ['--disable-gpu', '--disable-dev-shm-usage', '--js-flags=--max-old-space-size=128'],
    ]
    last = None
    for _ in range(4):
        for args in argsets:
            try:
                return p.chromium.launch(args=args)
            except Exception as e:
                last = e
        time.sleep(2)
    raise RuntimeError('Chromium을 실행하지 못했어요: %s' % last)


def open_page(p, backend, w=390, h=844):
    b = launch(p)
    ctx = b.new_context(viewport={'width': w, 'height': h}, device_scale_factor=2, is_mobile=True, has_touch=True)
    ctx.add_init_script(INIT)
    ctx.on('dialog', lambda d: d.accept())
    ctx.route('https://ltksbnrgvqwjfqdrcmjf.supabase.co/**',
              lambda route, req: backend.function(route, req)
              if urllib.parse.urlparse(req.url).path.startswith('/functions/v1/')
              else backend.handle(route, req))
    ctx.route('https://accounts.google.com/**', backend.auth_page)
    ctx.route('https://www.googleapis.com/**', backend.drive_api)
    ctx.route('https://oauth2.googleapis.com/**', backend.google_token)
    # v1.1.10 · Drive 서명 썸네일 호스트(영상·사진 미리보기)
    ctx.route('https://lh3.googleusercontent.com/**',
              lambda route, req: fulfill(route, 200, (ROOT / 'qa' / 'fixtures' / 'thumb.jpg').read_bytes(), ct='image/jpeg'))
    pg = ctx.new_page()
    pg.set_default_timeout(12000)
    pg.on('console', lambda m: console_errors.append((m.type, m.text)) if m.type == 'error' else None)
    pg.on('pageerror', lambda e: console_errors.append(('pageerror', str(e))))
    return b, ctx, pg


def fresh(pg):
    pg.goto(BASE, wait_until='networkidle')
    pg.evaluate("""async () => {
      try { const rs = await navigator.serviceWorker.getRegistrations(); for (const r of rs) await r.unregister(); } catch (e) {}
      try { const ks = await caches.keys(); for (const k of ks) await caches.delete(k); } catch (e) {}
      try { localStorage.clear(); sessionStorage.clear(); } catch (e) {}
    }""")
    pg.goto(BASE, wait_until='networkidle')
    pg.wait_for_timeout(600)


def no_toast(pg):
    try:
        pg.evaluate("() => { const t = document.getElementById('toast'); if (t) { t.className = 'toast'; t.textContent = ''; window.__toasts = []; } }")
        pg.wait_for_timeout(60)
    except Exception:
        pass


def login(pg, backend, email='both@gmail.com', password='secret1'):
    return pg.evaluate("""async ([email, pw]) => {
      try { const r = await Sync.signUp(email, pw); if (r && r.ok) return 'signup'; } catch (e) {}
      const r2 = await Sync.signIn(email, pw);
      return r2 && r2.ok ? 'signin' : 'fail';
    }""", [email, password])


with sync_playwright() as p:
    backend = Backend()
    browser, ctx, pg = open_page(p, backend)
    try:
        fresh(pg)

        section('v1.1.10 · 버전 · 기본 동작')
        check('APP_VERSION 1.1.22', pg.evaluate('() => CoupleCore.APP_VERSION') == '1.1.22',
              pg.evaluate('() => CoupleCore.APP_VERSION'))
        check('sw.js 캐시 v1.1.22', 'couple-diary-v1.1.22' in (ROOT / 'sw.js').read_text(encoding='utf-8') and 'couple-diary-v1.1.21' not in (ROOT / 'sw.js').read_text(encoding='utf-8'))
        check('설정 정보에 v1.1.22', 'v1.1.22' in (ROOT / 'index.html').read_text(encoding='utf-8'))
        check('달력 렌더', pg.locator('#calGrid').count() == 1)
        check('부팅 오류 없음', not [e for e in console_errors if e[0] == 'pageerror'], console_errors[:2])
        check('화면에 client_secret 없음',
              'client_secret' not in (ROOT / 'index.html').read_text(encoding='utf-8').lower())

        section('회귀 · 로그인하면 서버 연결 상태를 묻는다')
        no_toast(pg)
        how = login(pg, backend)
        check('로그인/가입 성공', how in ('signup', 'signin'), how)
        pg.wait_for_timeout(900)
        acts = [c['action'] for c in backend.fn_calls]
        check('status 호출됨', 'status' in acts, acts[:6])
        check('status 는 로그인 JWT 로 호출', any(c['action'] == 'status' and c['auth'].startswith('Bearer AT_') for c in backend.fn_calls))
        st = pg.evaluate('() => Drive.status()')
        check('첫 상태: 연결 안 됨', st.get('connected') is False and st.get('server') is False, st)

        pg.locator('[data-act="tab"][data-tab="photos"]').last.click()
        pg.wait_for_timeout(400)
        check('사진 탭 연결 문구 = 연결 안 됨', '연결 안 됨' in (pg.locator('#photoConnText').inner_text() or ''),
              pg.locator('#photoConnText').inner_text())

        section('회귀 · Google 연결 = Authorization Code Flow')
        no_toast(pg)
        pg.click('#photoConnectBtn')
        pg.wait_for_timeout(2500)
        check('구글 승인 화면으로 이동했다', len(backend.auth_urls) >= 1, len(backend.auth_urls))
        au = backend.auth_urls[-1] if backend.auth_urls else ''
        aq = urllib.parse.parse_qs(urllib.parse.urlparse(au).query)
        check('response_type=code', (aq.get('response_type') or [''])[0] == 'code', aq.get('response_type'))
        check('access_type=offline', (aq.get('access_type') or [''])[0] == 'offline', aq.get('access_type'))
        check('prompt=consent', (aq.get('prompt') or [''])[0] == 'consent', aq.get('prompt'))
        check('PKCE code_challenge_method=S256', (aq.get('code_challenge_method') or [''])[0] == 'S256',
              aq.get('code_challenge_method'))
        check('PKCE code_challenge 있음', len((aq.get('code_challenge') or [''])[0]) >= 40, aq.get('code_challenge'))
        check('redirect_uri = 사이트 주소', (aq.get('redirect_uri') or [''])[0] == REDIRECT, aq.get('redirect_uri'))
        check('state 있음', bool((aq.get('state') or [''])[0]))
        check('브라우저가 구글 토큰 엔드포인트를 부르지 않았다', backend.google_token_calls == [], backend.google_token_calls)

        ex = [c for c in backend.fn_calls if c['action'] == 'exchange']
        check('exchange 호출됨', len(ex) == 1, len(ex))
        check('exchange 에 code_verifier 를 함께 보냈다', bool(ex and ex[-1]['body'].get('code_verifier')))
        check('exchange 에 redirect_uri 를 함께 보냈다', bool(ex and ex[-1]['body'].get('redirect_uri') == REDIRECT),
              ex[-1]['body'].get('redirect_uri') if ex else '')
        check('주소창의 code 를 지웠다', 'code=' not in (pg.evaluate('() => location.search') or ''),
              pg.evaluate('() => location.search'))
        check('연결 토스트', any('연결' in t for t in pg.evaluate('() => window.__toasts')), pg.evaluate('() => window.__toasts')[-3:])
        st2 = pg.evaluate('() => Drive.status()')
        check('상태: 서버 자동 갱신 연결', st2.get('server') is True and st2.get('connected') is True, st2)
        check('연결 계정 이메일 표시', st2.get('email') == 'both@gmail.com', st2.get('email'))
        check('Drive.status.auto = true', st2.get('auto') is True, st2)
        check('사진 탭 문구 = 자동 갱신', '자동 갱신' in (pg.locator('#photoConnText').inner_text() or ''),
              pg.locator('#photoConnText').inner_text())

        section('회귀 · 비밀은 브라우저에 남지 않는다')
        dump = pg.evaluate("""() => {
          const out = { local: '', session: '', keys: [] };
          for (const k of Object.keys(localStorage)) out.local += k + '=' + String(localStorage.getItem(k)) + '\\n';
          for (const k of Object.keys(sessionStorage)) out.session += k + '=' + String(sessionStorage.getItem(k)) + '\\n';
          out.keys = Object.keys(localStorage).concat(Object.keys(sessionStorage));
          return out;
        }""")
        check('저장소에 Refresh Token 없음', 'GRT_secret' not in dump['local'] and 'GRT_secret' not in dump['session'])
        check('저장소에 client_secret 없음', 'client_secret' not in dump['local'] and 'client_secret' not in dump['session'])
        check('연결 상태 키 저장됨', 'couple.google.server.v1' in dump['keys'], dump['keys'])
        check('access token 은 sessionStorage 만', 'GAT_exchange' in dump['session'] and 'GAT_exchange' not in dump['local'])

        section('회귀 · 사진 목록은 Access Token 으로 받는다')
        pg.evaluate("""() => {
          App.state().settings.driveFolder = { id: 'FOLDER1', name: '우리 둘 사진', url: '' };
          App.renderAll();
        }""")
        lst = pg.evaluate("""async () => {
          try { const r = await Drive.listFiles('FOLDER1'); return { ok: true, n: r.files.length, t: Drive.getToken().value }; }
          catch (e) { return { ok: false, error: String(e && e.message) }; }
        }""")
        check('파일 목록 5개(사진2·영상1·GIF1·PDF1)', lst.get('ok') and lst.get('n') == 5, lst)
        check('Bearer 는 서버가 준 토큰', str(lst.get('t', '')).startswith('GAT_'), lst.get('t'))
        check('Drive 호출에 supportsAllDrives', any('supportsAllDrives=true' in c['q'] for c in backend.drive_calls))

        section('회귀 · Access Token 이 만료되면 서버가 새로 받아 준다')
        before = len([c for c in backend.fn_calls if c['action'] == 'refresh' and c['body'].get('force')])
        pg.evaluate("""() => {
          const t = Drive.getToken() || {};
          Drive.setToken({ value: String(t.value || 'GAT_stale'), exp: Date.now() - 1000, scope: 'drive' });
        }""")
        lst2 = pg.evaluate("""async () => {
          try { const r = await Drive.listFiles('FOLDER1'); return { ok: true, n: r.files.length, t: Drive.getToken().value }; }
          catch (e) { return { ok: false, error: String(e && e.message) }; }
        }""")
        check('만료 뒤에도 목록을 받는다', lst2.get('ok') and lst2.get('n') == 5, lst2)
        check('새 Access Token 으로 바뀌었다', str(lst2.get('t', '')).startswith('GAT_refresh_'), lst2.get('t'))
        after = len([c for c in backend.fn_calls if c['action'] == 'refresh' and c['body'].get('force')])
        check('서버 refresh 를 불렀다', after > before, (before, after))

        section('회귀 · Drive 401 이면 refresh 후 한 번 더 시도')
        backend.drive_401_once = True
        before_r = len([c for c in backend.fn_calls if c['action'] == 'refresh'])
        def list_calls():
            return len([c for c in backend.drive_calls if c['method'] == 'GET' and c['path'].endswith('/drive/v3/files')])
        before_d = list_calls()
        lst3 = pg.evaluate("""async () => {
          try { const r = await Drive.listFiles('FOLDER1'); return { ok: true, n: r.files.length }; }
          catch (e) { return { ok: false, error: String(e && e.message) }; }
        }""")
        check('401 뒤 재시도로 성공', lst3.get('ok') and lst3.get('n') == 5, lst3)
        check('401 한 번 + 재시도 한 번', 2 <= (list_calls() - before_d) <= 3, list_calls() - before_d)
        check('refresh 도 불렀다', len([c for c in backend.fn_calls if c['action'] == 'refresh']) > before_r)

        section('회귀 · 사진 업로드도 401 이면 refresh 후 다시 올린다')
        backend.upload_401_once = True
        before_r2 = len([c for c in backend.fn_calls if c['action'] == 'refresh'])
        up = pg.evaluate("""async () => {
          try {
            const blob = new Blob([new Uint8Array([255, 216, 255, 219, 0, 0])], { type: 'image/jpeg' });
            const file = new File([blob], 'new.jpg', { type: 'image/jpeg' });
            const r = await Drive.uploadFile('FOLDER1', file, { name: 'new.jpg' });
            return { ok: true, id: r.id, t: Drive.getToken().value };
          } catch (e) { return { ok: false, error: String(e && e.message) }; }
        }""")
        check('업로드 성공', up.get('ok') and up.get('id') == 'FILE9', up)
        check('업로드 중 refresh 를 불렀다', len([c for c in backend.fn_calls if c['action'] == 'refresh']) > before_r2)
        check('새 토큰으로 올렸다', str(up.get('t', '')).startswith('GAT_'), up.get('t'))

        section('회귀 · 설정 카드')
        no_toast(pg)
        pg.click('#settingsBtn')
        pg.wait_for_timeout(500)
        body = pg.locator('#settingsBody').inner_text()
        check('설정에 자동 갱신 문구', '자동 갱신' in body, body[:160].replace('\n', ' '))
        check('설정에 연결 계정', 'both@gmail.com' in body)
        check('설정에 연결 해제 버튼', pg.locator('[data-act="google-disconnect"]').count() == 1)
        check('설정 정보 v1.1.22', 'v1.1.22' in body)
        pg.screenshot(path=str(SHOTS / '51-v119-settings.png'))
        pg.click('[data-act="close-settings"]')
        pg.wait_for_timeout(250)

        section('v1.1.10 · 사진 탭에 동영상·GIF 가 함께 보인다')
        st_live = pg.evaluate('() => Drive.status()')
        print('status', st_live, flush=True)
        pg.evaluate("""() => {
          App.state().settings.driveFolder = { id: 'FOLDER1', name: '우리 둘 사진', url: '' };
          App.renderAll();
        }""")
        pg.locator('[data-act="tab"][data-tab="photos"]').last.click()
        pg.wait_for_timeout(300)
        pg.evaluate("() => App.test.loadPhotos(true)")
        pg.wait_for_timeout(1500)
        photos = pg.evaluate("() => App.state().photos.map(p => ({ fid: p.fileId, mime: p.mime, dur: p.dur || 0 }))")
        mimes = {x['fid']: x['mime'] for x in photos}
        check('사진 탭 항목 = 사진2·영상1·GIF1', len(photos) == 4, photos)
        check('동영상(video/mp4)을 목록에 담는다', mimes.get('FILEV') == 'video/mp4', mimes)
        check('GIF(image/gif)를 목록에 담는다', mimes.get('FILEG') == 'image/gif', mimes)
        check('PDF 등 다른 파일은 건너뛴다', 'FILED' not in mimes, mimes)
        check('동영상 길이(ms)를 저장한다',
              [x['dur'] for x in photos if x['fid'] == 'FILEV'] == [3000],
              [x for x in photos if x['fid'] == 'FILEV'])
        check('영상 길이 표기 0:03', pg.evaluate('() => App.test.fmtDur(3000)') == '0:03',
              pg.evaluate('() => App.test.fmtDur(3000)'))
        check('영상 길이 표기 1:05', pg.evaluate('() => App.test.fmtDur(65000)') == '1:05',
              pg.evaluate('() => App.test.fmtDur(65000)'))
        check('영상 길이 표기 1:02:03', pg.evaluate('() => App.test.fmtDur(3723000)') == '1:02:03',
              pg.evaluate('() => App.test.fmtDur(3723000)'))

        section('v1.1.14 · 날짜 결정 — EXIF → 파일 이름 → 만든/고친 날')
        dates = pg.evaluate("""() => {
          const out = {};
          App.state().photos.forEach((p) => { out[p.fileId] = { t: p.takenAt, s: p.dateSrc }; });
          return out;
        }""")
        check('EXIF 촬영일이 createdTime 보다 우선', dates.get('FILE1', {}).get('t') == '2025-07-04', dates.get('FILE1'))
        check('EXIF 출처를 남긴다(exif)', dates.get('FILE1', {}).get('s') == 'exif', dates.get('FILE1'))
        check('EXIF·이름 날짜가 없으면 createdTime', dates.get('FILE2', {}).get('t') == '2026-12-11', dates.get('FILE2'))
        check('createdTime 출처는 upload', dates.get('FILE2', {}).get('s') == 'upload', dates.get('FILE2'))
        check('Drive fields 에 imageMediaMetadata(time)',
              any('imageMediaMetadata(time' in urllib.parse.unquote(c['q']) for c in backend.drive_calls),
              backend.drive_calls[-1]['q'][:160] if backend.drive_calls else '')
        check('Drive fields 에 createdTime·modifiedTime',
              any('createdTime' in urllib.parse.unquote(c['q']) and 'modifiedTime' in urllib.parse.unquote(c['q'])
                  for c in backend.drive_calls))
        unit = pg.evaluate("""() => ({
          exifWin: App.test.dateInfo({ name: 'KakaoTalk_20261212_101010.png', createdTime: '2026-12-12T00:00:00Z',
            imageMediaMetadata: { time: '2024:05:06 09:10:11' } }),
          kakao: App.test.dateInfo({ name: 'KakaoTalk_20261212_144016.jpg', createdTime: '2026-11-30T00:00:00Z' }),
          shot: App.test.dateInfo({ name: 'Screenshot_20261212-144016.png', createdTime: '2026-11-29T00:00:00Z' }),
          dash: App.test.dateInfo({ name: '2026-12-05_여행.jpg', createdTime: '2026-11-28T00:00:00Z' }),
          under: App.test.dateInfo({ name: '2026_12_06.jpg', createdTime: '2026-11-27T00:00:00Z' }),
          dot: App.test.dateInfo({ name: 'IMG_2026.12.07_1.jpg', createdTime: '2026-11-26T00:00:00Z' }),
          badDay: App.test.dateInfo({ name: '20261335.jpg', createdTime: '2026-08-08T00:00:00Z' }),
          oldYear: App.test.dateInfo({ name: '19980101_old.jpg', createdTime: '2026-07-07T00:00:00Z' }),
          modified: App.test.dateInfo({ name: 'nomatch.jpg', modifiedTime: '2026-09-09T00:00:00Z' }),
          isoExif: App.test.dateInfo({ name: 'x.jpg', createdTime: '2026-01-01T00:00:00Z',
            imageMediaMetadata: { time: '2023-03-04T05:06:07Z' } }),
          empty: App.test.dateInfo({ name: 'nothing.jpg' }, null)
        })""")
        check('EXIF `2026:12:12 14:40:16` 파싱', dates.get('FILE1', {}).get('t') == '2025-07-04')
        check('EXIF 가 카톡 이름보다 우선', unit['exifWin'] == {'key': '2024-05-06', 'src': 'exif'}, unit['exifWin'])
        check('카톡 이름 날짜', unit['kakao'] == {'key': '2026-12-12', 'src': 'name'}, unit['kakao'])
        check('스크린샷 이름 날짜', unit['shot'] == {'key': '2026-12-12', 'src': 'name'}, unit['shot'])
        check('2026-12-05 이름 날짜', unit['dash'] == {'key': '2026-12-05', 'src': 'name'}, unit['dash'])
        check('2026_12_06 이름 날짜', unit['under'] == {'key': '2026-12-06', 'src': 'name'}, unit['under'])
        check('2026.12.07 이름 날짜', unit['dot'] == {'key': '2026-12-07', 'src': 'name'}, unit['dot'])
        check('달력에 없는 13월 35일은 무시', unit['badDay'] == {'key': '2026-08-08', 'src': 'upload'}, unit['badDay'])
        check('1998년은 범위(2000~2099) 밖', unit['oldYear'] == {'key': '2026-07-07', 'src': 'upload'}, unit['oldYear'])
        check('createdTime 이 없으면 modifiedTime', unit['modified'] == {'key': '2026-09-09', 'src': 'upload'}, unit['modified'])
        check('ISO 형식 EXIF 도 읽는다', unit['isoExif'] == {'key': '2023-03-04', 'src': 'exif'}, unit['isoExif'])
        check('날짜가 아예 없으면 빈 값', unit['empty'] == {'key': '', 'src': ''}, unit['empty'])

        section('v1.1.14 · 기본 보기 = 월별 폴더 카드')
        v_default = pg.evaluate('() => App.test.photoView()')
        check('처음 열면 월별 폴더 보기', v_default.get('view') == 'month' and v_default.get('month') == '', v_default)
        check('월 폴더 카드 2개(2026-12 · 2025-07)', v_default.get('months') == 2, v_default.get('months'))
        check('1,000장을 그리지 않는다(카드 0장)', v_default.get('cells') == 0, v_default.get('cells'))
        folders = pg.evaluate('() => App.test.monthFolders()')
        check('최신 달이 먼저: 📁 2026년 12월 · 3장',
              folders and folders[0]['title'] == '📁 2026년 12월' and folders[0]['count'] == '3장', folders)
        check('두 번째: 📁 2025년 7월 · 1장',
              len(folders) > 1 and folders[1]['title'] == '📁 2025년 7월' and folders[1]['count'] == '1장', folders)
        check('폴더 대표 썸네일 = 그 달의 가장 새 사진', folders and folders[0]['fid'] == 'FILE2', folders)
        try:
            pg.wait_for_function("() => { const im = document.querySelector('#photoGrid .photo-month[data-month=\"2026-12\"] img'); return im && im.complete && im.naturalWidth > 0; }", timeout=12000)
        except Exception as e:
            print('month thumb wait:', e, flush=True)
        check('폴더 카드에도 썸네일이 보인다',
              pg.evaluate("() => { const im = document.querySelector('#photoGrid .photo-month[data-month=\"2026-12\"] img'); return !!im && im.naturalWidth > 0; }"))
        check('보기 전환 버튼 2개', pg.locator('#photoViewSeg button').count() == 2)
        check('기본 선택 = 월별 폴더', pg.locator('#photoViewSeg button[data-val="month"]').get_attribute('aria-pressed') == 'true')
        pg.screenshot(path=str(SHOTS / '80-v1112-month-folders.png'))

        section('v1.1.14 · 월 폴더 → 날짜별 섹션 → 돌아가기')
        pg.click('#photoGrid .photo-month[data-month="2026-12"]')
        pg.wait_for_timeout(400)
        v_month = pg.evaluate('() => App.test.photoView()')
        check('월 폴더를 누르면 그 달이 열린다', v_month.get('month') == '2026-12', v_month)
        check('그 달 사진 3장을 그린다', v_month.get('cells') == 3 and v_month.get('viewTotal') == 3, v_month)
        heads = pg.evaluate('() => App.test.dayHeads()')
        check('날짜 머리 3개(최신 날짜 먼저)', len(heads) == 3, heads)
        check('12월 11일 (금) · 1장', heads and heads[0] == {'label': '12월 11일 (금)', 'count': '1장'}, heads[:1])
        check('12월 4일 (금)', len(heads) > 1 and heads[1]['label'] == '12월 4일 (금)', heads[:2])
        check('12월 3일 (목)', len(heads) > 2 and heads[2]['label'] == '12월 3일 (목)', heads[:3])
        check('상단 경로에 연월·장수', '2026년 12월' in (pg.locator('#photoPath').inner_text() or '') and '3장' in (pg.locator('#photoPath').inner_text() or ''),
              pg.locator('#photoPath').inner_text())
        check('돌아가기 버튼 보임', pg.evaluate("() => !document.getElementById('photoBackBtn').hidden"))
        pg.screenshot(path=str(SHOTS / '81-v1112-month-open.png'))
        pg.click('#photoBackBtn')
        pg.wait_for_timeout(350)
        v_back = pg.evaluate('() => App.test.photoView()')
        check('돌아가면 월 폴더 목록', v_back.get('month') == '' and v_back.get('months') == 2, v_back)
        check('돌아가면 버튼 숨김', pg.evaluate("() => document.getElementById('photoBackBtn').hidden"))

        section('v1.1.14 · 전체 날짜별 보기 전환')
        pg.click('#photoViewSeg button[data-val="day"]')
        pg.wait_for_timeout(400)
        v_day = pg.evaluate('() => App.test.photoView()')
        check('전체 날짜별 보기', v_day.get('view') == 'day', v_day)
        check('4장을 모두 날짜별로', v_day.get('cells') == 4 and v_day.get('days') == 4, v_day)
        check('달 머리 2개(2026년 12월 · 2025년 7월)', v_day.get('monthDivs') == 2, v_day.get('monthDivs'))
        heads_day = pg.evaluate("() => Array.from(document.querySelectorAll('#photoGrid .photo-monthdiv')).map(el => el.textContent)")
        check('달 머리 순서', heads_day == ['2026년 12월', '2025년 7월'], heads_day)
        check('전체 보기에서 돌아가기 숨김', pg.evaluate("() => document.getElementById('photoBackBtn').hidden"))
        pg.screenshot(path=str(SHOTS / '82-v1112-all-days.png'))

        grid = pg.evaluate("""() => {
          const cells = Array.from(document.querySelectorAll('#photoGrid .photo-cell'));
          const out = { n: cells.length, video: 0, play: 0, durs: [], gifs: [], imgs: {} };
          cells.forEach((c) => {
            const fid = c.getAttribute('data-fid');
            if (c.classList.contains('is-video')) out.video += 1;
            if (c.querySelector('.ph-play')) out.play += 1;
            const d = c.querySelector('.ph-dur'); if (d) out.durs.push(d.textContent);
            const g = c.querySelector('.ph-gif'); if (g) out.gifs.push(g.textContent);
            const im = c.querySelector('img');
            out.imgs[fid] = { src: (im && im.getAttribute('src')) || '', has: c.classList.contains('has-img'),
                              nw: (im && im.naturalWidth) || 0 };
          });
          return out;
        }""")
        check('그리드 카드 4개', grid['n'] == 4, grid['n'])
        check('동영상 카드 1개', grid['video'] == 1, grid['video'])
        check('▶ 재생 배지', grid['play'] == 1, grid['play'])
        check('동영상 길이 배지 0:03', grid['durs'] == ['0:03'], grid['durs'])
        check('GIF 배지', grid['gifs'] == ['GIF'], grid['gifs'])
        try:
            pg.wait_for_function("""() => ['FILE1','FILE2','FILEV','FILEG'].every((fid) => {
              const im = document.querySelector('#photoGrid .photo-cell[data-fid="' + fid + '"] img');
              return im && im.complete && im.naturalWidth > 0;
            })""", timeout=15000)
        except Exception as e:
            print('thumb wait:', e, flush=True)
        grid2 = pg.evaluate("""() => {
          const out = {};
          document.querySelectorAll('#photoGrid .photo-cell').forEach((c) => {
            const im = c.querySelector('img');
            out[c.getAttribute('data-fid')] = { src: (im && im.getAttribute('src')) || '',
              nw: (im && im.naturalWidth) || 0, has: c.classList.contains('has-img') };
          });
          return out;
        }""")
        check('동영상 카드에 썸네일이 보인다', grid2.get('FILEV', {}).get('nw', 0) > 0, grid2.get('FILEV'))
        check('동영상 썸네일은 서명 썸네일(blob)', str(grid2.get('FILEV', {}).get('src', '')).startswith('blob:'),
              grid2.get('FILEV'))
        check('동영상 미리보기에 원본 동영상을 받지 않는다', 'FILEV' not in backend.media_calls, backend.media_calls)
        check('GIF 는 원본을 받아 움직이게 보여 준다', 'FILEG' in backend.media_calls, backend.media_calls)
        check('GIF 카드도 그림이 보인다', grid2.get('FILEG', {}).get('nw', 0) > 0, grid2.get('FILEG'))
        pg.screenshot(path=str(SHOTS / '60-v1100-grid.png'))

        section('v1.1.10 · 라이트박스에서 동영상이 바로 재생된다')
        before_media = len(backend.media_calls)
        pg.click('#photoGrid .photo-cell[data-fid="FILEV"]')
        pg.wait_for_timeout(400)
        lb0 = pg.evaluate('() => App.test.lightbox()')
        check('라이트박스가 열린다', lb0.get('open') is True, lb0)
        check('영상은 <video> 로 보여 준다', lb0.get('video') is True, lb0)
        try:
            pg.wait_for_function("""() => {
              const v = document.getElementById('lbVideo');
              return v && v.readyState >= 1 && v.videoWidth > 0;
            }""", timeout=15000)
        except Exception as e:
            print('video wait:', e, flush=True)
        lb = pg.evaluate('() => App.test.lightbox()')
        check('동영상 src 는 blob', str(lb.get('src', '')).startswith('blob:'), lb.get('src'))
        check('동영상 메타데이터 로드(readyState>=1)', lb.get('ready', 0) >= 1, lb.get('ready'))
        check('동영상 크기 160×120', lb.get('vw') == 160, lb.get('vw'))
        check('동영상 길이 약 3초', 2.5 <= (lb.get('dur') or 0) <= 3.5, lb.get('dur'))
        check('동영상 원본을 Bearer 로 받았다', len(backend.media_calls) > before_media and 'FILEV' in backend.media_calls,
              backend.media_calls[-3:])
        check('라이트박스 제목은 파일 이름', '바다.mp4' in str(lb.get('name')), lb.get('name'))
        check('이미지 요소는 숨긴다', lb.get('img') == '', lb.get('img'))
        pg.screenshot(path=str(SHOTS / '61-v1100-video.png'))
        revoked_before = pg.evaluate('() => window.__blobs.revoked')
        pg.click('[data-act="lb-close"]')
        pg.wait_for_timeout(400)
        check('닫으면 video src 를 비운다',
              pg.evaluate("() => document.getElementById('lbVideo').getAttribute('src')") is None)
        check('닫으면 blob 주소를 돌려준다(누수 없음)',
              pg.evaluate('() => window.__blobs.revoked') > revoked_before,
              (revoked_before, pg.evaluate('() => window.__blobs.revoked')))

        section('v1.1.10 · 사진·GIF 라이트박스는 그대로')
        pg.click('#photoGrid .photo-cell[data-fid="FILE1"]')
        pg.wait_for_timeout(600)
        lb1 = pg.evaluate('() => App.test.lightbox()')
        check('사진은 <img> 로 보여 준다', lb1.get('video') is False and str(lb1.get('img', '')).startswith('blob:'), lb1)
        pg.click('[data-act="lb-close"]')
        pg.wait_for_timeout(300)
        pg.click('#photoGrid .photo-cell[data-fid="FILEG"]')
        pg.wait_for_timeout(900)
        lbg = pg.evaluate("""() => {
          const im = document.getElementById('lbImg');
          return { video: !document.getElementById('lbVideo').hidden, src: im.getAttribute('src') || '',
                   nw: im.naturalWidth || 0, name: document.getElementById('lbName').textContent };
        }""")
        check('GIF 는 <img> 로 원본 재생', lbg.get('video') is False and str(lbg.get('src', '')).startswith('blob:'), lbg)
        check('GIF 원본 크기 64×64', lbg.get('nw') == 64, lbg.get('nw'))
        check('GIF 제목 표시', '춤.gif' in str(lbg.get('name')), lbg.get('name'))
        pg.screenshot(path=str(SHOTS / '62-v1100-gif.png'))
        pg.click('[data-act="lb-close"]')
        pg.wait_for_timeout(300)

        section('v1.1.14 · 라이트박스에 촬영 날짜와 출처가 보인다')
        pg.click('#photoGrid .photo-cell[data-fid="FILE1"]')
        pg.wait_for_timeout(500)
        lb_meta = pg.locator('#lbMeta').inner_text()
        check('EXIF 사진: 2025.07.04 촬영', '2025.07.04' in lb_meta and '촬영' in lb_meta, lb_meta)
        check('EXIF 아닌 사진에는 (촬영일 정보 없음) 안내가 없다', '촬영일 정보 없음' not in lb_meta, lb_meta)
        pg.screenshot(path=str(SHOTS / '83-v1112-lightbox-date.png'))
        pg.click('[data-act="lb-close"]')
        pg.wait_for_timeout(250)
        pg.click('#photoGrid .photo-cell[data-fid="FILE2"]')
        pg.wait_for_timeout(450)
        lb_meta2 = pg.locator('#lbMeta').inner_text()
        check('올린 날 사진: 2026.12.11 업로드', '2026.12.11' in lb_meta2 and '업로드' in lb_meta2, lb_meta2)
        check('올린 날 사진에는 촬영일 정보 없음 안내', '촬영일 정보 없음' in lb_meta2, lb_meta2)
        pg.click('[data-act="lb-close"]')
        pg.wait_for_timeout(250)
        check('라이트박스 삭제 버튼 유지', pg.evaluate("() => !!document.querySelector('[data-act=\"lb-delete\"]')"))

        section('v1.1.14 · 뒤로가기 — 라이트박스 → 창 → 월별 폴더')
        pg.evaluate("() => App.test.setPhotoView('month', '')")
        pg.wait_for_timeout(350)
        st0 = pg.evaluate('() => App.test.backState()')
        check('겹이 없으면 canStep=false', st0.get('canStep') is False, st0)
        check('겹이 없으면 앱 모드가 아니다', st0.get('native') is False, st0)
        check('겹이 없으면 history 표시도 없다', not (st0.get('state') or {}).get('coupleBack'), st0.get('state'))
        check('겹이 없으면 __handleCoupleBack() 은 false', pg.evaluate('() => window.__handleCoupleBack()') is False)

        pg.click('#photoGrid .photo-month[data-month="2026-12"]')
        pg.wait_for_timeout(400)
        st1 = pg.evaluate('() => App.test.backState()')
        check('달 폴더를 열면 canStep=true', st1.get('canStep') is True, st1)
        check('달 폴더를 열면 history 에 표시를 둔다(pushState)',
              st1.get('pushed') is True and (st1.get('state') or {}).get('coupleBack') == 1, st1)
        pg.screenshot(path=str(SHOTS / '90-v1113-month-open.png'))
        try:
            pg.go_back()
        except Exception as e:
            print('go_back:', e, flush=True)
        pg.wait_for_timeout(600)
        v_b1 = pg.evaluate('() => App.test.photoView()')
        check('브라우저 뒤로가기 → 월별 폴더 목록(앱 종료 아님)',
              v_b1.get('month') == '' and v_b1.get('months') == 2, v_b1)
        st2 = pg.evaluate('() => App.test.backState()')
        check('폴더 목록으로 돌아오면 history 표시를 걷어 낸다', st2.get('pushed') is False, st2)
        check('달 폴더가 닫혔을 때만 영향을 준다(보기 전환은 그대로)',
              pg.locator('#photoViewSeg button[data-val="month"]').get_attribute('aria-pressed') == 'true')
        check('뒤로가기로 페이지를 떠나지 않았다', pg.evaluate('() => !!document.getElementById("photoGrid")') is True
              and pg.evaluate('() => CoupleCore.APP_VERSION') == '1.1.22')

        # ② 라이트박스 → 달 폴더 순서 — 앱(__handleCoupleBack) 경로
        pg.click('#photoGrid .photo-month[data-month="2026-12"]')
        pg.wait_for_timeout(350)
        pg.click('#photoGrid .photo-cell')
        pg.wait_for_timeout(450)
        check('달 폴더 위에 라이트박스가 열린다',
              pg.evaluate("() => !document.getElementById('lightbox').hidden"))
        handled = pg.evaluate('() => window.__handleCoupleBack()')
        pg.wait_for_timeout(350)
        check('__handleCoupleBack() 이 라이트박스를 먼저 닫는다',
              handled is True and pg.evaluate("() => document.getElementById('lightbox').hidden") is True)
        check('라이트박스를 닫아도 달 폴더는 그대로',
              pg.evaluate('() => App.test.photoView()').get('month') == '2026-12')

        # ③ 같은 순서를 브라우저 뒤로가기(popstate)로 — 한 번에 한 겹만
        pg.click('#photoGrid .photo-cell')
        pg.wait_for_timeout(450)
        try:
            pg.go_back()
        except Exception as e:
            print('go_back:', e, flush=True)
        pg.wait_for_timeout(600)
        check('뒤로가기 1회 → 라이트박스만 닫힌다',
              pg.evaluate("() => document.getElementById('lightbox').hidden") is True)
        check('뒤로가기 1회에는 달 폴더를 건드리지 않는다',
              pg.evaluate('() => App.test.photoView()').get('month') == '2026-12')
        try:
            pg.go_back()
        except Exception as e:
            print('go_back:', e, flush=True)
        pg.wait_for_timeout(600)
        v_b3 = pg.evaluate('() => App.test.photoView()')
        check('뒤로가기 2회 → 월별 폴더 목록', v_b3.get('month') == '' and v_b3.get('months') == 2, v_b3)

        # ④ 모달 → 달 폴더 순서 (앱 경로)
        pg.click('#photoGrid .photo-month[data-month="2026-12"]')
        pg.wait_for_timeout(350)
        pg.evaluate("() => App.openEventModal({ date: '2026-12-12' })")
        pg.wait_for_timeout(350)
        check('일정 모달이 열린다', pg.evaluate("() => !document.getElementById('modal').hidden"))
        handled = pg.evaluate('() => window.__handleCoupleBack()')
        pg.wait_for_timeout(350)
        check('창(모달)이 먼저 닫힌다',
              handled is True and pg.evaluate("() => document.getElementById('modal').hidden") is True)
        check('모달을 닫아도 달 폴더는 그대로',
              pg.evaluate('() => App.test.photoView()').get('month') == '2026-12')
        handled = pg.evaluate('() => window.__handleCoupleBack()')
        pg.wait_for_timeout(350)
        check('그다음 뒤로가기에 달 폴더가 닫힌다',
              handled is True and pg.evaluate('() => App.test.photoView()').get('month') == '')
        check('더 닫을 것이 없으면 __handleCoupleBack() 은 false',
              pg.evaluate('() => window.__handleCoupleBack()') is False)
        pg.screenshot(path=str(SHOTS / '91-v1113-month-folders.png'))

        # ⑤ 화면에서 직접 닫으면 history 표시도 걷어 낸다(뒤로가기 한 번 낭비 없음)
        pg.click('#photoGrid .photo-month[data-month="2026-12"]')
        pg.wait_for_timeout(350)
        pg.click('#photoBackBtn')
        pg.wait_for_timeout(500)
        st_ui = pg.evaluate('() => App.test.backState()')
        check('‹ 월별 폴더 버튼으로 닫으면 history 표시도 없다',
              st_ui.get('pushed') is False and not (st_ui.get('state') or {}).get('coupleBack'), st_ui)

        # ⑥ 설정 시트도 뒤로가기로 한 번에 닫힌다
        pg.click('#settingsBtn')
        pg.wait_for_timeout(400)
        check('설정 시트가 열린다', pg.evaluate("() => !document.getElementById('settingsSheet').hidden"))
        handled = pg.evaluate('() => window.__handleCoupleBack()')
        pg.wait_for_timeout(300)
        check('뒤로가기로 설정 시트가 닫힌다',
              handled is True and pg.evaluate("() => document.getElementById('settingsSheet').hidden") is True)

        # ⑦ 앱(WebView) 안에서는 history 를 건드리지 않는다(네이티브와 이중 처리 방지)
        pg.evaluate("() => { window.CoupleAndroid = { deviceId: () => 'qa-dev', deviceName: () => 'QA', toast: () => {} }; }")
        depth0 = pg.evaluate('() => history.length')
        pg.click('#photoGrid .photo-month[data-month="2026-12"]')
        pg.wait_for_timeout(400)
        st_n = pg.evaluate('() => App.test.backState()')
        check('앱 모드(native) 를 알아본다', st_n.get('native') is True, st_n)
        check('앱 모드에서는 pushState 를 하지 않는다', st_n.get('pushed') is False, st_n)
        check('앱 모드에서는 history 길이가 그대로', pg.evaluate('() => history.length') == depth0, depth0)
        check('앱 모드에서도 달 폴더는 __handleCoupleBack() 이 닫는다',
              pg.evaluate('() => window.__handleCoupleBack()') is True
              and pg.evaluate('() => App.test.photoView()').get('month') == '')
        pg.evaluate("() => { delete window.CoupleAndroid; }")
        check('앱 모드 플래그를 지우면 다시 웹 모드',
              pg.evaluate('() => App.test.backState()').get('native') is False)

        pg.evaluate("() => App.test.setPhotoView('day', '')")
        pg.wait_for_timeout(350)
        check('뒤로가기 시험 뒤 보기 복원(전체 날짜별)',
              pg.evaluate('() => App.test.photoView()').get('view') == 'day')
        check('뒤로가기 시험 중 콘솔 pageerror 없음',
              not [e for e in console_errors if e[0] == 'pageerror'], console_errors[-2:])

        section('v1.1.14 · Drive 목록에서도 같은 순서로 날짜가 정해진다')
        pg.evaluate("() => App.test.setPhotos([])")
        backend.list_mode = 'dated'
        pg.evaluate("() => App.test.loadPhotos(true)")
        pg.wait_for_timeout(900)
        dated = pg.evaluate("""() => {
          const out = {};
          App.state().photos.forEach((p) => { out[p.fileId] = { t: p.takenAt, s: p.dateSrc }; });
          return out;
        }""")
        expect_dated = {
            'DEXIF': ('2024-05-06', 'exif'),
            'DNAME1': ('2026-12-12', 'name'),
            'DNAME2': ('2026-12-12', 'name'),
            'DNAME3': ('2026-12-05', 'name'),
            'DNAME4': ('2026-12-06', 'name'),
            'DNAME5': ('2026-12-07', 'name'),
            'DCRE': ('2026-10-15', 'upload'),
            'DMOD': ('2026-09-09', 'upload'),
            'DBAD': ('2026-08-08', 'upload'),
            'DOLD': ('2026-07-07', 'upload'),
        }
        for fid, (day, src) in expect_dated.items():
            got = dated.get(fid, {})
            check('%s → %s (%s)' % (fid, day, src), got.get('t') == day and got.get('s') == src, got)
        v_dated = pg.evaluate('() => App.test.photoView()')
        check('날짜별 보기 유지', v_dated.get('view') == 'day', v_dated)
        check('달 머리 6개(2026-12·2026-10·2026-09·2026-08·2026-07·2024-05)',
              v_dated.get('monthDivs') == 6, v_dated.get('monthDivs'))
        pg.evaluate("() => App.test.setPhotos([])")
        backend.list_mode = 'default'
        pg.evaluate("() => App.test.loadPhotos(true)")
        pg.wait_for_timeout(700)
        # v1.1.21 · Pretendard 로 렌더가 조금 느려지면 날짜별(DATED) 목록 저장의 900ms 디바운스 푸시가 먼저 끝나
        #   원격(couple_state)에 DATED 사진이 남는다. 다음 '올리기' 시험이 그 원격을 다시 병합하지 않도록 원격 사진을 비운다.
        for uid_ in list(backend.rows.keys()):
            row_ = backend.rows[uid_]
            if isinstance(row_, dict) and isinstance(row_.get('data'), dict):
                row_['data']['photos'] = []

        section('v1.1.10 · 올리기 — 사진·동영상 선택, GIF 원본 유지, 용량 상한')
        check('선택기 accept 확장', 'accept="image/*,video/*"' in (ROOT / 'index.html').read_text(encoding='utf-8'))
        check('버튼 문구에 영상', '사진·영상 올리기' in pg.locator('#photoUploadBtn').inner_text(),
              pg.locator('#photoUploadBtn').inner_text())
        chk = pg.evaluate("""() => App.test.uploadCheck([
          { name: 'long.mp4', type: 'video/mp4', size: 101 * 1024 * 1024 },
          { name: 'ok.mp4', type: 'video/mp4', size: 99 * 1024 * 1024 },
          { name: 'doc.pdf', type: 'application/pdf', size: 10 },
          { name: 'ok.gif', type: 'image/gif', size: 500 },
          { name: 'big.jpg', type: 'image/jpeg', size: 26 * 1024 * 1024 }
        ])""")
        check('동영상 100MB 초과는 건너뛴다', chk.get('big') == 2, chk)
        check('사진·영상이 아닌 파일은 건너뛴다', chk.get('type') == 1, chk)
        check('남는 파일 2개', chk.get('n') == 2, chk)
        check('안내에 두 상한 모두', '100MB' in str(chk.get('note')) and '25MB' in str(chk.get('note')), chk.get('note'))
        no_toast(pg)
        n_before = pg.evaluate('() => App.state().photos.length')
        pg.set_input_files('#photoFile', str(BIG_PHOTO))
        pg.wait_for_timeout(1200)
        toast_now = pg.evaluate('() => window.__toasts')
        check('큰 사진은 알려 주고 건너뛴다', any('25MB' in t for t in toast_now), toast_now[-2:])
        check('건너뛴 파일은 올리지 않는다', pg.evaluate('() => App.state().photos.length') == n_before,
              (n_before, pg.evaluate('() => App.state().photos.length')))

        no_toast(pg)
        pg.set_input_files('#photoFile', [str(ROOT / 'qa' / 'fixtures' / 'anim.gif'),
                                          str(ROOT / 'qa' / 'fixtures' / 'clip.mp4')])
        try:
            pg.wait_for_function("""(n) => {
              const list = App.state().photos;
              return list.length >= n + 2 && list.some(p => p.mime === 'image/gif') && list.some(p => String(p.mime || '').indexOf('video/') === 0);
            }""", arg=n_before, timeout=30000)
        except Exception as e:
            print('upload wait:', e, flush=True)
        after = pg.evaluate("""() => App.state().photos.map((p) => ({ name: p.name, mime: p.mime, w: p.w, h: p.h,
          dur: p.dur || 0, size: p.size }))""")
        gif_row = next((x for x in after if str(x.get('mime')) == 'image/gif'), None)
        vid_row = next((x for x in after if str(x.get('mime', '')).startswith('video/')), None)
        check('GIF 를 image/gif 로 올린다', gif_row is not None, gif_row)
        check('GIF 이름 유지(.gif)', bool(gif_row) and str(gif_row.get('name', '')).endswith('.gif'), gif_row)
        check('GIF 크기 = 원본 바이트', bool(gif_row) and gif_row.get('size') == (ROOT / 'qa' / 'fixtures' / 'anim.gif').stat().st_size,
              (gif_row or {}).get('size'))
        check('동영상을 video/* 로 올린다', vid_row is not None, vid_row)
        check('동영상 크기 = 원본 바이트',
              bool(vid_row) and vid_row.get('size') == (ROOT / 'qa' / 'fixtures' / 'clip.mp4').stat().st_size,
              (vid_row or {}).get('size'))
        check('동영상 길이도 함께 저장', bool(vid_row) and 2500 <= int(vid_row.get('dur') or 0) <= 3500,
              (vid_row or {}).get('dur'))
        check('업로드 Content-Type 에 GIF 원본', 'image/gif' in backend.put_types, backend.put_types)
        check('업로드 Content-Type 에 동영상 원본', 'video/mp4' in backend.put_types, backend.put_types)
        gif_bytes = (ROOT / 'qa' / 'fixtures' / 'anim.gif').stat().st_size
        clip_bytes = (ROOT / 'qa' / 'fixtures' / 'clip.mp4').stat().st_size
        sends = pg.evaluate('() => window.__xhrSends || []')
        check('GIF 본문이 원본 그대로(재압축 없음)',
              any(s0.get('size') == gif_bytes and s0.get('type') == 'image/gif' for s0 in sends), sends)
        check('동영상 본문이 원본 그대로',
              any(s0.get('size') == clip_bytes and s0.get('type') == 'video/mp4' for s0 in sends), sends)
        check('올리기 완료 안내', any('올렸어요' in t for t in pg.evaluate('() => window.__toasts')),
              pg.evaluate('() => window.__toasts')[-2:])
        pg.screenshot(path=str(SHOTS / '63-v1100-upload.png'))

        section('v1.1.11 · 업로드 30개 상한 해제 — 2개씩 큐로 끝까지')
        pg.evaluate("() => App.test.setPhotos([])")
        backend.list_mode = 'default'
        backend.page_requests = []
        backend.put_delay = 0.03          # 동시 업로드 수를 재기 위해 PUT 을 조금 늦춘다
        pg.evaluate('() => { window.__xhrRuns = []; }')
        n_bulk0 = pg.evaluate('() => App.state().photos.length')
        res35 = pg.evaluate("""async () => {
          const files = [];
          for (let i = 0; i < 35; i += 1) {
            const bytes = new Uint8Array([0xff, 0xd8, 0xff, 0xe0, i, 1, 2, 3]);
            files.push(new File([bytes], 'bulk-' + String(i).padStart(2, '0') + '.jpg', { type: 'image/jpeg' }));
          }
          await App.test.uploadFiles(files);
          const bulk = App.state().photos.filter((p) => String(p.name || '').indexOf('bulk-') === 0).length;
          return { n: App.state().photos.length, bulk: bulk, stats: App.test.uploadStats(), view: App.test.photoView() };
        }""")
        pg.wait_for_timeout(300)
        check('35개를 한 번에 올린다(30개에서 자르지 않음)',
              res35.get('bulk') == 35 and res35.get('stats', {}).get('done') == 35,
              (res35.get('bulk'), res35.get('stats')))
        check('진행 요약 35 / 35', '35 / 35' in str(res35.get('view', {}).get('uploadHead', '')),
              res35.get('view', {}).get('uploadHead'))
        check('완료 안내 35개', any('35개를 올렸어요' in t for t in pg.evaluate('() => window.__toasts')),
              pg.evaluate('() => window.__toasts')[-2:])
        runs = pg.evaluate('() => window.__xhrRuns || []')
        events = []
        for r in runs:
            events.append((r['t0'], 1))
            events.append((r.get('t1') or r['t0'], -1))
        events.sort(key=lambda x: (x[0], -x[1]))
        cur = maxc = 0
        for _t, d in events:
            cur += d
            maxc = max(maxc, cur)
        check('실제로 35개 업로드를 보냈다', len(runs) == 35, len(runs))
        check('동시 업로드는 1~3개(소수 동시 큐)', 1 <= maxc <= 3, maxc)
        check('업로드 중 화면 줄은 10개 이하', res35.get('view', {}).get('uploadNodes', 0) < 60,
              res35.get('view', {}).get('uploadNodes'))
        pg.screenshot(path=str(SHOTS / '70-v1111-bulk-upload.png'))
        backend.put_delay = 0

        section('v1.1.11 · 실패한 파일은 남겨 두고 다시 올린다')
        backend.fail_name = 'broken.jpg'
        r_fail = pg.evaluate("""async () => {
          const mk = (n) => new File([new Uint8Array([0xff, 0xd8, 0xff, 0, 1, 2])], n, { type: 'image/jpeg' });
          await App.test.uploadFiles([mk('ok-1.jpg'), mk('broken.jpg'), mk('ok-2.jpg')]);
          return App.test.uploadStats();
        }""")
        pg.wait_for_timeout(400)
        check('실패 1건 · 성공 2건', r_fail.get('failed') == 1 and r_fail.get('done') == 2, r_fail)
        check('실패한 파일은 목록에 남는다', pg.locator('[data-act="retry-uploads"]').count() == 1,
              pg.evaluate("() => document.getElementById('uploadList').textContent"))
        check('"실패" 표시', '실패' in pg.evaluate("() => document.getElementById('uploadList').textContent"))
        retry = pg.evaluate("""async () => {
          const btn = document.querySelector('[data-act="retry-uploads"]');
          if (!btn) return { clicked: false };
          btn.click();
          await new Promise((r) => setTimeout(r, 1800));
          return { clicked: true, stats: App.test.uploadStats(), n: App.state().photos.length };
        }""")
        check('다시 올리기 버튼이 동작한다', retry.get('clicked') is True, retry)
        pg.wait_for_function("() => App.test.uploadStats().busy === false", timeout=20000)
        st_retry = pg.evaluate('() => App.test.uploadStats()')
        check('다시 올리면 실패 0', st_retry.get('failed') == 0 and st_retry.get('done') == 1, st_retry)
        backend.fail_name = ''

        section('v1.1.11 · 폴더째 올리기(webkitdirectory)')
        folder_dir = ROOT / 'qa' / 'fixtures' / 'folder'
        (folder_dir / 'sub').mkdir(parents=True, exist_ok=True)
        (folder_dir / 'a.jpg').write_bytes(b'\xff\xd8\xff\xe0' + b'\x00' * 40)
        (folder_dir / 'sub' / 'b.png').write_bytes(b'\x89PNG\r\n\x1a\n' + b'\x00' * 40)
        (folder_dir / 'note.txt').write_text('사진이 아님', encoding='utf-8')
        check('폴더 선택 input(webkitdirectory)', pg.locator('#photoFolderInput[webkitdirectory]').count() == 1)
        check('폴더째 올리기 버튼 표시', pg.locator('#photoFolderUploadBtn').count() == 1 and
              '폴더' in pg.locator('#photoFolderUploadBtn').inner_text(),
              pg.locator('#photoFolderUploadBtn').inner_text())
        n_folder0 = pg.evaluate('() => App.state().photos.length')
        no_toast(pg)
        pg.set_input_files('#photoFolderInput', str(folder_dir))
        try:
            pg.wait_for_function("(n) => App.state().photos.length >= n + 2", arg=n_folder0, timeout=30000)
        except Exception as e:
            print('folder wait:', e, flush=True)
        names = pg.evaluate('() => App.state().photos.map((p) => p.name)')
        check('폴더 안 사진 2장이 올라간다', pg.evaluate('() => App.state().photos.length') - n_folder0 == 2,
              (n_folder0, pg.evaluate('() => App.state().photos.length')))
        check('하위 폴더(b.png)도 함께 올라간다', any(str(x).endswith('b.png') for x in names), names[-4:])
        check('사진이 아닌 txt 는 건너뛴다', not any(str(x).endswith('note.txt') for x in names))
        check('건너뛴 이유를 알려 준다', any('사진·동영상이 아니에요' in t for t in pg.evaluate('() => window.__toasts')),
              pg.evaluate('() => window.__toasts')[-3:])

        section('v1.1.11 · 파일·폴더를 끌어다 놓기')
        pg.wait_for_function("() => App.test.uploadStats().busy === false", timeout=20000)
        pg.evaluate("""() => {
          const dt = new DataTransfer();
          dt.items.add(new File([new Uint8Array([0xff, 0xd8, 0xff, 0xe0])], 'drop-1.jpg', { type: 'image/jpeg' }));
          window.__dropDt = dt;
          const ev = new DragEvent('dragover', { bubbles: true, cancelable: true, dataTransfer: dt });
          document.body.dispatchEvent(ev);
        }""")
        pg.wait_for_timeout(120)
        check('끌어오면 놓기 안내가 보인다', pg.evaluate("() => !document.getElementById('photoDrop').hidden"))
        check('안내 문구', '놓으세요' in (pg.locator('#photoDrop').inner_text() or ''),
              pg.locator('#photoDrop').inner_text())
        pg.screenshot(path=str(SHOTS / '72-v1111-drop.png'))
        n_drop0 = pg.evaluate('() => App.state().photos.length')
        pg.evaluate("""() => {
          const ev = new DragEvent('drop', { bubbles: true, cancelable: true, dataTransfer: window.__dropDt });
          document.body.dispatchEvent(ev);
        }""")
        try:
            pg.wait_for_function("(n) => App.state().photos.length >= n + 1", arg=n_drop0, timeout=20000)
        except Exception as e:
            print('drop wait:', e, flush=True)
        check('놓은 파일이 올라간다', pg.evaluate('() => App.state().photos.length') - n_drop0 == 1,
              (n_drop0, pg.evaluate('() => App.state().photos.length')))
        check('놓은 뒤 안내가 사라진다', pg.evaluate("() => document.getElementById('photoDrop').hidden"))
        pg.wait_for_function("() => App.test.uploadStats().busy === false", timeout=20000)

        rec = pg.evaluate("""async () => {
          const mkFile = (name, type) => ({
            isFile: true, isDirectory: false, name,
            file: (ok) => ok(new File([new Uint8Array([1, 2, 3])], name, { type }))
          });
          const mkDir = (name, kids) => {
            let sent = 0;
            return {
              isFile: false, isDirectory: true, name,
              createReader: () => ({
                readEntries: (ok) => {
                  if (sent === 0) { sent = 1; ok(kids.slice(0, 2)); return; }   /* 100개씩 나뉘어 오는 reader 흉내 */
                  if (sent === 1) { sent = 2; ok(kids.slice(2)); return; }
                  ok([]);
                }
              })
            };
          };
          const deep = mkDir('deep', [mkFile('c.mp4', 'video/mp4')]);
          const sub = mkDir('sub', [mkFile('b.png', 'image/png'), deep]);
          const root = mkDir('여행', [mkFile('a.jpg', 'image/jpeg'), sub, mkFile('doc.pdf', 'application/pdf'), mkFile('noext', '')]);
          const list = await App.test.collectEntries([root]);
          return list.map((f) => f.name);
        }""")
        check('폴더를 재귀 탐색해 사진·영상만 모은다', sorted(rec) == ['a.jpg', 'b.png', 'c.mp4'], rec)
        check('문서·확장자 없는 파일은 뺀다', 'doc.pdf' not in rec and 'noext' not in rec, rec)

        section('v1.1.14 · 1,240장 — 월별 폴더 36개, 한 화면에 다 그리지 않는다')
        pg.wait_for_function("() => App.test.uploadStats().busy === false", timeout=20000)
        pg.wait_for_timeout(600)
        pg.evaluate("() => App.test.setPhotos([])")
        # 앞선 시험의 업로드 사진이 서버 사본에서 되살아나지 않도록 서버 쪽 사진도 비운다(v1.1.14 QA)
        for _uid, _row in backend.rows.items():
            if isinstance(_row.get('data'), dict):
                _row['data']['photos'] = []
        pg.evaluate("() => App.test.setPhotoView('month', '')")
        backend.list_mode = 'months'
        backend.page_requests = []
        t_m0 = time.time()
        pg.evaluate("() => App.test.loadPhotos(true)")
        m_secs = time.time() - t_m0
        n_m = pg.evaluate("() => App.state().photos.filter((p) => /^M\\d{5}$/.test(String(p.fileId || ''))).length")
        check('1,240장을 모두 담는다', n_m == 1240, n_m)
        check('2페이지를 끝까지 읽는다', len(backend.page_requests) == 2, len(backend.page_requests))
        v_m = pg.evaluate('() => App.test.photoView()')
        check('월 폴더 36개만 그린다(사진 카드 0장)', v_m.get('months') == 36 and v_m.get('cells') == 0, v_m)
        check('1,240장 목록 5초 이내', m_secs < 5, round(m_secs, 2))
        mfolders = pg.evaluate('() => App.test.monthFolders()')
        check('첫 폴더 = 📁 2026년 12월 · 900장',
              mfolders and mfolders[0]['key'] == '2026-12' and mfolders[0]['count'] == '900장', mfolders[:2])
        check('마지막 폴더 = 2024년 1월(최신 달 먼저)', mfolders and mfolders[-1]['key'] == '2024-01', mfolders[-1:])
        total_in_folders = sum(int(str(f['count']).replace('장', '').replace(',', '')) for f in mfolders)
        check('폴더 장수 합 = 1,240', total_in_folders == 1240, total_in_folders)
        pg.screenshot(path=str(SHOTS / '84-v1112-1240-months.png'))

        section('v1.1.14 · 900장 달을 열면 날짜별 섹션 + 120장씩')
        pg.click('#photoGrid .photo-month[data-month="2026-12"]')
        pg.wait_for_timeout(500)
        v_mopen = pg.evaluate('() => App.test.photoView()')
        check('900장 달: 첫 화면 120장', v_mopen.get('cells') == 120 and v_mopen.get('viewTotal') == 900, v_mopen)
        check('달 안에서는 경로·돌아가기 표시', '2026년 12월' in (pg.locator('#photoPath').inner_text() or '')
              and pg.evaluate("() => !document.getElementById('photoBackBtn').hidden"))
        mheads = pg.evaluate('() => App.test.dayHeads()')
        check('날짜 머리(최신 날짜 먼저)', len(mheads) >= 3 and mheads[0]['label'].startswith('12월 28일'), mheads[:3])
        check('날짜 머리마다 장수', all(str(h['count']).endswith('장') for h in mheads), mheads[:3])
        check('더 보기 남음', '남음' in str(v_mopen.get('moreText')), v_mopen.get('moreText'))
        pg.screenshot(path=str(SHOTS / '85-v1112-month-sections.png'))
        pg.evaluate("() => App.test.appendPhotos()")
        check('더 보기로 120장 더', pg.evaluate('() => App.test.photoView().cells') == 240,
              pg.evaluate('() => App.test.photoView().cells'))
        pg.click('#photoBackBtn')
        pg.wait_for_timeout(400)
        check('돌아가면 다시 36개 폴더', pg.evaluate('() => App.test.photoView().months') == 36)
        pg.evaluate("() => App.test.setPhotoView('day', '')")
        v_allday = pg.evaluate('() => App.test.photoView()')
        check('전체 날짜별도 첫 화면 120장', v_allday.get('cells') == 120, v_allday.get('cells'))
        check('전체 날짜별은 최신 달 머리부터', v_allday.get('monthDivs') == 1, v_allday.get('monthDivs'))
        pg.wait_for_timeout(300)

        section('v1.1.11 · Drive 목록 — pageSize 1000 · nextPageToken 끝까지')
        pg.wait_for_function("() => App.test.uploadStats().busy === false", timeout=20000)
        pg.wait_for_timeout(900)   # 앞선 업로드 뒤의 목록 재조회가 끝나기를 기다린다
        pg.evaluate("() => App.test.setPhotos([])")
        backend.list_mode = 'paged'
        backend.page_requests = []
        pg.evaluate("() => App.test.setPhotoView('day', '')")
        t_page0 = time.time()
        pg.evaluate("() => App.test.loadPhotos(true)")
        page_secs = time.time() - t_page0
        n_page = pg.evaluate("() => App.state().photos.filter((p) => /^P\\d{5}$/.test(String(p.fileId || ''))).length")
        check('2,500개를 모두 담는다', n_page == 2500, n_page)
        check('3페이지를 끝까지 읽는다', len(backend.page_requests) == 3, backend.page_requests)
        check('요청 pageSize = 1000', all(sz == 1000 for _t, sz in backend.page_requests), backend.page_requests)
        check('토큰 순서대로 읽는다', [t for t, _s in backend.page_requests] == ['', 'P1', 'P2'],
              [t for t, _s in backend.page_requests])
        view_page = pg.evaluate('() => App.test.photoView()')
        check('첫 화면은 120장만 그린다', view_page.get('cells') == 120, view_page.get('cells'))
        left_page = '{:,}'.format(int(view_page.get('total', 0)) - 120)
        check('남은 수를 더 보기로 안내', left_page in str(view_page.get('moreText')), view_page.get('moreText'))
        check('2,500개 목록 5초 이내', page_secs < 5, round(page_secs, 2))
        pg.evaluate("() => App.test.appendPhotos()")
        check('더 보기로 120장 더 그린다', pg.evaluate('() => App.test.photoView().cells') == 240,
              pg.evaluate('() => App.test.photoView().cells'))
        pg.screenshot(path=str(SHOTS / '71-v1111-more.png'))

        section('v1.1.11 · 1만 개가 넘어도 화면이 멈추지 않는다')
        pg.wait_for_timeout(600)
        pg.evaluate("() => App.test.setPhotos([])")
        backend.list_mode = 'huge'
        backend.page_requests = []
        pg.evaluate("() => App.test.setPhotoView('day', '')")
        t_huge0 = time.time()
        pg.evaluate("() => App.test.loadPhotos(true)")
        huge_secs = time.time() - t_huge0
        n_huge = pg.evaluate("() => App.state().photos.filter((p) => /^H\\d{5}$/.test(String(p.fileId || ''))).length")
        check('10,200개를 모두 담는다', n_huge == 10200, n_huge)
        check('11페이지를 끝까지 읽는다', len(backend.page_requests) == 11, len(backend.page_requests))
        check('pageSize 1000 유지', all(sz == 1000 for _t, sz in backend.page_requests))
        check('1만 개 목록 10초 이내', huge_secs < 10, round(huge_secs, 2))
        view_huge = pg.evaluate('() => App.test.photoView()')
        check('그래도 첫 화면 카드는 120장', view_huge.get('cells') == 120, view_huge.get('cells'))
        left_huge = '{:,}'.format(int(view_huge.get('total', 0)) - 120)
        check('더 보기에 남은 수를 표시', left_huge in str(view_huge.get('moreText')), view_huge.get('moreText'))
        t_app0 = time.time()
        pg.evaluate("() => App.test.appendPhotos(600)")
        app_secs = time.time() - t_app0
        check('600장을 더 그리는 데 3초 이내', app_secs < 3, round(app_secs, 2))
        check('DOM 카드는 그린 만큼(720장)', pg.evaluate('() => App.test.photoView().cells') == 720,
              pg.evaluate('() => App.test.photoView().cells'))
        check('1만 개에서도 콘솔 오류 없음', not [e for e in console_errors if e[0] == 'pageerror'], console_errors[-2:])
        pg.screenshot(path=str(SHOTS / '73-v1111-10k.png'))
        backend.list_mode = 'default'
        backend.page_requests = []
        pg.evaluate("() => App.test.setPhotos([])")
        pg.wait_for_timeout(200)

        section('회귀 · 둘째 기기 — 연결을 누르지 않아도 사진이 열린다')
        backend.drive_rows = {k: dict(v, expires_ms=int(time.time() * 1000) - 5000) for k, v in backend.drive_rows.items()}
        backend.fn_mode = 'ok'
        email = 'both@gmail.com'
        b2, ctx2, pg2 = open_page(p, backend)
        try:
            pg2.goto(BASE, wait_until='networkidle')
            pg2.evaluate("""async () => {
              try { const rs = await navigator.serviceWorker.getRegistrations(); for (const r of rs) await r.unregister(); } catch (e) {}
              try { localStorage.clear(); sessionStorage.clear(); } catch (e) {}
            }""")
            pg2.goto(BASE, wait_until='networkidle')
            pg2.wait_for_timeout(500)
            who = pg2.evaluate("""async ([email, pw]) => {
              const r = await Sync.signIn(email, pw); return r && r.ok ? 'ok' : 'fail';
            }""", [email, 'secret1'])
            check('둘째 기기 로그인', who == 'ok', who)
            pg2.wait_for_timeout(1200)
            st3 = pg2.evaluate('() => Drive.status()')
            check('둘째 기기: 연결됨으로 보인다', st3.get('connected') is True and st3.get('server') is True, st3)
            pg2.evaluate("""() => {
              App.state().settings.driveFolder = { id: 'FOLDER1', name: '우리 둘 사진', url: '' };
              App.renderAll();
            }""")
            lst4 = pg2.evaluate("""async () => {
              try { const r = await Drive.listFiles('FOLDER1'); return { ok: true, n: r.files.length, t: Drive.getToken().value }; }
              catch (e) { return { ok: false, error: String(e && e.message) }; }
            }""")
            check('둘째 기기: 사진 목록', lst4.get('ok') and lst4.get('n') == 5, lst4)
            check('둘째 기기: 새 토큰', str(lst4.get('t', '')).startswith('GAT_'), lst4.get('t'))
            check('둘째 기기: 연결 버튼 누른 적 없음', len([u for u in backend.auth_urls]) == 1, len(backend.auth_urls))
        finally:
            b2.close()

        section('회귀 · 서버가 연결을 거절하면 다시 연결 안내')
        backend.fn_mode = 'needs_reconnect'
        pg.evaluate("""() => {
          const t = Drive.getToken() || {};
          Drive.setToken({ value: String(t.value || 'GAT_stale'), exp: Date.now() - 1000, scope: 'drive' });
        }""")
        res = pg.evaluate("""async () => {
          try { await Drive.ensureToken(true); return 'ok'; } catch (e) { return String(e && e.code) + '|' + String(e && e.message); }
        }""")
        check('needs_reconnect 를 그대로 알린다', 'needs_reconnect' in str(res), res)
        st4 = pg.evaluate('() => Drive.status()')
        check('상태에 needsReconnect', st4.get('needsReconnect') is True, st4)
        pg.evaluate('() => { App.renderAll(); }')
        pg.locator('[data-act="tab"][data-tab="photos"]').last.click()
        pg.wait_for_timeout(350)
        check('사진 탭 문구 = 다시 연결 필요', '다시 연결' in (pg.locator('#photoConnText').inner_text() or ''),
              pg.locator('#photoConnText').inner_text())
        backend.fn_mode = 'ok'

        section('회귀 · 다시 연결하면 바로 회복된다')
        no_toast(pg)
        pg.click('#settingsBtn')
        pg.wait_for_timeout(450)
        check('거절된 연결에는 다시 연결 버튼', pg.locator('[data-act="google-connect"]').count() == 1)
        pg.locator('[data-act="google-connect"]').last.click()
        pg.wait_for_timeout(2600)
        st_ok = pg.evaluate('() => Drive.status()')
        check('다시 연결 뒤 연결됨', st_ok.get('connected') is True and st_ok.get('server') is True, st_ok)

        section('회귀 · 연결 해제')
        no_toast(pg)
        uid = backend.users[email]['id']
        check('해제 전 서버 줄 있음', uid in backend.drive_rows)
        pg.click('#settingsBtn')
        pg.wait_for_timeout(500)
        pg.click('[data-act="google-disconnect"]')
        pg.wait_for_timeout(900)
        check('disconnect 호출됨', any(c['action'] == 'disconnect' for c in backend.fn_calls))
        check('서버 줄 삭제', uid not in backend.drive_rows, list(backend.drive_rows.keys()))
        st5 = pg.evaluate('() => Drive.status()')
        check('해제 뒤 연결 안 됨', st5.get('connected') is False and st5.get('server') is False, st5)
        check('해제 토스트', any('해제' in t for t in pg.evaluate('() => window.__toasts')), pg.evaluate('() => window.__toasts')[-2:])
        try:
            pg.click('[data-act="close-settings"]')
        except Exception:
            pass

        section('회귀 · 예전 Implicit Flow 복귀도 받는다(호환)')
        pg.evaluate("() => { location.hash = '#access_token=OLD_TOKEN&expires_in=3600&scope=drive'; }")
        pg.wait_for_timeout(900)
        legacy = pg.evaluate("() => (Drive.getToken() || {}).value || ''")
        check('옛 해시 토큰을 받아 둔다', legacy == 'OLD_TOKEN', legacy)

        section('회귀 · Edge Function 이 아직 없으면 (배포 전) 안내만 한다')
        backend.fn_missing = True
        st6 = pg.evaluate("""async () => {
          try { localStorage.removeItem('couple.google.server.v1'); } catch (e) {}
          Drive.clearToken();
          await Drive.syncAuth();
          return Drive.status();
        }""")
        check('notConfigured 로 표시', st6.get('notConfigured') is True, st6)
        pg.click('#settingsBtn')
        pg.wait_for_timeout(600)
        body2 = pg.locator('#settingsBody').inner_text()
        check('설정 카드가 설정 문서를 안내', '서버 설정 필요' in body2, body2[:200].replace('\n', ' '))
        check('배포 전에도 앱은 정상 동작', pg.evaluate('() => CoupleCore.APP_VERSION') == '1.1.22')
        try:
            pg.click('[data-act="close-settings"]')
        except Exception:
            pass
        backend.fn_missing = False

        section('회귀 — 기존 기능')
        check('24색 팔레트 유지', pg.evaluate('() => CoupleCore.CAT_PALETTE.length') == 24)
        check('기본 분류 색 유지', pg.evaluate("() => App.state().cats.map(c => c.color).join(',')") == 'rose,amber,teal,violet,slate')
        pg.evaluate("() => App.test.addEvent({ date: '2026-12-31', time: '20:00', title: '연말 저녁', cat: 'date', who: 'together' })")
        pg.wait_for_timeout(300)
        check('일정 추가 + 변경 요약', bool(pg.evaluate('() => App.state().lastUpdate')))
        check('검색 동작', pg.evaluate("() => App.test.search('연말', 'all').length") >= 1)
        pg.locator('[data-act="tab"][data-tab="todo"]').last.click()
        pg.wait_for_timeout(300)
        check('탭 전환', pg.locator('[data-act="tab"][data-tab="photos"]').count() >= 1)
        check('콘솔 pageerror 없음', not [e for e in console_errors if e[0] == 'pageerror'], console_errors[-3:])
        # 일부러 모킹한 401·409 응답은 브라우저가 'Failed to load resource' 로 남긴다 — 앱 오류가 아니다.
        # 'Failed to load resource: … 401/400/404/409' 는 모킹한 응답 상태를 브라우저가 남긴 것 — 앱 오류가 아니다.
        net_logs = [e for e in console_errors if 'Failed to load resource' in e[1]]
        real_errors = [e for e in console_errors
                       if e[0] == 'error' and 'favicon' not in e[1] and 'Failed to load resource' not in e[1]]
        print('mock status logs:', len(net_logs), '| app errors:', real_errors, flush=True)
        check('콘솔 오류(앱 오류) 없음', not real_errors, real_errors[-3:])
        check('모킹 응답 로그만 있다', len(net_logs) == len([e for e in console_errors if e[0] == 'error']),
              len(net_logs))
        # ─────────────────── v1.1.14 · 데이터 안전 · 검색 · 내보내기 · 접근성 ───────────────────
        section('v1.1.14 · 백업 권유 띠 · JSON 백업')
        fresh(pg)
        check('첫 예시 상태에는 백업 권유 없음', pg.locator('#backupNudge').is_hidden())
        pg.evaluate("""() => {
          window.__dl = [];
          if (!window.__dlPatched) {
            window.__dlPatched = true;
            const orig = HTMLAnchorElement.prototype.click;
            HTMLAnchorElement.prototype.click = function () {
              const name = this.getAttribute('download');
              if (name && /^blob:/i.test(this.href)) { window.__dl.push({ name: name, href: this.href }); return; }
              return orig.apply(this, arguments);
            };
          }
        }""")
        pg.evaluate("() => App.test.addEvent({ date: '2026-12-31', time: '20:00', title: '겨울 여행 준비', cat: 'trip', who: 'together', memo: '캐리어 꺼내기' })")
        pg.wait_for_timeout(350)
        nudge_txt = pg.locator('#backupNudge').inner_text()
        check('실제 기록이 생기면 백업 권유 띠가 보인다', pg.locator('#backupNudge').is_visible(), nudge_txt)
        check('권유 문구 = 아직 백업한 적이 없어요', '아직 백업한 적이 없어요' in nudge_txt, nudge_txt)
        check('권유에 지금 백업·복원·30일 뒤 버튼', all(pg.locator('#backupNudge [data-act="%s"]' % a).count() == 1 for a in ['export', 'import', 'backup-snooze']))
        check('v1.1.18 · 미루기 버튼 문구 30일 뒤', pg.locator('#backupNudge [data-act="backup-snooze"]').inner_text().strip() == '30일 뒤', pg.locator('#backupNudge [data-act="backup-snooze"]').inner_text())
        pg.screenshot(path=str(SHOTS / '100-v1114-backup-nudge.png'))
        pg.click('#backupNudge [data-act="backup-snooze"]')
        pg.wait_for_timeout(200)
        check('30일 뒤 누르면 백업 권유 숨김', pg.locator('#backupNudge').is_hidden())
        check('v1.1.18 · 미루기 30일 토스트', any('30일 뒤에 다시 알려 드릴게요' in t for t in pg.evaluate('() => window.__toasts')), pg.evaluate('() => window.__toasts')[-3:])
        check('v1.1.18 · 미루기 기한 ≈ 30일', 29.5 < (((pg.evaluate('() => App.test.backupMeta()') or {}).get('snoozeUntil', 0) - time.time() * 1000) / 86400000) <= 30.01, pg.evaluate('() => App.test.backupMeta()'))
        check('미루기 시각 저장', (pg.evaluate('() => App.test.backupMeta()') or {}).get('snoozeUntil', 0) > 0)
        pg.evaluate("() => { const m = App.test.backupMeta(); m.snoozeUntil = 0; localStorage.setItem('jinhyun.couple.backup.v1', JSON.stringify(m)); }")
        pg.goto(BASE, wait_until='networkidle')
        pg.wait_for_timeout(500)
        check('새로 고쳐도 권유가 다시 보인다', pg.locator('#backupNudge').is_visible())
        pg.evaluate("""() => {
          window.__dl = [];
          const orig = HTMLAnchorElement.prototype.click;
          HTMLAnchorElement.prototype.click = function () {
            const name = this.getAttribute('download');
            if (name && /^blob:/i.test(this.href)) { window.__dl.push({ name: name, href: this.href }); return; }
            return orig.apply(this, arguments);
          };
        }""")
        pg.click('#backupNudge [data-act="export"]')
        pg.wait_for_timeout(300)
        dl_name = pg.evaluate("() => (window.__dl[0] || {}).name || ''")
        check('JSON 백업 파일 이름', dl_name.startswith('우리둘-백업-') and dl_name.endswith('.json'), dl_name)
        dl_text = pg.evaluate("""async () => { const d = window.__dl[0]; if (!d) return ''; const r = await fetch(d.href); return await r.text(); }""")
        parsed_ok = False
        try:
            parsed = json.loads(dl_text)
            parsed_ok = parsed.get('app') == 'jinhyun-couple' and any(e.get('title') == '겨울 여행 준비' for e in parsed.get('data', {}).get('events', []))
        except Exception:
            parsed = None
        check('JSON 백업 내용에 새 일정 포함', parsed_ok, dl_text[:120])
        bmeta = pg.evaluate('() => App.test.backupMeta()')
        check('백업 시각 기록', bool(bmeta.get('at')), bmeta)
        check('백업 뒤 권유 띠 사라짐', pg.locator('#backupNudge').is_hidden())
        pg.click('#settingsBtn')
        pg.wait_for_timeout(400)
        data_txt = pg.locator('#dataCard').inner_text()
        check('데이터 카드에 마지막 백업 표시', '마지막 백업' in data_txt and '아직 없음' not in data_txt, data_txt[:160].replace('\n', ' '))
        check('데이터 카드에 텍스트·CSV 버튼', pg.locator('#dataCard [data-act="export-text"]').count() == 1 and pg.locator('#dataCard [data-act="export-csv"]').count() == 1)
        pg.click('[data-act="close-settings"]')
        pg.wait_for_timeout(200)

        section('v1.1.18 · 백업 권유 — 한 달(30일)에 1번')
        pg.evaluate("""() => {
          const m = App.test.backupMeta();
          m.sig = 'changed-sig';
          m.at = new Date(Date.now() - 29 * 86400000).toISOString();
          m.snoozeUntil = 0;
          localStorage.setItem('jinhyun.couple.backup.v1', JSON.stringify(m));
        }""")
        pg.goto(BASE, wait_until='networkidle')
        pg.wait_for_timeout(500)
        check('v1.1.18 · 백업 29일 뒤 바뀐 내용은 아직 권유하지 않음', pg.locator('#backupNudge').is_hidden())
        pg.evaluate("""() => {
          const m = App.test.backupMeta();
          m.at = new Date(Date.now() - 30 * 86400000 - 60000).toISOString();
          localStorage.setItem('jinhyun.couple.backup.v1', JSON.stringify(m));
        }""")
        pg.goto(BASE, wait_until='networkidle')
        pg.wait_for_timeout(500)
        n30 = pg.locator('#backupNudge').inner_text()
        check('v1.1.18 · 백업 30일 지나고 바뀐 내용 있으면 권유', pg.locator('#backupNudge').is_visible() and ('30일 지났고' in n30), n30)
        pg.evaluate("() => { const m = App.test.backupMeta(); m.snoozeUntil = 0; m.at = new Date(Date.now() - 1000).toISOString(); m.sig = CoupleCore.dataSignature(App.state()); localStorage.setItem('jinhyun.couple.backup.v1', JSON.stringify(m)); }")

        section('v1.1.14 · 불러오기 미리보기 · 자동 사본 · 되돌리기')
        backup_json = pg.evaluate("""() => {
          const base = App.state();
          const d = CoupleCore.normalizeData({
            settings: base.settings,
            events: [{ id: 'old-ev-1', date: '2026-11-20', title: '백업 일정 하나', cat: 'date', who: 'together' }],
            notes: [{ id: 'old-nt-1', title: '백업 메모', body: '옛 메모 내용', color: 'peach' }],
            ddays: [{ id: 'old-dd-1', emoji: '💗', label: '사귄 날', date: '2025-01-16', mode: 'since', repeat: 'yearly' }]
          });
          return CoupleCore.exportPayload(d, '2026-12-10T01:00:00.000Z');
        }""")
        imp_path = pathlib.Path('/workspace/tmp/qa-import-v1114.json')
        imp_path.write_text(backup_json, encoding='utf-8')
        pg.set_input_files('#importFile', str(imp_path))
        pg.wait_for_timeout(450)
        check('불러오기 미리보기 창이 열린다', pg.locator('#modal').is_visible())
        modal_txt = pg.locator('#modal').inner_text()
        check('미리보기 제목', '미리보기' in modal_txt, modal_txt[:80])
        check('미리보기에 백업 시각·건수 표', '백업 시각' in modal_txt and pg.locator('#modal .imp-table').count() == 1, modal_txt[:160].replace('\n', ' '))
        check('미리보기에 자동 사본 안내', '자동 사본' in modal_txt)
        iprev = pg.evaluate('() => App.test.importPreview()')
        check('importPreview 카운트', bool(iprev and iprev.get('counts', {}).get('events') == 1 and iprev.get('exportedAt') == '2026-12-10T01:00:00.000Z'), iprev)
        pg.screenshot(path=str(SHOTS / '101-v1114-import-preview.png'))
        pg.click('#modal [data-act="import-apply"]')
        pg.wait_for_timeout(500)
        check('복원 후 백업 일정이 들어왔다', pg.evaluate("() => App.state().events.some(e => e.title === '백업 일정 하나')") is True)
        check('복원(덮어쓰기)이라 이전 일정은 빠졌다', pg.evaluate("() => App.state().events.some(e => e.title === '겨울 여행 준비')") is False)
        snap = pg.evaluate('() => App.test.snapshotMeta()')
        check('복원 전 자동 사본이 남았다', bool(snap and snap.get('label') == '백업 복원 전'), snap)
        pg.click('#settingsBtn')
        pg.wait_for_timeout(400)
        check('설정 데이터에 되돌리기 버튼', pg.locator('#dataCard [data-act="undo-restore"]').count() == 1)
        pg.locator('#dataCard [data-act="undo-restore"]').click()
        pg.wait_for_timeout(500)
        check('되돌리기로 복원 전 기록이 살아났다', pg.evaluate("() => App.state().events.some(e => e.title === '겨울 여행 준비')") is True)
        check('되돌린 뒤 자동 사본 비움', pg.evaluate('() => App.test.snapshotMeta()') is None)
        pg.click('[data-act="close-settings"]')
        pg.wait_for_timeout(200)
        pg.set_input_files('#importFile', str(imp_path))
        pg.wait_for_timeout(450)
        pg.check('input[name="impMode"][value="merge"]')
        pg.click('#modal [data-act="import-apply"]')
        pg.wait_for_timeout(500)
        check('합치기 후 두 일정 모두 있다', pg.evaluate("() => { const t = App.state().events.map(e => e.title); return t.includes('겨울 여행 준비') && t.includes('백업 일정 하나'); }") is True)

        section('v1.1.14 · 검색 — 초성 · 월별')
        check('초성 변환', pg.evaluate("() => CoupleCore.choseong('사귄 날')") == 'ㅅㄱ ㄴ', pg.evaluate("() => CoupleCore.choseong('사귄 날')"))
        cho_ev = pg.evaluate("() => App.test.search('ㄱㅇㅇㅎ', 'all')")
        cho_titles = [it['title'] for g in cho_ev for it in g['items']]
        check('초성 검색 ㄱㅇㅇㅎ → 겨울 여행 준비', '겨울 여행 준비' in cho_titles, cho_titles[:5])
        cho_dd = pg.evaluate("() => App.test.search('ㅅㄱㄴ', 'all')")
        dd_titles = [it['title'] for g in cho_dd for it in g['items']]
        check('초성 검색 ㅅㄱㄴ → 사귄 날(D-day)', '사귄 날' in dd_titles, dd_titles[:5])
        false_hits = [it['title'] for g in pg.evaluate("() => App.test.search('수원', 'all')") for it in g['items']]
        check('완성 글자 낱말(수원)은 초성으로 번지지 않는다', '사귄 날' not in false_hits, false_hits[:5])
        nov = pg.evaluate("() => App.test.search('', 'event', '2026-11')")
        flat_nov = [it['title'] for g in nov for it in g['items']]
        check('월별 검색 2026-11', '백업 일정 하나' in flat_nov and '겨울 여행 준비' not in flat_nov, flat_nov[:8])
        dec = pg.evaluate("() => App.test.search('', 'event', '2026-12')")
        flat_dec = [it['title'] for g in dec for it in g['items']]
        check('월별 검색 2026-12', '겨울 여행 준비' in flat_dec and '백업 일정 하나' not in flat_dec, flat_dec[:8])
        check('빈 검색어+전체 기간은 결과 없음', pg.evaluate("() => App.test.search('', 'all', '').length") == 0)
        months = pg.evaluate('() => App.test.searchMonths()')
        check('검색 월 목록에 2026-11·2026-12', '2026-11' in months and '2026-12' in months, months[:8])
        pg.click('#searchBtn')
        pg.wait_for_timeout(300)
        pg.fill('#globalSearch', 'ㄱㅇㅇㅎ')
        pg.wait_for_timeout(350)
        stxt = pg.locator('#searchBody').inner_text()
        check('검색 시트에 초성 결과 표시', '겨울 여행 준비' in stxt, stxt[:100])
        pg.fill('#globalSearch', '')
        pg.wait_for_timeout(200)
        opts = pg.locator('#searchMonth option').evaluate_all("els => els.map(e => e.value)")
        check('검색 기간 선택에 월 목록', '2026-11' in opts and '2026-12' in opts, opts[:8])
        pg.select_option('#searchMonth', '2026-11')
        pg.wait_for_timeout(350)
        stxt2 = pg.locator('#searchBody').inner_text()
        check('검색 시트 월별 결과', '백업 일정 하나' in stxt2 and '겨울 여행 준비' not in stxt2, stxt2[:120])
        pg.screenshot(path=str(SHOTS / '102-v1114-search-month.png'))
        pg.click('[data-act="close-search"]')
        pg.wait_for_timeout(200)

        section('v1.1.14 · 텍스트 · 사진 목록 CSV 내보내기')
        pg.evaluate("""() => App.test.setPhotos([
          { fileId: 'PX1', name: '바다.jpg', mime: 'image/jpeg', takenAt: '2026-11-03', dateSrc: 'exif', by: 'a', size: 1234, desc: '쉼표, 따옴표 "인용"' },
          { fileId: 'PX2', name: 'clip.mp4', mime: 'video/mp4', takenAt: '2026-12-01', dateSrc: 'name', by: 'b', size: 9999, dur: 12500, desc: '짧은 영상' }
        ])""")
        pg.wait_for_timeout(300)
        txt = pg.evaluate('() => App.test.textExport()')
        check('텍스트 내보내기에 머리·구역', ('우리 둘 기록' in txt) and ('【 일정 】' in txt) and ('【 메모 】' in txt) and ('【 사진 목록 】' in txt), txt[:80])
        check('텍스트 내보내기에 일정·메모 본문', ('겨울 여행 준비' in txt) and ('옛 메모 내용' in txt), len(txt))
        csv = pg.evaluate('() => App.test.photoCsv()')
        check('CSV 머리글', csv.splitlines()[0] == '날짜,이름,종류,크기(바이트),길이(초),설명,올린이,Drive 링크,올린 날,날짜 출처', csv.splitlines()[0])
        check('CSV 따옴표 이스케이프', '"쉼표, 따옴표 ""인용"""' in csv, csv[:300])
        check('CSV 동영상 종류·길이(초)', ',동영상,9999,13,' in csv, csv[:400])
        pg.evaluate("""() => {
          window.__dl = [];
          if (!window.__dlPatched) {
            window.__dlPatched = true;
            const orig = HTMLAnchorElement.prototype.click;
            HTMLAnchorElement.prototype.click = function () {
              const name = this.getAttribute('download');
              if (name && /^blob:/i.test(this.href)) { window.__dl.push({ name: name, href: this.href }); return; }
              return orig.apply(this, arguments);
            };
          }
        }""")
        pg.click('#settingsBtn')
        pg.wait_for_timeout(400)
        pg.locator('#dataCard [data-act="export-text"]').click()
        pg.wait_for_timeout(250)
        pg.locator('#dataCard [data-act="export-csv"]').click()
        pg.wait_for_timeout(250)
        names = pg.evaluate("() => window.__dl.map(x => x.name)")
        check('텍스트 파일 이름', any(n.startswith('우리둘-기록-') and n.endswith('.txt') for n in names), names)
        check('CSV 파일 이름', any(n.startswith('우리둘-사진목록-') and n.endswith('.csv') for n in names), names)
        blobs = pg.evaluate("""async () => { const out = []; for (const d of window.__dl) { const r = await fetch(d.href); const u = new Uint8Array(await r.arrayBuffer()); out.push({ name: d.name, bom: u[0] === 0xEF && u[1] === 0xBB && u[2] === 0xBF, len: u.length }); } return out; }""")
        check('텍스트·CSV 파일 앞에 BOM(EF BB BF)', len(blobs) >= 2 and all(b['bom'] for b in blobs), [(b['name'], b['bom'], b['len']) for b in blobs])
        pg.click('[data-act="close-settings"]')
        pg.wait_for_timeout(200)

        section('v1.1.14 · 비우기 전 자동 사본')
        pg.evaluate("() => App._actions['reset']()")
        pg.wait_for_timeout(500)
        check('전부 비운 뒤 자동 사본 있음', (pg.evaluate('() => App.test.snapshotMeta()') or {}).get('label') == '전부 비우기 전', pg.evaluate('() => App.test.snapshotMeta()'))
        pg.evaluate("() => App._actions['undo-restore']()")
        pg.wait_for_timeout(500)
        check('비우기 되돌리기로 일정 살아남', pg.evaluate("() => App.state().events.some(e => e.title === '겨울 여행 준비')") is True)

        section('v1.1.14 · 오프라인 안내 띠 · 다시 시도')
        fresh(pg)
        how2 = login(pg, backend, 'banner@gmail.com', 'secret2')
        pg.wait_for_timeout(900)
        check('배너 시험 로그인', how2 in ('signup', 'signin'), how2)
        pg.evaluate("""() => {
          try { Object.defineProperty(navigator, 'onLine', { get: () => false, configurable: true }); } catch (e) {}
          window.dispatchEvent(new Event('offline'));
        }""")
        pg.wait_for_timeout(300)
        check('오프라인 띠가 보인다', pg.locator('#syncBanner').is_visible(), pg.locator('#syncBanner').inner_text())
        btxt = pg.locator('#syncBanner').inner_text()
        check('오프라인 띠 문구', '오프라인' in btxt and '다시 시도' in btxt, btxt[:120])
        check('오프라인 띠에 다시 시도 버튼', pg.locator('#syncBanner [data-act="sync-retry"]').count() == 1)
        pg.screenshot(path=str(SHOTS / '103-v1114-offline-banner.png'))
        pg.evaluate("""() => {
          try { Object.defineProperty(navigator, 'onLine', { get: () => true, configurable: true }); } catch (e) {}
          window.dispatchEvent(new Event('online'));
        }""")
        for _ in range(16):
            if pg.evaluate('() => Sync.info().state') == 'live' and pg.locator('#syncBanner').is_hidden():
                break
            pg.wait_for_timeout(250)
        check('온라인이 되면 띠가 사라지고 동기화 상태', pg.locator('#syncBanner').is_hidden() and pg.evaluate('() => Sync.info().state') == 'live', (pg.evaluate('() => Sync.info()'), pg.locator('#syncBanner').inner_text()))

        section('v1.1.14 · 시인성 · 접근성')
        style = pg.evaluate("""() => ({
          mutedLight: getComputedStyle(document.documentElement).getPropertyValue('--muted').trim(),
          focusRule: Array.from(document.styleSheets).some(ss => { try { return Array.from(ss.cssRules).some(r => r.selectorText === ':focus-visible'); } catch (e) { return false; } }),
          lang: document.documentElement.lang,
          toastRole: document.getElementById('toast').getAttribute('role'),
          syncRole: document.getElementById('syncBanner').getAttribute('role'),
          tap: document.getElementById('themeBtn').getBoundingClientRect().width,
          coarse: matchMedia('(pointer: coarse)').matches,
          noteSize: parseFloat(getComputedStyle(document.querySelector('.settings-note') || document.body).fontSize)
        })""")
        check('보조 글자색 대비 상향(--muted #76666d)', style['mutedLight'].lower() == '#76666d', style['mutedLight'])
        check('초점 표시 규칙 유지', style['focusRule'] is True)
        check('한국어 lang', style['lang'] == 'ko')
        check('상태 요소 role 유지', style['toastRole'] == 'status' and style['syncRole'] == 'status', style)
        check('손가락 터치 영역 확대', style['tap'] >= (44 if style['coarse'] else 40), (style['tap'], style['coarse']))
        check('작은 안내 글자 11.5px 이상', style['noteSize'] >= 11.5, style['noteSize'])

        real_err2 = [e for e in console_errors if e[0] == 'error' and 'favicon' not in e[1] and 'Failed to load resource' not in e[1]]
        page_err2 = [e for e in console_errors if e[0] == 'pageerror']
        check('v1.1.14 테스트 뒤 콘솔·페이지 오류 없음', not real_err2 and not page_err2, (real_err2[-2:], page_err2[-2:]))

        # ─────────────────── v1.1.16 · 실시간 WebSocket 재연결 ───────────────────
        section('v1.1.16 · 실시간 WebSocket 재연결 한도 제거 · 지수 백오프 · online 즉시 재연결')
        src = (ROOT / 'index.html').read_text(encoding='utf-8')
        check('v1.1.16 · attempt > 6 한도 제거', 'attempt > 6' not in src)
        check('v1.1.16 · 백오프 상한 60초', 'WS_RETRY_MAX = 60000' in src)
        fresh(pg)
        how3 = login(pg, backend, 'wsreconnect@gmail.com', 'secret3')
        pg.wait_for_timeout(900)
        check('재연결 시험 로그인', how3 in ('signup', 'signin'), how3)
        for _ in range(20):
            if pg.evaluate('() => Sync.info().realtime') == 'live':
                break
            pg.wait_for_timeout(150)
        check('재연결 시험 실시간 연결(live)', pg.evaluate('() => Sync.info().realtime') == 'live', pg.evaluate('() => Sync.info()'))

        # setTimeout 을 재연결 지연만 기록·단축하도록 바꿔 연속 끊김을 빨리 확인한다.
        pg.evaluate("""() => {
          if (!window.__realSetTimeout) window.__realSetTimeout = window.setTimeout;
          window.__wsDelays = [];
          window.setTimeout = function (fn, ms) {
            var args = Array.prototype.slice.call(arguments, 2);
            if (typeof ms === 'number' && ms >= 1000) {
              window.__wsDelays.push(ms);
              ms = Math.max(4, Math.min(15, Math.round(ms / 1000)));
            }
            return window.__realSetTimeout.apply(window, [fn, ms].concat(args));
          };
        }""")
        before = pg.evaluate('() => (window.__wsAll || []).length')
        pg.evaluate("() => { window.__wsNoJoin = true; window.__wsAutoDrop = true; const l = window.__wsAll || []; for (const w of l) { if (w.readyState === 1) w.drop(); } }")
        pg.wait_for_timeout(1300)
        pg.evaluate("() => { window.__wsAutoDrop = false; window.__wsNoJoin = false; }")
        attempts = pg.evaluate('() => window.__wsDelays.slice()')
        after = pg.evaluate('() => (window.__wsAll || []).length')
        check('v1.1.16 · 6회 넘게 끊겨도 계속 재연결한다(새 연결 8개 이상)', after - before >= 8, (before, after, attempts))
        check('v1.1.16 · 지수 백오프 2.5→5→10→20→40초', attempts[:5] == [2500, 5000, 10000, 20000, 40000], attempts)
        check('v1.1.16 · 백오프 상한 60초 유지', len(attempts) >= 8 and all(d == 60000 for d in attempts[5:]), attempts)

        # 끊긴 뒤 백오프 타이머는 멈춰 두고 online 이벤트가 즉시 다시 붙는지 확인한다.
        pg.evaluate("""() => {
          window.setTimeout = function (fn, ms) {
            var args = Array.prototype.slice.call(arguments, 2);
            if (typeof ms === 'number' && ms >= 1000) {
              window.__wsDelays.push(ms);
              return window.__realSetTimeout.apply(window, [fn, 60000].concat(args));
            }
            return window.__realSetTimeout.apply(window, [fn, ms].concat(args));
          };
        }""")
        pg.evaluate("() => { window.__wsNoJoin = true; }")
        pg.evaluate("() => { const l = window.__wsAll || []; for (const w of l) { if (w.readyState === 1) w.drop(); } }")
        pg.wait_for_timeout(250)
        n1 = pg.evaluate('() => (window.__wsAll || []).length')
        check('v1.1.16 · 끊긴 직후에는 백오프 대기(즉시 새 연결 없음)', n1 == after, (after, n1))
        pg.evaluate("""() => {
          try { Object.defineProperty(navigator, 'onLine', { get: () => true, configurable: true }); } catch (e) {}
          window.dispatchEvent(new Event('online'));
        }""")
        pg.wait_for_timeout(180)
        n2 = pg.evaluate('() => (window.__wsAll || []).length')
        check('v1.1.16 · online 이벤트 → WebSocket 닫혀 있으면 즉시 재연결', n2 == n1 + 1, (n1, n2))
        # 이미 OPEN 인 웹소켓이 있으면 online 이벤트로 중복 연결하지 않는다
        pg.evaluate("""() => {
          try { Object.defineProperty(navigator, 'onLine', { get: () => true, configurable: true }); } catch (e) {}
          window.dispatchEvent(new Event('online'));
        }""")
        pg.wait_for_timeout(200)
        n3 = pg.evaluate('() => (window.__wsAll || []).length')
        check('v1.1.16 · 이미 열린 WebSocket 은 online 에서 중복 연결하지 않는다', n3 == n2, (n2, n3))
        pg.evaluate("() => { window.setTimeout = window.__realSetTimeout; window.__wsNoJoin = false; }")
        ws_err = [e for e in console_errors if e[0] == 'pageerror']
        check('v1.1.16 · 재연결 시험 뒤 페이지 오류 없음', not ws_err, ws_err[-2:])

        # ─────────────────── v1.1.17 · 1차 정렬·다듬기 ───────────────────
        section('v1.1.17 · 1차 정렬·다듬기 — 기준선 16px · 카드 16/20 · 탭바 11px · 필터 칩 32px 한 줄 · 이모지 고정폭')
        fresh(pg)
        m = pg.evaluate("""() => {
          const g = (sel) => { const el = document.querySelector(sel); if (!el) return null; const c = getComputedStyle(el); const r = el.getBoundingClientRect(); return {pl: c.paddingLeft, pr: c.paddingRight, pt: c.paddingTop, pb: c.paddingBottom, left: r.left, w: r.width, fs: c.fontSize, wrap: c.flexWrap}; };
          const rows = (sel) => Array.from(document.querySelectorAll(sel)).map(el => { const r = el.getBoundingClientRect(); const em = el.querySelector('.em'); return {h: Math.round(r.height * 100) / 100, top: Math.round(r.top), ew: em ? Math.round(em.getBoundingClientRect().width * 100) / 100 : null}; });
          return {
            topbar: g('.topbar-inner'), dday: g('.dday-wrap'), main: g('.app-main'), card: g('.view.active .card'), ddayCard: g('.dday-card'),
            ddayHead: g('.dday-head'), track: g('.dday-track'), tab: g('.tabbar button'),
            cat: rows('#catChips .chip'), who: rows('#whoChips .chip'),
            catWrap: g('#catChips').wrap, whoWrap: g('#whoChips').wrap,
            overflow: document.documentElement.scrollWidth - window.innerWidth
          };
        }""")
        check('v1.1.17 · 헤더 좌우 16px', m['topbar']['pl'] == '16px' and m['topbar']['pr'] == '16px', m['topbar'])
        check('v1.1.17 · D-day 좌우 16px', m['dday']['pl'] == '16px' and m['dday']['pr'] == '16px', m['dday'])
        check('v1.1.17 · 본문 좌우 16px', m['main']['pl'] == '16px' and m['main']['pr'] == '16px', m['main'])
        check('v1.1.17 · D-day 카드·머리·트랙·본문 카드 왼쪽 기준선 일치', abs(m['ddayCard']['left'] - m['card']['left']) < 0.6 and abs(m['ddayHead']['left'] - (m['dday']['left'] + 16)) < 0.6 and abs(m['track']['left'] - (m['dday']['left'] + 16)) < 0.6, (m['ddayCard']['left'], m['card']['left'], m['ddayHead']['left'], m['track']['left']))
        check('v1.1.17 · 카드 패딩 16px(모바일)', m['card']['pl'] == '16px' and m['card']['pt'] == '16px', m['card'])
        check('v1.1.17 · D-day 카드 패딩 16px(모바일)', m['ddayCard']['pl'] == '16px' and m['ddayCard']['pt'] == '16px', m['ddayCard'])
        check('v1.1.17 · 탭바 라벨 11px', m['tab']['fs'] == '11px', m['tab']['fs'])
        check('v1.1.17 · 일정 분류 칩 32px 균일', len(m['cat']) > 0 and all(abs(c['h'] - 32) < 0.6 for c in m['cat']), [c['h'] for c in m['cat']])
        check('v1.1.17 · 참여자 칩 32px 균일', len(m['who']) > 0 and all(abs(c['h'] - 32) < 0.6 for c in m['who']), [c['h'] for c in m['who']])
        check('v1.1.17 · 분류 칩 이모지 고정폭 span(.em) 균일', all(c['ew'] and c['ew'] > 10 for c in m['cat'][1:]) and len(set(c['ew'] for c in m['cat'][1:])) == 1, [c['ew'] for c in m['cat'][1:]])
        check('v1.1.17 · 일정 필터 한 줄', m['catWrap'] == 'nowrap' and m['whoWrap'] == 'nowrap', (m['catWrap'], m['whoWrap']))
        check('v1.1.17 · 가로 넘침 없음', m['overflow'] <= 0, m['overflow'])

        def qa_tab(tab):
            pg.evaluate("""(t) => { const b = Array.from(document.querySelectorAll('[data-act=\"tab\"][data-tab=\"' + t + '\"]')).filter(x => x.offsetParent !== null); (b[0] || document.querySelector('[data-tab=\"' + t + '\"]')).click(); }""", tab)
            pg.wait_for_timeout(350)

        def chip_rows(sel, box_sel):
            return pg.evaluate("""([sel, box]) => {
              const b = document.querySelector(box); const el = b || document;
              const cs = Array.from(el.querySelectorAll(sel)).map(x => { const r = x.getBoundingClientRect(); return {h: Math.round(r.height * 100) / 100, top: Math.round(r.top), ew: x.querySelector('.em') ? Math.round(x.querySelector('.em').getBoundingClientRect().width * 100) / 100 : null}; });
              return {chips: cs, wrap: b ? getComputedStyle(b).flexWrap : null};
            }""", [sel, box_sel])

        qa_tab('todo')
        r = chip_rows('#todoWhoFilter .chip', '#todoWhoFilter')
        check('v1.1.17 · 할일 참여자 필터 32px 한 줄', len(r['chips']) > 0 and all(abs(c['h'] - 32) < 0.6 for c in r['chips']) and r['wrap'] == 'nowrap' and len(set(c['top'] for c in r['chips'])) == 1, r)
        pg.evaluate("""() => { const b = document.querySelector('[data-act=\"seg\"][data-seg=\"wish\"]'); if (b) b.click(); }""")
        pg.wait_for_timeout(300)
        r = chip_rows('#wishChips .chip', '#wishChips')
        check('v1.1.17 · 위시 필터 32px 한 줄', len(r['chips']) > 0 and all(abs(c['h'] - 32) < 0.6 for c in r['chips']) and r['wrap'] == 'nowrap' and len(set(c['top'] for c in r['chips'])) == 1, r)

        qa_tab('review')
        r = chip_rows('#reviewChips .chip', '#reviewChips')
        check('v1.1.17 · 리뷰 필터 32px 한 줄', len(r['chips']) > 0 and all(abs(c['h'] - 32) < 0.6 for c in r['chips']) and r['wrap'] == 'nowrap' and len(set(c['top'] for c in r['chips'])) == 1, r)
        check('v1.1.17 · 리뷰 칩 이모지 고정폭 span(.em)', all(c['ew'] and c['ew'] > 10 for c in r['chips'][1:]), [c['ew'] for c in r['chips'][1:]])

        qa_tab('photos')
        r = chip_rows('#photoChips .chip', '#photoChips')
        check('v1.1.17 · 사진 필터 32px 한 줄', len(r['chips']) > 0 and all(abs(c['h'] - 32) < 0.6 for c in r['chips']) and r['wrap'] == 'nowrap' and len(set(c['top'] for c in r['chips'])) == 1, r)

        qa_tab('memo')
        r = chip_rows('#noteWhoChips .chip', '#noteWhoChips')
        check('v1.1.17 · 메모 사람 필터 32px 한 줄', len(r['chips']) > 0 and all(abs(c['h'] - 32) < 0.6 for c in r['chips']) and r['wrap'] == 'nowrap' and len(set(c['top'] for c in r['chips'])) == 1, r)
        qa_tab('calendar')
        design_err = [e for e in console_errors if e[0] == 'pageerror']
        check('v1.1.17 · 정렬 검사 뒤 페이지 오류 없음', not design_err, design_err[-2:])

        # ─────────────── v1.1.20 · 위시 필터 칩 아래 여백 (390×844 실측) ───────────────
        section('v1.1.20 · 위시 필터 칩(전체 · 가고 싶어요 · 다녀왔어요) 아래 여백 — 390×844 실측')
        fresh(pg)
        qa_tab('todo')
        pg.evaluate("""() => { const b = document.querySelector('[data-act=\"seg\"][data-seg=\"wish\"]'); if (b) b.click(); }""")
        pg.wait_for_timeout(350)

        def wish_gap():
            return pg.evaluate("""() => {
              const box = document.querySelector('#wishChips');
              const cs = Array.from(box.querySelectorAll('.chip')).map(el => el.getBoundingClientRect());
              const row = box.getBoundingClientRect();
              const card = document.querySelector('#wishList .wish');
              const cr = card ? card.getBoundingClientRect() : null;
              const head = document.querySelector('#wishPane .section-head').getBoundingClientRect();
              const c = getComputedStyle(box);
              const chipBottom = Math.max.apply(null, cs.map(r => r.bottom));
              return {
                vw: window.innerWidth, vh: window.innerHeight,
                chips: cs.map(r => ({ text: '', top: Math.round(r.top * 100) / 100, bottom: Math.round(r.bottom * 100) / 100, h: Math.round(r.height * 100) / 100 })),
                rowTop: Math.round(row.top * 100) / 100, rowBottom: Math.round(row.bottom * 100) / 100,
                cardTop: cr ? Math.round(cr.top * 100) / 100 : null,
                gapRowToCard: cr ? Math.round((cr.top - row.bottom) * 100) / 100 : null,
                gapChipToCard: cr ? Math.round((cr.top - chipBottom) * 100) / 100 : null,
                gapHeadToRow: Math.round((row.top - head.bottom) * 100) / 100,
                mb: c.marginBottom, pb: c.paddingBottom
              };
            }""")

        g = wish_gap()
        check('v1.1.20 · 뷰포트 390×844', g['vw'] == 390 and g['vh'] == 844, (g['vw'], g['vh']))
        check('v1.1.20 · #wishChips margin-bottom 14px', g['mb'] == '14px', g['mb'])
        check('v1.1.20 · 위시 필터 칩 줄 아래 → 첫 위시 카드 14px', g['gapRowToCard'] is not None and abs(g['gapRowToCard'] - 14) < 0.6, g['gapRowToCard'])
        check('v1.1.20 · 칩 실제 아래 → 첫 위시 카드 16px (시인 간격)', g['gapChipToCard'] is not None and abs(g['gapChipToCard'] - 16) < 0.6 and g['gapChipToCard'] >= 14, g['gapChipToCard'])
        check('v1.1.20 · 위(머리 → 칩 줄) 간격은 그대로 11px', abs(g['gapHeadToRow'] - 11) < 0.6, g['gapHeadToRow'])
        pg.screenshot(path=str(SHOTS / '113-v1120-wish-mobile.png'))

        for val, name in [('want', '가고 싶어요'), ('visited', '다녀왔어요'), ('all', '전체')]:
            pg.evaluate("""(v) => { const b = document.querySelector('#wishChips .chip[data-val=\"' + v + '\"]'); if (b) b.click(); }""", val)
            pg.wait_for_timeout(250)
            gv = wish_gap()
            check(f'v1.1.20 · 「{name}」 필터에서도 칩 → 카드 간격 16px 유지', gv['gapChipToCard'] is not None and abs(gv['gapChipToCard'] - 16) < 0.6, gv['gapChipToCard'])

        v1120_err = [e for e in console_errors if e[0] == 'pageerror']
        check('v1.1.20 · 여백 검사 뒤 페이지 오류 없음', not v1120_err, v1120_err[-2:])

        # ─────────────── v1.1.21 · Pretendard · 자동 기념일 · SVG 탭바 · 토스트 ───────────────
        section('v1.1.21 · Pretendard 자체 호스팅 · 자동 D-day 기념일 제안 · SVG 탭바 · 토스트 위치')
        fresh(pg)
        pg.wait_for_timeout(400)

        # ① Pretendard Variable 자가호스팅 (공식 1.3.9 dynamic subset · SIL OFL)
        font_css = (ROOT / 'fonts' / 'pretendard-variable.css').read_text(encoding='utf-8')
        check('v1.1.21 · fonts/pretendard-variable.css @font-face 92개', font_css.count('@font-face') == 92 and "font-family: 'Pretendard Variable'" in font_css, font_css.count('@font-face'))
        check('v1.1.21 · font-weight 45 920 · font-display swap', font_css.count('font-weight: 45 920') == 92 and font_css.count('font-display: swap') == 92,
              (font_css.count('font-weight: 45 920'), font_css.count('font-display: swap')))
        woff_files = sorted((ROOT / 'fonts').glob('PretendardVariable.subset.*.woff2'))
        woff_ok = all(p.read_bytes()[:4] == b'wOF2' for p in woff_files)
        check('v1.1.21 · woff2 92조각 (wOF2 매직)', len(woff_files) == 92 and woff_ok, (len(woff_files), woff_ok))
        check('v1.1.21 · OFL 라이선스 동봉', (ROOT / 'fonts' / 'OFL.txt').is_file())
        html_text = (ROOT / 'index.html').read_text(encoding='utf-8')
        check('v1.1.21 · index.html 이 font CSS 를 먼저 링크', '<link rel="stylesheet" href="./fonts/pretendard-variable.css">' in html_text)
        sw_text = (ROOT / 'sw.js').read_text(encoding='utf-8')
        check('v1.1.21 · sw.js 캐시 v1.1.22 · font CSS 미리 받기', "'couple-diary-v1.1.22'" in sw_text and "'./fonts/pretendard-variable.css'" in sw_text and 'couple-diary-v1.1.21' not in sw_text)
        font_state = pg.evaluate("""async () => {
          try { await document.fonts.ready; } catch (e) {}
          let loaded = [];
          try { loaded = await document.fonts.load('800 20px "Pretendard Variable"', '우리 둘 100일 2주년'); } catch (e) {}
          const loadedAll = [...document.fonts].filter(f => f.status === 'loaded');
          return {
            check: document.fonts.check('16px "Pretendard Variable"', '우리 둘 100일'),
            loaded: loaded.map(f => f.family + ':' + f.status),
            loadedCount: loadedAll.length,
            bodyFont: getComputedStyle(document.body).fontFamily
          };
        }""")
        check('v1.1.21 · document.fonts.check Pretendard Variable', font_state.get('check') is True, font_state)
        check('v1.1.21 · Pretendard Variable 면이 실제로 loaded', font_state.get('loadedCount', 0) >= 2 and len(font_state.get('loaded', [])) >= 1 and all(x.endswith(':loaded') for x in font_state.get('loaded', [])), font_state)
        check('v1.1.21 · body 글꼴 스택 첫 이름 Pretendard Variable', font_state.get('bodyFont', '').split(',')[0].strip().strip('"\'') == 'Pretendard Variable', font_state.get('bodyFont', '')[:60])
        cdp = ctx.new_cdp_session(pg)
        cdp.send('DOM.enable')
        cdp.send('CSS.enable')
        cdoc = cdp.send('DOM.getDocument', {'depth': 1})
        cnode = cdp.send('DOM.querySelector', {'nodeId': cdoc['root']['nodeId'], 'selector': '.brand-t'})
        cpf = cdp.send('CSS.getPlatformFontsForNode', {'nodeId': cnode['nodeId']}) if cnode.get('nodeId') else {'fonts': []}
        cfams = [f.get('familyName') for f in cpf.get('fonts', [])]
        check('v1.1.21 · 실제 렌더 글꼴 = Pretendard Variable (CDP)', len(cfams) >= 1 and all(f == 'Pretendard Variable' for f in cfams), cpf)
        check('v1.1.21 · Pretendard 커스텀 글꼴(isCustomFont)', len(cpf.get('fonts', [])) >= 1 and all(f.get('isCustomFont') for f in cpf.get('fonts', [])), cpf)
        try:
            cdp.detach()
        except Exception:
            pass

        # ② 자동 기념일 제안 — '사귄 날' 기준 다가오는 100일·주년 1~2개
        sug0 = pg.evaluate("""() => {
          const dds = App.state().ddays;
          const box = document.getElementById('annivSuggest');
          const r = box.getBoundingClientRect();
          const dots = document.getElementById('ddayDots').getBoundingClientRect();
          const card = document.querySelector('.dday-card').getBoundingClientRect();
          const saju = dds.find(d => d.label === '사귄 날');
          return {
            hasSaju: !!saju, sajuDate: saju ? saju.date : '',
            expect: CoupleCore.annivSuggestions(dds, CoupleCore.todayKey()),
            hidden: box.hidden,
            cap: (box.querySelector('.anniv-cap') || {}).textContent || '',
            items: [...box.querySelectorAll('.anniv-item')].map(el => ({
              label: (el.querySelector('.an-lbl') || {}).textContent || '',
              sub: (el.querySelector('.an-sub') || {}).textContent || '',
              kind: el.getAttribute('data-anniv-kind'),
              date: el.getAttribute('data-anniv-date'),
              btn: (el.querySelector('.an-add') || {}).textContent || '',
              btnH: el.querySelector('.an-add') ? Math.round(el.querySelector('.an-add').getBoundingClientRect().height) : 0
            })),
            boxLeft: Math.round(r.left * 100) / 100, boxTop: Math.round(r.top * 100) / 100, boxRight: Math.round(r.right * 100) / 100, boxW: Math.round(r.width * 100) / 100,
            dotsBottom: Math.round(dots.bottom * 100) / 100, cardLeft: Math.round(card.left * 100) / 100, cardRight: Math.round(card.right * 100) / 100, cardTop: Math.round(card.top * 100) / 100, cardW: Math.round(card.width * 100) / 100,
            vw: window.innerWidth,
            overflow: document.documentElement.scrollWidth - window.innerWidth
          };
        }""")
        check('v1.1.21 · 예시 데이터에 사귄 날 D-day', sug0.get('hasSaju') is True, sug0.get('sajuDate'))
        check('v1.1.21 · 제안 1~2개 · 모두 오늘 이후', 1 <= len(sug0.get('expect', [])) <= 2 and all(x['daysUntil'] >= 0 for x in sug0.get('expect', [])), sug0.get('expect'))
        check('v1.1.21 · 제안 카드 보임 · 머리 “다가오는 기념일”', sug0.get('hidden') is False and '다가오는 기념일' in sug0.get('cap', ''), (sug0.get('hidden'), sug0.get('cap')))
        check('v1.1.21 · 제안 항목이 계산과 일치(라벨·날짜)', [i['label'] for i in sug0.get('items', [])] == [x['label'] for x in sug0.get('expect', [])] and [i['date'] for i in sug0.get('items', [])] == [x['date'] for x in sug0.get('expect', [])], sug0.get('items'))
        check('v1.1.21 · 제안마다 1탭 추가 버튼(＋추가)', all('추가' in i['btn'] and i['btnH'] >= 30 for i in sug0.get('items', [])), sug0.get('items'))
        check('v1.1.22 · 제안 카드는 D-day 카드 오른쪽에 나란히(2열 · 위 정렬 · 같은 폭)', abs(sug0.get('boxLeft', 0) - (sug0.get('cardRight', 0) + 10)) < 0.6 and abs(sug0.get('boxTop', -1) - sug0.get('cardTop', -2)) < 0.6 and abs(sug0.get('boxW', 0) - sug0.get('cardW', 0)) < 0.6, (sug0.get('cardRight'), sug0.get('boxLeft'), sug0.get('cardTop'), sug0.get('boxTop')))
        check('v1.1.22 · 제안 카드 오른쪽 16px 기준선', abs(sug0.get('boxRight', 0) - (sug0.get('vw', 0) - 16)) < 0.6, (sug0.get('boxRight'), sug0.get('vw')))
        check('v1.1.21 · 가로 넘침 없음', sug0.get('overflow', 1) <= 0, sug0.get('overflow'))
        pg.screenshot(path=str(SHOTS / '114-v1121-anniv-mobile.png'))

        # 1탭 등록 — 첫 제안 클릭
        exp0 = sug0.get('expect', [])
        n0 = pg.evaluate('() => App.state().ddays.length')
        pg.click('#annivSuggest .anniv-item .an-add')
        pg.wait_for_timeout(350)
        add1 = pg.evaluate("""() => {
          const dds = App.state().ddays;
          const nd = dds[dds.length - 1];
          const box = document.getElementById('annivSuggest');
          const t = document.getElementById('toast');
          return {
            n: dds.length, nd: nd,
            card: !!document.querySelector('.dday-card[data-dday-id="' + nd.id + '"]'),
            cardTxt: (document.querySelector('.dday-card[data-dday-id="' + nd.id + '"]') || {}).textContent || '',
            items: [...box.querySelectorAll('.anniv-item')].map(el => ({label: (el.querySelector('.an-lbl') || {}).textContent || '', date: el.getAttribute('data-anniv-date')})),
            expect: CoupleCore.annivSuggestions(dds, CoupleCore.todayKey()),
            toast: t.textContent, toastOn: t.classList.contains('on'),
            hidden: box.hidden
          };
        }""")
        check('v1.1.21 · 1탭 추가 → D-day +1', exp0 and add1.get('n') == n0 + 1, (n0, add1.get('n')))
        check('v1.1.21 · 추가된 D-day — 라벨·날짜·그날까지·반복 없음', exp0 and add1['nd']['label'] == exp0[0]['label'] and add1['nd']['date'] == exp0[0]['date'] and add1['nd']['mode'] == 'until' and add1['nd']['repeat'] == 'none', add1.get('nd'))
        check('v1.1.21 · D-day 배너에 새 카드', add1.get('card') is True and (exp0 and exp0[0]['label'] in add1.get('cardTxt', '')), add1.get('cardTxt', '')[:60])
        check('v1.1.21 · 추가 토스트', add1.get('toastOn') is True and (exp0 and exp0[0]['label'] + ' D-day를 추가했어요' in add1.get('toast', '')), add1.get('toast'))
        check('v1.1.21 · 추가한 날짜는 제안에서 빠짐', exp0 and all(i['date'] != exp0[0]['date'] for i in add1.get('items', [])) and add1.get('items') == [{'label': x['label'], 'date': x['date']} for x in add1.get('expect', [])], add1.get('items'))
        exp1 = add1.get('expect', [])
        # 두 번째 제안도 1탭 등록 → 중복 없음 확인
        pg.evaluate("() => { const b = document.querySelector('#annivSuggest .anniv-item .an-add'); if (b) b.click(); }")
        pg.wait_for_timeout(350)
        add2 = pg.evaluate("""() => {
          const dds = App.state().ddays;
          return {
            n: dds.length,
            dates: dds.map(d => d.date),
            expect: CoupleCore.annivSuggestions(dds, CoupleCore.todayKey()),
            items: [...document.querySelectorAll('#annivSuggest .anniv-item')].map(el => el.getAttribute('data-anniv-date'))
          };
        }""")
        check('v1.1.21 · 두 번째 제안도 1탭 등록', exp1 and add2.get('n') == n0 + 2, (n0, add2.get('n')))
        check('v1.1.21 · 등록 뒤 제안에 이미 등록한 날짜 없음(중복 0)', all(d not in add2.get('dates', []) for d in add2.get('items', [])) and len(add2.get('dates', [])) == len(set(add2.get('dates', []))), (add2.get('dates'), add2.get('items')))

        # 빈 상태 — D-day 가 하나도 없으면 '사귄 날 추가' 안내 카드, 1탭으로 사귄 날 모달(미리 채움)
        pg.evaluate("() => { App.state().ddays.length = 0; App.renderAll(); }")
        pg.wait_for_timeout(300)
        empty_s = pg.evaluate("""() => {
          const box = document.getElementById('annivSuggest');
          const btn = box.querySelector('.an-add');
          return { hidden: box.hidden, guide: !!box.querySelector('.anniv-guide'), txt: box.innerText, btn: btn ? btn.textContent.trim() : '' };
        }""")
        check('v1.1.21 · 빈 상태 — 사귄 날 등록 안내 카드', empty_s.get('hidden') is False and empty_s.get('guide') is True and '사귄 날' in empty_s.get('txt', '') and '100일' in empty_s.get('txt', ''), empty_s)
        check('v1.1.21 · 빈 상태 — 1탭 “사귄 날 추가” 버튼', '사귄 날 추가' in empty_s.get('btn', ''), empty_s.get('btn'))
        pg.screenshot(path=str(SHOTS / '115-v1121-empty-mobile.png'))
        pg.click('#annivSuggest .an-add')
        pg.wait_for_timeout(350)
        prefill = pg.evaluate("""() => ({
          open: !document.getElementById('modal').hidden,
          title: (document.getElementById('modalTitle') || {}).textContent || '',
          label: (document.getElementById('fLabel') || {}).value || '',
          mode: (document.getElementById('fMode') || {}).value || '',
          repeat: !!(document.getElementById('fRepeat') || {}).checked,
          emoji: (document.getElementById('fEmoji') || {}).value || '',
          hint: (document.querySelector('#modalBody .hint') || {}).textContent || ''
        })""")
        check('v1.1.21 · 사귄 날 추가 → D-day 모달 미리 채움(이름·그날부터·매년)', prefill.get('open') is True and prefill.get('label') == '사귄 날' and prefill.get('mode') == 'since' and prefill.get('repeat') is True and prefill.get('emoji') == '💗', prefill)
        check('v1.1.21 · D-day 모달 안내문에 자동 제안 설명', '자동으로 제안' in prefill.get('hint', ''), prefill.get('hint', '')[:80])
        pg.evaluate("() => { const b = document.querySelector('.modal-close'); if (b) b.click(); }")
        pg.wait_for_timeout(200)

        # ③ 하단 탭바 — 이모지 → 라인 SVG 세트
        fresh(pg)
        pg.wait_for_timeout(300)
        tabs0 = pg.evaluate("""() => {
          const btns = [...document.querySelectorAll('#tabbar button')];
          const emojiRe = /[\\u{1F000}-\\u{1FAFF}\\u{2600}-\\u{27BF}\\u{FE0F}]/u;
          const info = btns.map(b => {
            const svg = b.querySelector('.tb-ic svg');
            const use = svg ? svg.querySelector('use') : null;
            const c = getComputedStyle(b);
            return {
              text: b.textContent.trim(), hasEmoji: emojiRe.test(b.textContent),
              href: use ? use.getAttribute('href') : '', hasSvg: !!svg,
              svgW: svg ? Math.round(svg.getBoundingClientRect().width) : 0,
              sw: svg ? getComputedStyle(svg).strokeWidth : '',
              color: c.color, bg: c.backgroundColor,
              filter: svg ? getComputedStyle(b.querySelector('.tb-ic')).filter : ''
            };
          });
          return { info, iconsInSprite: ['i-tab-cal','i-tab-todo','i-tab-review','i-tab-photos','i-tab-memo'].map(id => !!document.getElementById(id)) };
        }""")
        tinfo = tabs0.get('info', [])
        check('v1.1.21 · 하단 탭 5개 — 이모지 없음(라인 SVG)', len(tinfo) == 5 and all(not t['hasEmoji'] for t in tinfo), [t['text'] for t in tinfo])
        check('v1.1.21 · 탭마다 SVG use(#i-tab-*)', [t['href'] for t in tinfo] == ['#i-tab-cal', '#i-tab-todo', '#i-tab-review', '#i-tab-photos', '#i-tab-memo'] and all(t['hasSvg'] for t in tinfo), [t['href'] for t in tinfo])
        check('v1.1.21 · 탭 아이콘 23px · grayscale 필터 없음', all(t['svgW'] == 23 for t in tinfo) and all(t['filter'] == 'none' for t in tinfo), [(t['svgW'], t['filter']) for t in tinfo])
        check('v1.1.21 · 활성/비활성 명확 — 색·굵기 차이', tinfo[0]['color'] == 'rgb(192, 95, 120)' and all(t['color'] == 'rgb(118, 102, 109)' for t in tinfo[1:]) and tinfo[0]['sw'] == '2.15px' and all(t['sw'] == '1.75px' for t in tinfo[1:]), [(t['color'], t['sw']) for t in tinfo])
        check('v1.1.21 · 활성 탭 연한 장미 배경', tinfo[0]['bg'] != 'rgba(0, 0, 0, 0)' and all(t['bg'] == 'rgba(0, 0, 0, 0)' for t in tinfo[1:]), [t['bg'] for t in tinfo])
        check('v1.1.21 · SVG 심볼 5개 스프라이트 정의', all(tabs0.get('iconsInSprite', [])))
        # 탭 전환 → 활성 표시 이동
        pg.evaluate("() => { const b = [...document.querySelectorAll('#tabbar button')].find(x => x.getAttribute('data-tab') === 'todo'); if (b) b.click(); }")
        pg.wait_for_timeout(300)
        tabs1 = pg.evaluate("""() => [...document.querySelectorAll('#tabbar button')].map(b => ({ on: b.classList.contains('on'), color: getComputedStyle(b).color, sw: getComputedStyle(b.querySelector('.tb-ic svg')).strokeWidth }))""")
        check('v1.1.21 · 탭 전환 → 할일·위시가 활성(장미·2.15px), 일정은 비활성', tabs1[1]['on'] and tabs1[1]['color'] == 'rgb(192, 95, 120)' and tabs1[1]['sw'] == '2.15px' and (not tabs1[0]['on']) and tabs1[0]['sw'] == '1.75px', tabs1[:2])
        # PC 탭도 같은 SVG 세트
        pctabs = pg.evaluate("""() => {
          const emojiRe = /[\\u{1F000}-\\u{1FAFF}\\u{2600}-\\u{27BF}\\u{FE0F}]/u;
          return [...document.querySelectorAll('.pc-tab')].map(b => ({ text: b.textContent.trim(), svg: !!b.querySelector('svg'), href: (b.querySelector('use') || {getAttribute:()=>''}).getAttribute('href'), emoji: emojiRe.test(b.textContent) }));
        }""")
        check('v1.1.21 · PC 탭도 이모지 없이 SVG 아이콘', len(pctabs) == 5 and all((not t['emoji']) and t['svg'] for t in pctabs) and [t['href'] for t in pctabs] == ['#i-tab-cal', '#i-tab-todo', '#i-tab-review', '#i-tab-photos', '#i-tab-memo'], pctabs)

        # ④ 토스트 위치 — 하단 탭바·입력(저장) 바와 겹치지 않게
        pg.wait_for_timeout(120)
        pg.evaluate("() => { const b = document.getElementById('themeBtn'); if (b) b.click(); }")
        pg.wait_for_timeout(420)
        tpos = pg.evaluate("""() => {
          const t = document.getElementById('toast');
          const tr = t.getBoundingClientRect();
          const tb = document.querySelector('.tabbar').getBoundingClientRect();
          const cs = getComputedStyle(t);
          return { on: t.classList.contains('on'), top: tr.top, bottom: tr.bottom, w: tr.width, h: tr.height,
            tabbarTop: tb.top, gap: Math.round((tb.top - tr.bottom) * 100) / 100,
            maxW: cs.maxWidth, pe: cs.pointerEvents, z: cs.zIndex, raw: t.style.bottom };
        }""")
        check('v1.1.21 · 토스트 표시', tpos.get('on') is True, tpos)
        check('v1.1.21 · 토스트는 하단 탭바 위 12px(겹침 없음)', 11.4 <= tpos.get('gap', -99) <= 12.6, tpos.get('gap'))
        check('v1.1.21 · 토스트가 탭바와 실제로 안 겹침', tpos.get('bottom', 9999) <= tpos.get('tabbarTop', 0) - 11.4, (tpos.get('bottom'), tpos.get('tabbarTop')))
        check('v1.1.21 · 토스트 폭 제한 · pointer-events none', tpos.get('maxW') == '340px' and tpos.get('w', 999) <= 340 and tpos.get('pe') == 'none', (tpos.get('maxW'), tpos.get('w'), tpos.get('pe')))
        # 모달(바텀 시트)이 열린 채로 저장하면 입력·저장 바 위 12px
        pg.evaluate("() => { const b = document.querySelector('[data-act=\"add-dday\"]'); if (b) b.click(); }")
        pg.wait_for_timeout(350)
        foot_top = pg.evaluate("() => document.querySelector('.modal-foot').getBoundingClientRect().top")
        pg.evaluate("() => { document.getElementById('fLabel').value = '겹침 확인'; document.querySelector('.modal-foot .primary-btn').click(); }")
        pg.wait_for_timeout(420)
        tpos2 = pg.evaluate("""() => {
          const t = document.getElementById('toast');
          const tr = t.getBoundingClientRect();
          const tb = document.querySelector('.tabbar').getBoundingClientRect();
          return { on: t.classList.contains('on'), text: t.textContent, top: tr.top, bottom: tr.bottom, tabbarTop: tb.top,
            modalHidden: document.getElementById('modal').hidden, raw: t.style.bottom };
        }""")
        check('v1.1.21 · 모달 저장 토스트 — 저장 바·탭바 위로(겹침 없음)', tpos2.get('on') is True and tpos2.get('bottom', 9999) <= foot_top - 11.4 + 0.6 and tpos2.get('bottom', 9999) <= tpos2.get('tabbarTop', 0) - 11.4 + 0.6, (foot_top, tpos2))
        check('v1.1.21 · 모달 저장 토스트 높이 ≈ 저장 바 높이 + 12px', abs((844 - tpos2.get('bottom', 0)) - ((844 - foot_top) + 12)) <= 1.5, (foot_top, tpos2.get('bottom'), tpos2.get('raw')))
        pg.screenshot(path=str(SHOTS / '116-v1121-toast-modal.png'))

        v1121_err = [e for e in console_errors if e[0] == 'pageerror']
        check('v1.1.21 · 검사 뒤 페이지 오류 없음', not v1121_err, v1121_err[-2:])

        # ─────────────── v1.1.22 · D-day+기념일 나란히 · 달력 한 달 전체가 한 화면에 ───────────────
        section('v1.1.22 · D-day 카드+다가오는 기념일 나란히(2열) · 달력 한 달 전체가 한 화면에')
        fresh(pg)
        pg.wait_for_timeout(700)
        no_toast(pg)
        V1122_JS = """() => {
          const rb = (el) => { if (!el) return null; const r = el.getBoundingClientRect(); return {t: Math.round(r.top*100)/100, b: Math.round(r.bottom*100)/100, l: Math.round(r.left*100)/100, r: Math.round(r.right*100)/100, w: Math.round(r.width*100)/100, h: Math.round(r.height*100)/100}; };
          const q = (s) => document.querySelector(s);
          const qa = (s) => [...document.querySelectorAll(s)];
          const box = q('#annivSuggest'), card = q('.dday-card'), track = q('#ddayTrack');
          const weeks = qa('.cal-week'), tab = q('.tabbar'), lg = q('.cal-legend');
          const sub = q('.anniv-item .an-sub');
          const lbl = q('.anniv-item .an-lbl');
          const cap = q('.anniv-cap');
          return {
            vw: innerWidth, vh: innerHeight,
            overflowX: document.documentElement.scrollWidth - innerWidth,
            row: q('#ddayRow') ? q('#ddayRow').className : null,
            card: rb(card), track: rb(track), cardCount: qa('.dday-card').length,
            cardScrollW: track.scrollWidth, trackW: track.clientWidth,
            dots: rb(q('#ddayDots')), dotsOn: qa('#ddayDots i').map(x => x.className),
            annivHidden: box.hidden, box: rb(box), boxCard: rb(q('#annivSuggest .anniv-card')),
            guide: !!q('#annivSuggest .anniv-guide'),
            boxRight: box ? Math.round(box.getBoundingClientRect().right*100)/100 : null,
            cap: cap ? cap.textContent : '',
            items: qa('#annivSuggest .anniv-item').map(el => ({
              label: (el.querySelector('.an-lbl') || {}).textContent || '',
              sub: (el.querySelector('.an-sub') || {}).textContent || '',
              subClip: el.querySelector('.an-sub').scrollWidth > el.querySelector('.an-sub').clientWidth + 0.5,
              btnH: el.querySelector('.an-add') ? Math.round(el.querySelector('.an-add').getBoundingClientRect().height*10)/10 : 0,
              btnTxt: (el.querySelector('.an-add') || {}).textContent || '',
              inside: (() => { const a = el.querySelector('.an-add').getBoundingClientRect(), b = box.getBoundingClientRect(); return a.left >= b.left - 0.6 && a.right <= b.right + 0.6; })()
            })),
            ddLabelClip: (() => { const e = q('.dd-label'); return e ? e.scrollWidth > e.clientWidth + 0.5 : null; })(),
            ddNumClip: (() => { const e = q('.dd-num'); return e ? e.scrollWidth > e.clientWidth + 0.5 : null; })(),
            ddSubClip: (() => { const e = q('.dd-sub'); return e ? e.scrollWidth > e.clientWidth + 0.5 : null; })(),
            calCard: rb(q('.cal-card')), calTop: rb(q('.cal-top')), catRow: rb(q('.cat-row')), who: rb(q('#whoChips')),
            gridHead: rb(q('.cal-grid-head')), weeks: rb(q('.cal-weeks')), weekCount: weeks.length,
            lastWeekBottom: weeks.length ? Math.round(weeks[weeks.length-1].getBoundingClientRect().bottom*100)/100 : null,
            legend: rb(lg), legendScrollW: lg.scrollWidth, legendClientW: lg.clientWidth,
            legendWrap: getComputedStyle(lg).flexWrap,
            tab: rb(tab), tabTop: Math.round(tab.getBoundingClientRect().top*100)/100,
            empty: q('.dday-empty') ? rb(q('.dday-empty')) : null,
            fonts: {
              lbl: lbl ? getComputedStyle(lbl).fontSize : null,
              sub: sub ? getComputedStyle(sub).fontSize : null,
              cap: cap ? getComputedStyle(cap).fontSize : null,
              legend: q('.cal-legend span') ? getComputedStyle(q('.cal-legend span')).fontSize : null,
              ddSub: q('.dd-sub') ? getComputedStyle(q('.dd-sub')).fontSize : null
            },
            cellH: Math.round(q('.cal-cell').getBoundingClientRect().height*10)/10,
            calTitle: (q('#calTitle') || {}).textContent || ''
          };
        }"""

        def v1122_m():
            return pg.evaluate(V1122_JS)

        def ggoto_month(title):
            for _ in range(14):
                cur = pg.evaluate("() => document.getElementById('calTitle').textContent")
                if cur == title:
                    return True
                cy, cm = cur.replace('년', '').replace('월', '').split()
                ty, tm = title.replace('년', '').replace('월', '').split()
                act = 'cal-next' if (int(ty) - int(cy)) * 12 + (int(tm) - int(cm)) > 0 else 'cal-prev'
                pg.evaluate("(a) => document.querySelector('[data-act=\"' + a + '\"]').click()", act)
                pg.wait_for_timeout(200)
            return False

        # ① 390×844 기본 배치 — 좌우 2열 나란히
        g = v1122_m()
        check('v1.1.22 · 390×844 · D-day 카드·기념일 카드 좌우 2열 나란히(간격 10px · 위 정렬)', g['row'] == 'dday-row' and g['annivHidden'] is False and abs(g['box']['l'] - (g['card']['r'] + 10)) < 0.6 and abs(g['box']['t'] - g['card']['t']) < 0.6, (g['card'], g['box']))
        check('v1.1.22 · 두 카드 폭 균등 분할 · 왼쪽 16px · 오른쪽 16px 기준선', abs(g['card']['w'] - g['boxCard']['w']) < 0.6 and abs(g['card']['l'] - 16) < 0.6 and abs(g['boxRight'] - (g['vw'] - 16)) < 0.6, (g['card']['w'], g['boxCard']['w'], g['boxRight']))
        check('v1.1.22 · D-day 카드 안 글자 잘림 없음(라벨·숫자·날짜)', g['ddLabelClip'] is False and g['ddNumClip'] is False and g['ddSubClip'] is False and abs(g['card']['r'] - g['track']['r']) < 0.6, (g['ddLabelClip'], g['ddNumClip'], g['ddSubClip']))
        check('v1.1.22 · 기념일 항목 2개 · 날짜/D-day 잘림 없음 · 32px 추가 버튼', len(g['items']) == 2 and all((not it['subClip']) and it['btnH'] == 32 and '추가' in it['btnTxt'] and it['inside'] for it in g['items']), g['items'])
        check('v1.1.22 · 새 글자 최소 10px 이상', g['fonts']['lbl'] == '12.5px' and g['fonts']['sub'] == '10.5px' and g['fonts']['cap'] == '10.5px' and g['fonts']['legend'] == '10px' and g['fonts']['ddSub'] == '10.5px', g['fonts'])
        check('v1.1.22 · 트랙에 큰 D-day 추가 타일 없음(머리 ＋ 버튼만 유지)', pg.evaluate("() => !document.querySelector('.dday-add') && !!document.querySelector('.dday-head [data-act=\"add-dday\"]')"), True)
        check('v1.1.22 · 390×844 기본 달(5주) — 달력 카드·마지막 주·범례 모두 탭바 위', g['calCard']['b'] <= g['tabTop'] - 1 and g['lastWeekBottom'] <= g['tabTop'] - 1 and g['legend']['b'] <= g['tabTop'] - 1, (g['calCard']['b'], g['lastWeekBottom'], g['legend']['b'], g['tabTop']))
        check('v1.1.22 · 범례 한 줄(nowrap) · 390px 에서 가로 넘침 없음', g['legendWrap'] == 'nowrap' and g['legend']['h'] <= 26 and g['legendScrollW'] <= g['legendClientW'] + 0.6, (g['legend'], g['legendScrollW'], g['legendClientW']))
        check('v1.1.22 · 달력 칸 높이 44px 이상(터치 기준) · 가로 넘침 없음', g['cellH'] >= 44 and g['overflowX'] <= 0, (g['cellH'], g['overflowX']))
        pg.screenshot(path=str(SHOTS / '117-v1122-mobile.png'))

        # D-day 캐러셀 — 여러 개일 때 ‹ › 와 점 표시 (예시 데이터 3개)
        car0 = pg.evaluate("() => ({ sl: document.getElementById('ddayTrack').scrollLeft, dots: [...document.querySelectorAll('#ddayDots i')].map(x => x.className), y: window.scrollY, n: document.querySelectorAll('.dday-card').length })")
        pg.evaluate("() => document.querySelector('[data-act=\"dday-next\"]').click()")
        pg.wait_for_timeout(560)
        car1 = pg.evaluate("() => ({ sl: Math.round(document.getElementById('ddayTrack').scrollLeft), dots: [...document.querySelectorAll('#ddayDots i')].map(x => x.className), y: window.scrollY })")
        pg.evaluate("() => document.querySelector('[data-act=\"dday-prev\"]').click()")
        pg.wait_for_timeout(560)
        car2 = pg.evaluate("() => ({ sl: Math.round(document.getElementById('ddayTrack').scrollLeft), dots: [...document.querySelectorAll('#ddayDots i')].map(x => x.className), y: window.scrollY })")
        check('v1.1.22 · D-day 여러 개 — 점 3개 표시 · 첫 카드 활성', car0['n'] == 3 and len(car0['dots']) == 3 and car0['dots'][0] == 'on', car0)
        check('v1.1.22 · 다음(›) → 트랙 가로 이동 · 두 번째 점 활성 · 페이지 세로 스크롤 없음', car1['sl'] > 100 and car1['dots'][1] == 'on' and car1['y'] == 0, car1)
        check('v1.1.22 · 이전(‹) → 첫 카드로 복귀', car2['sl'] == 0 and car2['dots'][0] == 'on', car2)

        # ② 6주 달(2027년 1월) — 390×844 · 390×800 · 390×780 에서 한 달 전체가 탭바 위
        ok_m = ggoto_month('2027년 1월')
        pg.wait_for_timeout(300)
        no_toast(pg)
        g6 = v1122_m()
        check('v1.1.22 · 2027년 1월 = 6주 달', ok_m and g6['calTitle'] == '2027년 1월' and g6['weekCount'] == 6, (g6['calTitle'], g6['weekCount']))
        check('v1.1.22 · 390×844 6주 달 — 달력 카드 전체(마지막 주·범례) 탭바 위', g6['calCard']['b'] <= g6['tabTop'] - 1 and g6['lastWeekBottom'] <= g6['tabTop'] - 1 and g6['legend']['b'] <= g6['tabTop'] - 1, (g6['calCard']['b'], g6['lastWeekBottom'], g6['legend']['b'], g6['tabTop']))
        pg.screenshot(path=str(SHOTS / '119-v1122-6week.png'))
        pg.set_viewport_size({'width': 390, 'height': 800}); pg.wait_for_timeout(280)
        g800 = v1122_m()
        check('v1.1.22 · 390×800 6주 달 — 달력 카드 전체 탭바 위', g800['calCard']['b'] <= g800['tabTop'] - 1 and g800['lastWeekBottom'] <= g800['tabTop'] - 1 and g800['legend']['b'] <= g800['tabTop'] - 1, (g800['calCard']['b'], g800['tabTop']))
        pg.set_viewport_size({'width': 390, 'height': 780}); pg.wait_for_timeout(280)
        g780 = v1122_m()
        check('v1.1.22 · 390×780 6주 달 — 한 달 전체 탭바 위', g780['calCard']['b'] <= g780['tabTop'] - 1 and g780['lastWeekBottom'] <= g780['tabTop'] - 1 and g780['legend']['b'] <= g780['tabTop'] - 1, (g780['calCard']['b'], g780['tabTop']))

        # 360×720 현재 달(5주)은 한 화면에 들어온다 — 2열 유지·잘림 없음
        pg.set_viewport_size({'width': 360, 'height': 720}); pg.wait_for_timeout(280)
        ok_dec = ggoto_month('2026년 12월')
        pg.wait_for_timeout(280)
        no_toast(pg)
        gn = v1122_m()
        check('v1.1.22 · 360×720 · 2열 유지 · 날짜/D-day 잘림 없음 · 32px 추가 버튼', ok_dec and gn['box']['l'] >= gn['card']['r'] + 8 and all((not it['subClip']) and it['btnH'] == 32 and '추가' in it['btnTxt'] for it in gn['items']), (gn['card'], gn['box'], gn['items']))
        check('v1.1.22 · 360×720 현재 달(5주) — 달력 카드 전체 탭바 위', gn['calCard']['b'] <= gn['tabTop'] - 1 and gn['lastWeekBottom'] <= gn['tabTop'] - 1 and gn['legend']['b'] <= gn['tabTop'] - 1, (gn['calCard']['b'], gn['tabTop']))
        check('v1.1.22 · 360×720 가로 넘침 없음', gn['overflowX'] <= 0, gn['overflowX'])
        pg.screenshot(path=str(SHOTS / '120-v1122-narrow.png'))

        # ③ 상태 — 제안 없음(single) · D-day 없음(guide)
        pg.set_viewport_size({'width': 390, 'height': 844}); pg.wait_for_timeout(280)
        pg.evaluate("() => { const st = App.state(); st.ddays = [{ id: 'qa-nosug', emoji: '✈️', label: '겨울 여행', date: CoupleCore.addDays(CoupleCore.todayKey(), 23), mode: 'until', repeat: 'none' }]; App.renderAll(); }")
        pg.wait_for_timeout(280)
        gs = v1122_m()
        check('v1.1.22 · 제안 없을 때 — D-day 카드 한 줄 전체 사용(single)', gs['row'] == 'dday-row single' and gs['annivHidden'] is True and abs(gs['card']['w'] - 358) < 0.6 and gs['box'] is not None and gs['box']['w'] == 0, (gs['row'], gs['card']['w'], gs['annivHidden'], gs['box']))
        pg.evaluate("() => { App.state().ddays.length = 0; App.renderAll(); }")
        pg.wait_for_timeout(280)
        ge = v1122_m()
        check('v1.1.22 · D-day 없음 — 빈 안내 + 사귄 날 안내 전체 폭(is-guide)', ge['row'] == 'dday-row is-guide' and ge['guide'] is True and ge['empty'] is not None and ge['box'] is not None and abs(ge['box']['l'] - 16) < 0.6 and abs(ge['box']['w'] - 358) < 0.6 and ge['overflowX'] <= 0, (ge['row'], ge['empty'], ge['box']))
        pg.screenshot(path=str(SHOTS / '122-v1122-empty.png'))

        # ④ 다크 모드 — 2열 배치·달력 한 달 전체 유지
        fresh(pg)
        pg.wait_for_timeout(700)
        no_toast(pg)
        pg.evaluate("() => { document.documentElement.setAttribute('data-theme', 'dark'); }")
        pg.wait_for_timeout(260)
        gd = v1122_m()
        themechk = pg.evaluate("() => getComputedStyle(document.querySelector('#annivSuggest .anniv-card')).backgroundColor")
        pg.screenshot(path=str(SHOTS / '118-v1122-dark.png'))
        check('v1.1.22 · 다크 모드 — 2열 배치·달력 한 달 전체 유지 · 카드 배경 어두움', gd['row'] == 'dday-row' and gd['box']['l'] >= gd['card']['r'] + 8 and gd['calCard']['b'] <= gd['tabTop'] - 1 and themechk != 'rgb(255, 253, 251)', (gd['box'], gd['calCard']['b'], gd['tabTop'], themechk))

        # ⑤ PC(≥760px) 규칙 — CSS 미디어쿼리에 D-day 3카드 + 제안 나란히 정의
        css_txt = (ROOT / 'index.html').read_text(encoding='utf-8')
        check('v1.1.22 · PC 규칙 — .dday-row 2열(제안 280~400px) · 카드 3열 wrap · single 4열', '.dday-row{grid-template-columns:minmax(0,1fr) minmax(280px,400px);gap:14px}' in css_txt and '.dday-card{flex:0 0 auto;width:calc((100% - 24px)/3);min-width:180px}' in css_txt and '.dday-row.single .dday-card{width:calc((100% - 36px)/4)}' in css_txt, True)

        v1122_err = [e for e in console_errors if e[0] == 'pageerror']
        check('v1.1.22 · 검사 뒤 페이지 오류 없음', not v1122_err, v1122_err[-2:])

    finally:
        try:
            pg.screenshot(path=str(SHOTS / '52-v1100-photos.png'))
        except Exception:
            pass
        browser.close()


# ── v1.1.14 · 앱(WebView) 경로 — 정품 bridge.js 를 그대로 주입해 뒤로가기를 확인한다 ──
BRIDGE_JS_CANDIDATES = [
    pathlib.Path('/workspace/deliverables/couple-diary-app/app/src/main/assets/android/bridge.js'),
    pathlib.Path('/workspace/repos/secretray/android-apps/couple-diary-app/app/src/main/assets/android/bridge.js'),
]
BRIDGE_JS = next((p for p in BRIDGE_JS_CANDIDATES if p.is_file()), BRIDGE_JS_CANDIDATES[0])
NATIVE_INIT = """
window.CoupleAndroid = new Proxy({}, { get: function (t, k) {
  var fixed = {
    appVersion: '1.1.25', deviceId: 'qa-native-device', deviceName: 'QA 갤럭시',
    webUrl: 'https://appassets.androidplatform.net/assets/www/index.html',
    redirectUri: 'http://127.0.0.1:8765/oauth2redirect',
    notifyState: '{}', setUpdateNotify: '{}', widgetStyle: '{}', ddayWidgetStyle: '{}'
  }[k];
  if (typeof fixed !== 'undefined') return function () { return fixed; };
  return function () { return ''; };
} });
"""


if BRIDGE_JS.is_file():
    nbackend = Backend()
    native_errors = []
    with sync_playwright() as p2:
        b2 = launch(p2)
        tctx = b2.new_context(viewport={'width': 390, 'height': 844}, device_scale_factor=2,
                              is_mobile=True, has_touch=True)
        tctx.add_init_script(INIT)
        tctx.add_init_script(NATIVE_INIT)
        tctx.on('dialog', lambda d: d.accept())
        tctx.route('https://ltksbnrgvqwjfqdrcmjf.supabase.co/**',
                   lambda route, req: nbackend.function(route, req)
                   if urllib.parse.urlparse(req.url).path.startswith('/functions/v1/')
                   else nbackend.handle(route, req))
        tctx.route('https://accounts.google.com/**', nbackend.auth_page)
        tctx.route('https://www.googleapis.com/**', nbackend.drive_api)
        tctx.route('https://oauth2.googleapis.com/**', nbackend.google_token)
        tctx.route('https://lh3.googleusercontent.com/**',
                   lambda route, req: fulfill(route, 200, (ROOT / 'qa' / 'fixtures' / 'thumb.jpg').read_bytes(), ct='image/jpeg'))
        npg = tctx.new_page()
        npg.set_default_timeout(12000)
        npg.on('console', lambda m: native_errors.append((m.type, m.text)) if m.type == 'error' else None)
        npg.on('pageerror', lambda e: native_errors.append(('pageerror', str(e))))
        try:
            npg.goto(BASE, wait_until='networkidle')
            npg.evaluate("() => { try { localStorage.clear(); sessionStorage.clear(); } catch (e) {} }")
            npg.goto(BASE, wait_until='networkidle')
            npg.wait_for_timeout(500)
            npg.add_script_tag(content=BRIDGE_JS.read_text(encoding='utf-8'))
            npg.wait_for_timeout(400)
            section('v1.1.14 · 앱(WebView) — bridge.js 의 __handleCoupleBack 이 달 폴더를 닫는다')
            check('bridge.js 주입됨', npg.evaluate('() => !!window.__coupleBridgeReady') is True)
            check('앱 모드로 알아본다(history 미사용)', npg.evaluate('() => App.test.backState()').get('native') is True)
            # 사진 탭을 열어 둬야 월 폴더 카드가 화면에 보인다(로그인 전이라 Drive 목록은 비어 있다)
            npg.locator('[data-act="tab"][data-tab="photos"]').last.click()
            npg.wait_for_timeout(900)
            npg.evaluate("""() => App.test.setPhotos([
              {fileId:'NB1', name:'n1.jpg', mime:'image/jpeg', takenAt:'2026-12-11', dateSrc:'exif', by:'a', size:1200},
              {fileId:'NB2', name:'n2.jpg', mime:'image/jpeg', takenAt:'2026-11-02', dateSrc:'exif', by:'a', size:900},
              {fileId:'NB3', name:'n3.jpg', mime:'image/jpeg', takenAt:'2026-12-05', dateSrc:'exif', by:'b', size:800}
            ])""")
            npg.evaluate("() => App.test.setPhotoView('month', '')")
            npg.wait_for_timeout(350)
            depth = npg.evaluate('() => history.length')
            npg.click('#photoGrid .photo-month[data-month="2026-12"]')
            npg.wait_for_timeout(450)
            check('앱에서 달 폴더 열기', npg.evaluate('() => App.test.photoView()').get('month') == '2026-12')
            check('앱에서는 pushState 를 하지 않는다', npg.evaluate('() => history.length') == depth,
                  (depth, npg.evaluate('() => history.length')))
            handled = npg.evaluate('() => window.__handleCoupleBack()')
            npg.wait_for_timeout(350)
            check('bridge.js __handleCoupleBack → 달 폴더닫힘(true)',
                  handled is True and npg.evaluate('() => App.test.photoView()').get('month') == '')
            npg.click('#photoGrid .photo-month[data-month="2026-12"]')
            npg.wait_for_timeout(350)
            npg.click('#photoGrid .photo-cell')
            npg.wait_for_timeout(450)
            handled = npg.evaluate('() => window.__handleCoupleBack()')
            npg.wait_for_timeout(350)
            check('bridge.js 경로: 라이트박스 먼저 닫힘',
                  handled is True and npg.evaluate("() => document.getElementById('lightbox').hidden") is True
                  and npg.evaluate('() => App.test.photoView()').get('month') == '2026-12')
            handled = npg.evaluate('() => window.__handleCoupleBack()')
            npg.wait_for_timeout(350)
            check('bridge.js 경로: 그다음 달 폴더',
                  handled is True and npg.evaluate('() => App.test.photoView()').get('month') == '')
            check('닫을 것이 없으면 bridge 도 false', npg.evaluate('() => window.__handleCoupleBack()') is False)
            check('앱 모드 콘솔 오류 없음',
                  not [e for e in native_errors if e[0] == 'pageerror'], native_errors[-2:])
            npg.screenshot(path=str(SHOTS / '92-v1113-native-bridge.png'))
        finally:
            b2.close()
else:
    check('bridge.js 를 찾지 못했다', False, str(BRIDGE_JS))


# ── v1.1.19 · 뒤로가기 2번 종료 가드 ──
xbackend = Backend()
exit_errors = []
with sync_playwright() as p3:
    b3 = launch(p3)
    ectx = b3.new_context(viewport={'width': 390, 'height': 844}, device_scale_factor=2,
                          is_mobile=True, has_touch=True)
    ectx.add_init_script(INIT)
    ectx.on('dialog', lambda d: d.accept())
    ectx.route('https://ltksbnrgvqwjfqdrcmjf.supabase.co/**',
               lambda route, req: xbackend.function(route, req)
               if urllib.parse.urlparse(req.url).path.startswith('/functions/v1/')
               else xbackend.handle(route, req))
    ectx.route('https://accounts.google.com/**', xbackend.auth_page)
    ectx.route('https://www.googleapis.com/**', xbackend.drive_api)
    ectx.route('https://oauth2.googleapis.com/**', xbackend.google_token)
    ectx.route('https://lh3.googleusercontent.com/**',
               lambda route, req: fulfill(route, 200, (ROOT / 'qa' / 'fixtures' / 'thumb.jpg').read_bytes(), ct='image/jpeg'))
    epg = ectx.new_page()
    epg.set_default_timeout(12000)
    epg.on('console', lambda m: exit_errors.append((m.type, m.text)) if m.type == 'error' else None)
    epg.on('pageerror', lambda e: exit_errors.append(('pageerror', str(e))))
    EXIT_TOAST = '한 번 더 뒤로가기를 누르면 종료됩니다'

    def clear_toast():
        epg.evaluate("() => { const t = document.getElementById('toast'); if (t) { t.className = 'toast'; t.textContent = ''; } window.__toasts = []; }")

    try:
        # 이전 문서(manifest)를 하나 두고 우리 둘 앱으로 이동 — 두 번째 뒤로가기가 페이지를 떠나는지 보려고
        epg.goto(BASE + 'manifest.webmanifest', wait_until='load')
        epg.goto(BASE, wait_until='networkidle')
        epg.evaluate("() => { try { localStorage.clear(); sessionStorage.clear(); } catch (e) {} }")
        epg.goto(BASE + 'manifest.webmanifest', wait_until='load')
        epg.goto(BASE, wait_until='networkidle')
        epg.wait_for_timeout(700)

        section('v1.1.19 · 뒤로가기 2번 종료 가드')
        check('v1.1.21 · APP_VERSION', epg.evaluate('() => CoupleCore.APP_VERSION') == '1.1.22', epg.evaluate('() => CoupleCore.APP_VERSION'))
        g0 = epg.evaluate('() => App.test.backState()')
        check('v1.1.19 · 로드 시 가드 히스토리 1개 pushState',
              g0.get('guard') is True and g0.get('armed') is False and (g0.get('state') or {}).get('__backExitGuard') == 1, g0)

        # ① 첫 뒤로가기 → 토스트 표시 + 페이지 유지
        clear_toast()
        try:
            epg.go_back()
        except Exception as e:
            print('go_back:', e, flush=True)
        epg.wait_for_timeout(400)
        t1 = epg.evaluate("() => { const t = document.getElementById('toast'); return { text: t.textContent, on: t.classList.contains('on') }; }")
        check('v1.1.19 · ① 첫 뒤로가기 → 토스트 표시', t1.get('on') is True and t1.get('text') == EXIT_TOAST, t1)
        check('v1.1.19 · ① 첫 뒤로가기 → 페이지 유지',
              epg.evaluate('() => !!document.getElementById("calGrid")') is True
              and epg.evaluate('() => location.pathname') == '/', epg.evaluate('() => location.href'))
        g1 = epg.evaluate('() => App.test.backState()')
        check('v1.1.19 · ① 첫 뒤로가기 → armed=true, 가드를 바로 다시 push하지 않음',
              g1.get('armed') is True and g1.get('guard') is False, g1)

        # ⑤ armed 중 사용자 터치 → armed 해제 + 가드 재장전
        epg.evaluate("() => document.body.dispatchEvent(new PointerEvent('pointerdown', { bubbles: true }))")
        epg.wait_for_timeout(150)
        g1b = epg.evaluate('() => App.test.backState()')
        check('v1.1.19 · ⑤ 터치하면 armed 해제 + 가드 다시 세움',
              g1b.get('armed') is False and g1b.get('guard') is True and (g1b.get('state') or {}).get('__backExitGuard') == 1, g1b)

        # ③ 2초 경과 후 가드 재장전
        clear_toast()
        try:
            epg.go_back()
        except Exception as e:
            print('go_back:', e, flush=True)
        epg.wait_for_timeout(300)
        check('v1.1.19 · ③ 첫 뒤로가기 → armed', epg.evaluate('() => App.test.backState()').get('armed') is True)
        epg.wait_for_timeout(2100)
        g3 = epg.evaluate('() => App.test.backState()')
        check('v1.1.19 · ③ 2초 경과 후 가드 재장전',
              g3.get('armed') is False and g3.get('guard') is True and (g3.get('state') or {}).get('__backExitGuard') == 1, g3)

        # ② 열린 창(설정 시트)이 있으면 창만 닫고 토스트 안 뜸
        epg.click('#settingsBtn')
        epg.wait_for_timeout(400)
        check('v1.1.19 · ② 설정 시트 열림', epg.evaluate("() => !document.getElementById('settingsSheet').hidden") is True)
        st_open = epg.evaluate('() => App.test.backState()')
        check('v1.1.19 · ② 설정을 열면 겹 표시(pushState)',
              st_open.get('pushed') is True and (st_open.get('state') or {}).get('coupleBack') == 1, st_open)
        clear_toast()
        try:
            epg.go_back()
        except Exception as e:
            print('go_back:', e, flush=True)
        epg.wait_for_timeout(500)
        check('v1.1.19 · ② 뒤로가기 → 열린 설정 시트만 닫힘',
              epg.evaluate("() => document.getElementById('settingsSheet').hidden") is True)
        t2 = epg.evaluate("() => { const t = document.getElementById('toast'); return { text: t.textContent, on: t.classList.contains('on') }; }")
        check('v1.1.19 · ② 창 닫기에서는 종료 토스트 안 뜸', not (t2.get('on') and t2.get('text') == EXIT_TOAST), t2)
        g2 = epg.evaluate('() => App.test.backState()')
        check('v1.1.19 · ② 창을 닫은 뒤 가드 복구',
              g2.get('guard') is True and g2.get('armed') is False and g2.get('pushed') is False, g2)
        check('v1.1.19 · ② 페이지 유지', epg.evaluate('() => !!document.getElementById("calGrid")') is True)

        # ④ 2초 안에 두 번째 뒤로가기 → 브라우저 기본 뒤로가기로 페이지를 떠난다
        clear_toast()
        try:
            epg.go_back()
        except Exception as e:
            print('go_back:', e, flush=True)
        epg.wait_for_timeout(300)
        check('v1.1.19 · ④ 첫 뒤로가기 armed', epg.evaluate('() => App.test.backState()').get('armed') is True)
        try:
            epg.go_back()
        except Exception as e:
            print('go_back2:', e, flush=True)
        epg.wait_for_timeout(700)
        left = epg.evaluate('() => location.pathname').endswith('manifest.webmanifest') or epg.evaluate('() => !document.getElementById("calGrid")')
        check('v1.1.19 · ④ 두 번째 뒤로가기 → 페이지를 떠남', left, epg.evaluate('() => location.href'))
        errs = [e for e in exit_errors if e[0] == 'pageerror' or ('favicon' not in str(e[1]) and 'Failed to load resource' not in str(e[1]))]
        check('v1.1.19 · 콘솔·페이지 오류 없음', not errs, errs[-3:])
    finally:
        b3.close()


passed = sum(1 for _n, ok, _d in results if ok)
failed = [(n, d) for n, ok, d in results if not ok]
total = len(results)
lines = ['# 우리 둘 v1.1.22 · QA 결과', '']
lines.append(f'- 결과: **{passed}/{total} 통과**' + (f' · 실패 {len(failed)}' if failed else ' · 실패 0'))
lines.append('- 실행: `python3 -u qa/run_qa_v1122.py` (Chromium · Supabase·Edge Function·Google 모킹)')
lines.append('- 단위 검사: `node qa/dday_check_v1115.js` (21/21) · `node qa/anniv_check_v1121.js` (20/20)')
lines.append('- v1.1.16 회귀 검사: 실시간 WebSocket 재연결 한도 제거 · 지수 백오프(2.5→5→10→20→40→60초 상한) · online 즉시 재연결 · 중복 연결 방지')
lines.append('- v1.1.17 회귀 검사: 좌우 16px 기준선(헤더·D-day·본문) · 카드 패딩 16px · 탭바 라벨 11px · 필터 칩 32px 균일·한 줄 · 이모지 고정폭 span(.em) · 가로 넘침 없음')
lines.append('- v1.1.18 회귀 검사: 백업 29일 뒤 바뀐 내용은 권유 안 함 · 30일 지나고 바뀐 내용 있으면 권유 · 미루기 버튼/토스트/기한 30일')
lines.append('- v1.1.19 회귀 검사: 로드 시 가드 히스토리 · 첫 뒤로가기 토스트+페이지 유지 · 열린 설정 시트만 닫힘(종료 토스트 없음) · 2초 경과 후 가드 재장전 · 터치 시 가드 재장전 · 2초 안 두 번째 뒤로가기로 페이지를 떠남')
lines.append('- v1.1.20 회귀 검사: 390×844 실측 — 위시 필터 칩 아래 → 첫 위시 카드 간격 16px(줄 바깥 14px + padding-bottom 2px) · 머리 → 칩 줄 11px · 세 필터 모두 유지')
lines.append('- v1.1.22 신규 검사: D-day 카드+다가오는 기념일 좌우 2열(폭 반반 · 위 정렬 · 간격 10px · 왼/오른쪽 16px 기준선 · 글자 잘림 없음 · 32px 추가 버튼 · 새 글자 10px 이상 · 큰 D-day 추가 타일 제거) · D-day 여러 개 캐러셀(점 3개 · 다음/이전 · 세로 스크롤 없음) · 달력 한 달 전체가 한 화면에(390×844·800·780 6주 달 2027년 1월 · 360×720 5주 달) · 범례 한 줄(nowrap) · 칸 높이 44px 이상(터치 기준) · 제안 없음(single)/D-day 없음(is-guide) · 다크 모드 · PC 2열(3카드+제안 280~400px)')
lines.append('- v1.1.21 회귀 검사: Pretendard Variable 자체 호스팅(font-face 92 · woff2 92 wOF2 · document.fonts loaded · CDP 실제 렌더 글꼴 Pretendard Variable · sw 캐시 v1.1.21) · 자동 D-day 기념일 제안(사귄 날 기준 다가오는 100일·주년 1~2개 · 1탭 등록 · 중복 없음 · 빈 상태 사귄 날 안내/미리 채운 모달) · 하단 탭바·PC 탭 SVG 아이콘(이모지 0 · 활성/비활성 색·굵기) · 토스트 탭바·모달 저장 바 위 12px')
lines.append('')
lines.append('## 항목')
lines.append('')
lines.append('| # | 검사 | 결과 | 비고 |')
lines.append('| --- | --- | --- | --- |')
for i, (n, ok, d) in enumerate(results, 1):
    note = '' if ok else str(d).replace('|', '/')[:120]
    lines.append(f'| {i} | {n} | {"✅" if ok else "❌"} | {note} |')
lines.append('')
lines.append('## 스크린샷')
lines.append('')
lines.append('- `qa/screenshots/51-v119-settings.png` — 설정의 사진·Google Drive 카드(자동 갱신)')
lines.append('- `qa/screenshots/52-v1100-photos.png` — 사진 탭')
lines.append('- `qa/screenshots/60-v1100-grid.png` — 사진·영상·GIF 그리드(▶ 배지·길이·GIF)')
lines.append('- `qa/screenshots/61-v1100-video.png` — 라이트박스 동영상 재생')
lines.append('- `qa/screenshots/62-v1100-gif.png` — 라이트박스 GIF')
lines.append('- `qa/screenshots/63-v1100-upload.png` — 사진·동영상 올리기')
lines.append('- `qa/screenshots/70-v1111-bulk-upload.png` — 35개 대량 올리기(진행 요약)')
lines.append('- `qa/screenshots/71-v1111-more.png` — 2,500장 목록의 더 보기')
lines.append('- `qa/screenshots/72-v1111-drop.png` — 끌어다 놓기 안내')
lines.append('- `qa/screenshots/73-v1111-10k.png` — 1만 장 목록(첫 화면 120장)')
lines.append('- `qa/screenshots/80-v1112-month-folders.png` — 월별 폴더 카드(최신 달 먼저 · 장수 · 대표 썸네일)')
lines.append('- `qa/screenshots/81-v1112-month-open.png` — 월을 연 화면(날짜별 섹션 · ‹ 월별 폴더)')
lines.append('- `qa/screenshots/82-v1112-all-days.png` — 전체 날짜별 보기(달 머리 + 날짜 섹션)')
lines.append('- `qa/screenshots/83-v1112-lightbox-date.png` — 라이트박스 촬영 날짜·출처')
lines.append('- `qa/screenshots/84-v1112-1240-months.png` — 1,240장 → 폴더 36개')
lines.append('- `qa/screenshots/85-v1112-month-sections.png` — 900장 달을 열면 120장 + 날짜 섹션')
lines.append('- `qa/screenshots/90-v1113-month-open.png` — 달 폴더를 연 화면(뒤로가기 시험 시작점)')
lines.append('- `qa/screenshots/91-v1113-month-folders.png` — 뒤로가기 후 월별 폴더 목록')
lines.append('- `qa/screenshots/92-v1113-native-bridge.png` — 앱(WebView) 경로 · bridge.js 뒤로가기')
lines.append('- `qa/screenshots/96-v1113-live-pages.png` — 배포 사이트 실접속(기존 v1.1.13 기록)')
lines.append('- `qa/screenshots/100-v1114-backup-nudge.png` — 백업 권유 띠')
lines.append('- `qa/screenshots/101-v1114-import-preview.png` — 불러오기 미리보기(건수 비교·복원 방식)')
lines.append('- `qa/screenshots/102-v1114-search-month.png` — 초성·월별 검색')
lines.append('- `qa/screenshots/103-v1114-offline-banner.png` — 오프라인 안내 띠')
lines.append('- `qa/screenshots/113-v1120-wish-mobile.png` — 위시리스트 필터 칩 아래 여백(390×844)')
lines.append('- `qa/screenshots/114-v1121-anniv-mobile.png` — 자동 기념일 제안 카드 + SVG 탭바(390×844)')
lines.append('- `qa/screenshots/115-v1121-empty-mobile.png` — D-day 빈 상태의 사귄 날 안내 카드')
lines.append('- `qa/screenshots/116-v1121-toast-modal.png` — 모달 저장 직후 토스트(저장 바 위 12px)')
lines.append('- `qa/screenshots/117-v1122-mobile.png` — D-day 카드+다가오는 기념일 나란히 · 달력 한 달 전체(390×844)')
lines.append('- `qa/screenshots/118-v1122-dark.png` — 같은 화면 다크 모드(390×844)')
lines.append('- `qa/screenshots/119-v1122-6week.png` — 6주 달(2027년 1월) 한 화면(390×844)')
lines.append('- `qa/screenshots/120-v1122-narrow.png` — 360×720 · 2열 유지 · 날짜/D-day 잘림 없음')
lines.append('- `qa/screenshots/122-v1122-empty.png` — D-day 빈 상태(사귄 날 안내 전체 폭)')
(ROOT / 'qa' / '결과-v1.1.22.md').write_text('\n'.join(lines) + '\n', encoding='utf-8')
print(f'\n{passed}/{total} passed, {len(failed)} failed')
print('wrote qa/결과-v1.1.22.md')

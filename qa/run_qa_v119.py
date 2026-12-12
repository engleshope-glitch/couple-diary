#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
우리 둘 v1.1.9 — Chromium E2E QA (Google Drive OAuth Refresh Token 자동 갱신)
  python3 -u qa/run_qa_v119.py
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
        if self.drive_401_once:
            self.drive_401_once = False
            fulfill(route, 401, json.dumps({'error': {'code': 401, 'message': 'Invalid Credentials'}}))
            return
        if u.path.startswith('/upload/drive/v3/files') and request.method == 'PUT':
            # 업로드 세션 주소에는 Authorization 이 붙지 않는다(구글 resumable 업로드 규칙).
            fulfill(route, 200, json.dumps({'id': 'FILE9', 'name': 'new.jpg', 'mimeType': 'image/jpeg',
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
            fulfill(route, 200, '', headers={'Location': 'https://www.googleapis.com/upload/drive/v3/files?upload_id=up1'})
            return
        if u.path.endswith('/drive/v3/files'):
            body = {'files': [
                {'id': 'FILE1', 'name': '제주.jpg', 'mimeType': 'image/jpeg', 'createdTime': '2026-12-01T10:00:00Z',
                 'size': '1200', 'thumbnailLink': 'https://lh3.googleusercontent.com/x=s220'},
                {'id': 'FILE2', 'name': '부산.jpg', 'mimeType': 'image/jpeg', 'createdTime': '2026-12-02T10:00:00Z',
                 'size': '900', 'thumbnailLink': 'https://lh3.googleusercontent.com/y=s220'}
            ]}
            fulfill(route, 200, json.dumps(body))
            return
        if '/drive/v3/files/FILE1' in u.path:
            fulfill(route, 200, json.dumps({'id': 'FILE1', 'name': '제주.jpg', 'thumbnailLink': 'https://lh3.googleusercontent.com/x=s220'}))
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
    constructor(url) { this.url = url; this.readyState = 1; setTimeout(() => { if (this.onopen) this.onopen(); }, 30); }
    send(raw) {
      let m = null; try { m = JSON.parse(raw); } catch (e) {}
      if (m && m.event === 'phx_join') {
        setTimeout(() => { if (this.onmessage) this.onmessage({ data: JSON.stringify({ event: 'phx_reply', payload: { status: 'ok' } }) }); }, 40);
      }
    }
    close() { this.readyState = 3; if (this.onclose) this.onclose(); }
  }
  window.WebSocket = FakeWS;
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

        section('v1.1.9 · 버전 · 기본 동작')
        check('APP_VERSION 1.1.9', pg.evaluate('() => CoupleCore.APP_VERSION') == '1.1.9',
              pg.evaluate('() => CoupleCore.APP_VERSION'))
        check('sw.js 캐시 v1.1.9', 'couple-diary-v1.1.9' in (ROOT / 'sw.js').read_text(encoding='utf-8'))
        check('설정 정보에 v1.1.9', 'v1.1.9' in (ROOT / 'index.html').read_text(encoding='utf-8'))
        check('달력 렌더', pg.locator('#calGrid').count() == 1)
        check('부팅 오류 없음', not [e for e in console_errors if e[0] == 'pageerror'], console_errors[:2])
        check('화면에 client_secret 없음',
              'client_secret' not in (ROOT / 'index.html').read_text(encoding='utf-8').lower())

        section('v1.1.9 · 로그인하면 서버 연결 상태를 묻는다')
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

        section('v1.1.9 · Google 연결 = Authorization Code Flow')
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

        section('v1.1.9 · 비밀은 브라우저에 남지 않는다')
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

        section('v1.1.9 · 사진 목록은 Access Token 으로 받는다')
        pg.evaluate("""() => {
          App.state().settings.driveFolder = { id: 'FOLDER1', name: '우리 둘 사진', url: '' };
          App.renderAll();
        }""")
        lst = pg.evaluate("""async () => {
          try { const r = await Drive.listFiles('FOLDER1'); return { ok: true, n: r.files.length, t: Drive.getToken().value }; }
          catch (e) { return { ok: false, error: String(e && e.message) }; }
        }""")
        check('파일 목록 2장', lst.get('ok') and lst.get('n') == 2, lst)
        check('Bearer 는 서버가 준 토큰', str(lst.get('t', '')).startswith('GAT_'), lst.get('t'))
        check('Drive 호출에 supportsAllDrives', any('supportsAllDrives=true' in c['q'] for c in backend.drive_calls))

        section('v1.1.9 · Access Token 이 만료되면 서버가 새로 받아 준다')
        before = len([c for c in backend.fn_calls if c['action'] == 'refresh' and c['body'].get('force')])
        pg.evaluate("""() => {
          const t = Drive.getToken() || {};
          Drive.setToken({ value: String(t.value || 'GAT_stale'), exp: Date.now() - 1000, scope: 'drive' });
        }""")
        lst2 = pg.evaluate("""async () => {
          try { const r = await Drive.listFiles('FOLDER1'); return { ok: true, n: r.files.length, t: Drive.getToken().value }; }
          catch (e) { return { ok: false, error: String(e && e.message) }; }
        }""")
        check('만료 뒤에도 목록을 받는다', lst2.get('ok') and lst2.get('n') == 2, lst2)
        check('새 Access Token 으로 바뀌었다', str(lst2.get('t', '')).startswith('GAT_refresh_'), lst2.get('t'))
        after = len([c for c in backend.fn_calls if c['action'] == 'refresh' and c['body'].get('force')])
        check('서버 refresh 를 불렀다', after > before, (before, after))

        section('v1.1.9 · Drive 401 이면 refresh 후 한 번 더 시도')
        backend.drive_401_once = True
        before_r = len([c for c in backend.fn_calls if c['action'] == 'refresh'])
        before_d = len(backend.drive_calls)
        lst3 = pg.evaluate("""async () => {
          try { const r = await Drive.listFiles('FOLDER1'); return { ok: true, n: r.files.length }; }
          catch (e) { return { ok: false, error: String(e && e.message) }; }
        }""")
        check('401 뒤 재시도로 성공', lst3.get('ok') and lst3.get('n') == 2, lst3)
        check('401 한 번 + 재시도 한 번', 2 <= (len(backend.drive_calls) - before_d) <= 3,
              len(backend.drive_calls) - before_d)
        check('refresh 도 불렀다', len([c for c in backend.fn_calls if c['action'] == 'refresh']) > before_r)

        section('v1.1.9 · 사진 업로드도 401 이면 refresh 후 다시 올린다')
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

        section('v1.1.9 · 설정 카드')
        no_toast(pg)
        pg.click('#settingsBtn')
        pg.wait_for_timeout(500)
        body = pg.locator('#settingsBody').inner_text()
        check('설정에 자동 갱신 문구', '자동 갱신' in body, body[:160].replace('\n', ' '))
        check('설정에 연결 계정', 'both@gmail.com' in body)
        check('설정에 연결 해제 버튼', pg.locator('[data-act="google-disconnect"]').count() == 1)
        check('설정 정보 v1.1.9', 'v1.1.9' in body)
        pg.screenshot(path=str(SHOTS / '51-v119-settings.png'))
        pg.click('[data-act="close-settings"]')
        pg.wait_for_timeout(250)

        section('v1.1.9 · 둘째 기기 — 연결을 누르지 않아도 사진이 열린다')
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
            check('둘째 기기: 사진 목록', lst4.get('ok') and lst4.get('n') == 2, lst4)
            check('둘째 기기: 새 토큰', str(lst4.get('t', '')).startswith('GAT_'), lst4.get('t'))
            check('둘째 기기: 연결 버튼 누른 적 없음', len([u for u in backend.auth_urls]) == 1, len(backend.auth_urls))
        finally:
            b2.close()

        section('v1.1.9 · 서버가 연결을 거절하면 다시 연결 안내')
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

        section('v1.1.9 · 다시 연결하면 바로 회복된다')
        no_toast(pg)
        pg.click('#settingsBtn')
        pg.wait_for_timeout(450)
        check('거절된 연결에는 다시 연결 버튼', pg.locator('[data-act="google-connect"]').count() == 1)
        pg.locator('[data-act="google-connect"]').last.click()
        pg.wait_for_timeout(2600)
        st_ok = pg.evaluate('() => Drive.status()')
        check('다시 연결 뒤 연결됨', st_ok.get('connected') is True and st_ok.get('server') is True, st_ok)

        section('v1.1.9 · 연결 해제')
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

        section('v1.1.9 · 예전 Implicit Flow 복귀도 받는다(호환)')
        pg.evaluate("() => { location.hash = '#access_token=OLD_TOKEN&expires_in=3600&scope=drive'; }")
        pg.wait_for_timeout(900)
        legacy = pg.evaluate("() => (Drive.getToken() || {}).value || ''")
        check('옛 해시 토큰을 받아 둔다', legacy == 'OLD_TOKEN', legacy)

        section('v1.1.9 · Edge Function 이 아직 없으면 (배포 전) 안내만 한다')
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
        check('배포 전에도 앱은 정상 동작', pg.evaluate('() => CoupleCore.APP_VERSION') == '1.1.9')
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
    finally:
        try:
            pg.screenshot(path=str(SHOTS / '52-v119-photos.png'))
        except Exception:
            pass
        browser.close()

passed = sum(1 for _n, ok, _d in results if ok)
failed = [(n, d) for n, ok, d in results if not ok]
total = len(results)
lines = ['# 우리 둘 v1.1.9 · QA 결과', '']
lines.append(f'- 결과: **{passed}/{total} 통과**' + (f' · 실패 {len(failed)}' if failed else ' · 실패 0'))
lines.append('- 실행: `python3 -u qa/run_qa_v119.py` (Chromium · Supabase·Edge Function·Google 모킹)')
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
lines.append('- `qa/screenshots/52-v119-photos.png` — 사진 탭')
(ROOT / 'qa' / '결과-v1.1.9.md').write_text('\n'.join(lines) + '\n', encoding='utf-8')
print(f'\n{passed}/{total} passed, {len(failed)} failed')
print('wrote qa/결과-v1.1.9.md')

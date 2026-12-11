#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
우리 둘 v1.1.7 — Chromium E2E QA (단일 페이지 · 뷰포트 전환 방식)
  python3 -u qa/run_qa.py
필요: playwright(python), Pillow, Chromium
"""
import base64, io, json, pathlib, re, socketserver, threading, time, urllib.parse, sys, uuid
import http.server

ROOT = pathlib.Path(__file__).resolve().parents[1]
SHOTS = ROOT / 'qa' / 'screenshots'
SHOTS.mkdir(parents=True, exist_ok=True)
import os
PORT = 8920 + (os.getpid() % 60)
BASE = f'http://127.0.0.1:{PORT}/'
CLIENT_ID = '1035873579295-r59plmgjokvp48kdruqh8a7lnkckb58h.apps.googleusercontent.com'
TODAY = time.strftime('%Y-%m-%d')

results, console_errors = [], []

def check(name, cond, detail=''):
    ok = bool(cond)
    results.append((name, ok, str(detail)[:220]))
    print(('PASS ' if ok else 'FAIL ') + name + ((' · ' + str(detail)[:140]) if detail and not ok else ''), flush=True)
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
        import urllib.request
        urllib.request.urlopen(BASE, timeout=4).read()
        break
    except Exception as _e:
        print('  (server wait %d)' % _i, flush=True)
        time.sleep(0.5)

# ---------------------------------------------------------------- images
def make_png(w=640, h=480, rgb=(255, 214, 224)):
    from PIL import Image, ImageDraw
    im = Image.new('RGB', (w, h), rgb)
    d = ImageDraw.Draw(im)
    for i in range(h):
        t = i / max(1, h - 1)
        d.line([(0, i), (w, i)], fill=(int(255 - 40 * t), int(214 - 30 * t), int(224 + 20 * t)))
    d.ellipse([w * .3, h * .3, w * .7, h * .7], fill=(255, 255, 255))
    buf = io.BytesIO(); im.save(buf, 'JPEG', quality=84)
    return buf.getvalue()

JPEG = make_png()
THUMB = make_png(300, 300, (230, 221, 248))

CORS = {
    'Access-Control-Allow-Origin': '*',
    'Access-Control-Allow-Methods': 'GET, POST, PATCH, DELETE, PUT, OPTIONS',
    'Access-Control-Allow-Headers': 'authorization, apikey, content-type, prefer, x-upload-content-type, x-upload-content-length, range',
    'Access-Control-Expose-Headers': 'Location, Content-Range, Content-Length'
}
def fulfill(route, status=200, body='', ct='application/json', headers=None):
    h = dict(CORS)
    if headers: h.update(headers)
    route.fulfill(status=status, content_type=ct, headers=h, body=body)

# v1.0.1 · 실제 Google 승인 화면 대신, 승인을 마치고 앱으로 토큰 해시를 들려 보내는 화면
oauth_hits = []
def google_auth(route, request):
    oauth_hits.append(request.url)
    target = BASE + '#access_token=FAKE_TOKEN_123&expires_in=3600&token_type=Bearer&scope=' + urllib.parse.quote('https://www.googleapis.com/auth/drive')
    html = '<!doctype html><meta charset="utf-8"><title>Google 로그인</title><script>location.replace(' + json.dumps(target) + ')</script>'
    route.fulfill(status=200, content_type='text/html; charset=utf-8', body=html)

# ---------------------------------------------------------------- mocks
class DriveMock:
    def __init__(self):
        self.files = [
            {'id': 'FILE_A1', 'name': '겨울바다.jpg', 'mimeType': 'image/jpeg', 'size': '234567',
             'createdTime': '2026-12-05T09:00:00Z', 'imageMediaMetadata': {'width': 1200, 'height': 800},
             'thumbnailLink': 'https://lh3.googleusercontent.com/d/FILE_A1=w220'},
            {'id': 'FILE_B2', 'name': '숙소앞.jpg', 'mimeType': 'image/jpeg', 'size': '345678',
             'createdTime': '2026-12-06T09:00:00Z', 'imageMediaMetadata': {'width': 900, 'height': 1200},
             'thumbnailLink': 'https://lh3.googleusercontent.com/d/FILE_B2=w220'},
            {'id': 'FILE_V3', 'name': '영상.mp4', 'mimeType': 'video/mp4', 'size': '9999999',
             'createdTime': '2026-12-06T10:00:00Z'}
        ]
        self.uploaded, self.trashed = [], []
        self.pending_names, self.up_no = [], 0
        self.list_calls = 0
        # v1.1.5 · 썸네일 경로 추적
        self.thumb_status = 200      # preview(signed) 링크 응답 — 403 이면 Bearer 폴백을 확인한다
        self.thumb_calls = 0
        self.media_calls = []        # alt=media 요청의 Authorization 헤더
        self.legacy_thumb = 0        # <img src=drive.google.com/thumbnail…> 로 남은 요청(0 이어야 한다)
        self.hide_thumbs = False     # 목록에 thumbnailLink 를 빼고(만료 링크 흔적) 새로 받아오는지
    def handle(self, route, request):
        url = request.url
        unq = urllib.parse.unquote(url)
        if request.method == 'OPTIONS':
            fulfill(route, 204); return
        if 'lh3.googleusercontent.com' in url:
            self.thumb_calls += 1
            if self.thumb_status != 200:
                fulfill(route, self.thumb_status, '', 'text/plain'); return
            fulfill(route, 200, THUMB, 'image/jpeg'); return
        if 'drive.google.com/thumbnail' in url:
            self.legacy_thumb += 1
            fulfill(route, 403, '', 'text/plain'); return
        if '/upload/drive/v3/files' in url:
            if request.method == 'POST':
                try:
                    meta0 = json.loads(request.post_data or '{}')
                    self.pending_names.append(meta0.get('name') or '새사진.jpg')
                except Exception:
                    self.pending_names.append('새사진.jpg')
                fulfill(route, 200, '', 'text/plain', {
                    'Location': 'https://www.googleapis.com/upload/drive/v3/files?uploadType=resumable&upload_id=test123'
                })
                return
            if request.method == 'PUT':
                self.up_no += 1
                name = self.pending_names.pop(0) if self.pending_names else ('새사진%d.jpg' % self.up_no)
                meta = {'id': 'NEWFILE%04d' % self.up_no, 'name': name, 'mimeType': 'image/jpeg', 'size': '1234',
                        'createdTime': '2026-12-06T03:00:00Z',
                        'imageMediaMetadata': {'width': 800, 'height': 600}}
                self.files.insert(0, meta); self.uploaded.append(meta)
                fulfill(route, 200, json.dumps(meta)); return
        if '/drive/v3/files' in url:
            if 'application/vnd.google-apps.folder' in unq:
                fulfill(route, 200, json.dumps({'files': [
                    {'id': 'FOLDER1234567890', 'name': '우리 둘 사진'},
                    {'id': 'FOLDER2222222222', 'name': '여행 사진'}
                ]})); return
            if request.method == 'PATCH':
                fid = re.search(r'/drive/v3/files/([A-Za-z0-9_-]+)', url)
                if fid:
                    self.trashed.append(fid.group(1))
                    self.files = [f for f in self.files if f['id'] != fid.group(1)]
                fulfill(route, 200, '{}'); return
            if 'alt=media' in url:
                self.media_calls.append(request.headers.get('authorization') or '')
                fulfill(route, 200, JPEG, 'image/jpeg'); return
            if re.search(r'/drive/v3/files/[A-Za-z0-9_-]+', url):
                fid = re.search(r'/drive/v3/files/([A-Za-z0-9_-]+)', url)
                if 'fields=' in unq and 'thumbnailLink' in unq:
                    route.fulfill(status=200, content_type='application/json', headers=dict(CORS), body=json.dumps({
                        'id': fid.group(1), 'thumbnailLink': 'https://lh3.googleusercontent.com/d/%s=w220' % fid.group(1)}))
                    return
                fulfill(route, 200, json.dumps({'id': 'FOLDER1234567890', 'name': '우리 둘 사진'})); return
            self.list_calls += 1
            out = []
            for f in self.files:
                c = dict(f)
                if self.hide_thumbs:
                    c.pop('thumbnailLink', None)
                out.append(c)
            fulfill(route, 200, json.dumps({'files': out})); return
        route.continue_()

class SupaMock:
    """couple-diary 전용 Supabase 모킹 — Auth(가입/로그인/갱신/로그아웃) + couple_state 1줄"""
    def __init__(self):
        self.row = None
        self.users = {}       # email -> {id, password}
        self.tokens = {}      # access_token -> user_id
        self.refresh = {}     # refresh_token -> user_id
        self.rows_by_user = {}
        self.log = []         # (method, path)
        self.push_calls = []  # v1.1.8 · send-fcm-push 요청 body
        self.token_log = []   # grant_type
        self.seq = 0
    def _issue(self, uid, email):
        self.seq += 1
        at = 'AT_%02d_%s' % (self.seq, uid[:8])
        rt = 'RT_%02d_%s' % (self.seq, uid[:8])
        self.tokens[at] = uid
        self.refresh[rt] = uid
        return {'access_token': at, 'refresh_token': rt, 'token_type': 'bearer',
                'expires_in': 3600, 'user': {'id': uid, 'email': email}}
    def _user_of(self, request):
        h = request.headers.get('authorization') or ''
        if not h.lower().startswith('bearer '):
            return None
        return self.tokens.get(h[7:].strip())
    def _stamp(self):
        self.seq += 1
        return '2026-12-06T12:%02d:%02d+00:00' % ((self.seq // 60) % 60, self.seq % 60)
    def handle(self, route, request):
        u = urllib.parse.urlparse(request.url)
        q = urllib.parse.parse_qs(u.query)
        self.log.append((request.method, u.path))
        if request.method == 'OPTIONS':
            fulfill(route, 204); return
        body = {}
        if request.post_data:
            try:
                body = json.loads(request.post_data)
            except Exception:
                body = {}
        # ---------------- Auth ----------------
        if u.path == '/auth/v1/signup' and request.method == 'POST':
            email = str(body.get('email') or '').strip().lower()
            pw = str(body.get('password') or '')
            if len(pw) < 6:
                fulfill(route, 422, json.dumps({'code': 'weak_password', 'msg': 'Password should be at least 6 characters'})); return
            if email in self.users:
                fulfill(route, 400, json.dumps({'code': 'user_already_exists', 'msg': 'User already registered'})); return
            uid = str(uuid.uuid4())
            self.users[email] = {'id': uid, 'password': pw}
            fulfill(route, 200, json.dumps(self._issue(uid, email))); return
        if u.path == '/auth/v1/token':
            grant = (q.get('grant_type') or [''])[0]
            self.token_log.append(grant)
            if grant == 'password':
                email = str(body.get('email') or '').strip().lower()
                pw = str(body.get('password') or '')
                rec = self.users.get(email)
                if not rec or rec['password'] != pw:
                    fulfill(route, 400, json.dumps({'code': 'invalid_credentials', 'msg': 'Invalid login credentials'})); return
                fulfill(route, 200, json.dumps(self._issue(rec['id'], email))); return
            if grant == 'refresh_token':
                rt = str(body.get('refresh_token') or '')
                uid = self.refresh.get(rt)
                if not uid:
                    fulfill(route, 401, json.dumps({'code': 'invalid_grant', 'msg': 'Invalid Refresh Token: Already Used'})); return
                email = next((e for e, r in self.users.items() if r['id'] == uid), '')
                fulfill(route, 200, json.dumps(self._issue(uid, email))); return
            fulfill(route, 400, json.dumps({'msg': 'unsupported grant'})); return
        if u.path == '/auth/v1/logout':
            fulfill(route, 204); return
        # ---------------- REST ----------------
        if u.path == '/functions/v1/send-fcm-push':
            # v1.1.8 · 저장 뒤 상대 기기 푸시를 부르는 함수(이 QA 는 발송을 흉내만 낸다)
            if request.method == 'OPTIONS':
                fulfill(route, 204); return
            self.push_calls.append(body)
            fulfill(route, 200, json.dumps({'ok': True, 'sent': 0})); return
        if u.path == '/rest/v1/couple_state':
            uid = self._user_of(request)
            if not uid:
                fulfill(route, 401, json.dumps({'code': 'PGRST301', 'message': 'JWT expired or invalid'})); return
            want = (q.get('user_id') or [''])[0]
            if want.startswith('eq.'):
                want = want[3:]
            if want and want != uid:
                fulfill(route, 403, json.dumps({'code': '42501', 'message': 'row-level security policy'})); return
            if request.method == 'GET':
                r = self.rows_by_user.get(uid)
                fulfill(route, 200, json.dumps([r] if r else [])); return
            if request.method in ('POST', 'PATCH'):
                if str(body.get('user_id') or '') != uid:
                    fulfill(route, 403, json.dumps({'code': '42501', 'message': 'new row violates row-level security policy'})); return
                prev = self.rows_by_user.get(uid)
                data = body.get('data', prev['data'] if prev else {})
                r = {'user_id': uid, 'data': data, 'updated_at': self._stamp()}
                self.rows_by_user[uid] = r
                self.row = r
                fulfill(route, 200, json.dumps([r])); return
            if request.method == 'DELETE':
                self.rows_by_user.pop(uid, None); self.row = None
                fulfill(route, 204); return
        fulfill(route, 404, '{}')

INIT_SCRIPT = """
(() => {
  window.__popups = 0; window.__popupUrl = ''; window.__toasts = [];
  const origOpen = window.open;
  const bumpOpen = () => { try { sessionStorage.setItem('__openCalls', String((+sessionStorage.getItem('__openCalls') || 0) + 1)); } catch (e) {} };
  window.open = function(url, name, feat) {
    window.__popups += 1; window.__popupUrl = String(url || ''); bumpOpen();
    const w = { closed: false, close() { this.closed = true; }, location: { href: 'about:blank' } };
    setTimeout(() => {
      w.location.href = location.origin + location.pathname +
        '#access_token=FAKE_TOKEN_123&expires_in=3600&token_type=Bearer&scope=' +
        encodeURIComponent('https://www.googleapis.com/auth/drive');
    }, 350);
    return w;
  };
  document.addEventListener('DOMContentLoaded', () => {
    const t = document.getElementById('toast');
    if (!t || !window.MutationObserver) return;
    const push = () => { if (t.textContent && t.classList.contains('on')) window.__toasts.push(t.textContent); };
    new MutationObserver(push).observe(t, { childList: true, subtree: true, characterData: true, attributes: true, attributeFilter: ['class'] });
  });
  window.__wsSent = []; window.__wsLog = [];
  class FakeWS {
    constructor(url) {
      this.url = url; this.readyState = 1; window.__lastWS = this;
      window.__wsLog.push('new ' + url);
      setTimeout(() => { if (this.onopen) this.onopen(); }, 30);
    }
    send(raw) {
      let m = null; try { m = JSON.parse(raw); } catch (e) {}
      if (m) window.__wsSent.push(m);
      if (m && m.event === 'phx_join') {
        setTimeout(() => { if (this.onmessage) this.onmessage({ data: JSON.stringify({ event: 'phx_reply', payload: { status: 'ok' } }) }); }, 40);
      }
    }
    close() { this.readyState = 3; if (this.onclose) this.onclose(); }
    emit(payload) { if (this.onmessage) this.onmessage({ data: JSON.stringify(payload) }); }
  }
  window.WebSocket = FakeWS;
})();
"""

# ---------------------------------------------------------------- browser
from playwright.sync_api import sync_playwright

def launch(p):
    argsets = [
        ['--disable-gpu', '--disable-dev-shm-usage', '--single-process', '--no-zygote', '--js-flags=--max-old-space-size=96'],
        ['--disable-gpu', '--disable-dev-shm-usage', '--js-flags=--max-old-space-size=128'],
    ]
    last = None
    for i in range(4):
        for args in argsets:
            try:
                return p.chromium.launch(args=args)
            except Exception as e:
                last = e
        print('  (browser launch retry %d)' % i, flush=True)
        time.sleep(2)
    raise RuntimeError('Chromium을 실행하지 못했어요: %s' % last)

def open_page(p):
    last = None
    for i in range(12):
        b = None
        try:
            b = launch(p)
            ctx = b.new_context(viewport={'width': 390, 'height': 844}, device_scale_factor=2,
                                is_mobile=True, has_touch=True)
            ctx.add_init_script(INIT_SCRIPT)
            pg = ctx.new_page()
            pg.set_default_timeout(12000)
            pg.on('console', lambda m: console_errors.append((m.type, m.text)) if m.type == 'error' else None)
            pg.on('pageerror', lambda e: console_errors.append(('pageerror', str(e))))
            return b, ctx, pg
        except Exception as e:
            last = e
            print('  (page retry %d)' % i, flush=True)
            try:
                if b: b.close()
            except Exception: pass
            time.sleep(3)
    raise RuntimeError('화면을 열지 못했어요: %s' % last)

def goto(pg):
    pg.goto(BASE, wait_until='networkidle')
    pg.wait_for_timeout(700)

def reset(pg, keep_routes=True):
    pg.evaluate("() => { try { localStorage.clear(); sessionStorage.clear(); } catch(e) {} window.__popups = 0; window.__popupUrl = ''; }")
    pg.reload(wait_until='networkidle')
    pg.wait_for_timeout(600)

def clear_console(): console_errors.clear()

def app_errors():
    out = []
    for t, m in console_errors:
        if t == 'pageerror': out.append((t, m)); continue
        if 'Failed to load resource' in m and ('drive.google.com' in m or 'googleapis.com' in m or 'supabase.co' in m or 'googleusercontent.com' in m): continue
        out.append((t, m))
    return out

def visible(loc):
    try: return loc.is_visible()
    except Exception: return False

def no_toast(pg):
    try:
        pg.evaluate("() => { const t = document.getElementById('toast'); if (t) { t.className = 'toast'; t.textContent = ''; } }")
        pg.wait_for_timeout(60)
    except Exception:
        pass

def vp(pg, w, h):
    pg.set_viewport_size({'width': w, 'height': h})
    pg.wait_for_timeout(250)

# =================================================================== run
with sync_playwright() as p:
    browser, ctx, pg = open_page(p)
    drive = DriveMock(); supa = SupaMock()
    try:
        pg.goto(BASE, wait_until='networkidle')
        pg.evaluate("""async () => {
          try {
            const rs = await navigator.serviceWorker.getRegistrations();
            for (const r of rs) await r.unregister();
            const ks = await caches.keys();
            for (const k of ks) await caches.delete(k);
          } catch (e) {}
          try { localStorage.clear(); sessionStorage.clear(); } catch (e) {}
        }""")
        goto(pg)

        # ------------------------------------------------ 1) 390 라이트
        section('모바일 390 · 라이트 · 기본 기능')
        check('앱이 뜬다', pg.locator('#brandTitle').inner_text().strip() == '우리 둘')
        check('하단 탭 5개', pg.locator('.tabbar button').count() == 5)
        check('화면 뷰 5개', pg.locator('.view').count() == 5)
        check('사진 탭이 탭바에 있다', pg.locator('.tabbar [data-tab="photos"]').count() == 1)
        check('PC 탭은 모바일에서 숨김', not visible(pg.locator('.pc-tabs')))
        check('D-day 카드 렌더', pg.locator('.dday-card').count() >= 3)
        check('예시 데이터', pg.evaluate("() => App.state().events.length") >= 6)
        check('예시 연속 일정 존재', pg.evaluate("() => App.state().events.some(e => e.end && e.end > e.date)"))
        check('가로 스크롤 없음(390)', pg.evaluate("() => document.documentElement.scrollWidth <= window.innerWidth + 1"))
        check('Google 팝업 자동 실행 없음', pg.evaluate("() => window.__popups") == 0)
        check('뷰포트 user-scalable 없음', 'user-scalable=no' not in pg.evaluate("() => document.querySelector('meta[name=viewport]').content"))
        check('뷰포트 maximum-scale 없음', 'maximum-scale' not in pg.evaluate("() => document.querySelector('meta[name=viewport]').content"))
        check('달력 칸 touch-action manipulation', pg.evaluate("() => getComputedStyle(document.querySelector('.cal-cell')).touchAction") == 'manipulation')
        check('오늘 칸 파스텔 강조', pg.locator('.cal-cell.today').count() == 1 and
              'gradient' in pg.evaluate("() => getComputedStyle(document.querySelector('.cal-cell.today')).backgroundImage"))
        check('오늘 네모 버튼 날짜', pg.locator('#todaySqNum').inner_text() == str(int(TODAY[8:10])))
        check('다일 일정 막대', pg.locator('.cal-bar').count() >= 1)
        check('분류 칩 6개(전체+5)', pg.locator('#catChips .chip').count() == 6)
        check('⚙ 분류 칩은 스크롤 밖 슬롯', pg.locator('.cat-row > .chip.cat-manage').count() == 1 and
              pg.locator('#catChips .chip.cat-manage').count() == 0)

        cell = pg.locator('.cal-cell[data-date="2026-12-15"]').first
        cell.dblclick(); pg.wait_for_timeout(250)
        check('더블클릭 → 일정 추가', visible(pg.locator('#modal')) and pg.locator('#modalTitle').inner_text() == '일정 추가')
        check('더블클릭 날짜 일치', pg.input_value('#fDate') == '2026-12-15')
        pg.fill('#fTitle', 'QA 연속 일정'); pg.fill('#fEnd', '2026-12-18')
        pg.click('#modalForm .primary-btn'); pg.wait_for_timeout(400)
        bar = pg.locator('.cal-bar', has_text='QA 연속 일정').first
        check('연속 일정 막대 생성', bar.count() == 1)
        check('막대 4칸 span', 'span 4' in (bar.get_attribute('style') or ''))
        check('연속 종료일 저장', any(e['end'] == '2026-12-18' for e in pg.evaluate("() => App.state().events")))
        pg.locator('.cal-cell[data-date="2026-12-16"] .cd').click(); pg.wait_for_timeout(200)
        check('중간 날짜에도 표시', 'QA 연속 일정' in pg.locator('#dayPanel').inner_text())
        check('연속 배지', pg.locator('.ev .ev-range').count() >= 1)
        pg.click('.cal-cell[data-date="2026-12-20"]'); pg.wait_for_timeout(150)
        check('한 번 터치는 선택만', not visible(pg.locator('#modal')) and pg.evaluate("() => App.ui.selected") == '2026-12-20')

        pg.click('[data-act="cal-next"]'); pg.wait_for_timeout(150)
        pg.click('#todaySq'); pg.wait_for_timeout(200)
        check('[오늘] 버튼 이번 달 복귀', pg.locator('#calTitle').inner_text() == '2026년 12월')
        check('[오늘] 버튼 오늘 선택', pg.evaluate("() => App.ui.selected") == TODAY)

        # ------------------------------------------------ 1b) v1.0.2 달력 칸 일정 표시
        section('v1.0.2 · 달력 칸 일정 표시(하루 칩 · 다일 막대)')
        reset(pg)
        vp(pg, 390, 844)
        no_toast(pg)
        pg.evaluate("""() => {
          App.test.addEvent({date:'2026-12-08', title:'점심 약속', cat:'date', who:'a', time:'12:30'});
          App.test.addEvent({date:'2026-12-08', title:'아이들 하원', cat:'kids', who:'b', time:'17:00'});
          App.test.addEvent({date:'2026-12-09', title:'병원', cat:'etc', who:'a', time:'09:00'});
          App.test.addEvent({date:'2026-12-09', title:'저녁 산책', cat:'date', who:'a', time:'19:30'});
          App.test.addEvent({date:'2026-12-10', title:'영화 보기', cat:'date', who:'a'});
          App.test.addEvent({date:'2026-12-10', title:'책 읽기', cat:'etc', who:'a'});
          App.test.addEvent({date:'2026-12-10', title:'산책', cat:'etc', who:'a'});
          App.test.addEvent({date:'2026-12-10', title:'친구 만나기', cat:'etc', who:'a'});
          App.test.addEvent({date:'2026-12-29', title:'숙소 체크인', cat:'trip', who:'together', time:'15:00'});
        }""")
        pg.wait_for_timeout(350)
        no_toast(pg)

        LAYOUT = r"""() => {
          const R = el => el.getBoundingClientRect();
          const cs = el => getComputedStyle(el);
          const out = [];
          document.querySelectorAll('.cal-week').forEach(w => {
            const cells = [...w.querySelectorAll('.cal-cell')];
            const cd = [...w.querySelectorAll('.cal-cell .cd')];
            w.querySelectorAll('.cal-bar').forEach(b => {
              const st = b.getAttribute('style') || '';
              const m = st.match(/grid-column:\s*(\d+)\s*\/\s*span\s*(\d+)/);
              const col = m ? (+m[1] - 1) : 0;
              const span = m ? +m[2] : 1;
              const br = R(b), cr = R(cells[col]);
              out.push({
                text: b.textContent.trim(), one: b.classList.contains('one'), tag: b.tagName,
                col: col, span: span, row: +cs(b).gridRowStart, room: b.dataset.room === '1',
                bg: cs(b).backgroundColor, fg: cs(b).color, h: +br.height.toFixed(1),
                left: br.left, right: br.right, top: br.top, bottom: br.bottom,
                cellLeft: cr.left, cellRight: cr.right, cellTop: cr.top, cellBottom: cr.bottom,
                cdBottom: cd[col] ? R(cd[col]).bottom : 0,
                date: cells[col].dataset.date, lanes: +w.dataset.lanes, lcount: w.style.getPropertyValue('--lcount'),
                cellH: +cr.height.toFixed(1)
              });
            });
            w.querySelectorAll('.cal-over').forEach(m => {
              out.push({ text: m.textContent.trim(), over: true, col: +cs(m).gridColumnStart - 1,
                         row: +cs(m).gridRowStart, date: cells[+cs(m).gridColumnStart - 1].dataset.date,
                         lanes: +w.dataset.lanes });
            });
          });
          return out;
        }"""
        lay = pg.evaluate(LAYOUT)
        chips = [c for c in lay if c.get('one')]
        bars = [c for c in lay if not c.get('one') and not c.get('over')]
        overs = [c for c in lay if c.get('over')]

        check('칩 : 하루 일정이 칸 안 칩으로', len(chips) >= 6, len(chips))
        check('칩 : 제목 그대로 표시', any('점심 약속' in c['text'] for c in chips), [c['text'] for c in chips][:4])
        check('칩 : 1칸 폭', all(c['span'] == 1 for c in chips), [c['span'] for c in chips])
        check('칩 : 날짜 칸 안에 들어감', all(c['left'] >= c['cellLeft'] - 1 and c['right'] <= c['cellRight'] + 1 for c in chips),
              [(c['text'], round(c['left']), round(c['cellLeft']), round(c['right']), round(c['cellRight'])) for c in chips if not (c['left'] >= c['cellLeft'] - 1 and c['right'] <= c['cellRight'] + 1)][:2])
        check('칩 : 날짜 숫자 아래 · 칸 아래로 안 넘침', all(c['top'] > c['cdBottom'] and c['bottom'] <= c['cellBottom'] + 1 for c in chips),
              [(c['text'], round(c['top']), round(c['cdBottom']), round(c['bottom']), round(c['cellBottom'])) for c in chips if not (c['top'] > c['cdBottom'] and c['bottom'] <= c['cellBottom'] + 1)][:2])
        check('칩 : 분류 색 파스텔 배경', all(c['bg'] not in ('rgba(0, 0, 0, 0)', 'transparent') for c in chips), [c['bg'] for c in chips][:2])
        check('칩 : 칸 배경과 다른 색', len(set(c['bg'] for c in chips)) >= 3, sorted(set(c['bg'] for c in chips)))
        check('다일 막대 : 여러 칸 span 유지', any(c['span'] >= 3 for c in bars), [(c['text'], c['span']) for c in bars])
        check('다일 막대 : 1줄 높이 유지', all(c['h'] <= 15 for c in bars), [(c['text'], c['h']) for c in bars])
        check('칩 : 보기 전용 span(칸 누름 방해 없음)', all(c['tag'] == 'SPAN' for c in chips))

        # 같은 레인(줄) 안에서 칸이 겹치지 않는지 주(week)마다 확인
        clashes = []
        seen = {}
        for c in lay:
            if c.get('over'):
                continue
            k = (c['cellTop'], c['row'])
            for o in seen.get(k, []):
                if not (c['col'] + c['span'] - 1 < o['col'] or o['col'] + o['span'] - 1 < c['col']):
                    clashes.append((c['text'], o['text']))
            seen.setdefault(k, []).append(c)
        check('레인 정렬 : 같은 줄에서 칸 겹침 없음', not clashes, clashes[:3])
        check('레인 정렬 : 막대와 하루 칩이 다른 줄', any(c['row'] > 1 for c in chips), [(c['text'], c['row']) for c in chips])

        d10 = [c for c in lay if c['date'] == '2026-12-10' and not c.get('one') and not c.get('over')]
        over10 = [c for c in overs if c['date'] == '2026-12-10']
        check('넘침 : 3줄을 넘으면 +n', len(over10) == 1 and over10[0]['text'].startswith('+'), over10)
        check('넘침 : 숨긴 건수를 정확히 셈', over10 and over10[0]['text'] == '+' + str(
            len([e for e in pg.evaluate("() => App.state().events") if e['date'] == '2026-12-10']) - 3), over10)
        h_small = [c['cellH'] for c in lay if c.get('lanes') == 1 and not c.get('over')]
        h_big = [c['cellH'] for c in lay if c.get('lanes', 0) >= 3 and not c.get('over')]
        check('칸 높이 : 레인이 늘면 칸도 높아짐', h_big and h_small and min(h_big) > max(h_small), (h_small[:1], h_big[:1]))

        room = [c for c in chips if c['room'] and c['h'] > 14]
        check('2줄 칩 : 아래 줄이 비면 제목 2줄', len(room) >= 1, [(c['text'], c['h']) for c in chips])
        blocked = [c for c in chips if c['date'] == '2026-12-08' and not c['room']]
        check('2줄 칩 : 아래 줄이 차면 1줄', bool(blocked) and all(c['h'] <= 15 for c in blocked),
              [(c['text'], c['room'], c['h']) for c in chips if c['date'] == '2026-12-08'])

        # 칩을 눌러도 날짜만 선택되고, 그 칸은 더블터치로 일정 추가가 그대로 된다
        chip = pg.locator('.cal-bar.one', has_text='점심 약속').first
        chip.scroll_into_view_if_needed()
        pg.wait_for_timeout(120)
        box = chip.bounding_box()
        pg.mouse.click(box['x'] + box['width'] / 2, box['y'] + box['height'] / 2)
        pg.wait_for_timeout(220)
        check('칩을 눌러도 날짜만 선택', pg.evaluate("() => App.ui.selected") == '2026-12-08' and not visible(pg.locator('#modal')),
              pg.evaluate("() => App.ui.selected"))
        cell09 = pg.locator('.cal-cell[data-date="2026-12-09"]').bounding_box()
        pg.mouse.dblclick(cell09['x'] + cell09['width'] / 2, cell09['y'] + cell09['height'] / 2)
        pg.wait_for_timeout(300)
        check('칩 있는 칸도 더블터치 → 일정 추가', visible(pg.locator('#modal')) and pg.input_value('#fDate') == '2026-12-09',
              pg.locator('#modalTitle').inner_text() if visible(pg.locator('#modal')) else 'no modal')
        pg.click('[data-act="close-modal"]'); pg.wait_for_timeout(200)

        no_toast(pg)
        pg.screenshot(path=str(SHOTS / '11-cell-events-mobile.png'))

        # 다크 테마 대비
        pg.click('#themeBtn'); pg.click('#themeBtn'); pg.wait_for_timeout(300)
        CONTRAST = """() => {
          const lum = c => {
            const p = (c.match(/[0-9.]+/g) || ['0','0','0']).map(Number);
            const f = v => { v = v / 255; return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); };
            return 0.2126 * f(p[0]) + 0.7152 * f(p[1]) + 0.0722 * f(p[2]);
          };
          return [...document.querySelectorAll('.cal-bar')].map(b => {
            const s = getComputedStyle(b);
            const a = lum(s.color), c = lum(s.backgroundColor);
            return +(((Math.max(a, c) + 0.05) / (Math.min(a, c) + 0.05)).toFixed(2));
          });
        }"""
        cr = pg.evaluate(CONTRAST)
        check('다크 : 칩 글자 대비 4.5 이상', cr and min(cr) >= 4.5, min(cr) if cr else None)
        lay_d = pg.evaluate(LAYOUT)
        check('다크 : 칩 개수 유지', len([c for c in lay_d if c.get('one')]) == len(chips),
              (len(chips), len([c for c in lay_d if c.get('one')])))
        no_toast(pg)
        pg.screenshot(path=str(SHOTS / '12-cell-events-dark.png'))
        pg.click('#themeBtn'); pg.wait_for_timeout(200)

        # 360
        vp(pg, 360, 780)
        lay3 = pg.evaluate(LAYOUT)
        ch3 = [c for c in lay3 if c.get('one')]
        check('360 : 칩이 칸 안에', ch3 and all(c['left'] >= c['cellLeft'] - 1 and c['right'] <= c['cellRight'] + 1 for c in ch3),
              [(c['text'], round(c['left']), round(c['cellLeft']), round(c['right']), round(c['cellRight'])) for c in ch3 if not (c['left'] >= c['cellLeft'] - 1 and c['right'] <= c['cellRight'] + 1)][:2])
        check('360 : 칸 아래로 안 넘침', all(c['bottom'] <= c['cellBottom'] + 1 for c in ch3),
              [(c['text'], round(c['bottom']), round(c['cellBottom'])) for c in ch3 if c['bottom'] > c['cellBottom'] + 1][:2])
        check('360 : 가로 스크롤 없음', pg.evaluate("() => document.documentElement.scrollWidth <= window.innerWidth + 1"))
        no_toast(pg)
        pg.screenshot(path=str(SHOTS / '13-cell-events-360.png'))

        # PC 1024
        vp(pg, 1024, 900)
        lay4 = pg.evaluate(LAYOUT)
        ch4 = [c for c in lay4 if c.get('one')]
        check('1024 : 칩이 칸 안에', ch4 and all(c['left'] >= c['cellLeft'] - 1 and c['right'] <= c['cellRight'] + 1 for c in ch4))
        check('1024 : 칩 아래로 안 넘침', all(c['bottom'] <= c['cellBottom'] + 1 for c in ch4),
              [(c['text'], round(c['bottom']), round(c['cellBottom'])) for c in ch4 if c['bottom'] > c['cellBottom'] + 1][:2])
        check('1024 : 2줄 칩 유지', any(c['room'] and c['h'] > 15 for c in ch4))
        check('1024 : 가로 스크롤 없음', pg.evaluate("() => document.documentElement.scrollWidth <= window.innerWidth + 1"))
        no_toast(pg)
        pg.screenshot(path=str(SHOTS / '14-cell-events-pc.png'))
        vp(pg, 390, 844)
        reset(pg)
        check('v1.0.2 콘솔 오류 없음', len(app_errors()) == 0, app_errors()[:3])

        pg.click('#searchBtn'); pg.wait_for_timeout(250)
        h1 = pg.evaluate("() => document.querySelector('.search-hero .search-box').getBoundingClientRect().height")
        pg.fill('#globalSearch', '수원'); pg.wait_for_timeout(250)
        h2 = pg.evaluate("() => document.querySelector('.search-hero .search-box').getBoundingClientRect().height")
        h3 = pg.evaluate("() => document.getElementById('globalSearch').getBoundingClientRect().height")
        check('검색창 높이 입력 전/후 동일', abs(h1 - h2) < 0.5, f'{h1} vs {h2}')
        check('검색 입력창 높이 44 고정', abs(h3 - 44) < 0.6, h3)
        check('검색 지우기 버튼 자리 유지', pg.evaluate("() => { const b=document.getElementById('clearSearchBtn'); const r=b.getBoundingClientRect(); return r.width>0 && getComputedStyle(b).pointerEvents!=='none'; }"))
        check('검색 결과 있음', pg.locator('.sr-item').count() >= 2)
        no_toast(pg); pg.screenshot(path=str(SHOTS / '05-search.png'))
        pg.click('[data-act="close-search"]'); pg.wait_for_timeout(200)

        check('통합검색 · 일정', pg.evaluate("() => CoupleCore.searchAll(App.state(), '여행', 'event').length") >= 1)
        check('통합검색 · 할일/위시', pg.evaluate("() => CoupleCore.searchAll(App.state(), '여행', 'todo')[0].items.length") >= 1)
        check('통합검색 · 메모', pg.evaluate("() => CoupleCore.searchAll(App.state(), '준비물', 'note')[0].items.length") >= 1)
        check('통합검색 · 리뷰', pg.evaluate("() => CoupleCore.searchAll(App.state(), '수원', 'review')[0].items.length") >= 1)
        check('통합검색 · 위시', pg.evaluate("() => CoupleCore.searchAll(App.state(), '성수동', 'todo').some(g => g.items.some(i => i.kind === 'wish'))"))
        pg.evaluate("() => App.test.setPhoto({fileId:'SEARCHPIC1', name:'겨울바다.jpg', mime:'image/jpeg', desc:'숙소 앞 바다', by:'a', takenAt:'2026-12-05'})")
        pg.wait_for_timeout(150)
        check('통합검색 · 사진', pg.evaluate("() => CoupleCore.searchAll(App.state(), '바다', 'photo')[0].items.length") >= 1)

        pg.click('.tabbar [data-tab="photos"]'); pg.wait_for_timeout(350)
        check('사진 탭 활성', 'active' in (pg.locator('[data-view="photos"]').get_attribute('class') or ''))
        check('사진 연결 버튼', visible(pg.locator('#photoConnectBtn')))
        pg.screenshot(path=str(SHOTS / '04-photos.png'), full_page=True)

        pg.click('#settingsBtn'); pg.wait_for_timeout(300)
        check('설정 시트 열림', visible(pg.locator('#settingsSheet')))
        check('설정 카드 9개', pg.locator('#settingsBody .sheet-card').count() >= 8)
        pg.click('[data-act="cat-add"]'); pg.wait_for_timeout(200)
        pg.fill('#fLabel', '운동'); pg.fill('#fEmoji', '🏃')
        pg.click('#modalForm .primary-btn'); pg.wait_for_timeout(300)
        check('분류 추가', '운동' in pg.evaluate("() => App.state().cats.map(c => c.label)"))
        check('분류 칩 추가', '운동' in pg.locator('#catChips').inner_text())
        pg.locator('#catsCard .cat-row').last.locator('[data-act="cat-edit"]').click(); pg.wait_for_timeout(200)
        check('분류 수정 모달', pg.locator('#modalTitle').inner_text() == '분류 수정')
        pg.fill('#fLabel', '운동·산책'); pg.click('#modalForm .primary-btn'); pg.wait_for_timeout(250)
        check('분류 수정', '운동·산책' in pg.evaluate("() => App.state().cats.map(c => c.label)"))
        pg.evaluate("() => App.test.addEvent({date:'2026-12-22', title:'분류 삭제 테스트', cat: App.state().cats[App.state().cats.length-1].key, who:'together'})")
        pg.locator('#catsCard .cat-row').last.locator('[data-act="cat-del"]').click(); pg.wait_for_timeout(250)
        pg.click('#modalForm .primary-btn'); pg.wait_for_timeout(350)
        check('분류 삭제', '운동·산책' not in pg.evaluate("() => App.state().cats.map(c => c.label)"))
        check('삭제 분류 일정 → 기타', any(e['title'] == '분류 삭제 테스트' and e['cat'] == 'etc' for e in pg.evaluate("() => App.state().events")))
        pg.locator('#catsCard .cat-row').filter(has_text='기타').first.locator('[data-act="cat-del"]').click(); pg.wait_for_timeout(250)
        pg.click('#modalForm .primary-btn'); pg.wait_for_timeout(300)
        check('기타 분류 삭제 불가', '기타' in pg.evaluate("() => App.state().cats.map(c => c.label)") and not visible(pg.locator('#modal')))
        no_toast(pg); pg.screenshot(path=str(SHOTS / '08-settings.png'))
        pg.click('[data-act="close-settings"]'); pg.wait_for_timeout(250)

        pg.click('.tabbar [data-tab="calendar"]'); pg.wait_for_timeout(250)
        no_toast(pg); pg.screenshot(path=str(SHOTS / '01-mobile-light.png'), full_page=True)
        pg.click('#themeBtn'); pg.click('#themeBtn'); pg.wait_for_timeout(300)
        check('다크 테마 전환', pg.get_attribute('html', 'data-theme') == 'dark')
        check('다크 딥 플럼 배경', pg.evaluate("() => getComputedStyle(document.body).backgroundColor") == 'rgb(27, 22, 32)')
        no_toast(pg); pg.screenshot(path=str(SHOTS / '02-mobile-dark.png'), full_page=True)
        pg.click('#themeBtn'); pg.wait_for_timeout(150)
        check('라이트 복귀', pg.get_attribute('html', 'data-theme') == 'light')

        before = pg.evaluate("() => App.state().events.length")
        pg.reload(wait_until='networkidle'); pg.wait_for_timeout(500)
        check('새로고침 후 데이터 유지', pg.evaluate("() => App.state().events.length") == before)
        check('콘솔 오류 없음(1)', len(app_errors()) == 0, app_errors()[:3])

        # ------------------------------------------------ 2) 360
        section('모바일 360')
        vp(pg, 360, 780)
        check('360 가로 스크롤 없음', pg.evaluate("() => document.documentElement.scrollWidth <= window.innerWidth + 1"))
        check('360 탭바 5개', pg.locator('.tabbar button').count() == 5)
        check('360 오늘 버튼 보임', visible(pg.locator('#todaySq')))
        pg.click('#searchBtn'); pg.wait_for_timeout(200)
        a = pg.evaluate("() => document.querySelector('.search-hero .search-box').getBoundingClientRect().height")
        pg.fill('#globalSearch', '생일'); pg.wait_for_timeout(200)
        b2 = pg.evaluate("() => document.querySelector('.search-hero .search-box').getBoundingClientRect().height")
        check('360 검색창 높이 고정', abs(a - b2) < 0.5, f'{a}/{b2}')
        pg.screenshot(path=str(SHOTS / '03-mobile-360.png'))
        pg.click('[data-act="close-search"]'); pg.wait_for_timeout(150)

        # ------------------------------------------------ 3) PC 1024
        section('PC 1024')
        vp(pg, 1024, 900)
        check('PC 상단 탭 표시', visible(pg.locator('.pc-tabs')))
        check('PC 하단 탭 숨김', not visible(pg.locator('.tabbar')))
        check('PC 탭 5개', pg.locator('.pc-tab').count() == 5)
        cols = pg.evaluate("() => getComputedStyle(document.querySelector('.cal-layout')).gridTemplateColumns")
        check('PC 달력 2단', len(cols.split(' ')) >= 2, cols)
        check('PC 가로 스크롤 없음', pg.evaluate("() => document.documentElement.scrollWidth <= window.innerWidth + 1"))
        pg.click('#searchBtn'); pg.wait_for_timeout(200)
        c1 = pg.evaluate("() => document.querySelector('.search-hero .search-box').getBoundingClientRect().height")
        pg.fill('#globalSearch', '숙소'); pg.wait_for_timeout(200)
        c2 = pg.evaluate("() => document.querySelector('.search-hero .search-box').getBoundingClientRect().height")
        check('PC 검색창 높이 고정', abs(c1 - c2) < 0.5, f'{c1}/{c2}')
        pg.click('[data-act="close-search"]'); pg.wait_for_timeout(200)
        no_toast(pg); pg.screenshot(path=str(SHOTS / '06-pc-light.png'), full_page=True)
        pg.click('#themeBtn'); pg.click('#themeBtn'); pg.wait_for_timeout(300)
        check('PC 다크', pg.get_attribute('html', 'data-theme') == 'dark')
        no_toast(pg); pg.screenshot(path=str(SHOTS / '07-pc-dark.png'))
        pg.click('#themeBtn'); pg.wait_for_timeout(150)

        # ------------------------------------------------ 4) Google / 사진
        section('Google OAuth · 폴더 · 사진')
        vp(pg, 390, 844)
        reset(pg)
        ctx.route('https://www.googleapis.com/**', drive.handle)
        ctx.route('https://drive.google.com/**', drive.handle)
        ctx.route('https://lh3.googleusercontent.com/**', drive.handle)
        ctx.route('https://accounts.google.com/**', google_auth)
        pg.evaluate("() => { window.__popups = 0; }")
        pg.click('.tabbar [data-tab="photos"]'); pg.wait_for_timeout(250)
        check('로드 후 팝업 0', pg.evaluate("() => window.__popups") == 0)

        # ------------------------------------------------ v1.0.1 모바일 현재 탭 리디렉션 → 해시 복귀
        section('v1.0.1 · 모바일 OAuth 해시 복귀')
        oauth_hits.clear()
        pg.evaluate("() => document.getElementById('photoConnectBtn').click()")
        for _ in range(40):
            if oauth_hits:
                break
            pg.wait_for_timeout(150)
        back_ok = False
        for _ in range(60):
            try:
                if pg.evaluate("() => location.hash === '' && !!window.Drive && Drive.status().connected"):
                    back_ok = True
                    break
            except Exception:
                pass
            pg.wait_for_timeout(150)
        check('모바일 연결 → 현재 탭 이동', len(oauth_hits) == 1, len(oauth_hits))
        check('모바일에서 팝업 안 씀', pg.evaluate("() => +sessionStorage.getItem('__openCalls') || 0") == 0, pg.evaluate("() => sessionStorage.getItem('__openCalls')"))
        if oauth_hits:
            q = urllib.parse.parse_qs(urllib.parse.urlparse(oauth_hits[0]).query)
            check('승인 URL 클라이언트 ID', q.get('client_id', [''])[0] == CLIENT_ID)
            check('승인 URL response_type=token', q.get('response_type', [''])[0] == 'token')
            check('승인 URL redirect_uri = 사이트 루트', q.get('redirect_uri', [''])[0] == BASE, q.get('redirect_uri'))
            check('승인 URL drive 스코프', 'auth/drive' in q.get('scope', [''])[0])
        check('해시 복귀 → 토큰 저장', back_ok)
        check('해시 정리(#access_token 제거)', pg.evaluate("() => location.hash") == '', pg.evaluate("() => location.hash"))
        check('복귀 후 사진 탭', pg.evaluate("() => App.ui.tab") == 'photos', pg.evaluate("() => App.ui.tab"))
        check('연결 안내 토스트', any('Google에 연결했어요' in x for x in pg.evaluate("() => window.__toasts || []")), pg.evaluate("() => window.__toasts || []"))
        check('복귀 표시(sessionStorage) 제거', pg.evaluate("() => sessionStorage.getItem('couple.google.pending')") is None)
        check('연결 상태 표시', '연결됨' in pg.locator('#photoConnText').inner_text())

        # ------------------------------------------------ v1.0.1 팝업 경로(데스크톱)는 그대로 동작
        pg.evaluate("() => { window.__popups = 0; }")
        popup_ok = pg.evaluate(
            "(cid) => Drive.connect(cid, {scope:'https://www.googleapis.com/auth/drive', mode:'popup'}).then(r => !!(r && r.connected))",
            CLIENT_ID)
        check('팝업 경로 · 연결 성공', popup_ok is True)
        check('팝업 경로 · 팝업 1회', pg.evaluate("() => window.__popups") == 1)
        check('팝업 경로 · 토큰 저장', pg.evaluate("() => Drive.status().connected"))
        parse = pg.evaluate("""() => [
          CoupleCore.parseDriveFolderId('https://drive.google.com/drive/folders/1AbCdEfGhIjKlMnOpQrStUvWxYz12345?usp=sharing'),
          CoupleCore.parseDriveFolderId('https://drive.google.com/open?id=1AbCdEfGhIjKlMnOpQrStUvWxYz12345'),
          CoupleCore.parseDriveFolderId('1AbCdEfGhIjKlMnOpQrStUvWxYz12345'),
          CoupleCore.parseDriveFolderId('https://drive.google.com/drive/my-drive')]""")
        check('폴더 /folders/ 파싱', parse[0] == '1AbCdEfGhIjKlMnOpQrStUvWxYz12345')
        check('폴더 ?id= 파싱', parse[1] == '1AbCdEfGhIjKlMnOpQrStUvWxYz12345')
        check('폴더 ID 직접 입력', parse[2] == '1AbCdEfGhIjKlMnOpQrStUvWxYz12345')
        check('잘못된 주소 거부', parse[3] == '')
        pg.click('#photoFolderBtn'); pg.wait_for_timeout(250)
        pg.click('[data-act="folder-list"]'); pg.wait_for_timeout(900)
        check('내 폴더 목록', pg.locator('[data-act="pick-folder"]').count() >= 2, pg.locator('[data-act="pick-folder"]').count())
        pg.locator('[data-act="pick-folder"]').first.click(); pg.wait_for_timeout(250)
        check('폴더 고르기 → 입력', pg.input_value('#fFolder') == 'FOLDER1234567890', pg.input_value('#fFolder'))
        check('폴더 고르기 → 이름', pg.input_value('#fFolderName') == '우리 둘 사진')
        pg.click('#modalForm .primary-btn'); pg.wait_for_timeout(1300)
        check('폴더 저장', pg.evaluate("() => App.state().settings.driveFolder.id") == 'FOLDER1234567890')
        check('폴더 이름 저장', pg.evaluate("() => App.state().settings.driveFolder.name") == '우리 둘 사진')
        check('폴더 저장 후 파일 목록 요청', drive.list_calls >= 1, drive.list_calls)
        check('Drive 목록 사진 2장', pg.locator('.photo-cell').count() == 2, pg.locator('.photo-cell').count())
        check('동영상 제외', pg.locator('.photo-cell .ph-who', has_text='동영상').count() == 0)
        check('사진 카운트 칩', '전체 2' in pg.locator('#photoChips').inner_text(), pg.locator('#photoChips').inner_text())
        for _ in range(30):
            if pg.locator('.photo-cell.has-img').count() >= 2:
                break
            pg.wait_for_timeout(150)
        check('그리드 썸네일 2장 표시', pg.locator('.photo-cell.has-img').count() == 2, pg.locator('.photo-cell.has-img').count())
        no_toast(pg); pg.screenshot(path=str(SHOTS / '09-photos-grid.png'), full_page=True)
        pg.locator('.photo-cell').first.click(); pg.wait_for_timeout(900)
        check('라이트박스 열림', visible(pg.locator('#lightbox')))
        check('라이트박스 파일명', pg.locator('#lbName').inner_text() in ('겨울바다.jpg', '숙소앞.jpg'))
        check('라이트박스 이미지 로드', pg.evaluate("() => { const i=document.getElementById('lbImg'); return i.complete && i.naturalWidth>0 && i.src.indexOf('blob:') === 0; }"))
        pg.screenshot(path=str(SHOTS / '10-lightbox.png'))
        try:
            with pg.expect_download(timeout=8000) as dl:
                pg.click('[data-act="lb-download"]')
            check('사진 다운로드', dl.value.suggested_filename.endswith('.jpg'), dl.value.suggested_filename)
        except Exception as e:
            check('사진 다운로드', False, str(e)[:100])
        pg.click('[data-act="lb-desc"]'); pg.wait_for_timeout(200)
        pg.fill('#fDesc', '숙소 앞 바다 · QA'); pg.click('#modalForm .primary-btn'); pg.wait_for_timeout(300)
        check('사진 설명 저장', any(ph['desc'] == '숙소 앞 바다 · QA' for ph in pg.evaluate("() => App.state().photos")))
        check('사진 설명 검색', pg.evaluate("() => CoupleCore.searchAll(App.state(), '바다', 'photo')[0].items.length") >= 1)
        pg.click('[data-act="lb-close"]'); pg.wait_for_timeout(200)
        up_before = pg.evaluate("() => App.state().photos.length")
        pg.set_input_files('#photoFile', files=[
            {'name': '새사진1.jpg', 'mimeType': 'image/jpeg', 'buffer': JPEG},
            {'name': '새사진2.jpg', 'mimeType': 'image/jpeg', 'buffer': JPEG}
        ])
        pg.wait_for_timeout(3600)
        photos_after = pg.evaluate("() => App.state().photos")
        ids = [ph['fileId'] for ph in photos_after]
        check('멀티 업로드 2장', len(photos_after) == up_before + 2, len(photos_after))
        check('업로드 파일 ID', 'NEWFILE0001' in ids and 'NEWFILE0002' in ids, ids)
        check('업로드 사진 이름', any(ph['name'].startswith('새사진') for ph in photos_after))
        check('업로드 후 fileId 중복 없음', len(ids) == len(set(ids)), ids)
        n_before = pg.evaluate("() => App.state().photos.length")
        pg.locator('.photo-cell').first.click(); pg.wait_for_timeout(300)
        pg.click('[data-act="lb-delete"]'); pg.wait_for_timeout(250)
        pg.click('#modalForm .primary-btn'); pg.wait_for_timeout(900)
        check('사진 삭제(휴지통)', pg.evaluate("() => App.state().photos.length") == n_before - 1, pg.evaluate("() => App.state().photos.length"))
        check('삭제 tombstone', pg.evaluate("() => Object.keys(App.state().tombstones).length") >= 1)

        # ------------------------------------------------ v1.0.1 오류 해시 복귀 · 팝업 차단 폴백
        section('v1.0.1 · 오류 해시 · 팝업 차단 폴백')
        pg.evaluate("() => { try { localStorage.clear(); sessionStorage.clear(); } catch (e) {} }")
        pg.goto(BASE + '?err=1#error=access_denied', wait_until='networkidle')
        pg.wait_for_timeout(600)
        check('오류 해시 정리', pg.evaluate("() => location.hash") == '', pg.evaluate("() => location.hash"))
        check('오류 해시 토큰 없음', not pg.evaluate("() => Drive.status().connected"))
        check('오류 안내 토스트', any('취소' in x for x in pg.evaluate("() => window.__toasts || []")), pg.evaluate("() => window.__toasts || []"))
        check('오류 해시 사진 탭 강제 이동 없음', pg.evaluate("() => App.ui.tab") != 'photos')

        # v1.1.5 · PC도 팝업 없이 현재 탭 리디렉션 → 복귀
        section('v1.1.5 · PC OAuth 현재 탭 이동 · 팝업 안전장치')
        vp(pg, 1024, 900)
        pg.evaluate("() => { try { localStorage.clear(); sessionStorage.clear(); } catch (e) {} }")
        pg.reload(wait_until='networkidle'); pg.wait_for_timeout(500)
        check('PC 환경 감지(팝업 여부와 무관)', pg.evaluate("() => Drive.isMobileClient()") is False)
        pg.evaluate("() => { window.__popups = 0; sessionStorage.setItem('__openCalls', '0'); window.open = function(){ window.__popups += 1; sessionStorage.setItem('__openCalls', String((+sessionStorage.getItem('__openCalls') || 0) + 1)); return null; }; }")
        pg.click('.pc-tabs [data-tab="photos"]'); pg.wait_for_timeout(300)
        oauth_hits.clear()
        pg.evaluate("() => document.getElementById('photoConnectBtn').click()")
        for _ in range(40):
            if oauth_hits:
                break
            pg.wait_for_timeout(150)
        pc_ok = False
        for _ in range(60):
            try:
                if pg.evaluate("() => location.hash === '' && !!window.Drive && Drive.status().connected"):
                    pc_ok = True
                    break
            except Exception:
                pass
            pg.wait_for_timeout(150)
        check('PC 연결 → 현재 탭 이동', len(oauth_hits) == 1, len(oauth_hits))
        check('PC 연결 → 팝업 0회', pg.evaluate("() => +sessionStorage.getItem('__openCalls') || 0") == 0, pg.evaluate("() => sessionStorage.getItem('__openCalls')"))
        check('PC 복귀 → 토큰 저장', pc_ok)
        check('PC 복귀 → 📸 사진 탭', pg.evaluate("() => App.ui.tab") == 'photos', pg.evaluate("() => App.ui.tab"))
        check('PC 복귀 → 해시 정리', pg.evaluate("() => location.hash") == '')
        pg.screenshot(path=str(SHOTS / '33-v115-pc-oauth.png'))
        check('사진 콘솔 오류 없음', len(app_errors()) == 0, app_errors()[:3])

        # 팝업 창 안에서 이 앱이 열려 버리는 경우의 안전장치 — 부팅하지 않고 opener 로 넘기고 닫는다
        pg2 = ctx.new_page()
        pg2.set_default_timeout(12000)
        pg2.add_init_script("""(() => {
          window.__relayed = []; window.__closedByApp = false;
          try {
            Object.defineProperty(window, 'opener', { configurable: true,
              value: { postMessage: (m) => window.__relayed.push(m) } });
          } catch (e) {}
          window.close = () => { window.__closedByApp = true; };
        })();""")
        pg2.goto(BASE + '#access_token=POPUP_TOKEN&expires_in=3600&token_type=Bearer', wait_until='networkidle')
        pg2.wait_for_timeout(700)
        relayed = pg2.evaluate("() => window.__relayed")
        check('팝업 안전장치 · opener 에 결과 전달', bool(relayed) and relayed[0].get('type') == 'couple-google-auth'
              and 'POPUP_TOKEN' in relayed[0].get('hash', ''), relayed)
        check('팝업 안전장치 · 팝업 안에서 앱을 부팅하지 않음', pg2.evaluate("() => App.state() === null"),
              pg2.evaluate("() => !!document.getElementById('brandTitle') && document.getElementById('brandTitle').textContent"))
        check('팝업 안전장치 · 창 닫기 시도', pg2.evaluate("() => window.__closedByApp === true"))
        check('팝업 안전장치 · 해시 정리', pg2.evaluate("() => location.hash") == '')
        pg2.screenshot(path=str(SHOTS / '34-v115-popup-guard.png'))
        pg2.close()

        # ------------------------------------------------ 4b) v1.1.5 사진 썸네일 · 중복
        section('v1.1.5 · Drive 사진 썸네일 표시 · fileId 중복 차단')
        vp(pg, 390, 844)
        orig_files = list(drive.files)
        drive.files = [dict(orig_files[0])]   # 실제 사용자처럼 Drive 에는 사진 1장
        drive.thumb_status = 200
        drive.thumb_calls = 0
        drive.legacy_thumb = 0
        drive.media_calls.clear()
        pg.evaluate("""() => {
          try { localStorage.clear(); sessionStorage.clear(); } catch (e) {}
          localStorage.setItem('jinhyun.couple.v1', JSON.stringify({
            meta: { createdAt: '2026-12-01T00:00:00.000Z', updatedAt: '2026-12-01T00:00:00.000Z',
                    settingsUpdatedAt: '2026-12-01T00:00:00.000Z', seeded: true },
            settings: { personA: '진현', personB: '희연', driveFolder: { id: 'FOLDER1234567890', name: '우리 둘 사진' } },
            photos: [
              { id: 'ph_local', fileId: 'FILE_A1', name: '20261129_144016.jpg', mime: 'image/jpeg', by: 'a',
                createdAt: '2026-12-06T03:00:00.000Z', updatedAt: '2026-12-06T03:00:00.000Z' },
              { id: 'ph_list', fileId: 'FILE_A1', name: '20261129_144016.jpg', mime: 'image/jpeg', by: 'a',
                takenAt: '2026-12-06', desc: '바다', createdAt: '2026-12-06T02:00:00.000Z', updatedAt: '2026-12-06T02:00:00.000Z' }
            ]
          }));
          sessionStorage.setItem('couple.google.token.v1', JSON.stringify({ value: 'FAKE_TOKEN_123', exp: Date.now() + 3600000,
            scope: 'https://www.googleapis.com/auth/drive' }));
        }""")
        pg.reload(wait_until='networkidle'); pg.wait_for_timeout(600)
        check('v1.1.5 부팅 시 같은 fileId 두 줄 → 1장으로 접힘',
              pg.evaluate("() => App.state().photos.length") == 1, pg.evaluate("() => App.state().photos.map(p => p.id)"))
        check('v1.1.5 접힌 기록이 날짜·설명 유지',
              pg.evaluate("() => { const p = App.state().photos[0]; return p && p.takenAt === '2026-12-06' && p.desc === '바다'; }"))
        check('v1.1.5 접힌 결과를 저장소에도 반영',
              len(json.loads(pg.evaluate("() => localStorage.getItem('jinhyun.couple.v1')")).get('photos', [])) == 1)
        pg.click('.tabbar [data-tab="photos"]'); pg.wait_for_timeout(400)
        for _ in range(30):
            if pg.locator('.photo-cell.has-img').count() >= 1:
                break
            pg.wait_for_timeout(150)
        check('v1.1.5 Drive 목록 1장만 표시', pg.locator('.photo-cell').count() == 1, pg.locator('.photo-cell').count())
        check('v1.1.5 칩도 전체 1', '전체 1' in pg.locator('#photoChips').inner_text(), pg.locator('#photoChips').inner_text())
        check('v1.1.5 카드 썸네일 실제 이미지', pg.evaluate("() => { const i = document.querySelector('.photo-cell img'); return !!i && i.complete && i.naturalWidth > 0; }"))
        check('v1.1.5 썸네일 주소는 blob(Google 쿠키 불필요)',
              pg.evaluate("() => { const i = document.querySelector('.photo-cell img'); return !!i && i.src.indexOf('blob:') === 0; }"))
        check('v1.1.5 레거시 drive.google.com/thumbnail 요청 없음', drive.legacy_thumb == 0, drive.legacy_thumb)
        check('v1.1.5 서명 썸네일(thumbnailLink) 사용', drive.thumb_calls >= 1, drive.thumb_calls)
        check('v1.1.5 날짜 배지(12.06) 표시', pg.locator('.ph-date').count() == 1 and '12.06' in pg.locator('.ph-date').inner_text(),
              pg.locator('.ph-date').all_inner_texts())
        no_toast(pg); pg.screenshot(path=str(SHOTS / '30-v115-photos.png'), full_page=True)
        pg.locator('.photo-cell').first.click(); pg.wait_for_timeout(900)
        check('v1.1.5 라이트박스 원본 blob 표시',
              pg.evaluate("() => { const i = document.getElementById('lbImg'); return i.complete && i.naturalWidth > 0 && i.src.indexOf('blob:') === 0; }"))
        check('v1.1.5 라이트박스 원본 요청에 Bearer', any('Bearer FAKE_TOKEN_123' in a for a in drive.media_calls), drive.media_calls[:2])
        check('v1.1.5 라이트박스 재시도 안내 숨김', pg.evaluate("() => document.getElementById('lbRetry').hidden") is True)
        pg.screenshot(path=str(SHOTS / '31-v115-lightbox.png'))
        pg.click('[data-act="lb-close"]'); pg.wait_for_timeout(200)

        # 서명 썸네일 링크가 403(만료·차단) 이어도 Bearer 원본으로 보여야 한다
        clear_console()
        drive.thumb_status = 403
        drive.thumb_calls = 0
        drive.legacy_thumb = 0
        drive.media_calls.clear()
        pg.reload(wait_until='networkidle'); pg.wait_for_timeout(400)
        pg.click('.tabbar [data-tab="photos"]')
        for _ in range(40):
            if pg.locator('.photo-cell.has-img').count() >= 1:
                break
            pg.wait_for_timeout(150)
        check('v1.1.5 썸네일 403 → Bearer 폴백으로 표시', pg.locator('.photo-cell.has-img').count() == 1, pg.locator('.photo-cell.has-img').count())
        check('v1.1.5 폴백 요청 모두 Authorization Bearer', bool(drive.media_calls) and all('Bearer' in a for a in drive.media_calls), drive.media_calls[:2])
        check('v1.1.5 폴백에서도 레거시 썸네일 요청 없음', drive.legacy_thumb == 0, drive.legacy_thumb)
        pg.screenshot(path=str(SHOTS / '32-v115-fallback.png'), full_page=True)
        drive.thumb_status = 200

        # 병합·중복 제거 단위 확인
        dupe = pg.evaluate("""() => {
          const C = CoupleCore;
          const a = { settings: {}, people: App.state().people, photos: [
            { id: 'd1', fileId: 'DUPFILE', name: 'n.jpg', by: 'a' } ] };
          const b = { settings: {}, people: App.state().people, photos: [
            { id: 'd2', fileId: 'DUPFILE', name: 'n.jpg', by: 'a', takenAt: '2026-12-06', desc: '바다' } ] };
          const merged = C.mergeState(a, b).photos;
          const ded = C.dedupePhotos([
            { id: 'x1', fileId: 'K1', name: 'a.jpg', by: 'a' },
            { id: 'x2', fileId: 'K1', name: 'a.jpg', by: 'b', takenAt: '2026-12-06', desc: '설명' },
            { id: 'x3', fileId: 'K1', name: 'a.jpg', by: 'k1' },
            { id: 'x4', fileId: 'K2', name: 'b.jpg', by: 'a' }
          ]);
          return { merged: merged.length, mergedId: merged[0] && merged[0].id, mergedTaken: merged[0] && merged[0].takenAt,
                   mergedDesc: merged[0] && merged[0].desc, ded: ded.length, dedTaken: ded[0].takenAt, dedBy: ded[0].by };
        }""")
        check('v1.1.5 mergeState 같은 fileId → 1장', dupe['merged'] == 1, dupe)
        check('v1.1.5 병합이 알찬 기록(날짜·설명)을 남김', dupe['mergedTaken'] == '2026-12-06' and dupe['mergedDesc'] == '바다', dupe)
        check('v1.1.5 dedupePhotos 3+1 → 2장', dupe['ded'] == 2, dupe)
        check('v1.1.5 dedupe 가 담당을 합침', 'k1' in str(dupe['dedBy']) and 'b' in str(dupe['dedBy']), dupe['dedBy'])
        setp = pg.evaluate("""() => {
          App.test.setPhotos([
            { fileId: 'SETDUP', name: 'a.jpg', by: 'a' },
            { fileId: 'SETDUP', name: 'a.jpg', by: 'a', takenAt: '2026-12-06' }
          ]);
          return App.state().photos.length;
        }""")
        check('v1.1.5 setPhotos 중복 2 → 1장', setp == 1, setp)
        pg.evaluate("() => App.test.setPhotos([])")   # 방금 만든 로컬 기록은 비우고 Drive 목록만 본다
        pg.wait_for_timeout(200)

        # Drive 목록이 같은 파일을 두 번 돌려줘도 한 장
        drive.files = [dict(orig_files[0]), dict(orig_files[0])]
        pg.evaluate("() => App.test.loadPhotos(false)")
        pg.wait_for_timeout(900)
        check('v1.1.5 Drive 목록 중복 응답도 1장', pg.locator('.photo-cell').count() == 1, pg.locator('.photo-cell').count())
        check('v1.1.5 목록 재조회 후에도 state 중복 없음',
              pg.evaluate("() => { const ids = App.state().photos.map(p => p.fileId); return ids.length === new Set(ids).size; }"))
        drive.files = orig_files
        drive.thumb_status = 200
        check('v1.1.5 사진 콘솔 오류 없음', len([e for e in console_errors if e[0] == 'pageerror']) == 0,
              [e for e in console_errors if e[0] == 'pageerror'][:3])

        # ------------------------------------------------ 5) Supabase (v1.1.0 · Auth)
        section('v1.1.0 · Supabase 내장 · 이메일 Auth 동기화')
        reset(pg)
        vp(pg, 390, 844)
        clear_console()
        ctx.route('https://ltksbnrgvqwjfqdrcmjf.supabase.co/**', supa.handle)

        def ev(eid, title, date='2026-12-25', ts='2026-12-06T01:00:00.000Z'):
            return {'id': eid, 'date': date, 'end': '', 'time': '19:00', 'title': title,
                    'cat': 'date', 'who': 'b', 'memo': '', 'createdAt': ts, 'updatedAt': ts}

        pg.click('#settingsBtn'); pg.wait_for_timeout(350)
        check('설정 시트 열림', visible(pg.locator('#settingsSheet')))
        check('내장 URL', pg.evaluate("() => Sync.URL") == 'https://ltksbnrgvqwjfqdrcmjf.supabase.co', pg.evaluate("() => Sync.URL"))
        check('내장 KEY', pg.evaluate("() => Sync.KEY") == 'sb_publishable_CvFOMw5IfEZlugx9m92rAA__AdEF3WC')
        check('내장 TABLE', pg.evaluate("() => Sync.TABLE") == 'couple_state')
        check('Supabase URL 입력란 제거', pg.locator('#setSbUrl').count() == 0)
        check('anon 키 입력란 제거', pg.locator('#setSbKey').count() == 0)
        check('초대 코드 입력란 제거', pg.locator('#setSbCode').count() == 0)
        check('새 방 만들기 제거', pg.locator('[data-act="sync-create"]').count() == 0)
        check('초대 링크 복사 제거', pg.locator('[data-act="sync-copy-invite"]').count() == 0)
        check('연결 해제 버튼 제거', pg.locator('[data-act="sync-disconnect"]').count() == 0)
        check('이메일 입력칸', visible(pg.locator('#syncEmail')))
        check('비밀번호 입력칸(type=password)', pg.locator('#syncPassword').get_attribute('type') == 'password')
        check('로그인 버튼', pg.locator('#syncLoginForm button[type="submit"]').count() == 1)
        check('회원가입 버튼', pg.locator('[data-act="sync-signup"]').count() == 1)
        check('로그인 전 상태 off', pg.evaluate("() => Sync.info().state") == 'off')
        check('로그인 전 configured false', pg.evaluate("() => Sync.info().configured") is False)
        no_toast(pg)
        pg.evaluate("() => { const c = [...document.querySelectorAll('.sheet-card')].find(x => x.textContent.indexOf('둘의 실시간 동기화') >= 0); if (c) c.scrollIntoView({block:'center'}); }")
        pg.wait_for_timeout(250)
        pg.screenshot(path=str(SHOTS / '16-sync-login.png'))

        pg.fill('#syncEmail', 'couple@test.dev')
        pg.fill('#syncPassword', 'secret123')
        pg.click('[data-act="sync-signup"]')
        for _ in range(70):
            if supa.row:
                break
            pg.wait_for_timeout(250)
        check('회원가입 요청', ('POST', '/auth/v1/signup') in supa.log)
        check('가입 즉시 로그인 세션', pg.evaluate("() => Sync.isLoggedIn()") is True)
        check('세션 이메일', pg.evaluate("() => Sync.session().email") == 'couple@test.dev')
        check('user_id 부여', bool(pg.evaluate("() => (Sync.session() || {}).user_id")))
        check('서버 행 생성', supa.row is not None)
        check('행 키 = user_id (방/코드 없음)', bool(supa.row) and supa.row['user_id'] == pg.evaluate("() => Sync.session().user_id"))
        check('첫 업로드 = couple_state POST', any(m == 'POST' and p == '/rest/v1/couple_state' for m, p in supa.log))
        check('첫 업로드에 예시 일정 포함', bool(supa.row) and len(supa.row['data'].get('events', [])) >= 6,
              len(supa.row['data'].get('events', [])) if supa.row else None)
        for _ in range(40):
            if pg.evaluate("() => !!Sync.info().lastSync"):
                break
            pg.wait_for_timeout(200)
        check('동기화 상태 live', pg.evaluate("() => Sync.info().state") == 'live')
        check('설정에 계정 이메일', 'couple@test.dev' in pg.locator('#settingsBody').inner_text())
        check('지금 동기화 버튼 표시', pg.locator('[data-act="sync-now"]').count() == 1)
        check('로그아웃 버튼 표시', pg.locator('[data-act="sync-logout"]').count() == 1)
        check('로그인 후 비밀번호 칸 숨김', pg.locator('#syncPassword').count() == 0)
        check('동기화 배지 표시', pg.locator('#syncPill').count() == 1 and
              ('동기화' in pg.locator('#syncPill').inner_text() or '실시간' in pg.locator('#syncPill').inner_text()),
              pg.locator('#syncPill').inner_text() if pg.locator('#syncPill').count() else 'none')
        check('마지막 동기화 시각 표시', pg.locator('#syncLast').count() == 1 and '아직' not in pg.locator('#syncLast').inner_text(),
              pg.locator('#syncLast').inner_text() if pg.locator('#syncLast').count() else 'none')
        no_toast(pg); pg.screenshot(path=str(SHOTS / '15-sync-signed-in.png'))

        for _ in range(30):
            if pg.evaluate("() => !!window.__wsSent.find(m => m.event === 'phx_join')"):
                break
            pg.wait_for_timeout(200)
        check('Realtime join', pg.evaluate("() => !!window.__wsSent.find(m => m.event === 'phx_join')"))
        check('Realtime 토픽 = user_id', pg.evaluate(
            "() => { const j = window.__wsSent.find(m => m.event === 'phx_join'); return !!j && j.topic.indexOf(Sync.session().user_id) >= 0; }"))
        check('Realtime 필터 user_id', pg.evaluate(
            "() => { const j = window.__wsSent.find(m => m.event === 'phx_join'); return !!j && JSON.stringify(j.payload).indexOf('user_id=eq.') >= 0; }"))
        check('Realtime 연결에 access_token', pg.evaluate(
            "() => ((window.__lastWS && window.__lastWS.url) || '').indexOf('access_token=') >= 0"))
        for _ in range(30):
            if pg.evaluate("() => Sync.info().realtime") == 'live':
                break
            pg.wait_for_timeout(200)
        check('실시간 연결 live', pg.evaluate("() => Sync.info().realtime") == 'live')

        pg.evaluate("() => App.test.addEvent({date:'2026-12-24', title:'동기화 테스트 일정', cat:'date', who:'a'})")
        pushed = False
        for _ in range(60):
            if supa.row and any(e.get('title') == '동기화 테스트 일정' for e in supa.row['data'].get('events', [])):
                pushed = True
                break
            pg.wait_for_timeout(250)
        check('로컬 편집 자동 업로드', pushed)
        check('업로드 후 updated_at 갱신', bool(supa.row and supa.row.get('updated_at')))

        uid = pg.evaluate("() => Sync.session().user_id")
        remote = json.loads(json.dumps(supa.row['data']))
        remote['events'].append(ev('ev-remote-1', '상대가 추가한 일정'))
        remote['meta']['updatedAt'] = '2026-12-06T01:00:00.000Z'
        supa.row = {'user_id': uid, 'data': remote, 'updated_at': '2026-12-06T01:00:01+00:00'}
        supa.rows_by_user[uid] = supa.row
        pg.evaluate("() => App.sync.pull()"); pg.wait_for_timeout(900)
        check('원격 변경 pull 반영', any(e['title'] == '상대가 추가한 일정' for e in pg.evaluate("() => App.state().events")))
        check('pull 은 user_id 로 조회', any(m == 'GET' and p == '/rest/v1/couple_state' for m, p in supa.log))

        live = json.loads(json.dumps(supa.row['data']))
        live['events'].append(ev('ev-rt-1', '실시간으로 온 일정', '2026-12-26', '2026-12-06T02:00:00.000Z'))
        live['meta']['updatedAt'] = '2026-12-06T02:00:00.000Z'
        pg.evaluate(
            "(data) => { window.__lastWS.emit({event:'postgres_changes', payload:{data:{schema:'public', table:'couple_state', record:{user_id: Sync.session().user_id, data:data, updated_at:'2026-12-06T02:00:00+00:00'}}}}); }",
            live)
        pg.wait_for_timeout(700)
        check('Realtime 수신 반영', any(e['title'] == '실시간으로 온 일정' for e in pg.evaluate("() => App.state().events")))

        merge = pg.evaluate("""() => {
          const C = CoupleCore;
          const a = C.normalizeData({ events: [
            {id:'e1', date:'2026-12-01', title:'로컬', createdAt:'2026-12-01T00:00:00Z', updatedAt:'2026-12-05T00:00:00Z'},
            {id:'e2', date:'2026-12-02', title:'로컬만', createdAt:'2026-12-01T00:00:00Z', updatedAt:'2026-12-05T00:00:00Z'}],
            tombstones:{'e3':'2026-12-05T00:00:00Z'} });
          const b = C.normalizeData({ events: [
            {id:'e1', date:'2026-12-01', title:'원격이 더 최신', createdAt:'2026-12-01T00:00:00Z', updatedAt:'2026-12-06T00:00:00Z'},
            {id:'e3', date:'2026-12-03', title:'지워진 것', createdAt:'2026-12-01T00:00:00Z', updatedAt:'2026-12-04T00:00:00Z'},
            {id:'e4', date:'2026-12-04', title:'원격만', createdAt:'2026-12-01T00:00:00Z', updatedAt:'2026-12-05T00:00:00Z'}] });
          return C.mergeState(a, b).events.map(e => e.title).sort();
        }""")
        check('병합 · 최신 우선', '원격이 더 최신' in merge and '로컬' not in merge, merge)
        check('병합 · 합집합', '로컬만' in merge and '원격만' in merge, merge)
        check('병합 · 삭제 반영', '지워진 것' not in merge, merge)

        # 기기별 설정(테마·나는 누구)은 원격이 덮지 않고, driveFolder 는 동기화된다
        pg.select_option('#setTheme', 'dark'); pg.wait_for_timeout(200)
        pg.select_option('#setMe', 'b'); pg.wait_for_timeout(200)
        check('기기 테마 dark', pg.evaluate("() => App.state().settings.theme") == 'dark')
        check('기기 나=b', pg.evaluate("() => App.state().settings.me") == 'b')
        remote2 = json.loads(json.dumps(supa.row['data']))
        remote2['settings']['theme'] = 'light'
        remote2['settings']['me'] = 'a'
        remote2['settings']['driveFolder'] = {'id': 'FOLDER_QA_0001', 'name': '둘 사진함',
                                              'url': 'https://drive.google.com/drive/folders/FOLDER_QA_0001'}
        remote2['meta']['settingsUpdatedAt'] = '2026-12-06T03:00:00.000Z'
        remote2['meta']['updatedAt'] = '2026-12-06T03:00:00.000Z'
        remote2['events'].append(ev('ev-dev-1', '기기 설정 테스트', '2026-12-27', '2026-12-06T03:00:00.000Z'))
        supa.row['data'] = remote2
        pg.evaluate("() => App.sync.pull()"); pg.wait_for_timeout(900)
        check('원격 병합 · 새 일정 반영', any(e['title'] == '기기 설정 테스트' for e in pg.evaluate("() => App.state().events")))
        check('원격 병합 · 테마는 이 기기 값 유지', pg.evaluate("() => App.state().settings.theme") == 'dark')
        check('원격 병합 · 나는 이 기기 값 유지', pg.evaluate("() => App.state().settings.me") == 'b')
        check('driveFolder ID 는 동기화', pg.evaluate("() => App.state().settings.driveFolder.id") == 'FOLDER_QA_0001')

        # 로그아웃 — 세션만 지우고 기기 기록은 남긴다
        pg.click('[data-act="sync-logout"]'); pg.wait_for_timeout(500)
        check('로그아웃', pg.evaluate("() => Sync.isLoggedIn()") is False)
        check('로그아웃 후 로그인 폼', visible(pg.locator('#syncEmail')))
        check('로그아웃 후 동기화 off', pg.evaluate("() => Sync.info().state") == 'off')
        check('로그아웃 후 기기 기록 유지', pg.evaluate("() => App.state().events.length") > 0)
        check('로그아웃 요청', ('POST', '/auth/v1/logout') in supa.log)

        # 예시 데이터만 있는 새 기기 → 서버의 실제 기록을 그대로 따른다
        clean = json.loads(json.dumps(supa.row['data']))
        for k in ['ddays', 'events', 'todos', 'wishes', 'reviews', 'notes', 'photos']:
            clean[k] = [it for it in clean.get(k, []) if 'sample' not in str(it.get('id', ''))]
        clean['meta']['sample'] = False
        clean['meta']['seeded'] = False
        clean['meta']['updatedAt'] = '2026-12-06T04:00:00.000Z'
        clean['events'].append(ev('ev-real-1', '우리의 진짜 첫 기록', '2026-12-28', '2026-12-06T04:00:00.000Z'))
        supa.row['data'] = clean
        pg.evaluate("() => { try { localStorage.clear(); sessionStorage.clear(); } catch(e){} }")
        pg.reload(wait_until='networkidle'); pg.wait_for_timeout(700)
        check('새 기기 = 예시 데이터', pg.evaluate("() => App.state().meta.sample") is True)
        check('새 기기 = 로그인 전', pg.evaluate("() => Sync.isLoggedIn()") is False)
        pg.click('#settingsBtn'); pg.wait_for_timeout(300)
        pg.fill('#syncEmail', 'couple@test.dev')
        pg.fill('#syncPassword', 'secret123')
        pg.click('#syncLoginForm button[type="submit"]')
        replaced = False
        for _ in range(70):
            ids = pg.evaluate("() => App.state().events.map(e => e.id)")
            if 'ev-real-1' in ids:
                replaced = True
                break
            pg.wait_for_timeout(250)
        check('예시뿐인 기기 → 서버 기록 우선', replaced, pg.evaluate("() => App.state().events.map(e => e.id)"))
        ids2 = pg.evaluate("() => App.state().events.map(e => e.id)")
        check('예시 일정이 서버 기록으로 교체', not any('sample' in str(x) for x in ids2), ids2)
        check('예시 D-day도 교체', not any('sample' in str(x) for x in pg.evaluate("() => App.state().ddays.map(e => e.id)")))
        check('서버 기록 로그인 유지', pg.evaluate("() => Sync.isLoggedIn()") is True)

        # 액세스 토큰 만료 → 앱을 다시 열면 refresh_token 으로 조용히 갱신
        ref_before = supa.token_log.count('refresh_token')
        old_at = pg.evaluate("() => (Sync.session() || {}).access_token")
        pg.evaluate("""() => { const k='jinhyun.couple.auth.v1'; const s=JSON.parse(localStorage.getItem(k)); s.expires_at = Date.now() - 5000; localStorage.setItem(k, JSON.stringify(s)); }""")
        pg.reload(wait_until='networkidle'); pg.wait_for_timeout(600)
        for _ in range(40):
            if supa.token_log.count('refresh_token') > ref_before:
                break
            pg.wait_for_timeout(200)
        check('만료 토큰 refresh_token 갱신', supa.token_log.count('refresh_token') > ref_before, supa.token_log)
        check('갱신 후 로그인 유지', pg.evaluate("() => Sync.isLoggedIn()") is True)
        check('새 액세스 토큰으로 교체', pg.evaluate("() => (Sync.session() || {}).access_token") != old_at)
        for _ in range(30):
            if pg.evaluate("() => Sync.info().state") in ('live', 'busy'):
                break
            pg.wait_for_timeout(200)
        check('갱신 후 동기화 재개', pg.evaluate("() => Sync.info().state") in ('live', 'busy'),
              pg.evaluate("() => Sync.info().state"))
        check('동기화 콘솔 오류 없음', len(app_errors()) == 0, app_errors()[:3])

        # ------------------------------------------------ 6) PWA
        section('PWA 정합성')
        if visible(pg.locator('#settingsSheet')):
            pg.click('[data-act="close-settings"]'); pg.wait_for_timeout(200)
        manifest = json.loads(pg.request.get(BASE + 'manifest.webmanifest').body())
        check('manifest name', manifest.get('name') == '우리 둘 · 커플 다이어리')
        check('manifest start_url', manifest.get('start_url') == './')
        check('manifest scope', manifest.get('scope') == './')
        check('manifest display', manifest.get('display') == 'standalone')
        check('manifest 아이콘 4개', len(manifest.get('icons', [])) >= 3)
        for icon in ('icon-192.png', 'icon-512.png', 'icon-maskable-512.png', 'icon.svg'):
            check('아이콘 응답 ' + icon, pg.request.get(BASE + 'icons/' + icon).status == 200)
        sw = pg.request.get(BASE + 'sw.js')
        check('sw.js 응답', sw.status == 200)
        check('sw.js 상대경로', "'./index.html'" in sw.text() and "'./icons/icon-192.png'" in sw.text())
        check('manifest 링크', pg.locator('link[rel="manifest"]').count() == 1)
        check('apple-touch-icon 링크', pg.locator('link[rel="apple-touch-icon"]').count() == 1)
        ok_sw = True
        try:
            pg.evaluate("() => navigator.serviceWorker.ready.then(r => !!r.active)")
            pg.wait_for_timeout(1200)
            n_reg = pg.evaluate("() => navigator.serviceWorker.getRegistrations().then(r => r.length)")
            check('서비스 워커 등록', n_reg >= 1, n_reg)
        except Exception as e:
            ok_sw = False
            check('서비스 워커 등록', False, str(e)[:100])
        if ok_sw:
            try:
                ctx.set_offline(True)
                pg.reload(wait_until='domcontentloaded', timeout=15000)
                pg.wait_for_timeout(900)
                check('오프라인에서도 앱 로드', pg.locator('#brandTitle').inner_text().strip() == '우리 둘')
            except Exception as e:
                check('오프라인에서도 앱 로드', False, str(e)[:100])
            finally:
                try: ctx.set_offline(False)
                except Exception: pass

        # ------------------------------------------------ 7) XSS
        section('XSS · 저장')
        pg.wait_for_timeout(500)
        pg.evaluate("""() => App.test.addEvent({date:'2026-12-29', title:'<img src=x onerror="window.__xss=1">', cat:'etc', who:'a'})""")
        pg.wait_for_timeout(300)
        check('XSS 실행 안 됨', not pg.evaluate("() => !!window.__xss"))
        xss_title = pg.evaluate("() => { const e = App.state().events.find(e => e.date === '2026-12-29'); return e ? e.title : '(none)'; }")
        check('XSS 원문 보존', '<img' in xss_title, xss_title)
        check('달력 원본 태그 미주입', '<img src=x' not in pg.evaluate("() => document.querySelector('#calGrid').innerHTML"))

        # ------------------------------------------------ 8) v0.1 데이터 이전
        section('v0.1 데이터 이전')
        pg.goto(BASE, wait_until='networkidle')
        pg.evaluate("""() => {
          localStorage.removeItem('jinhyun.couple.auth.v1');
          localStorage.setItem('jinhyun.couple.v1', JSON.stringify({
            version: 1, meta: { createdAt: '2026-01-01T00:00:00Z', updatedAt: '2026-01-01T00:00:00Z' },
            settings: { title: '옛 우리', personA: '진현', personB: '자기' },
            events: [{ id: 'old1', date: '2026-12-30', title: '옛 일정', cat: 'date', who: 'a' }],
            todos: [], wishes: [], reviews: [], notes: [], ddays: []
          }));
        }""")
        pg.reload(wait_until='networkidle'); pg.wait_for_timeout(600)
        check('v0.1 데이터 열림', pg.locator('#brandTitle').inner_text().strip() == '옛 우리')
        check('v0.1 일정 보존', any(e['id'] == 'old1' for e in pg.evaluate("() => App.state().events")))
        check('v0.1 → v2 자동 보충', pg.evaluate("() => App.state().version") == 2 and pg.evaluate("() => App.state().cats.length") >= 5)

        # ------------------------------------------------ 9) 옛 초대 링크 · 익명 흐름
        section('v1.1.0 · 옛 초대 링크 · 익명 흐름 제거')
        invite = base64.b64encode(urllib.parse.quote(json.dumps({
            'u': 'https://demo.supabase.co', 'k': 'invite-anon-key',
            'c': '11111111-2222-4333-8444-555555555555'
        })).encode()).decode()
        pg.evaluate("() => { try { localStorage.clear(); sessionStorage.clear(); } catch(e){} }")
        pg.goto(BASE + '#join=' + invite, wait_until='domcontentloaded')
        pg.reload(wait_until='networkidle')
        pg.wait_for_timeout(700)
        check('초대 링크로 설정이 열리지 않음', not visible(pg.locator('#settingsSheet')))
        check('설정에 supabase 항목 없음', pg.evaluate("() => !('supabase' in App.state().settings)"))
        check('초대 링크로 로그인되지 않음', pg.evaluate("() => Sync.isLoggedIn()") is False)
        check('초대 해시를 OAuth로 오인하지 않음', not pg.evaluate("() => Drive.status().connected"))

        # ------------------------------------------------ 10) v1.1.0 SQL · 내장 상수
        section('v1.1.0 · SQL 스키마 · 내장 상수')
        sql = (ROOT / 'couple-supabase.sql').read_text(encoding='utf-8')
        html = (ROOT / 'index.html').read_text(encoding='utf-8')
        check('SQL · user_id 기본키(auth.users)', 'user_id    uuid primary key references auth.users(id) on delete cascade' in sql)
        check('SQL · data jsonb 기본값', "data       jsonb       not null default '{}'::jsonb" in sql)
        check('SQL · updated_at', 'updated_at timestamptz not null default now()' in sql)
        check('SQL · RLS 활성', 'alter table public.couple_state enable row level security' in sql)
        check('SQL · 본인 행 정책', 'using (auth.uid() = user_id)' in sql and 'with check (auth.uid() = user_id)' in sql)
        check('SQL · 갱신 트리거', 'create trigger trg_couple_state_touch' in sql)
        check('SQL · Realtime 등록', 'alter publication supabase_realtime add table public.couple_state' in sql)
        check('SQL · 옛 테이블 제거', 'drop table if exists public.couple_rooms' in sql and 'drop table if exists public.couple_data' in sql)
        check('SQL · 옛 couple_state 보존(legacy)', "'couple_state_legacy'" in sql and 'rename to %I' in sql)
        check('SQL · 옛 기록 가져오기 안내', 'on conflict (user_id) do update set data = excluded.data' in sql)
        check('index · 새 서버 URL', 'https://ltksbnrgvqwjfqdrcmjf.supabase.co' in html)
        check('index · 확정 KEY', 'sb_publishable_CvFOMw5IfEZlugx9m92rAA__AdEF3WC' in html)
        check('index · 옛 서버 URL 없음', 'zzrgjdzybrjemkorrlmj' not in html)
        check('index · 옛 익명 테이블 없음', 'couple_rooms' not in html and 'couple_data' not in html)
        check('index · 초대 해시 처리 없음', '#join=' not in html and 'parseJoinHash' not in html)
        check('index · Supabase 입력 UI 없음', 'setSbUrl' not in html and 'setSbKey' not in html and 'setSbCode' not in html)
        check('sw.js 캐시 v1.1.8', 'couple-diary-v1.1.8' in (ROOT / 'sw.js').read_text(encoding='utf-8'))

        # ------------------------------------------------ 11) v1.1.1 리뷰 종류 · 사람 커스텀
        section('v1.1.1 · 리뷰 종류 커스텀')
        reset(pg)
        vp(pg, 390, 844)
        clear_console()
        check('기본 리뷰 종류 5개', pg.evaluate("() => App.state().placeCats.map(c => c.key).join(',')") == 'stay,food,cafe,outing,etc',
              pg.evaluate("() => App.state().placeCats.map(c => c.key)"))
        check('기본 사람 4명', pg.evaluate("() => App.state().people.map(p => p.key).join(',')") == 'a,b,together,kids',
              pg.evaluate("() => App.state().people.map(p => p.key)"))
        pg.click('.tabbar [data-tab="review"]'); pg.wait_for_timeout(300)
        check('리뷰 칩 = 전체+5+관리', pg.locator('#reviewChips .chip').count() == 7, pg.locator('#reviewChips .chip').count())
        check('리뷰 종류 관리 칩', pg.locator('#reviewChips [data-act="manage-place"]').count() == 1)
        check('리뷰 칩 숫자 유지', '숙소 2' in pg.locator('#reviewChips').inner_text(), pg.locator('#reviewChips').inner_text())
        check('리뷰 카드 종류 배지', '숙소' in pg.locator('#reviewList').inner_text())

        pg.click('[data-act="manage-place"]'); pg.wait_for_timeout(450)
        check('관리 칩 → 설정 열림', visible(pg.locator('#settingsSheet')))
        check('설정 정보 버전 v1.1.8', '우리 둘 v1.1.8' in pg.locator('#settingsBody').inner_text())
        check('리뷰 종류 카드 보임', visible(pg.locator('#placeCatsCard')))
        check('리뷰 종류 줄 5개', pg.locator('#placeCatsCard .cat-row').count() == 5, pg.locator('#placeCatsCard .cat-row').count())
        check('순서 버튼', pg.locator('#placeCatsCard [data-act="pc-up"]').count() == 5 and pg.locator('#placeCatsCard [data-act="pc-down"]').count() == 5)
        pg.click('[data-act="pc-add"]'); pg.wait_for_timeout(250)
        check('종류 추가 모달', pg.locator('#modalTitle').inner_text() == '리뷰 종류 추가', pg.locator('#modalTitle').inner_text())
        pg.fill('#fLabel', '전시·공연'); pg.fill('#fEmoji', '🎨')
        pg.locator('#modalBody .picker.colors button').nth(3).click(); pg.wait_for_timeout(150)
        pg.click('#modalForm .primary-btn'); pg.wait_for_timeout(400)
        check('종류 추가 저장', '전시·공연' in pg.evaluate("() => App.state().placeCats.map(c => c.label)"))
        check('종류 추가 이모지', '🎨' in pg.evaluate("() => App.state().placeCats.map(c => c.emoji)"))
        check('리뷰 종류 줄 6개', pg.locator('#placeCatsCard .cat-row').count() == 6, pg.locator('#placeCatsCard .cat-row').count())
        pc_key = pg.evaluate("() => App.state().placeCats.find(c => c.label === '전시·공연').key")
        pg.click('[data-act="close-settings"]'); pg.wait_for_timeout(250)
        check('새 종류 칩', '전시·공연' in pg.locator('#reviewChips').inner_text(), pg.locator('#reviewChips').inner_text())
        check('리뷰 칩 8개', pg.locator('#reviewChips .chip').count() == 8, pg.locator('#reviewChips .chip').count())
        pg.click('[data-act="add-review"]'); pg.wait_for_timeout(250)
        check('리뷰 모달 종류 선택지', '전시·공연' in pg.locator('#modalBody').inner_text())
        pg.locator('#modalBody .picker [data-val="%s"]' % pc_key).click(); pg.wait_for_timeout(150)
        check('리뷰 모달 새 종류 선택', pg.evaluate("() => document.getElementById('fCat').value") == pc_key)
        pg.fill('#fTitle', '국립현대미술관'); pg.click('#modalForm .primary-btn'); pg.wait_for_timeout(350)
        check('새 종류로 리뷰 저장', any(r['cat'] == pc_key for r in pg.evaluate("() => App.state().reviews")))
        check('리뷰 카드 새 종류 이름', '전시·공연' in pg.locator('#reviewList').inner_text())
        check('칩에 리뷰 수 표시', '전시·공연 1' in pg.locator('#reviewChips').inner_text(), pg.locator('#reviewChips').inner_text())
        pg.click('.tabbar [data-tab="todo"]'); pg.wait_for_timeout(250)
        pg.click('.seg [data-seg="wish"]'); pg.wait_for_timeout(250)
        check('위시 카드 새 종류 이름', '카페' in pg.locator('#wishList').inner_text())
        pg.click('[data-act="add-wish"]'); pg.wait_for_timeout(250)
        check('위시 모달 종류 선택지', '전시·공연' in pg.locator('#modalBody').inner_text())
        pg.click('[data-act="close-modal"]'); pg.wait_for_timeout(150)
        pg.click('.tabbar [data-tab="review"]'); pg.wait_for_timeout(200)

        # 이름/아이콘/색 수정
        pg.click('[data-act="manage-place"]'); pg.wait_for_timeout(350)
        pg.click('#placeCatsCard [data-act="pc-edit"][data-id="%s"]' % pc_key); pg.wait_for_timeout(250)
        check('종류 수정 모달', pg.locator('#modalTitle').inner_text() == '리뷰 종류 수정')
        pg.fill('#fLabel', '미술관'); pg.fill('#fEmoji', '🖼️'); pg.click('#modalForm .primary-btn'); pg.wait_for_timeout(350)
        check('종류 이름 수정', '미술관' in pg.evaluate("() => App.state().placeCats.map(c => c.label)"))
        check('종류 이모지 수정', pg.evaluate("() => App.state().placeCats.find(c => c.key === '%s').emoji" % pc_key) == '🖼️')
        check('수정한 이름이 행에', '미술관' in pg.locator('#placeCatsCard').inner_text())
        check('수정한 이름이 카드에', '미술관' in pg.evaluate("() => document.getElementById('reviewList').innerText"))

        # 순서 변경
        order0 = pg.evaluate("() => App.state().placeCats.map(c => c.key)")
        pg.click('#placeCatsCard [data-act="pc-up"][data-id="%s"]' % pc_key); pg.wait_for_timeout(300)
        order1 = pg.evaluate("() => App.state().placeCats.map(c => c.key)")
        check('종류 위로 이동', order1.index(pc_key) == order0.index(pc_key) - 1, (order0, order1))
        pg.click('#placeCatsCard [data-act="pc-down"][data-id="%s"]' % pc_key); pg.wait_for_timeout(300)
        check('종류 아래로 이동', pg.evaluate("() => App.state().placeCats.map(c => c.key)") == order0)
        check('종류 순서 저장(localStorage)',
              pg.evaluate("() => JSON.parse(localStorage.getItem('jinhyun.couple.v1')).placeCats.map(c => c.key)") == order0)
        no_toast(pg); pg.screenshot(path=str(SHOTS / '19-settings-lists.png'))

        # 삭제 → 기타로 이동
        pg.click('#placeCatsCard [data-act="pc-del"][data-id="%s"]' % pc_key); pg.wait_for_timeout(300)
        check('종류 삭제 확인 모달', pg.locator('#modalTitle').inner_text() == '리뷰 종류 삭제')
        check('삭제 안내 문구', '기타로 옮겨집니다' in pg.locator('#modalBody').inner_text(), pg.locator('#modalBody').inner_text())
        pg.click('#modalForm .primary-btn'); pg.wait_for_timeout(400)
        check('종류 삭제', pc_key not in pg.evaluate("() => App.state().placeCats.map(c => c.key)"))
        check('삭제 종류 리뷰 → 기타', any(r['title'] == '국립현대미술관' and r['cat'] == 'etc' for r in pg.evaluate("() => App.state().reviews")))
        check('기본 종류는 그대로', pg.evaluate("() => App.state().placeCats.length") == 5)
        pg.click('#placeCatsCard [data-act="pc-del"][data-id="etc"]'); pg.wait_for_timeout(300)
        check('기타 종류 삭제 불가', not visible(pg.locator('#modal')) and
              '기타' in pg.evaluate("() => App.state().placeCats.map(c => c.label)"), pg.locator('#modalTitle').inner_text() if visible(pg.locator('#modal')) else '')
        pg.click('[data-act="close-settings"]'); pg.wait_for_timeout(250)
        check('종류 삭제 후 칩 7개', pg.locator('#reviewChips .chip').count() == 7, pg.locator('#reviewChips .chip').count())

        section('v1.1.6 · 설정의 💑 사람 · 담당 카드 제거 · 기존 데이터 호환')
        pg.click('.tabbar [data-tab="todo"]'); pg.wait_for_timeout(300)
        pg.click('.seg [data-seg="todo"]'); pg.wait_for_timeout(250)
        check('v1.1.6 담당 칩 = 전체+4 (관리 칩 없음)', pg.locator('#todoWhoFilter .chip').count() == 5, pg.locator('#todoWhoFilter .chip').count())
        check('v1.1.6 ⚙ 담당 칩 제거', pg.locator('#todoWhoFilter [data-act="manage-people"]').count() == 0)
        check('v1.1.6 빠른 추가 담당 선택지 4개', pg.evaluate("() => document.querySelectorAll('#todoWhoBox .who-picker .chip').length") == 4)
        pg.click('#settingsBtn'); pg.wait_for_timeout(550)
        check('v1.1.6 설정에 💑 사람 · 담당 카드 없음', pg.locator('#peopleCard').count() == 0)
        check('v1.1.6 설정에 ＋ 사람 추가 없음', pg.locator('[data-act="person-add"]').count() == 0)
        check('v1.1.6 설정에 사람·담당 안내 문구 없음', '사람 · 담당' not in pg.locator('#settingsBody').inner_text())
        check('v1.1.6 우리 이름 · 호칭 카드 유지', '우리 이름 · 호칭' in pg.locator('#settingsBody').inner_text())
        check('v1.1.6 👶 아이들 설정 카드 유지', visible(pg.locator('#kidsCard')))
        check('설정 카드 12개(사람 카드 제외 + v1.1.8 알림 카드)', pg.locator('#settingsBody .sheet-card').count() == 12,
              pg.locator('#settingsBody .sheet-card').count())
        check('v1.1.6 설정 가로 스크롤 없음', pg.evaluate("() => document.documentElement.scrollWidth <= window.innerWidth + 1"))
        no_toast(pg); pg.screenshot(path=str(SHOTS / '35-v116-settings.png'), full_page=True)
        pg.click('[data-act="close-settings"]'); pg.wait_for_timeout(300)

        # 예전 버전에서 추가한 커스텀 사람은 데이터에 그대로 남아 담당 칩·필터·선택지에 계속 쓰인다
        pg.evaluate("() => App.test.setPeople([{key:'a',label:'진현'},{key:'b',label:'자기'},{key:'together',label:'함께'},{key:'kids',label:'아이들'},{key:'fam',label:'가족',emoji:'👨‍👩‍👧'}])")
        pg.wait_for_timeout(400)
        check('v1.1.6 옛 커스텀 사람 보존', pg.evaluate("() => App.state().people.map(p => p.key).join(',')") == 'a,b,together,kids,fam',
              pg.evaluate("() => App.state().people.map(p => p.key)"))
        check('v1.1.6 커스텀 사람이 담당 칩에', '가족' in pg.locator('#todoWhoFilter').inner_text(), pg.locator('#todoWhoFilter').inner_text())
        check('v1.1.6 담당 칩 6개(전체+5)', pg.locator('#todoWhoFilter .chip').count() == 6, pg.locator('#todoWhoFilter .chip').count())
        check('v1.1.6 빠른 추가 선택지에 커스텀 사람', '가족' in pg.evaluate("() => document.getElementById('todoWhoBox').innerText"))
        pp_key = pg.evaluate("() => App.state().people.find(p => p.label === '가족').key")
        pg.fill('#todoInput', '가족 모임 잡기')
        pg.click('#todoWhoBox .who-picker [data-val="%s"]' % pp_key); pg.wait_for_timeout(150)
        pg.click('#todoForm button[type="submit"]'); pg.wait_for_timeout(400)
        check('v1.1.6 커스텀 사람으로 할일 저장', any(t['text'] == '가족 모임 잡기' and t['who'] == pp_key for t in pg.evaluate("() => App.state().todos")))
        check('v1.1.6 할일 배지에 커스텀 사람', '가족' in pg.locator('#todoList').inner_text())
        pg.click('#todoWhoFilter [data-who="%s"]' % pp_key); pg.wait_for_timeout(300)
        check('v1.1.6 커스텀 사람 필터 결과', pg.locator('#todoList .todo-item').count() == 1 and '가족 모임 잡기' in pg.locator('#todoList').inner_text(),
              pg.locator('#todoList').inner_text()[:80])
        pg.click('#todoWhoFilter [data-who="all"]'); pg.wait_for_timeout(200)
        pg.click('[data-act="edit-todo"]'); pg.wait_for_timeout(300)
        check('v1.1.6 할일 수정 모달에 커스텀 사람', '가족' in pg.locator('#modalBody').inner_text())
        pg.click('[data-act="close-modal"]'); pg.wait_for_timeout(200)
        check('v1.1.6 통합검색에 커스텀 사람', pg.evaluate("() => CoupleCore.searchAll(App.state(), '가족', 'todo').length") >= 1)

        # 위쪽 이름·호칭만 바꿔도 담당 칩·선택지·기존 기록이 즉시 따라오고, 커스텀 사람은 그대로 남는다
        pg.click('#settingsBtn'); pg.wait_for_timeout(500)
        check('v1.1.6 이름 카드에 나·상대 입력칸', pg.evaluate("() => !!document.getElementById('setA') && !!document.getElementById('setB')"))
        pg.fill('#setA', '나야'); pg.fill('#setB', '자기야')
        pg.click('[data-act="save-settings"]'); pg.wait_for_timeout(550)
        check('v1.1.6 이름 저장 → 설정', pg.evaluate("() => [App.state().settings.personA, App.state().settings.personB].join(',')") == '나야,자기야',
              pg.evaluate("() => [App.state().settings.personA, App.state().settings.personB]"))
        check('v1.1.6 이름 저장 → 사람 목록 a·b', pg.evaluate("() => [App.state().people.find(p => p.key === 'a').label, App.state().people.find(p => p.key === 'b').label].join(',')") == '나야,자기야',
              pg.evaluate("() => App.state().people.map(p => p.key + ':' + p.label)"))
        check('v1.1.6 이름 저장 → 커스텀 사람 이름 유지', pg.evaluate("() => App.state().people.find(p => p.key === '%s').label" % pp_key) == '가족')
        check('v1.1.6 이름 저장 → 함께 이름 유지', pg.evaluate("() => App.state().people.find(p => p.key === 'together').label") == '함께')
        pg.click('[data-act="close-settings"]'); pg.wait_for_timeout(350)
        check('v1.1.6 담당 칩에 새 이름 즉시 반영', '나야' in pg.locator('#todoWhoFilter').inner_text() and '자기야' in pg.locator('#todoWhoFilter').inner_text(),
              pg.locator('#todoWhoFilter').inner_text())
        pg.evaluate("() => App.test.addTodo({ text: '이름 연동 확인', who: 'b' })"); pg.wait_for_timeout(300)
        check('v1.1.6 할일 배지에 새 이름', '자기야' in pg.locator('#todoList').inner_text())

        # 👶 아이들 설정도 그대로 — 이름·아이들 설정만으로 a/b/together/kids/k1~k5 가 정해진다
        pg.click('#settingsBtn'); pg.wait_for_timeout(450)
        pg.click('#kidsCard .kid-count [data-val="2"]'); pg.wait_for_timeout(150)
        pg.fill('#kidName1', '하준'); pg.fill('#kidName2', '서연')
        pg.click('[data-act="save-children"]'); pg.wait_for_timeout(700)
        check('v1.1.6 아이들 저장 → 사람 k1·k2', pg.evaluate("() => App.state().people.filter(p => /^k[12]$/.test(p.key)).map(p => p.key + ':' + p.label).join(',')") == 'k1:하준,k2:서연',
              pg.evaluate("() => App.state().people.map(p => p.key + ':' + p.label)"))
        check('v1.1.6 아이들·커스텀 사람 공존', pg.evaluate("() => App.state().people.map(p => p.key).join(',')") == 'a,b,together,kids,k1,k2,fam',
              pg.evaluate("() => App.state().people.map(p => p.key)"))
        check('v1.1.6 커스텀 사람 이름도 그대로', pg.evaluate("() => App.state().people.find(p => p.key === 'fam').label") == '가족')

        # 새로고침해도 사람 목록·이름·아이·커스텀 사람이 그대로 (저장/복원 경로)
        pg.reload(wait_until='networkidle'); pg.wait_for_timeout(700)
        pg.click('.tabbar [data-tab="todo"]'); pg.wait_for_timeout(300)
        pg.click('.seg [data-seg="todo"]'); pg.wait_for_timeout(250)
        check('v1.1.6 새로고침 후 사람 목록 유지', pg.evaluate("() => App.state().people.map(p => p.key).join(',')") == 'a,b,together,kids,k1,k2,fam',
              pg.evaluate("() => App.state().people.map(p => p.key)"))
        check('v1.1.6 새로고침 후 이름 유지', pg.evaluate("() => [App.state().settings.personA, App.state().settings.personB].join(',')") == '나야,자기야')
        check('v1.1.6 새로고침 후 아이 이름 유지', pg.evaluate("() => App.state().settings.children.join(',')") == '하준,서연')
        check('v1.1.6 새로고침 후 커스텀 사람 배지', any(t['text'] == '가족 모임 잡기' and t['who'] == 'fam' for t in pg.evaluate("() => App.state().todos")))
        check('v1.1.6 새로고침 후 담당 칩 8개(전체+7)', pg.locator('#todoWhoFilter .chip').count() == 8, pg.locator('#todoWhoFilter .chip').count())

        # 정리 — 이후 검사를 위해 이름·아이·커스텀 사람을 처음 상태로 되돌린다
        pg.click('#settingsBtn'); pg.wait_for_timeout(500)
        pg.fill('#setA', '진현'); pg.fill('#setB', '자기')
        pg.click('[data-act="save-settings"]'); pg.wait_for_timeout(500)
        pg.click('#kidsCard .kid-count [data-val="0"]'); pg.wait_for_timeout(150)
        pg.click('[data-act="save-children"]'); pg.wait_for_timeout(650)
        pg.evaluate("() => App.test.setPeople([{key:'a',label:'진현'},{key:'b',label:'자기'},{key:'together',label:'함께'},{key:'kids',label:'아이들'}])")
        pg.wait_for_timeout(350)
        pg.click('[data-act="close-settings"]'); pg.wait_for_timeout(300)
        check('v1.1.6 정리 · 사람 4명', pg.evaluate("() => App.state().people.map(p => p.key).join(',')") == 'a,b,together,kids',
              pg.evaluate("() => App.state().people.map(p => p.key)"))
        for _label in ['가족 모임 잡기', '이름 연동 확인']:
            for _try in range(3):
                if not pg.evaluate("(t) => App.state().todos.some(x => x.text === t)", _label):
                    break
                pg.evaluate("""(t) => { const li = [...document.querySelectorAll('#todoList .todo-item')].find(x => x.innerText.indexOf(t) >= 0); if (li) li.querySelector('[data-act="del-todo"]').click(); }""", _label)
                pg.wait_for_timeout(300)
                if visible(pg.locator('#modal')):
                    pg.click('#modalForm .primary-btn'); pg.wait_for_timeout(350)
        check('v1.1.6 정리 · 연동 확인 할일 삭제', not pg.evaluate("() => App.state().todos.some(x => x.text === '가족 모임 잡기' || x.text === '이름 연동 확인')"),
              [t['text'] for t in pg.evaluate("() => App.state().todos")])
        check('v1.1.6 정리 후 담당 칩 5개', pg.locator('#todoWhoFilter .chip').count() == 5, pg.locator('#todoWhoFilter .chip').count())
        vp(pg, 360, 800)
        pg.wait_for_timeout(200)
        check('v1.1.6 360 가로 스크롤 없음', pg.evaluate("() => document.documentElement.scrollWidth <= window.innerWidth + 1"))
        vp(pg, 390, 844)
        no_toast(pg); pg.screenshot(path=str(SHOTS / '36-v116-todo-chips.png'), full_page=True)

        section('v1.1.1 · 병합 · v1.1.0 호환')
        merge2 = pg.evaluate("""() => {
          const C = CoupleCore;
          const a = C.normalizeData({ placeCats: [{key:'stay',label:'호텔',emoji:'🏨'},{key:'etc',label:'기타',emoji:'📍'}],
            meta: { updatedAt: '2026-12-06T05:00:00Z', placeCatsUpdatedAt: '2026-12-06T05:00:00Z' } });
          const b = C.normalizeData({ placeCats: [{key:'stay',label:'숙소',emoji:'🏨'},{key:'etc',label:'기타',emoji:'📍'}],
            meta: { updatedAt: '2026-12-06T01:00:00Z', placeCatsUpdatedAt: '2026-12-06T01:00:00Z' } });
          return C.mergeState(a, b).placeCats.map(c => c.label);
        }""")
        check('병합 · 종류는 수정 시각 최신 우선', '호텔' in merge2 and '숙소' not in merge2, merge2)
        merge3 = pg.evaluate("""() => {
          const C = CoupleCore;
          const a = C.normalizeData({ people: [{key:'a',label:'진현'},{key:'b',label:'희연'},{key:'together',label:'함께'},{key:'kids',label:'아이들'},{key:'m1',label:'가족'}],
            meta: { updatedAt: '2026-12-06T01:00:00Z', peopleUpdatedAt: '2026-12-06T05:00:00Z' } });
          const b = C.normalizeData({ people: [{key:'a',label:'진현'},{key:'b',label:'희연'},{key:'together',label:'함께'}],
            meta: { updatedAt: '2026-12-06T09:00:00Z', peopleUpdatedAt: '2026-12-06T02:00:00Z' } });
          const out = C.mergeState(a, b);
          return { keys: out.people.map(p => p.key), together: out.people.filter(p => p.key === 'together').length };
        }""")
        check('병합 · 문서가 최신이어도 사람 목록은 자기 시각 우선', 'm1' in merge3['keys'], merge3)
        check('병합 · 함께는 항상 남음', merge3['together'] == 1, merge3)
        merge4 = pg.evaluate("""() => {
          const C = CoupleCore;
          const a = C.normalizeData({ cats: [{key:'date',label:'데이트',emoji:'💑'},{key:'etc',label:'기타',emoji:'📌'}],
            meta: { updatedAt: '2026-12-06T01:00:00Z', catsUpdatedAt: '2026-12-06T01:00:00Z' } });
          const b = C.normalizeData({ cats: [{key:'date',label:'러브',emoji:'💗'},{key:'etc',label:'기타',emoji:'📌'}],
            meta: { updatedAt: '2026-12-06T03:00:00Z', catsUpdatedAt: '2026-12-06T03:00:00Z' } });
          return C.mergeState(a, b).cats.map(c => c.label);
        }""")
        check('병합 · 일정 분류도 자기 시각', '러브' in merge4, merge4)

        legacy = pg.evaluate("""() => {
          const C = CoupleCore;
          const d = C.normalizeData({ version: 2, meta: { updatedAt: '2026-12-01T00:00:00Z' },
            settings: { personA: '진현', personB: '희연' },
            todos: [{ id: 't1', text: '옛 할일', who: 'kids' }, { id: 't2', text: '옛 둘', who: 'together' }],
            wishes: [{ id: 'w1', title: '옛 위시', cat: 'cafe' }],
            reviews: [{ id: 'r1', title: '옛 리뷰', cat: 'outing', visitedOn: '2026-12-01', rating: 4 }] });
          return {
            placeCats: d.placeCats.map(c => c.key),
            people: d.people.map(p => p.key + ':' + p.label),
            rev: d.reviews[0].cat, wish: d.wishes[0].cat,
            todos: d.todos.map(t => t.id + ':' + t.who),
            events: 0
          };
        }""")
        check('v1.1.0 데이터 · 리뷰 종류 기본 보충', legacy['placeCats'] == ['stay', 'food', 'cafe', 'outing', 'etc'], legacy['placeCats'])
        check('v1.1.0 데이터 · 사람 기본 보충 + 이름 연동', legacy['people'] == ['a:진현', 'b:희연', 'together:함께', 'kids:아이들'], legacy['people'])
        check('v1.1.0 데이터 · 기존 리뷰 종류 보존', legacy['rev'] == 'outing', legacy['rev'])
        check('v1.1.0 데이터 · 기존 위시 종류 보존', legacy['wish'] == 'cafe', legacy['wish'])
        check('v1.1.0 데이터 · 기존 담당 보존', legacy['todos'] == ['t1:kids', 't2:together'], legacy['todos'])
        unknown = pg.evaluate("() => CoupleCore.normalizeData({ reviews: [{id:'x', title:'x', cat:'nope'}], wishes: [{id:'y', title:'y', cat:'gone'}] })")
        check('모르는 종류 → 기타', unknown['reviews'][0]['cat'] == 'etc' and unknown['wishes'][0]['cat'] == 'etc',
              (unknown['reviews'][0]['cat'], unknown['wishes'][0]['cat']))

        # 동기화: 첫 업로드 JSON에 새 목록 포함
        pg.click('#settingsBtn'); pg.wait_for_timeout(300)
        pg.fill('#syncEmail', 'custom@test.dev')
        pg.fill('#syncPassword', 'secret123')
        pg.click('[data-act="sync-signup"]')
        for _ in range(70):
            if supa.row and supa.row['data'].get('placeCats'):
                break
            pg.wait_for_timeout(250)
        up = supa.row['data'] if supa.row else {}
        check('업로드 JSON · placeCats', len(up.get('placeCats', [])) == 5, len(up.get('placeCats', [])) if up else None)
        check('업로드 JSON · people', len(up.get('people', [])) == 4, len(up.get('people', [])) if up else None)
        check('업로드 JSON · 목록 시각', bool((up.get('meta') or {}).get('placeCatsUpdatedAt')) and bool((up.get('meta') or {}).get('peopleUpdatedAt')), up.get('meta'))
        check('v1.1.1 콘솔 오류 없음', len(app_errors()) == 0, app_errors()[:3])

        # ================================================ v1.1.2
        section('v1.1.2 · 일정 탭 머리·분류 줄·달력 통일')
        if visible(pg.locator('#settingsSheet')):
            pg.click('[data-act="close-settings"]'); pg.wait_for_timeout(300)
        pg.click('.tabbar [data-tab="calendar"]'); pg.wait_for_timeout(250)
        vp(pg, 390, 844)
        no_toast(pg)
        hdr = pg.evaluate("""() => {
          const R = el => el.getBoundingClientRect();
          const cs = el => getComputedStyle(el);
          const card = document.querySelector('.cal-card');
          const prev = document.querySelector('[data-act=\"cal-prev\"]');
          const next = document.querySelector('[data-act=\"cal-next\"]');
          const title = document.getElementById('calTitle');
          const today = document.getElementById('todaySq');
          const sync = document.getElementById('calSyncBtn');
          const cr = R(card), pr = R(prev), nr = R(next), tr = R(title), sr = R(sync), br = R(today);
          const padL = parseFloat(cs(card).paddingLeft), padR = parseFloat(cs(card).paddingRight);
          return {
            prevBg: cs(prev).backgroundColor, prevBorder: parseFloat(cs(prev).borderTopWidth) || 0,
            syncBg: cs(sync).backgroundColor, syncSvg: !!sync.querySelector('svg'),
            todayBg: cs(today).backgroundColor, todayBorder: parseFloat(cs(today).borderTopWidth) || 0,
            todayBorderColor: cs(today).borderTopColor,
            todayW: +br.width.toFixed(1), todayH: +br.height.toFixed(1),
            todayLines: today.children.length,
            todayLabel: (today.querySelector('span') || {}).textContent || '',
            todayNum: (document.getElementById('todaySqNum') || {}).textContent || '',
            leftGap: +(pr.left - cr.left - padL).toFixed(1), rightGap: +(cr.right - sr.right - padR).toFixed(1),
            titleOff: +(((tr.left + tr.right) / 2) - ((pr.right + nr.left) / 2)).toFixed(1),
            todayOff: +(((br.left + br.right) / 2) - ((nr.right + sr.left) / 2)).toFixed(1),
            rowTop: [pr, nr, tr, br, sr].map(x => Math.round(x.top + x.height / 2)),
            cardTop: Math.round(cr.top), cardLeft: Math.round(cr.left)
          };
        }""")
        check('머리 · 화살표 배경 없음', hdr['prevBg'] in ('rgba(0, 0, 0, 0)', 'transparent') and hdr['prevBorder'] == 0, hdr['prevBg'])
        check('머리 · 새로고침 아이콘 버튼', hdr['syncSvg'] and hdr['syncBg'] in ('rgba(0, 0, 0, 0)', 'transparent'), hdr['syncBg'])
        check('머리 · 오늘 버튼 투명 바탕(분홍 채움 없음)', hdr['todayBg'] in ('rgba(0, 0, 0, 0)', 'transparent'), hdr['todayBg'])
        check('머리 · 오늘 버튼 테두리', 0.9 <= hdr['todayBorder'] <= 2 and 'rgba(0, 0, 0, 0)' not in hdr['todayBorderColor'],
              (hdr['todayBorder'], hdr['todayBorderColor']))
        check('머리 · 오늘 버튼 38px 정사각', abs(hdr['todayW'] - hdr['todayH']) < 1 and 36 <= hdr['todayH'] <= 40, (hdr['todayW'], hdr['todayH']))
        check('머리 · 오늘 버튼 두 줄(오늘 + 날짜)', hdr['todayLines'] == 2 and hdr['todayLabel'] == '오늘' and hdr['todayNum'] == str(int(TODAY[8:10])), hdr)
        check('머리 · 좌우 여백 균등', abs(hdr['leftGap'] - hdr['rightGap']) <= 1.5, (hdr['leftGap'], hdr['rightGap']))
        check('머리 · 연월이 ‹ › 사이 정중앙', abs(hdr['titleOff']) <= 1.5, hdr['titleOff'])
        check('머리 · 오늘이 › 와 ↻ 사이 정중앙', abs(hdr['todayOff']) <= 1.5, hdr['todayOff'])
        check('머리 · 한 줄 정렬', max(hdr['rowTop']) - min(hdr['rowTop']) <= 3, hdr['rowTop'])

        cat = pg.evaluate("""() => {
          const box = document.getElementById('catChips'); const cs = getComputedStyle(box);
          const ch = [...box.querySelectorAll('.chip')];
          const r0 = ch[0].getBoundingClientRect(); const c0 = getComputedStyle(ch[0]);
          return { n: ch.length, wrap: cs.flexWrap, overflowX: cs.overflowX,
            padTop: parseFloat(cs.paddingTop), padBottom: parseFloat(cs.paddingBottom),
            h: +r0.height.toFixed(1), font: c0.fontSize,
            manageIn: !!box.querySelector('.chip.cat-manage'),
            sameRow: ch.every(c => Math.abs(c.getBoundingClientRect().top - r0.top) < 1),
            scrollable: box.scrollWidth > box.clientWidth + 1,
            manageSlot: (() => { const m = document.querySelector('.cat-row > .chip.cat-manage'); if (!m) return false;
              const mr = m.getBoundingClientRect(), cr = document.querySelector('.cal-card').getBoundingClientRect();
              return mr.left >= cr.left - 1 && mr.right <= cr.right + 1 && mr.width > 20; })() };
        }""")
        check('분류 줄 · 칩 6개(전체+5)', cat['n'] == 6, cat['n'])
        check('분류 줄 · 한 줄(줄바꿈 없음)', cat['wrap'] == 'nowrap' and cat['sameRow'], (cat['wrap'], cat['sameRow']))
        check('분류 줄 · 가로 스크롤', cat['overflowX'] == 'auto' and cat['scrollable'], (cat['overflowX'], cat['scrollable']))
        check('분류 줄 · 위아래 여백 균등', abs(cat['padTop'] - cat['padBottom']) < 0.5, (cat['padTop'], cat['padBottom']))
        check('분류 줄 · 칩 원래 크기(32px)', 30 <= cat['h'] <= 33 and cat['font'] == '12.5px', (cat['h'], cat['font']))
        check('분류 줄 · ⚙ 분류는 스크롤 밖 고정 슬롯', (not cat['manageIn']) and cat['manageSlot'], cat)
        check('분류 줄 · ⚙ 분류 칩 늘 보임', cat['manageSlot'])

        # 마우스로 끌어 넘기기 — 끌고 난 뒤에는 칩이 눌리지 않는다
        cbox = pg.locator('#catChips').bounding_box()
        pg.mouse.move(cbox['x'] + cbox['width'] - 60, cbox['y'] + cbox['height'] / 2)
        pg.mouse.down()
        pg.mouse.move(cbox['x'] + 30, cbox['y'] + cbox['height'] / 2, steps=10)
        pg.mouse.up()
        pg.wait_for_timeout(250)
        check('분류 줄 · 끌어서 넘김', pg.evaluate("() => document.getElementById('catChips').scrollLeft") > 20,
              pg.evaluate("() => document.getElementById('catChips').scrollLeft"))
        check('분류 줄 · 끌고 난 뒤 칩 안 눌림', pg.evaluate("() => App.ui.cat") == 'all', pg.evaluate("() => App.ui.cat"))
        pg.evaluate("() => { document.getElementById('catChips').scrollLeft = 0; }")
        pg.wait_for_timeout(150)

        bars = pg.evaluate("""() => {
          const out = [];
          document.querySelectorAll('.cal-bar').forEach(b => {
            const cs = getComputedStyle(b), r = b.getBoundingClientRect();
            const inner = b.querySelector('.b-t');
            const ir = inner ? inner.getBoundingClientRect() : r;
            out.push({ text: b.textContent.trim(), multi: !b.classList.contains('one'),
              justify: cs.justifyContent, align: cs.textAlign, tag: b.tagName,
              off: +(((ir.left + ir.right) / 2) - ((r.left + r.right) / 2)).toFixed(1) });
          });
          return out;
        }""")
        check('달력 · 다일 막대 정중앙 정렬', any(x['multi'] for x in bars) and
              all(x['justify'] == 'center' and x['align'] == 'center' for x in bars if x['multi']),
              [(x['text'], x['justify'], x['align']) for x in bars if x['multi']][:3])
        check('달력 · 막대·칩 글자 가운데(좌우 치우침 없음)', all(abs(x['off']) <= 2 for x in bars),
              [(x['text'], x['off']) for x in bars if abs(x['off']) > 2][:3])
        check('달력 · 요일 7칸 · 격자', pg.locator('.cal-grid-head span').count() == 7 and pg.locator('.cal-cell').count() >= 35)
        check('달력 · 오늘 파스텔 강조', pg.locator('.cal-cell.today').count() == 1 and
              'gradient' in pg.evaluate("() => getComputedStyle(document.querySelector('.cal-cell.today')).backgroundImage"))

        # ================================================ v1.1.2 하트
        section('v1.1.2 · 날짜별 하트 (🩷 · ❤️) 카운터')
        pg.click('.cal-cell[data-date="2026-12-10"]'); pg.wait_for_timeout(250)
        check('하트 · 날짜 머리에 두 종류 카운터', pg.locator('#dayPanel .heart-ctl').count() == 2 and
              pg.locator('#dayPanel .heart-ctl.pink').count() == 1 and pg.locator('#dayPanel .heart-ctl.red').count() == 1)
        check('하트 · 카운터마다 − · 숫자 · ＋', pg.locator('#dayPanel .hb-btn[data-act="heart-dec"]').count() == 2 and
              pg.locator('#dayPanel .hb-btn[data-act="heart-inc"]').count() == 2 and
              pg.locator('#dayPanel .hb-n').count() == 2)
        check('하트 · 날짜 머리 아래에 위치', pg.evaluate("""() => {
          const head = document.querySelector('#dayPanel .day-head').getBoundingClientRect();
          const bar = document.querySelector('#dayPanel .heart-bar').getBoundingClientRect();
          return bar.top >= head.bottom - 1;
        }"""))
        check('하트 · 처음엔 0 / − 비활성', pg.locator('#dayPanel .hb-n').nth(0).inner_text() == '0' and
              pg.evaluate("() => document.querySelectorAll('#dayPanel .hb-btn')[0].disabled") is True)

        for _ in range(2):
            pg.click('#dayPanel .heart-ctl.pink [data-act="heart-inc"]'); pg.wait_for_timeout(140)
        check('하트 · 🩷 ＋ 로 2개', pg.locator('#dayPanel .heart-ctl.pink .hb-n').inner_text() == '2')
        check('하트 · state.hearts 저장', pg.evaluate("() => (App.state().hearts['2026-12-10'] || {}).pink") == 2,
              pg.evaluate("() => App.state().hearts"))
        check('하트 · updatedAt 기록', bool(pg.evaluate("() => (App.state().hearts['2026-12-10'] || {}).updatedAt")))
        check('하트 · 칸에 🩷🩷', pg.evaluate("() => document.querySelector('.cal-cell[data-date=\"2026-12-10\"] .cal-hearts').textContent") == '🩷🩷')
        check('하트 · localStorage 저장', pg.evaluate("() => JSON.parse(localStorage.getItem('jinhyun.couple.v1')).hearts['2026-12-10'].pink") == 2)

        for _ in range(5):
            pg.click('#dayPanel .heart-ctl.red [data-act="heart-inc"]'); pg.wait_for_timeout(120)
        check('하트 · ❤️ 5개', pg.locator('#dayPanel .heart-ctl.red .hb-n').inner_text() == '5')
        check('하트 · 4개 이상은 ❤️×5', '❤️×5' in pg.evaluate("() => document.querySelector('.cal-cell[data-date=\"2026-12-10\"] .cal-hearts').textContent"),
              pg.evaluate("() => document.querySelector('.cal-cell[data-date=\"2026-12-10\"] .cal-hearts').textContent"))
        check('하트 · 1~3개는 나란히(🩷🩷)', '🩷🩷' in pg.evaluate("() => document.querySelector('.cal-cell[data-date=\"2026-12-10\"] .cal-hearts').textContent"))

        pg.click('#dayPanel .heart-ctl.pink [data-act="heart-inc"]'); pg.wait_for_timeout(180)
        check('하트 · 🩷 3개는 나란히', pg.evaluate("() => document.querySelector('.cal-cell[data-date=\"2026-12-10\"] .cal-hearts').textContent").startswith('🩷🩷🩷'))
        pg.click('#dayPanel .heart-ctl.pink [data-act="heart-inc"]'); pg.wait_for_timeout(180)
        check('하트 · 🩷 4개는 🩷×4', '🩷×4' in pg.evaluate("() => document.querySelector('.cal-cell[data-date=\"2026-12-10\"] .cal-hearts').textContent"))

        for _ in range(5):
            pg.click('#dayPanel .heart-ctl.red [data-act="heart-dec"]'); pg.wait_for_timeout(120)
        check('하트 · ❤️ 0으로 내림', pg.locator('#dayPanel .heart-ctl.red .hb-n').inner_text() == '0')
        check('하트 · 0 항목도 남김(병합 보호)', pg.evaluate("() => App.state().hearts['2026-12-10'].red") == 0 and
              bool(pg.evaluate("() => App.state().hearts['2026-12-10'].updatedAt")))
        check('하트 · ❤️ 0이면 칸에서 사라짐', '❤️' not in pg.evaluate("() => document.querySelector('.cal-cell[data-date=\"2026-12-10\"] .cal-hearts').textContent"))
        check('하트 · 0에서 − 비활성', pg.evaluate("() => { const b = [...document.querySelectorAll('#dayPanel .heart-ctl.red .hb-btn')][0]; return b.disabled; }"))

        # D-day 날짜 — 🩷 최소 1개
        # 예시 D-day 는 '오늘 + 23일' 같은 상대 날짜라 실행일마다 달라진다 → 지금 달력에 보이는 D-day 를 찾아 쓴다
        dd = pg.evaluate('''() => { const s = App.state(); const mk = App.ui.calY + '-' + String(App.ui.calM + 1).padStart(2, '0');
          const inMonth = (s.ddays || []).filter(d => d.date && d.date.slice(0, 7) === mk);
          return (inMonth[0] || (s.ddays || []).find(d => d.date) || {}).date || ''; }''')
        check('하트 · 달력에 D-day 날짜 있음', bool(dd), dd)
        pg.click('.cal-cell[data-date="%s"] .cd' % dd); pg.wait_for_timeout(250)
        check('하트 · D-day 날 🩷 1개 자동', pg.locator('#dayPanel .heart-ctl.pink .hb-n').inner_text() == '1',
              pg.locator('#dayPanel .heart-ctl.pink .hb-n').inner_text())
        check('하트 · D-day 날 − 비활성', pg.evaluate("() => document.querySelector('#dayPanel .heart-ctl.pink .hb-btn').disabled") is True)
        check('하트 · D-day 칸에 🩷', pg.evaluate("() => document.querySelector('.cal-cell[data-date=\"%s\"] .cal-hearts').textContent" % dd) == '🩷')
        pg.click('#dayPanel .heart-ctl.pink [data-act="heart-inc"]'); pg.wait_for_timeout(180)
        check('하트 · D-day 날 ＋ 는 2부터', pg.locator('#dayPanel .heart-ctl.pink .hb-n').inner_text() == '2')
        pg.click('#dayPanel .heart-ctl.pink [data-act="heart-dec"]'); pg.wait_for_timeout(180)
        check('하트 · D-day 날 − 로 내리면 다시 1', pg.locator('#dayPanel .heart-ctl.pink .hb-n').inner_text() == '1' and
              pg.evaluate("() => document.querySelector('#dayPanel .heart-ctl.pink .hb-btn').disabled") is True)
        # 저장값이 0이어도(다른 기기에서 0으로 내린 기록) D-day 날은 1로 보인다
        pg.evaluate("""() => {
          const C = CoupleCore;
          App.state().hearts['%s'] = { pink: 0, red: 0, updatedAt: C.nowIso() };
          App.renderCalendar();
        }""" % dd)
        pg.wait_for_timeout(250)
        check('하트 · D-day 날 저장값 0이어도 1 유지', pg.locator('#dayPanel .heart-ctl.pink .hb-n').inner_text() == '1' and
              pg.evaluate("() => document.querySelector('.cal-cell[data-date=\"%s\"] .cal-hearts').textContent" % dd) == '🩷',
              pg.evaluate("() => App.state().hearts['%s']" % dd))
        pg.click('#dayPanel .heart-ctl.red [data-act="heart-inc"]'); pg.wait_for_timeout(160)
        check('하트 · D-day 날 ❤️ 자유 조절', pg.locator('#dayPanel .heart-ctl.red .hb-n').inner_text() == '1')

        # 표시 규칙 — 여러 날짜를 한 번에
        pg.evaluate("""() => {
          const C = CoupleCore, s = App.state();
          s.hearts = {};
          s.hearts['2026-12-10'] = { pink: 1, red: 0, updatedAt: C.nowIso() };
          s.hearts['2026-12-11'] = { pink: 3, red: 0, updatedAt: C.nowIso() };
          s.hearts['2026-12-12'] = { pink: 9, red: 0, updatedAt: C.nowIso() };
          s.hearts['2026-12-13'] = { pink: 2, red: 7, updatedAt: C.nowIso() };
          App.renderCalendar();
        }""")
        pg.wait_for_timeout(300)
        check('표시 · 🩷 1개', pg.evaluate("() => (document.querySelector('.cal-cell[data-date=\"2026-12-10\"] .cal-hearts')||{}).textContent") == '🩷')
        check('표시 · 🩷 3개 나란히', pg.evaluate("() => document.querySelector('.cal-cell[data-date=\"2026-12-11\"] .cal-hearts').textContent") == '🩷🩷🩷')
        check('표시 · 🩷 9개 → 🩷×9', pg.evaluate("() => document.querySelector('.cal-cell[data-date=\"2026-12-12\"] .cal-hearts').textContent") == '🩷×9')
        check('표시 · 두 종류 함께', pg.evaluate("() => document.querySelector('.cal-cell[data-date=\"2026-12-13\"] .cal-hearts').textContent") == '🩷🩷❤️×7',
              pg.evaluate("() => document.querySelector('.cal-cell[data-date=\"2026-12-13\"] .cal-hearts').textContent"))

        HL = """() => {
          const R = el => el.getBoundingClientRect();
          const bad = [];
          document.querySelectorAll('.cal-cell').forEach(cell => {
            const h = cell.querySelector('.cal-hearts');
            if (!h) return;
            const cr = R(cell), hr = R(h), nr = R(cell.querySelector('.cd'));
            if (hr.left < cr.left - 0.5 || hr.right > cr.right + 0.5) bad.push([cell.dataset.date, 'x', +hr.left.toFixed(1), +cr.left.toFixed(1), +hr.right.toFixed(1), +cr.right.toFixed(1)]);
            if (hr.top < nr.bottom - 0.5) bad.push([cell.dataset.date, 'y', +hr.top.toFixed(1), +nr.bottom.toFixed(1)]);
            if (hr.top < cr.top) bad.push([cell.dataset.date, 'top']);
          });
          return bad;
        }"""
        bad390 = pg.evaluate(HL)
        check('레이아웃 · 390 하트가 칸 안에', bad390 == [], bad390[:3])
        check('레이아웃 · 390 날짜 숫자와 안 겹침', all(b[1] != 'y' for b in bad390), bad390[:3])
        check('레이아웃 · 390 가로 스크롤 없음', pg.evaluate("() => document.documentElement.scrollWidth <= window.innerWidth + 1"))
        no_toast(pg); pg.screenshot(path=str(SHOTS / '20-v112-hearts.png'), full_page=True)
        vp(pg, 360, 800); pg.wait_for_timeout(300)
        bad360 = pg.evaluate(HL)
        check('레이아웃 · 360 하트가 칸 안에', bad360 == [], bad360[:3])
        check('레이아웃 · 360 날짜 숫자와 안 겹침', all(b[1] != 'y' for b in bad360), bad360[:3])
        check('레이아웃 · 360 가로 스크롤 없음', pg.evaluate("() => document.documentElement.scrollWidth <= window.innerWidth + 1"))
        hdr360 = pg.evaluate("""() => {
          const R = el => el.getBoundingClientRect();
          const today = document.getElementById('todaySq'), sync = document.getElementById('calSyncBtn');
          const title = document.getElementById('calTitle'), next = document.querySelector('[data-act=\"cal-next\"]');
          return { same: Math.abs((R(title).top + R(title).height / 2) - (R(today).top + R(today).height / 2)) <= 3,
                   off: +(((R(today).left + R(today).right) / 2) - ((R(next).right + R(sync).left) / 2)).toFixed(1) };
        }""")
        check('레이아웃 · 360 머리 한 줄 · 오늘 중앙', hdr360['same'] and abs(hdr360['off']) <= 2, hdr360)
        no_toast(pg); pg.screenshot(path=str(SHOTS / '21-v112-360.png'), full_page=True)
        vp(pg, 390, 844); pg.wait_for_timeout(250)

        # 새로고침 후 유지
        pg.reload(wait_until='networkidle'); pg.wait_for_timeout(700)
        check('하트 · 새로고침 후 유지', pg.evaluate("() => (App.state().hearts['2026-12-13'] || {}).red") == 7,
              pg.evaluate("() => App.state().hearts"))
        check('하트 · 새로고침 후 칸 표시', pg.evaluate("() => document.querySelector('.cal-cell[data-date=\"2026-12-13\"] .cal-hearts').textContent") == '🩷🩷❤️×7')

        section('v1.1.2 · 하트 동기화 · 병합 · 호환')
        merge5 = pg.evaluate("""() => {
          const C = CoupleCore;
          const a = C.normalizeData({ hearts: { '2026-12-10': { pink: 0, red: 0, updatedAt: '2026-12-06T10:00:00Z' } },
            meta: { updatedAt: '2026-12-06T10:00:00Z' } });
          const b = C.normalizeData({ hearts: { '2026-12-10': { pink: 3, red: 1, updatedAt: '2026-12-06T09:00:00Z' } },
            meta: { updatedAt: '2026-12-06T11:00:00Z' } });
          const m = C.mergeState(a, b);
          return { pink: m.hearts['2026-12-10'].pink, red: m.hearts['2026-12-10'].red };
        }""")
        check('병합 · 0으로 내린 날이 예전 값에 안 덮임', merge5['pink'] == 0 and merge5['red'] == 0, merge5)
        merge6 = pg.evaluate("""() => {
          const C = CoupleCore;
          const a = C.normalizeData({ hearts: { '2026-12-10': { pink: 1, red: 0, updatedAt: '2026-12-06T08:00:00Z' } },
            meta: { updatedAt: '2026-12-06T08:00:00Z' } });
          const b = C.normalizeData({ hearts: { '2026-12-10': { pink: 4, red: 2, updatedAt: '2026-12-06T12:00:00Z' } },
            meta: { updatedAt: '2026-12-06T12:00:00Z' } });
          return C.mergeState(a, b).hearts['2026-12-10'];
        }""")
        check('병합 · 더 최신 카운트가 이김', merge6['pink'] == 4 and merge6['red'] == 2, merge6)
        merge7 = pg.evaluate("""() => {
          const C = CoupleCore;
          const a = C.normalizeData({ hearts: { '2026-12-10': { pink: 2, red: 0, updatedAt: '2026-12-06T08:00:00Z' } } });
          const b = C.normalizeData({ hearts: { '2026-12-11': { pink: 0, red: 3, updatedAt: '2026-12-06T09:00:00Z' } } });
          const m = C.mergeState(a, b).hearts;
          return Object.keys(m).sort();
        }""")
        check('병합 · 서로 다른 날짜는 합쳐짐', merge7 == ['2026-12-10', '2026-12-11'], merge7)
        compat = pg.evaluate("""() => {
          const C = CoupleCore;
          const d = C.normalizeData({ version: 2, meta: { updatedAt: '2026-12-06T00:00:00Z' },
            events: [{ id: 'e1', date: '2026-12-10', title: '옛 일정' }] });
          return { hearts: Object.keys(d.hearts).length, event: d.events[0].title };
        }""")
        check('v1.1.1 데이터 · 하트 없음 → 빈 맵', compat['hearts'] == 0 and compat['event'] == '옛 일정', compat)
        badin = pg.evaluate("""() => {
          const C = CoupleCore;
          const d = C.normalizeData({ hearts: { 'nope': { pink: 2 }, '2026-13-40': { pink: 2 },
            '2026-12-05': { pink: 999, red: '3' }, '2026-12-06': 'x' } });
          return d.hearts;
        }""")
        check('입력 검증 · 잘못된 날짜·값 무시·상한 99',
              list(badin.keys()) == ['2026-12-05'] and badin['2026-12-05']['pink'] == 99 and badin['2026-12-05']['red'] == 3, badin)
        heartEntry = pg.evaluate("() => CoupleCore.heartEntry(App.state(), '2026-12-13')")
        check('하트 · 저장 구조 {pink,red,updatedAt}', set(heartEntry.keys()) == {'pink', 'red', 'updatedAt'} and heartEntry['pink'] == 2 and heartEntry['red'] == 7, heartEntry)

        # 동기화 업로드에 hearts 포함
        for _ in range(40):
            if (((supa.row or {}).get('data') or {}).get('hearts')):
                break
            pg.wait_for_timeout(250)
        goup = ((supa.row or {}).get('data') or {})
        gheart = goup.get('hearts') or {}
        check('업로드 JSON · hearts 포함', bool(gheart.get('2026-12-13')) and gheart['2026-12-13'].get('pink') == 2, list(gheart.keys())[:5])
        check('업로드 JSON · hearts updatedAt', bool((gheart.get('2026-12-13') or {}).get('updatedAt')), gheart.get('2026-12-13'))

        # ================================================ v1.1.3 UI 긴급 수정 3건
        section('v1.1.3 · 상단 D-DAY 여백 · 하단 탭 바 밀착 · ⚙ 분류 겹침')
        reset(pg)
        vp(pg, 390, 844)
        clear_console()
        pg.evaluate("() => { if (!document.querySelector('[data-view=calendar]').classList.contains('active')) { const t = document.querySelector('.tabbar [data-tab=calendar]'); if (t) t.click(); } }")
        pg.evaluate("() => window.scrollTo(0, 0)")
        pg.wait_for_timeout(400)

        # ① 상단 — 앱 바와 `우리의 D-DAY` 사이에 숨 쉴 틈
        pg.evaluate("() => window.scrollTo(0, 0)"); pg.wait_for_timeout(150)
        tg = pg.evaluate("""() => {
          const R = el => el.getBoundingClientRect();
          const bar = document.querySelector('.topbar');
          const wrap = document.querySelector('.dday-wrap');
          const head = document.querySelector('.dday-head');
          const cap = document.querySelector('.dday-cap');
          const card = document.querySelector('.dday-card');
          return { barBottom: +R(bar).bottom.toFixed(1), wrapTop: +R(wrap).top.toFixed(1),
            headTop: +R(head).top.toFixed(1), capTop: +R(cap).top.toFixed(1), cardTop: +R(card).top.toFixed(1),
            headBottom: +R(head).bottom.toFixed(1),
            padTop: parseFloat(getComputedStyle(wrap).paddingTop),
            headPadBottom: parseFloat(getComputedStyle(head).paddingBottom) };
        }""")
        check('v1.1.3 상단 · 앱 바 아래 여백 10px', tg['padTop'] >= 10 and tg['headTop'] - tg['barBottom'] >= 10, tg)
        check('v1.1.3 상단 · D-DAY 라벨이 앱 바에 붙지 않음', tg['headTop'] - tg['barBottom'] >= 10, tg)
        check('v1.1.3 상단 · 머리 아래 여백 9px', tg['headPadBottom'] >= 9 and tg['cardTop'] - tg['headBottom'] >= 1, tg)
        pg.evaluate("() => window.scrollTo(0, 0)")
        check('v1.1.3 상단 · 앱 바 바로 밑에 카드가 깔리지 않음',
              tg['cardTop'] - tg['barBottom'] >= 40, (tg['barBottom'], tg['cardTop']))

        # ② 하단 — 탭 바가 화면 바닥에 밀착, --app-bottom-inset 지원
        bt = pg.evaluate("""() => {
          const R = el => el.getBoundingClientRect();
          const bar = document.querySelector('.tabbar'); const cs = getComputedStyle(bar);
          return { vh: innerHeight, bottom: +R(bar).bottom.toFixed(1), top: +R(bar).top.toFixed(1),
            padB: cs.paddingBottom, padT: cs.paddingTop, bottomCss: cs.bottom,
            mainPadB: getComputedStyle(document.querySelector('.app-main')).paddingBottom };
        }""")
        check('v1.1.3 하단 · 탭 바가 화면 바닥에 밀착(브라우저)', abs(bt['bottom'] - bt['vh']) <= 1 and bt['bottomCss'] == '0px', bt)
        check('v1.1.3 하단 · 기본 패딩 7px / 아래 여백 96px', bt['padB'] == '7px' and bt['padT'] == '7px' and bt['mainPadB'] == '96px', bt)
        bt2 = pg.evaluate("""() => {
          const R = el => el.getBoundingClientRect();
          document.documentElement.style.setProperty('--app-bottom-inset', '24px');
          const bar = document.querySelector('.tabbar'); const cs = getComputedStyle(bar);
          return { vh: innerHeight, bottom: +R(bar).bottom.toFixed(1), top: +R(bar).top.toFixed(1),
            padB: cs.paddingBottom,
            mainPadB: getComputedStyle(document.querySelector('.app-main')).paddingBottom,
            toastBottom: getComputedStyle(document.querySelector('.toast')).bottom };
        }""")
        check('v1.1.3 하단 · 앱이 준 inset 도 탭 바 패딩에 합쳐짐(7+24)', bt2['padB'] == '31px', bt2)
        check('v1.1.3 하단 · inset 있어도 탭 바는 바닥에', abs(bt2['bottom'] - bt2['vh']) <= 1, bt2)
        check('v1.1.3 하단 · inset 만큼 탭 바가 높아짐', bt2['top'] < bt['top'] - 20, (bt['top'], bt2['top']))
        check('v1.1.3 하단 · 본문 아래 여백도 96+24', bt2['mainPadB'] == '120px', bt2)
        check('v1.1.3 하단 · 토스트도 inset 반영', bt2['toastBottom'] == '108px', bt2)
        pg.evaluate("() => document.documentElement.style.removeProperty('--app-bottom-inset')")
        pg.wait_for_timeout(120)
        bt3 = pg.evaluate("""() => { const cs = getComputedStyle(document.querySelector('.tabbar'));
          return { padB: cs.paddingBottom, vh: innerHeight,
            bottom: +document.querySelector('.tabbar').getBoundingClientRect().bottom.toFixed(1) }; }""")
        check('v1.1.3 하단 · inset 없으면 원래대로(7px)', bt3['padB'] == '7px' and abs(bt3['bottom'] - bt3['vh']) <= 1, bt3)
        css_src = (ROOT / 'index.html').read_text(encoding='utf-8')
        check('v1.1.3 하단 · CSS 가 env() 대신 --app-bottom-inset 폴백 사용',
              'var(--app-bottom-inset, env(safe-area-inset-bottom' in css_src and
              'calc(7px + var(--bottom-inset))' in css_src and
              'calc(7px + env(safe-area-inset-bottom' not in css_src)

        # ③ `⚙ 분류` — 가로 스크롤 영역 밖 고정 슬롯
        cp = pg.evaluate("""() => {
          const R = el => el.getBoundingClientRect();
          const box = document.getElementById('catChips');
          const btn = document.querySelector('.cat-row > .chip.cat-manage');
          const cs = btn ? getComputedStyle(btn) : {};
          const chips = box ? [...box.querySelectorAll('.chip')] : [];
          const last = chips.length ? R(chips[chips.length - 1]) : null;
          return { inChips: !!document.getElementById('catChips').querySelector('.chip.cat-manage'),
            btnLeft: btn ? +R(btn).left.toFixed(1) : null, btnRight: btn ? +R(btn).right.toFixed(1) : null,
            btnTop: btn ? +R(btn).top.toFixed(1) : null, btnH: btn ? +R(btn).height.toFixed(1) : null,
            boxLeft: +R(box).left.toFixed(1), boxRight: +R(box).right.toFixed(1),
            boxTop: +R(box).top.toFixed(1), boxH: +R(box).height.toFixed(1),
            lastRight: last ? +last.right.toFixed(1) : null,
            bg: cs.backgroundColor || '', pos: cs.position || '', z: cs.zIndex || '',
            clip: getComputedStyle(box).overflowX,
            scrollable: box.scrollWidth > box.clientWidth + 1,
            mask: getComputedStyle(box).maskImage || getComputedStyle(box).webkitMaskImage || '' };
        }""")
        check('v1.1.3 분류 · ⚙ 분류가 스크롤 영역(data)에 없음', cp['inChips'] == False, cp)
        check('v1.1.3 분류 · 칩 줄과 버튼 사이 6px 간격', 4 <= cp['btnLeft'] - cp['boxRight'] <= 10, cp)
        check('v1.1.3 분류 · 버튼이 칩 줄을 침범하지 않음', cp['btnLeft'] >= cp['boxRight'], cp)
        check('v1.1.3 분류 · 칩 줄은 넘치는 부분을 잘라냄', cp['clip'] in ('auto', 'scroll', 'hidden'), cp['clip'])
        check('v1.1.3 분류 · 넘친 칩은 잘려서 버튼과 안 겹침', cp['boxRight'] <= cp['btnLeft'] and (cp['lastRight'] or 0) > cp['boxRight'] + 1, cp)
        check('v1.1.3 분류 · 버튼 배경 불투명', cp['bg'].startswith('rgb(') and 'rgba' not in cp['bg'], cp['bg'])
        check('v1.1.3 분류 · 버튼이 칩 줄과 같은 줄·높이', abs((cp['btnTop'] + cp['btnH'] / 2) - (cp['boxTop'] + cp['boxH'] / 2)) <= 1.5, cp)
        cp2 = pg.evaluate("""() => {
          const R = el => el.getBoundingClientRect();
          const box = document.getElementById('catChips');
          box.scrollLeft = box.scrollWidth;
          const btn = document.querySelector('.cat-row > .chip.cat-manage');
          const chips = [...box.querySelectorAll('.chip')];
          const last = chips.length ? R(chips[chips.length - 1]) : null;
          return { scrolled: Math.round(box.scrollLeft),
            lastRight: last ? +last.right.toFixed(1) : null,
            boxRight: +R(box).right.toFixed(1), btnLeft: +R(btn).left.toFixed(1) };
        }""")
        check('v1.1.3 분류 · 끝까지 밀어도 칩이 버튼 뒤로 안 나옴',
              cp2['scrolled'] > 20 and cp2['lastRight'] <= cp2['boxRight'] + 1 and cp2['boxRight'] <= cp2['btnLeft'], cp2)
        pg.evaluate("() => { document.getElementById('catChips').scrollLeft = 0; }")
        pg.wait_for_timeout(120)
        pg.click('.cat-row > .chip.cat-manage'); pg.wait_for_timeout(450)
        check('v1.1.3 분류 · ⚙ 분류 → 설정 열림', visible(pg.locator('#settingsSheet')))
        check('v1.1.3 분류 · ⚙ 분류 → 분류 카드', visible(pg.locator('#catsCard')))
        pg.click('[data-act="close-settings"]'); pg.wait_for_timeout(300)
        check('v1.1.3 분류 · 설정 닫힘', not visible(pg.locator('#settingsSheet')))

        # 360px 에서도 세 수정이 유지되고 가로 스크롤이 없다
        vp(pg, 360, 780)
        pg.wait_for_timeout(300)
        sm = pg.evaluate("""() => {
          const R = el => el.getBoundingClientRect();
          const box = document.getElementById('catChips'); const btn = document.querySelector('.cat-row > .chip.cat-manage');
          return { noHScroll: document.documentElement.scrollWidth <= innerWidth + 1,
            gap: +(R(btn).left - R(box).right).toFixed(1),
            tabBottom: +R(document.querySelector('.tabbar')).bottom.toFixed(1), vh: innerHeight,
            topGap: +(R(document.querySelector('.dday-head')).top - R(document.querySelector('.topbar')).bottom).toFixed(1) };
        }""")
        check('v1.1.3 360 · 가로 스크롤 없음', sm['noHScroll'], sm)
        check('v1.1.3 360 · ⚙ 분류 간격 유지', 4 <= sm['gap'] <= 10, sm)
        check('v1.1.3 360 · 탭 바 바닥 밀착', abs(sm['tabBottom'] - sm['vh']) <= 1, sm)
        check('v1.1.3 360 · 상단 여백 유지', sm['topGap'] >= 10, sm)
        no_toast(pg); pg.screenshot(path=str(SHOTS / '23-v113-360.png'))
        vp(pg, 390, 844)
        pg.wait_for_timeout(300)
        no_toast(pg); pg.screenshot(path=str(SHOTS / '24-v113-390.png'))
        pg.click('#themeBtn'); pg.click('#themeBtn'); pg.wait_for_timeout(350)
        no_toast(pg); pg.screenshot(path=str(SHOTS / '25-v113-dark.png'))
        pg.click('#themeBtn'); pg.wait_for_timeout(200)
        # ================================================ v1.1.4
        section('v1.1.4 · 아이들 설정 (0~5명 · 개별 이름)')
        reset(pg)
        vp(pg, 390, 844)
        clear_console()
        check('v1.1.4 기본 아이 0명', pg.evaluate("() => App.state().settings.children.length") == 0)
        check('v1.1.4 기본 사람 4명', pg.evaluate("() => App.state().people.map(p => p.key).join(',')") == 'a,b,together,kids',
              pg.evaluate("() => App.state().people.map(p => p.key)"))
        pg.click('#settingsBtn'); pg.wait_for_timeout(450)
        check('v1.1.4 👶 아이들 설정 카드', visible(pg.locator('#kidsCard')))
        check('v1.1.4 아이 수 버튼 6개(없음+1~5)', pg.locator('#kidsCard .kid-count button').count() == 6,
              pg.locator('#kidsCard .kid-count button').count())
        check('v1.1.4 이름 줄 5개', pg.locator('#kidRows .kid-row').count() == 5)
        check('v1.1.4 처음엔 이름 줄 숨김', pg.locator('#kidRows .kid-row:visible').count() == 0,
              pg.locator('#kidRows .kid-row:visible').count())
        pg.click('#kidsCard .kid-count [data-val="2"]'); pg.wait_for_timeout(200)
        check('v1.1.4 2명 선택 → 이름 줄 2개', pg.locator('#kidRows .kid-row:visible').count() == 2)
        check('v1.1.4 아이 수 hidden 값', pg.evaluate("() => document.getElementById('fChildCount').value") == '2')
        check('v1.1.4 첫째/둘째 라벨', '첫째 이름' in pg.locator('#kidRows').inner_text() and '둘째 이름' in pg.locator('#kidRows').inner_text())
        pg.fill('#kidName1', '하준'); pg.fill('#kidName2', '서연')
        pg.click('[data-act="save-children"]'); pg.wait_for_timeout(700)
        check('v1.1.4 이름 저장 → 설정', pg.evaluate("() => App.state().settings.children.join(',')") == '하준,서연',
              pg.evaluate("() => App.state().settings.children"))
        check('v1.1.4 사람 목록에 개별 아이', pg.evaluate("() => App.state().people.map(p => p.key + ':' + p.label).join(',')") == 'a:진현,b:자기,together:함께,kids:아이들,k1:하준,k2:서연',
              pg.evaluate("() => App.state().people.map(p => p.key + ':' + p.label)"))
        check('v1.1.4 아이들 묶음 유지', 'kids' in pg.evaluate("() => App.state().people.map(p => p.key)"))
        check('v1.1.4 개별 아이는 👶', pg.evaluate("() => App.state().people.filter(p => p.key === 'k1')[0].emoji") == '👶')
        check('v1.1.4 카드 입력값에 이름 반영', pg.evaluate("() => [document.getElementById('kidName1').value, document.getElementById('kidName2').value].join(',')") == '하준,서연',
              pg.evaluate("() => [document.getElementById('kidName1').value, document.getElementById('kidName2').value]"))
        check('v1.1.6 사람 카드 없음(아이 2명이어도)', pg.locator('#peopleCard').count() == 0)
        check('v1.1.6 ＋ 사람 추가 없음', pg.locator('[data-act="person-add"]').count() == 0)
        check('v1.1.6 아이들은 👶 아이들 설정에서 관리', visible(pg.locator('#kidsCard')))
        pg.click('[data-act="close-settings"]'); pg.wait_for_timeout(350)
        check('v1.1.4 일정 담당 칩 6개', pg.locator('#whoChips .chip').count() == 6, pg.locator('#whoChips').inner_text())
        check('v1.1.4 칩에 개별 아이', '하준' in pg.locator('#whoChips').inner_text() and '서연' in pg.locator('#whoChips').inner_text())
        check('v1.1.4 칩에 아이들 묶음', '아이들' in pg.locator('#whoChips').inner_text())

        # 아이 수 줄이기 → 그 아이 담당은 아이들로
        pg.evaluate("""() => { const s = App.state(); s.events.push({ id: 'qa-k2', date: '2026-12-18', end: '', time: '', title: '둘째 준비물', cat: 'etc', who: 'k2', memo: '', createdAt: new Date().toISOString(), updatedAt: new Date().toISOString() }); App.renderCalendar(); }""")
        pg.click('#settingsBtn'); pg.wait_for_timeout(400)
        pg.click('#kidsCard .kid-count [data-val="1"]'); pg.wait_for_timeout(150)
        check('v1.1.4 1명 선택 → 줄 1개', pg.locator('#kidRows .kid-row:visible').count() == 1)
        pg.click('[data-act="save-children"]'); pg.wait_for_timeout(650)
        check('v1.1.4 줄인 아이 사람 목록에서 제거', pg.evaluate("() => App.state().people.map(p => p.key).join(',')") == 'a,b,together,kids,k1')
        check('v1.1.4 줄인 아이 담당 → 아이들', pg.evaluate("() => App.state().events.find(e => e.id === 'qa-k2').who") == 'kids',
              pg.evaluate("() => App.state().events.find(e => e.id === 'qa-k2').who"))
        check('v1.1.4 남은 아이 이름 유지', pg.evaluate("() => App.state().settings.children[0]") == '하준')
        # 다시 2명
        pg.click('#kidsCard .kid-count [data-val="2"]'); pg.wait_for_timeout(120)
        pg.fill('#kidName2', '서연')
        pg.click('[data-act="save-children"]'); pg.wait_for_timeout(650)
        check('v1.1.4 2명 복원', pg.evaluate("() => App.state().people.map(p => p.key).join(',')") == 'a,b,together,kids,k1,k2')
        pg.click('#kidsCard .kid-count [data-val="0"]'); pg.wait_for_timeout(120)
        pg.click('[data-act="save-children"]'); pg.wait_for_timeout(600)
        check('v1.1.4 0명 저장 → 사람 4명', pg.evaluate("() => App.state().people.map(p => p.key).join(',')") == 'a,b,together,kids')
        check('v1.1.4 0명에도 아이들 묶음', 'kids' in pg.evaluate("() => App.state().people.map(p => p.key)"))
        check('v1.1.4 아이 수 0 버튼 켜짐', 'on' in (pg.locator('#kidsCard .kid-count [data-val="0"]').get_attribute('class') or ''))
        # 다시 2명 (이후 검사용)
        pg.click('#kidsCard .kid-count [data-val="2"]'); pg.wait_for_timeout(120)
        pg.fill('#kidName1', '하준'); pg.fill('#kidName2', '서연')
        pg.click('[data-act="save-children"]'); pg.wait_for_timeout(650)
        check('v1.1.4 2명 재설정', pg.evaluate("() => App.state().settings.children.join(',')") == '하준,서연')
        # 아이 이름 바꾸기 — 👶 아이들 설정에서 바꾸면 사람 목록·담당 칩에도 바로 반영된다
        pg.click('#kidsCard .kid-count [data-val="2"]'); pg.wait_for_timeout(150)
        pg.fill('#kidName1', '하준'); pg.fill('#kidName2', '서연이')
        pg.click('[data-act="save-children"]'); pg.wait_for_timeout(700)
        check('v1.1.4 아이 이름 수정 → 설정', pg.evaluate("() => App.state().settings.children[1]") == '서연이',
              pg.evaluate("() => App.state().settings.children"))
        check('v1.1.4 아이 이름 수정 → 사람 목록', pg.evaluate("() => App.state().people.find(p => p.key === 'k2').label") == '서연이')
        pg.fill('#kidName2', '서연')
        pg.click('[data-act="save-children"]'); pg.wait_for_timeout(650)
        check('v1.1.4 아이 이름 되돌리기', pg.evaluate("() => App.state().settings.children[1]") == '서연')
        pg.click('[data-act="close-settings"]'); pg.wait_for_timeout(350)
        check('v1.1.6 아이 이름이 담당 칩에도', '서연' in pg.locator('#whoChips').inner_text(), pg.locator('#whoChips').inner_text())
        no_toast(pg); pg.screenshot(path=str(SHOTS / '26-v114-kids.png'))

        # 새로고침 후 유지 — 저장된 JSON에서 개별 아이 복원
        pg.reload(wait_until='networkidle'); pg.wait_for_timeout(650)
        check('v1.1.4 새로고침 후 아이 설정 유지', pg.evaluate("() => App.state().settings.children.join(',')") == '하준,서연')
        check('v1.1.4 새로고침 후 사람에 아이 유지', pg.evaluate("() => App.state().people.map(p => p.key).join(',')") == 'a,b,together,kids,k1,k2',
              pg.evaluate("() => App.state().people.map(p => p.key)"))
        check('v1.1.4 새로고침 후 담당 칩 유지', '하준' in pg.locator('#whoChips').inner_text() and '서연' in pg.locator('#whoChips').inner_text())

        section('v1.1.4 · 담당 다중 선택 — 일정 · 할일 · 메모 · 리뷰 · 사진')
        # 일정 — 모달 칩 다중
        pg.evaluate("() => App.openEventModal({ date: '2026-12-16' })"); pg.wait_for_timeout(300)
        check('v1.1.4 일정 모달 담당 칩 6개', pg.locator('#modalBody .who-picker .chip').count() == 6,
              pg.locator('#modalBody .who-picker .chip').count())
        check('v1.1.4 일정 모달 기본 선택 없음', pg.evaluate("() => document.getElementById('fWho').value") == '')
        pg.fill('#fTitle', '다중 담당 일정')
        pg.click('#modalBody .who-picker [data-val="b"]')
        pg.click('#modalBody .who-picker [data-val="k2"]')
        pg.wait_for_timeout(120)
        check('v1.1.4 칩 두 개 켜짐', pg.locator('#modalBody .who-picker .chip.on').count() == 2,
              pg.locator('#modalBody .who-picker .chip.on').count())
        check('v1.1.4 칩 토글 hidden 값', pg.evaluate("() => document.getElementById('fWho').value") == 'b,k2',
              pg.evaluate("() => document.getElementById('fWho').value"))
        pg.click('#modalBody .who-picker [data-val="b"]'); pg.wait_for_timeout(100)
        check('v1.1.4 다시 누르면 해제', pg.evaluate("() => document.getElementById('fWho').value") == 'k2')
        pg.click('#modalBody .who-picker [data-val="b"]'); pg.wait_for_timeout(100)
        pg.click('#modalForm .primary-btn'); pg.wait_for_timeout(450)
        qa_ev = pg.evaluate("() => App.state().events.find(e => e.title === '다중 담당 일정')")
        check('v1.1.4 일정 다중 담당 저장(배열)', isinstance(qa_ev.get('who'), list) and sorted(qa_ev['who']) == ['b', 'k2'], qa_ev.get('who'))
        check('v1.1.4 일정 배지 두 이름', '자기' in pg.locator('#dayPanel').inner_text() and '서연' in pg.locator('#dayPanel').inner_text(),
              pg.locator('#dayPanel').inner_text()[:120])
        # 사람별 필터 — 한 명이라도 포함되면 보인다
        pg.click('#whoChips [data-who="b"]'); pg.wait_for_timeout(300)
        check('v1.1.4 자기 필터에 다중 일정', '다중 담당 일정' in pg.locator('#dayPanel').inner_text())
        pg.click('#whoChips [data-who="b"]'); pg.wait_for_timeout(150)
        pg.click('#whoChips [data-who="k2"]'); pg.wait_for_timeout(300)
        check('v1.1.4 둘째 필터에 다중 일정', '다중 담당 일정' in pg.locator('#dayPanel').inner_text())
        pg.click('#whoChips [data-who="k2"]'); pg.wait_for_timeout(150)
        pg.click('#whoChips [data-who="a"]'); pg.wait_for_timeout(300)
        check('v1.1.4 포함 안 된 사람 필터엔 없음', '다중 담당 일정' not in pg.locator('#dayPanel').inner_text(),
              pg.locator('#dayPanel').inner_text()[:120])
        pg.click('#whoChips [data-who="a"]'); pg.wait_for_timeout(150)

        # 아이들 필터 — 묶음 + 개별 아이
        pg.evaluate("() => App.openEventModal({ date: '2026-12-17' })"); pg.wait_for_timeout(250)
        pg.fill('#fTitle', '아이들 묶음 일정')
        pg.click('#modalBody .who-picker [data-val="kids"]')
        pg.click('#modalForm .primary-btn'); pg.wait_for_timeout(400)
        pg.evaluate("() => { App.ui.selected = '2026-12-16'; App.renderCalendar(); }"); pg.wait_for_timeout(250)
        pg.click('#whoChips [data-who="kids"]'); pg.wait_for_timeout(300)
        check('v1.1.4 아이들 필터 = 개별 아이 일정', '다중 담당 일정' in pg.locator('#dayPanel').inner_text(),
              pg.locator('#dayPanel').inner_text()[:120])
        pg.evaluate("() => { App.ui.selected = '2026-12-17'; App.renderCalendar(); }"); pg.wait_for_timeout(300)
        check('v1.1.4 아이들 필터 = 아이들 묶음 일정', '아이들 묶음 일정' in pg.locator('#dayPanel').inner_text(),
              pg.locator('#dayPanel').inner_text()[:120])
        pg.click('#whoChips [data-who="kids"]'); pg.wait_for_timeout(150)
        pg.evaluate("() => { App.ui.selected = '2026-12-17'; App.renderCalendar(); }"); pg.wait_for_timeout(200)
        pg.click('#whoChips [data-who="k1"]'); pg.wait_for_timeout(350)
        check('v1.1.4 첫째 필터엔 아이들 묶음 없음', '아이들 묶음 일정' not in pg.locator('#dayPanel').inner_text(),
              pg.locator('#dayPanel').inner_text()[:120])
        pg.click('#whoChips [data-who="k1"]'); pg.wait_for_timeout(250)

        # 할일 — 빠른 추가 칩 다중
        pg.click('.tabbar [data-tab="todo"]'); pg.wait_for_timeout(350)
        check('v1.1.4 빠른 추가 담당 칩 6개', pg.locator('#todoWhoBox .chip').count() == 6, pg.locator('#todoWhoBox').inner_text())
        pg.fill('#todoInput', '다중 담당 할일')
        pg.click('#todoWhoBox [data-val="b"]')
        pg.click('#todoWhoBox [data-val="k1"]'); pg.wait_for_timeout(120)
        check('v1.1.4 빠른 추가 다중 선택', pg.evaluate("() => document.getElementById('todoWho').value") == 'b,k1')
        pg.click('#todoForm button[type="submit"]'); pg.wait_for_timeout(450)
        qa_td = pg.evaluate("() => App.state().todos.find(t => t.text === '다중 담당 할일')")
        check('v1.1.4 할일 다중 담당 저장(배열)', isinstance(qa_td.get('who'), list) and sorted(qa_td['who']) == ['b', 'k1'], qa_td.get('who'))
        check('v1.1.4 할일 배지 두 이름', '자기' in pg.locator('#todoList .todo-item', has_text='다중 담당 할일').inner_text() and
              '하준' in pg.locator('#todoList .todo-item', has_text='다중 담당 할일').inner_text(),
              pg.locator('#todoList .todo-item', has_text='다중 담당 할일').inner_text())
        pg.click('#todoWhoFilter [data-who="k1"]'); pg.wait_for_timeout(250)
        check('v1.1.4 할일 첫째 필터', pg.locator('#todoList .todo-item').count() == 1 and '다중 담당 할일' in pg.locator('#todoList').inner_text())
        pg.click('#todoWhoFilter [data-who="kids"]'); pg.wait_for_timeout(250)
        check('v1.1.4 할일 아이들 필터 = 개별 아이', '다중 담당 할일' in pg.locator('#todoList').inner_text())
        pg.click('#todoWhoFilter [data-who="all"]'); pg.wait_for_timeout(200)
        # 할일 수정 모달 다중
        pg.locator('#todoList .todo-item', has_text='다중 담당 할일').locator('[data-act="edit-todo"]').click(); pg.wait_for_timeout(300)
        check('v1.1.4 수정 모달 기존 두 명 선택', pg.evaluate("() => document.getElementById('fWho').value") == 'b,k1',
              pg.evaluate("() => document.getElementById('fWho').value"))
        pg.click('#modalBody .who-picker [data-val="together"]'); pg.wait_for_timeout(100)
        pg.click('#modalForm .primary-btn'); pg.wait_for_timeout(400)
        qa_td2 = pg.evaluate("() => App.state().todos.find(t => t.text === '다중 담당 할일')")
        check('v1.1.4 수정 모달 세 명 저장', isinstance(qa_td2.get('who'), list) and len(qa_td2['who']) == 3, qa_td2.get('who'))

        # 메모 — 사람·대상 태그
        pg.click('.tabbar [data-tab="memo"]'); pg.wait_for_timeout(350)
        check('v1.1.4 메모 사람 필터 칩', pg.locator('#noteWhoChips .chip').count() == 7, pg.locator('#noteWhoChips').inner_text())
        pg.click('[data-act="add-note"]'); pg.wait_for_timeout(300)
        check('v1.1.4 메모 모달 사람 태그 칩', pg.locator('#modalBody .who-picker .chip').count() == 6)
        pg.fill('#fBody', '하준 유치원 준비물')
        pg.click('#modalBody .who-picker [data-val="k1"]')
        pg.click('#modalBody .who-picker [data-val="kids"]')
        pg.click('#modalForm .primary-btn'); pg.wait_for_timeout(450)
        qa_nt = pg.evaluate("() => App.state().notes.find(n => n.body === '하준 유치원 준비물')")
        check('v1.1.4 메모 사람 태그 저장', isinstance(qa_nt.get('who'), list) and sorted(qa_nt['who']) == ['k1', 'kids'], qa_nt.get('who'))
        check('v1.1.4 메모 카드 태그 배지', pg.locator('#memoList .memo-tags .badge').count() >= 2, pg.locator('#memoList').inner_text()[:100])
        pg.click('#noteWhoChips [data-who="kids"]'); pg.wait_for_timeout(300)
        check('v1.1.4 메모 아이들 필터', '하준 유치원 준비물' in pg.locator('#memoList').inner_text())
        pg.click('#noteWhoChips [data-who="k1"]'); pg.wait_for_timeout(250)
        check('v1.1.4 메모 첫째 필터', '하준 유치원 준비물' in pg.locator('#memoList').inner_text())
        pg.click('#noteWhoChips [data-who="all"]'); pg.wait_for_timeout(200)

        # 리뷰 — 기록한 사람 다중
        pg.click('.tabbar [data-tab="review"]'); pg.wait_for_timeout(350)
        pg.click('[data-act="add-review"]'); pg.wait_for_timeout(300)
        pg.fill('#fTitle', '다중 리뷰 식당')
        check('v1.1.4 리뷰 기록자 칩 6개', pg.locator('#modalBody .who-picker .chip').count() == 6)
        pg.click('#modalBody .who-picker [data-val="b"]')
        pg.click('#modalBody .who-picker [data-val="k2"]')
        pg.click('#modalForm .primary-btn'); pg.wait_for_timeout(450)
        qa_rv = pg.evaluate("() => App.state().reviews.find(r => r.title === '다중 리뷰 식당')")
        check('v1.1.4 리뷰 기록자 다중 저장', isinstance(qa_rv.get('author'), list) and sorted(qa_rv['author']) == ['b', 'k2'], qa_rv.get('author'))
        check('v1.1.4 리뷰 카드 기록 배지', all(x in pg.locator('#reviewList .rv', has_text='다중 리뷰 식당').inner_text() for x in ['자기', '서연', '기록']),
              pg.locator('#reviewList .rv', has_text='다중 리뷰 식당').inner_text()[:120])

        # 사진 — 올린 사람·태그 다중
        pg.evaluate("() => App.test.setPhoto({ fileId: 'qa-photo-1', name: 'qa-photo.jpg', by: ['b', 'k1'], takenAt: '2026-12-01' })")
        pg.wait_for_timeout(300)
        pg.click('.tabbar [data-tab="photos"]'); pg.wait_for_timeout(350)
        check('v1.1.4 사진 필터 칩에 개별 아이', '하준' in pg.locator('#photoChips').inner_text(), pg.locator('#photoChips').inner_text())
        pg.click('#photoChips [data-val="k1"]'); pg.wait_for_timeout(350)
        check('v1.1.4 사진 첫째 필터', pg.locator('.photo-cell').count() == 1, pg.locator('.photo-cell').count())
        pg.click('#photoChips [data-val="all"]'); pg.wait_for_timeout(200)
        pg.evaluate("() => App.test.openLightbox(App.state().photos.find(p => p.fileId === 'qa-photo-1').id)")
        pg.wait_for_timeout(250)
        check('v1.1.4 사진 라이트박스 두 이름', '자기' in pg.locator('#lbMeta').inner_text() and '하준' in pg.locator('#lbMeta').inner_text(),
              pg.locator('#lbMeta').inner_text())
        pg.click('[data-act="lb-edit"]'); pg.wait_for_timeout(300)
        check('v1.1.4 사진 모달 태그 두 명', pg.evaluate("() => document.getElementById('fBy').value") == 'b,k1',
              pg.evaluate("() => document.getElementById('fBy').value"))
        pg.click('[data-act="close-modal"]'); pg.wait_for_timeout(150)
        pg.click('[data-act="lb-close"]'); pg.wait_for_timeout(150)

        # 통합 검색 — 사람 이름으로
        check('v1.1.4 검색 · 개별 아이 이름', len(pg.evaluate("() => CoupleCore.searchAll(App.state(), '서연', 'all')")) >= 1)
        check('v1.1.4 검색 · 메모 태그', len(pg.evaluate("() => CoupleCore.searchAll(App.state(), '하준', 'note')")) >= 1)
        check('v1.1.4 필터 도우미 · 아이들 묶음', pg.evaluate("() => [CoupleCore.whoMatches('kids','kids'), CoupleCore.whoMatches(['k2'],'kids'), CoupleCore.whoMatches(['k1','b'],'b'), CoupleCore.whoMatches('kids','k1')]") == [True, True, True, False],
              pg.evaluate("() => [CoupleCore.whoMatches('kids','kids'), CoupleCore.whoMatches(['k2'],'kids'), CoupleCore.whoMatches(['k1','b'],'b'), CoupleCore.whoMatches('kids','k1')]"))
        no_toast(pg); pg.screenshot(path=str(SHOTS / '27-v114-multi.png'), full_page=True)

        section('v1.1.4 · 데이터 호환 · 동기화 병합')
        legacy114 = pg.evaluate("""() => {
          const C = CoupleCore;
          const d = C.normalizeData({ version: 2, meta: { updatedAt: '2026-12-01T00:00:00Z' },
            settings: { personA: '진현', personB: '희연', personKids: '아이들' },
            events: [{ id: 'e1', date: '2026-12-01', title: '옛 일정', who: 'b' }],
            todos: [{ id: 't1', text: '옛 할일', who: 'kids' }],
            reviews: [{ id: 'r1', title: '옛 리뷰', cat: 'cafe', author: 'b' }],
            photos: [{ id: 'p1', fileId: 'oldfile1', by: 'b' }],
            notes: [{ id: 'n1', body: '옛 메모' }] });
          return { children: d.settings.children, people: d.people.map(p => p.key),
            evWho: d.events[0].who, tdWho: d.todos[0].who, rvWho: d.reviews[0].author,
            phWho: d.photos[0].by, ntWho: d.notes[0].who };
        }""")
        check('v1.1.4 옛 데이터 · 아이 설정 없음', legacy114['children'] == [] and legacy114['people'] == ['a', 'b', 'together', 'kids'], legacy114)
        check('v1.1.4 옛 데이터 · 단일 who 문자열 그대로', legacy114['evWho'] == 'b' and legacy114['tdWho'] == 'kids', (legacy114['evWho'], legacy114['tdWho']))
        check('v1.1.4 옛 데이터 · 리뷰/사진/메모', legacy114['rvWho'] == 'b' and legacy114['phWho'] == 'b' and legacy114['ntWho'] == '', legacy114)
        norm114 = pg.evaluate("""() => {
          const C = CoupleCore;
          const d = C.normalizeData({ settings: { children: ['하준', '서연', ''] },
            todos: [{ id: 't1', text: '배열', who: ['b', 'k2'] }, { id: 't2', text: '모름', who: ['zz', 'b'] }, { id: 't3', text: '없음', who: ['zz'] }] });
          return { children: d.settings.children, people: d.people.map(p => p.key + ':' + p.label),
            t1: d.todos[0].who, t2: d.todos[1].who, t3: d.todos[2].who };
        }""")
        check('v1.1.4 정규화 · 빈 아이 이름 기본값', norm114['children'] == ['하준', '서연', '셋째'], norm114['children'])
        check('v1.1.4 정규화 · 아이가 사람에 들어감', 'k2:서연' in norm114['people'] and 'k3:셋째' in norm114['people'], norm114['people'])
        check('v1.1.4 정규화 · 다중 배열 유지', norm114['t1'] == ['b', 'k2'], norm114['t1'])
        check('v1.1.4 정규화 · 모르는 사람 제거', norm114['t2'] == 'b', norm114['t2'])
        check('v1.1.4 정규화 · 전부 모르면 함께', norm114['t3'] == 'together', norm114['t3'])
        merge114 = pg.evaluate("""() => {
          const C = CoupleCore;
          const local = C.normalizeData({ settings: { children: ['하준', '서연'] },
            meta: { updatedAt: '2026-12-05T05:00:00Z', settingsUpdatedAt: '2026-12-05T05:00:00Z', peopleUpdatedAt: '2026-12-05T05:00:00Z' },
            events: [{ id: 'e1', date: '2026-12-18', title: '둘째', cat: 'etc', who: ['k2', 'b'], updatedAt: '2026-12-05T05:00:00Z' },
                     { id: 'e2', date: '2026-12-19', title: '둘째만', cat: 'etc', who: ['k2'], updatedAt: '2026-12-05T05:00:00Z' }],
            todos: [{ id: 't1', text: '둘', who: ['a', 'b'], updatedAt: '2026-12-05T05:00:00Z' }] });
          const remote = C.normalizeData({ settings: { children: ['하준'] },
            meta: { updatedAt: '2026-12-06T05:00:00Z', settingsUpdatedAt: '2026-12-06T05:00:00Z', peopleUpdatedAt: '2026-12-06T05:00:00Z' } });
          const out = C.mergeState(local, remote);
          return { children: out.settings.children, keys: out.people.map(p => p.key), labels: out.people.map(p => p.key + ':' + p.label),
            evWho: out.events[0].who, evWho2: out.events[1].who, tdWho: out.todos[0].who };
        }""")
        check('v1.1.4 병합 · 아이 설정은 최신 설정', merge114['children'] == ['하준'], merge114['children'])
        check('v1.1.4 병합 · 사람 목록에 아이 반영', merge114['labels'] == ['a:진현', 'b:자기', 'together:함께', 'kids:아이들', 'k1:하준'], merge114['labels'])
        check('v1.1.4 병합 · 사라진 아이만 빼고 나머지 유지', merge114['evWho'] == 'b', merge114['evWho'])
        check('v1.1.4 병합 · 사라진 아이만 있던 담당 → 아이들', merge114['evWho2'] == 'kids', merge114['evWho2'])
        check('v1.1.4 병합 · 다중 담당 유지', merge114['tdWho'] == ['a', 'b'], merge114['tdWho'])

        # 동기화 업로드 JSON에 아이 설정·사람 포함
        ctx.route('https://ltksbnrgvqwjfqdrcmjf.supabase.co/**', supa.handle)
        pg.click('#settingsBtn'); pg.wait_for_timeout(400)
        pg.fill('#syncEmail', 'kids114@test.dev')
        pg.fill('#syncPassword', 'secret123')
        pg.click('[data-act="sync-signup"]')
        for _ in range(70):
            if supa.row and supa.row.get('data', {}).get('settings', {}).get('children'):
                break
            pg.wait_for_timeout(250)
        up114 = (supa.row or {}).get('data', {})
        check('v1.1.4 업로드 JSON · 아이 설정', up114.get('settings', {}).get('children') == ['하준', '서연'],
              up114.get('settings', {}).get('children'))
        check('v1.1.4 업로드 JSON · 사람에 개별 아이', 'k1' in [p.get('key') for p in up114.get('people', [])] and 'k2' in [p.get('key') for p in up114.get('people', [])],
              [p.get('key') for p in up114.get('people', [])])
        if visible(pg.locator('#settingsSheet')):
            pg.click('[data-act="close-settings"]'); pg.wait_for_timeout(300)

        # 360 · 다크 · 오류
        vp(pg, 360, 800); pg.wait_for_timeout(350)
        check('v1.1.4 360 · 가로 스크롤 없음', pg.evaluate("() => document.documentElement.scrollWidth <= window.innerWidth + 1"),
              pg.evaluate("() => [document.documentElement.scrollWidth, window.innerWidth]"))
        pg.click('.tabbar [data-tab="todo"]'); pg.wait_for_timeout(300)
        check('v1.1.4 360 · 담당 칩 줄바꿈', pg.evaluate("() => document.getElementById('todoWhoBox').getBoundingClientRect().height") > 20)
        pg.click('#settingsBtn'); pg.wait_for_timeout(400)
        check('v1.1.4 360 · 아이들 카드 넘침 없음', pg.evaluate("""() => {
          const el = document.getElementById('kidsCard'); const R = el.getBoundingClientRect();
          return R.right <= window.innerWidth + 1 && R.left >= -1 && el.scrollWidth <= el.clientWidth + 2;
        }"""))
        pg.click('[data-act="close-settings"]'); pg.wait_for_timeout(250)
        no_toast(pg); pg.screenshot(path=str(SHOTS / '28-v114-360.png'), full_page=True)
        vp(pg, 390, 844); pg.wait_for_timeout(250)
        pg.click('#themeBtn'); pg.click('#themeBtn'); pg.wait_for_timeout(350)
        no_toast(pg); pg.screenshot(path=str(SHOTS / '29-v114-dark.png'))
        pg.click('#themeBtn'); pg.wait_for_timeout(250)
        pg.click('.tabbar [data-tab="calendar"]'); pg.wait_for_timeout(250)
        check('v1.1.4 콘솔 오류 없음', len(app_errors()) == 0, app_errors()[:3])

        # ------------------------------------------------ v1.1.7 · 분류 색 24색 팔레트
        section('v1.1.7 · 분류 색 24색 팔레트')
        reset(pg)
        vp(pg, 390, 844)
        clear_console()
        PAL = pg.evaluate("() => CoupleCore.CAT_PALETTE.map(p => [p.id, p.label, p.light, p.dark])")
        check('v1.1.7 · 24색 팔레트', len(PAL) == 24, len(PAL))
        check('v1.1.7 · ID·순서가 다른 앱과 같음',
              [p[0] for p in PAL] == 'blue,green,rose,violet,amber,teal,red,coral,orange,yellow,lime,mint,forest,aqua,sky,indigo,navy,purple,plum,magenta,pink,brown,slate,gray'.split(','),
              [p[0] for p in PAL])
        LIGHT24 = ','.join(['#5A689A', '#487A68', '#9A4A60', '#6C5A98', '#966E2E', '#2C6C78', '#C0392B', '#BC563A',
                            '#AC6019', '#8D7017', '#637C1F', '#2C8267', '#2E7A4E', '#237E84', '#3976BE', '#4A4EA8',
                            '#2B3A6B', '#7A4AA8', '#8E3F86', '#A83A99', '#B8437E', '#8A5A34', '#5A667A', '#70747B'])
        check('v1.1.7 · 대표색 24개 일치', ','.join(p[2] for p in PAL) == LIGHT24, ','.join(p[2] for p in PAL))
        check('v1.1.7 · 색마다 이름표', all(p[1] for p in PAL) and len(set(p[1] for p in PAL)) == 24, [p[1] for p in PAL])
        check('v1.1.7 · 라이트 대표색 흰 글자 대비 4.5 이상(막대·배지)',
              pg.evaluate("() => CoupleCore.CAT_PALETTE.every(p => CoupleCore.contrast(p.light, '#FFFFFF') >= 4.5)"),
              pg.evaluate("() => CoupleCore.CAT_PALETTE.map(p => p.id + ':' + CoupleCore.contrast(p.light, '#FFFFFF').toFixed(2))"))
        check('v1.1.7 · 다크 톤은 라이트보다 밝고 진한 글자와 4.5 이상',
              pg.evaluate("() => CoupleCore.CAT_PALETTE.every(p => CoupleCore.lum(p.dark) > CoupleCore.lum(p.light) && CoupleCore.contrast(p.dark, '#1B1620') >= 4.5)"),
              pg.evaluate("() => CoupleCore.CAT_PALETTE.map(p => p.id + ':' + CoupleCore.contrast(p.dark, '#1B1620').toFixed(2))"))
        check('v1.1.7 · 라이트 배경 위 점 3.0 이상',
              pg.evaluate("() => CoupleCore.CAT_PALETTE.every(p => CoupleCore.contrast(p.light, '#FBF7F4') >= 3)"))
        check('v1.1.7 · 다크 배경 위 점 3.0 이상',
              pg.evaluate("() => CoupleCore.CAT_PALETTE.every(p => CoupleCore.contrast(p.dark, '#251E2C') >= 3)"))
        check('v1.1.7 · 색 값 해석(ID·hex)', pg.evaluate("""() => {
          const r1 = CoupleCore.resolveColor('navy'), r2 = CoupleCore.resolveColor('#F4A3B6'), r3 = CoupleCore.resolveColor('nope');
          return r1.hex + '|' + r2.hex + '|' + (r2.id || '-') + '|' + r3.hex;
        }""") == '#2B3A6B|#F4A3B6|-|', pg.evaluate("() => [CoupleCore.resolveColor('navy'), CoupleCore.resolveColor('#f4a3b6')]"))
        check('v1.1.7 · 예전 hex 다크 톤은 더 밝게',
              pg.evaluate("() => CoupleCore.lum(CoupleCore.resolveColor('#f4a3b6').dark) > CoupleCore.lum('#f4a3b6')"),
              pg.evaluate("() => CoupleCore.resolveColor('#f4a3b6').dark"))

        # 기본 분류가 24색 ID 로 시작 (새 설치)
        check('v1.1.7 · 기본 분류 색 = ID', pg.evaluate("() => App.state().cats.map(c => c.color).join(',')") == 'rose,amber,teal,violet,slate',
              pg.evaluate("() => App.state().cats.map(c => c.color)"))
        check('v1.1.7 · 기본 리뷰 종류 색 = ID', pg.evaluate("() => App.state().placeCats.map(c => c.color).join(',')") == 'violet,coral,amber,mint,pink',
              pg.evaluate("() => App.state().placeCats.map(c => c.color)"))

        # 색 고르기 그리드 — 390 에서 6×4
        pg.click('#settingsBtn'); pg.wait_for_timeout(350)
        pg.click('[data-act="cat-add"]'); pg.wait_for_timeout(300)
        check('v1.1.7 · 분류 추가 모달', pg.locator('#modalTitle').inner_text() == '분류 추가')
        check('v1.1.7 · 24칸 그리드', pg.locator('#modalBody .cat-palette .palette-grid .pal').count() == 24,
              pg.locator('#modalBody .cat-palette .palette-grid .pal').count())
        check('v1.1.7 · 색 이름 라벨 24개', pg.locator('#modalBody .cat-palette .palette-grid .nm').count() == 24)
        check('v1.1.7 · 390 = 6×4', pg.evaluate("() => getComputedStyle(document.querySelector('#modalBody .palette-grid')).gridTemplateColumns.split(' ').length") == 6,
              pg.evaluate("() => getComputedStyle(document.querySelector('#modalBody .palette-grid')).gridTemplateColumns"))
        check('v1.1.7 · 그리드가 안내문을 덮지 않음', pg.evaluate("""() => {
          const g = document.querySelector('#modalBody .palette-grid');
          const hint = [...document.querySelectorAll('#modalBody .hint')].pop();
          return g.scrollHeight <= g.clientHeight + 2 && g.getBoundingClientRect().bottom <= hint.getBoundingClientRect().top + 1;
        }"""))
        no_toast(pg)
        pg.screenshot(path=str(SHOTS / '39-v117-palette-390.png'))
        pg.fill('#fLabel', '운동')
        pg.click('#modalBody .cat-palette .pal[data-val="navy"]'); pg.wait_for_timeout(150)
        check('v1.1.7 · 색 선택 = ID 저장값', pg.evaluate("() => document.getElementById('fColor').value") == 'navy',
              pg.evaluate("() => document.getElementById('fColor').value"))
        check('v1.1.7 · 선택 칸 표시(테두리+체크)', pg.locator('#modalBody .cat-palette .pal.on').count() == 1 and
              pg.evaluate("() => getComputedStyle(document.querySelector('#modalBody .cat-palette .pal.on .chk')).opacity") == '1',
              pg.locator('#modalBody .cat-palette .pal.on').count())
        check('v1.1.7 · 선택 이름표 강조', '남색' in pg.locator('#modalBody .cat-palette .pal.on').inner_text(),
              pg.locator('#modalBody .cat-palette .pal.on').inner_text())
        pg.click('#modalForm .primary-btn'); pg.wait_for_timeout(400)
        check('v1.1.7 · 분류 저장', pg.evaluate("() => App.state().cats.find(c => c.label === '운동').color") == 'navy',
              pg.evaluate("() => App.state().cats.map(c => c.label + ':' + c.color)"))
        navy_key = pg.evaluate("() => App.state().cats.find(c => c.label === '운동').key")
        pg.click('[data-act="close-settings"]'); pg.wait_for_timeout(300)
        check('v1.1.7 · 칩 점 = 남색 대표색', pg.evaluate("() => getComputedStyle(document.querySelector('#catChips .chip[data-cat=\"%s\"] .dot')).backgroundColor" % navy_key) == 'rgb(43, 58, 107)',
              pg.evaluate("() => getComputedStyle(document.querySelector('#catChips .chip[data-cat=\"%s\"] .dot')).backgroundColor" % navy_key))
        check('v1.1.7 · 칩에 두 톤 변수', pg.evaluate("() => { const c = document.querySelector('#catChips .chip[data-cat=\"%s\"]'); return c.style.getPropertyValue('--c').trim() + '|' + c.style.getPropertyValue('--cd').trim(); }" % navy_key) == '#2B3A6B|#AFBADE',
              pg.evaluate("() => document.querySelector('#catChips .chip[data-cat=\"%s\"]').getAttribute('style')" % navy_key))
        pg.click('#settingsBtn'); pg.wait_for_timeout(350)
        pg.click('#catsCard [data-act="cat-edit"][data-id="%s"]' % navy_key); pg.wait_for_timeout(300)
        check('v1.1.7 · 다시 열면 24색 칸이 선택됨', pg.locator('#modalBody .cat-palette .palette-grid .pal.on').count() == 1 and
              pg.locator('#modalBody .cat-palette .pal[data-val="navy"]').get_attribute('aria-pressed') == 'true',
              pg.locator('#modalBody .cat-palette .palette-grid .pal.on').count())
        check('v1.1.7 · 다시 열면 지금 색 칩 없음', pg.locator('#modalBody .cat-palette .palette-extra').count() == 0)
        pg.click('[data-act="close-modal"]'); pg.wait_for_timeout(200)
        pg.click('[data-act="close-settings"]'); pg.wait_for_timeout(250)

        # 일정 모달의 분류 선택지에도 색 점이 보인다 (24색 ID)
        pg.click('[data-act="add-event"]'); pg.wait_for_timeout(300)
        check('v1.1.7 · 일정 모달 분류 선택지 색 점', pg.evaluate("() => { const d = document.querySelector('#modalBody .picker .dot[style*=\"#2B3A6B\"]'); return d ? getComputedStyle(d).backgroundColor : 'none'; }") == 'rgb(43, 58, 107)',
              pg.evaluate("() => [...document.querySelectorAll('#modalBody .picker .dot')].map(d => d.getAttribute('style'))"))
        check('v1.1.7 · 일정 모달 색 점 크기', pg.evaluate("() => { const d = document.querySelector('#modalBody .picker .dot'); return d ? Math.round(d.getBoundingClientRect().width) : 0; }") >= 8)
        pg.click('[data-act="close-modal"]'); pg.wait_for_timeout(200)
        # 달력 칩·범례에 24색 반영 (분류 키를 그대로 두고 일정을 직접 넣는다 — 테스트 도우미는 기본 분류만 안다)
        pg.evaluate("""() => {
          const c = App.state().cats.find(x => x.color === 'navy');
          const now = new Date().toISOString();
          App.state().events.push({ id: 'evnavy', date: '2026-12-11', end: '', time: '', title: '남색 일정',
            cat: c.key, who: '["together"]', memo: '', createdAt: now, updatedAt: now });
          App.renderCalendar();
        }""")
        pg.wait_for_timeout(400)
        check('v1.1.7 · 달력 칩이 남색', pg.evaluate("""() => {
          const b = [...document.querySelectorAll('.cal-bar')].find(x => x.textContent.includes('남색 일정'));
          if (!b) return 'none';
          return getComputedStyle(b).borderLeftColor;
        }""") == 'rgb(43, 58, 107)', pg.evaluate("() => [...document.querySelectorAll('.cal-bar')].map(b => b.textContent.trim())"))
        check('v1.1.7 · 범례에 24색 점', pg.evaluate("() => document.querySelectorAll('#calLegend i').length") >= 6)
        no_toast(pg)
        pg.screenshot(path=str(SHOTS / '40-v117-calendar-light.png'))
        pg.click('.tabbar [data-tab="todo"]'); pg.wait_for_timeout(250)
        pg.click('.seg [data-seg="wish"]'); pg.wait_for_timeout(250)
        check('v1.1.7 · 위시 카드에 분류 색', pg.evaluate("() => { const w = document.querySelector('#wishList .wish'); return w ? w.style.getPropertyValue('--c').trim() : ''; }") != '',
              pg.evaluate("() => { const w = document.querySelector('#wishList .wish'); return w ? w.getAttribute('style') : 'none'; }"))
        check('v1.1.7 · 위시 이모지 타일 = 분류 색 혼합', pg.evaluate("""() => {
          const e = document.querySelector('#wishList .wish-emoji');
          if (!e) return false;
          const bg = getComputedStyle(e).backgroundColor;
          return bg !== 'rgba(0, 0, 0, 0)' && bg !== getComputedStyle(document.documentElement).getPropertyValue('--card-2').trim();
        }"""))
        pg.click('.tabbar [data-tab="review"]'); pg.wait_for_timeout(300)
        check('v1.1.7 · 리뷰 카드 액센트 = 분류 색', pg.evaluate("() => { const r = document.querySelector('#reviewList .rv'); return r ? r.style.getPropertyValue('--accent-c').trim() : ''; }") != '',
              pg.evaluate("() => { const r = document.querySelector('#reviewList .rv'); return r ? r.getAttribute('style') : 'none'; }"))
        no_toast(pg)
        pg.screenshot(path=str(SHOTS / '41-v117-review-light.png'))

        # 다크 모드 — 밝은 톤으로 그리기
        pg.click('#themeBtn'); pg.click('#themeBtn'); pg.wait_for_timeout(450)
        check('v1.1.7 · 다크 테마', pg.evaluate("() => document.documentElement.getAttribute('data-theme')") == 'dark')
        check('v1.1.7 · 다크에서 칩 점 = 밝은 톤', pg.evaluate("() => getComputedStyle(document.querySelector('#catChips .chip[data-cat=\"%s\"] .dot')).backgroundColor" % navy_key) == 'rgb(175, 186, 222)',
              pg.evaluate("() => getComputedStyle(document.querySelector('#catChips .chip[data-cat=\"%s\"] .dot')).backgroundColor" % navy_key))
        pg.click('.tabbar [data-tab="calendar"]'); pg.wait_for_timeout(300)
        DARKBAR = """() => {
          const b = [...document.querySelectorAll('.cal-bar')].find(x => x.textContent.includes('남색 일정'));
          const lum = c => { const p = (c.match(/[0-9.]+/g) || ['0','0','0']).map(Number);
            const f = v => { v = v / 255; return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); };
            return 0.2126 * f(p[0]) + 0.7152 * f(p[1]) + 0.0722 * f(p[2]); };
          if (!b) return 0;
          const s = getComputedStyle(b);
          const a = lum(s.color), c = lum(s.backgroundColor);
          return +(((Math.max(a, c) + 0.05) / (Math.min(a, c) + 0.05)).toFixed(2));
        }"""
        check('v1.1.7 · 다크 달력 칩 글자 대비 4.5 이상', pg.evaluate(DARKBAR) >= 4.5, pg.evaluate(DARKBAR))
        check('v1.1.7 · 다크 칩의 왼쪽 색막대 = 밝은 톤', pg.evaluate("() => { const b = [...document.querySelectorAll('.cal-bar')].find(x => x.textContent.includes('남색 일정')); return b ? getComputedStyle(b).borderLeftColor : 'none'; }") == 'rgb(175, 186, 222)',
              pg.evaluate("() => { const b = [...document.querySelectorAll('.cal-bar')].find(x => x.textContent.includes('남색 일정')); return b ? getComputedStyle(b).borderLeftColor : 'none'; }"))
        no_toast(pg)
        pg.screenshot(path=str(SHOTS / '42-v117-calendar-dark.png'))
        pg.click('#settingsBtn'); pg.wait_for_timeout(350)
        pg.click('[data-act="cat-add"]'); pg.wait_for_timeout(300)
        check('v1.1.7 · 다크 색 칸은 밝은 톤', pg.evaluate("() => getComputedStyle(document.querySelector('#modalBody .cat-palette .pal[data-val=\"navy\"] .sw')).backgroundColor") == 'rgb(175, 186, 222)',
              pg.evaluate("() => getComputedStyle(document.querySelector('#modalBody .cat-palette .pal[data-val=\"navy\"] .sw')).backgroundColor"))
        check('v1.1.7 · 다크 체크 표시는 진한 색', pg.evaluate("() => getComputedStyle(document.querySelector('#modalBody .cat-palette .pal[data-val=\"navy\"] .chk')).color") == 'rgb(27, 22, 32)',
              pg.evaluate("() => getComputedStyle(document.querySelector('#modalBody .cat-palette .pal[data-val=\"navy\"] .chk')).color"))
        no_toast(pg)
        pg.screenshot(path=str(SHOTS / '43-v117-palette-dark.png'))
        pg.click('[data-act="close-modal"]'); pg.wait_for_timeout(200)
        pg.click('[data-act="close-settings"]'); pg.wait_for_timeout(250)
        pg.click('#themeBtn'); pg.wait_for_timeout(250)

        # PC 1024 — 8×3
        vp(pg, 1024, 900); pg.wait_for_timeout(300)
        pg.click('#settingsBtn'); pg.wait_for_timeout(350)
        pg.click('[data-act="cat-add"]'); pg.wait_for_timeout(300)
        check('v1.1.7 · 1024 = 8×3', pg.evaluate("() => getComputedStyle(document.querySelector('#modalBody .palette-grid')).gridTemplateColumns.split(' ').length") == 8,
              pg.evaluate("() => getComputedStyle(document.querySelector('#modalBody .palette-grid')).gridTemplateColumns"))
        check('v1.1.7 · PC 색 칸 넘침 없음', pg.evaluate("""() => {
          const g = document.querySelector('#modalBody .palette-grid');
          const R = g.getBoundingClientRect();
          return R.right <= window.innerWidth + 1 && g.scrollWidth <= g.clientWidth + 2;
        }"""))
        no_toast(pg)
        pg.screenshot(path=str(SHOTS / '44-v117-palette-pc.png'))
        pg.click('[data-act="close-modal"]'); pg.wait_for_timeout(200)
        pg.click('[data-act="close-settings"]'); pg.wait_for_timeout(250)

        # 360 — 6×4 유지 · 가로 스크롤 없음
        vp(pg, 360, 780); pg.wait_for_timeout(350)
        pg.click('#settingsBtn'); pg.wait_for_timeout(350)
        pg.click('[data-act="cat-add"]'); pg.wait_for_timeout(300)
        check('v1.1.7 · 360 = 6×4', pg.evaluate("() => getComputedStyle(document.querySelector('#modalBody .palette-grid')).gridTemplateColumns.split(' ').length") == 6)
        check('v1.1.7 · 360 가로 스크롤 없음', pg.evaluate("() => document.documentElement.scrollWidth <= window.innerWidth + 1"),
              pg.evaluate("() => [document.documentElement.scrollWidth, window.innerWidth]"))
        check('v1.1.7 · 360 그리드 넘침 없음', pg.evaluate("() => { const g = document.querySelector('#modalBody .palette-grid'); return g.scrollWidth <= g.clientWidth + 2; }"))
        check('v1.1.7 · 360 색 이름 잘리지 않음', pg.evaluate("() => [...document.querySelectorAll('#modalBody .palette-grid .nm')].every(e => e.scrollWidth <= e.clientWidth + 1)"),
              pg.evaluate("() => [...document.querySelectorAll('#modalBody .palette-grid .nm')].filter(e => e.scrollWidth > e.clientWidth + 1).map(e => e.textContent)"))
        no_toast(pg)
        pg.screenshot(path=str(SHOTS / '45-v117-palette-360.png'))
        pg.click('[data-act="close-modal"]'); pg.wait_for_timeout(200)
        pg.click('[data-act="close-settings"]'); pg.wait_for_timeout(250)
        vp(pg, 390, 844); pg.wait_for_timeout(250)

        # 사람 색 고르기도 24색 (설정 화면에는 없지만 저장·표시는 그대로)
        pg.evaluate("() => App._actions['person-add']()"); pg.wait_for_timeout(350)
        check('v1.1.7 · 사람 추가 모달', pg.locator('#modalTitle').inner_text() == '사람 추가', pg.locator('#modalTitle').inner_text())
        check('v1.1.7 · 사람 색 24칸 + 색 없음', pg.locator('#modalBody .cat-palette .palette-grid .pal').count() == 24 and
              pg.locator('#modalBody .cat-palette .palette-extra .pal').count() == 1,
              (pg.locator('#modalBody .cat-palette .palette-grid .pal').count(), pg.locator('#modalBody .cat-palette .palette-extra .pal').count()))
        pg.fill('#fLabel', '가족')
        pg.click('#modalBody .cat-palette .pal[data-val="mint"]'); pg.wait_for_timeout(120)
        pg.click('#modalForm .primary-btn'); pg.wait_for_timeout(350)
        check('v1.1.7 · 사람 색 저장', pg.evaluate("() => { const p = App.state().people.find(x => x.label === '가족'); return p ? p.color : 'none'; }") == 'mint',
              pg.evaluate("() => App.state().people.map(p => p.label + ':' + p.color)"))
        no_toast(pg)

        # 예전 hex 저장분 읽기 호환 (24색 밖 색도 그대로)
        pg.evaluate("""() => {
          const s = App.state();
          s.cats = [
            { key: 'date', label: '데이트', emoji: '💑', color: '#f4a3b6' },
            { key: 'kids', label: '아이들', emoji: '👶', color: '#F3C877' },
            { key: 'etc', label: '기타', emoji: '📌', color: '#b9a5e8' }
          ];
          s.placeCats = [
            { key: 'stay', label: '숙소', emoji: '🏨', color: '#b9a5e8' },
            { key: 'food', label: '맛집', emoji: '🍽️', color: '#efad8f' },
            { key: 'etc', label: '기타', emoji: '📍', color: '#8fd0d8' }
          ];
          localStorage.setItem('jinhyun.couple.v1', JSON.stringify(s));
        }""")
        pg.reload(wait_until='networkidle'); pg.wait_for_timeout(700)
        check('v1.1.7 · 예전 hex 분류 색 그대로', pg.evaluate("() => App.state().cats.map(c => c.color).join(', ')") == '#f4a3b6, #f3c877, #b9a5e8',
              pg.evaluate("() => App.state().cats.map(c => c.color)"))
        check('v1.1.7 · 예전 hex 리뷰 종류 색 그대로', pg.evaluate("() => App.state().placeCats.map(c => c.color).join(', ')") == '#b9a5e8, #efad8f, #8fd0d8',
              pg.evaluate("() => App.state().placeCats.map(c => c.color)"))
        check('v1.1.7 · 예전 hex 칩 점 그대로', pg.evaluate("() => getComputedStyle(document.querySelector('#catChips .chip[data-cat=\"date\"] .dot')).backgroundColor") == 'rgb(244, 163, 182)',
              pg.evaluate("() => getComputedStyle(document.querySelector('#catChips .chip[data-cat=\"date\"] .dot')).backgroundColor"))
        check('v1.1.7 · 예전 hex 에도 다크 톤 계산', pg.evaluate("() => { const c = document.querySelector('#catChips .chip[data-cat=\"date\"]'); return c.style.getPropertyValue('--cd').trim(); }") == '#F9CAD5',
              pg.evaluate("() => document.querySelector('#catChips .chip[data-cat=\"date\"]').getAttribute('style')"))
        pg.click('#settingsBtn'); pg.wait_for_timeout(350)
        pg.locator('#catsCard .cat-row').first.locator('[data-act="cat-edit"]').click(); pg.wait_for_timeout(300)
        check('v1.1.7 · 예전 hex 는 지금 색 칩으로 표시', pg.locator('#modalBody .cat-palette .palette-extra .pal').count() == 1 and
              '지금 색' in pg.locator('#modalBody .cat-palette .palette-extra').inner_text(),
              pg.locator('#modalBody .cat-palette .palette-extra').inner_text())
        check('v1.1.7 · 예전 hex 면 그리드 선택 없음', pg.locator('#modalBody .cat-palette .palette-grid .pal.on').count() == 0,
              pg.locator('#modalBody .cat-palette .palette-grid .pal.on').count())
        check('v1.1.7 · 지금 색 그대로면 저장해도 유지', pg.evaluate("() => document.getElementById('fColor').value") == '#f4a3b6',
              pg.evaluate("() => document.getElementById('fColor').value"))
        pg.click('#modalForm .primary-btn'); pg.wait_for_timeout(350)
        check('v1.1.7 · 저장 후에도 예전 hex 유지', pg.evaluate("() => App.state().cats[0].color") == '#f4a3b6',
              pg.evaluate("() => App.state().cats[0].color"))
        no_toast(pg)
        pg.screenshot(path=str(SHOTS / '46-v117-legacy-color.png'))
        pg.click('[data-act="close-settings"]'); pg.wait_for_timeout(250)

        # 동기화 호환 — 24색 ID 와 예전 hex 가 섞인 문서도 그대로 읽고 합친다
        compat117 = pg.evaluate("""() => {
          const C = CoupleCore;
          const remote = C.normalizeData({ meta: { updatedAt: '2026-12-09T00:00:00Z', catsUpdatedAt: '2026-12-09T00:00:00Z' },
            cats: [{ key: 'a1', label: 'ID색', color: 'plum' }, { key: 'a2', label: '옛색', color: '#f4a3b6' }],
            placeCats: [{ key: 'p1', label: '물빛', color: 'aqua' }],
            events: [{ id: 'e1', date: '2026-12-12', title: '색 호환', cat: 'a1' }],
            people: [{ key: 'm1', label: '가족', color: 'magenta' }] });
          const local = C.normalizeData({ meta: { updatedAt: '2026-12-01T00:00:00Z' }, cats: [{ key: 'date', label: '데이트', color: '#f4a3b6' }] });
          const merged = C.mergeState(local, remote);
          const json = JSON.parse(JSON.stringify(remote));
          return {
            cats: remote.cats.map(c => c.key + ':' + c.color),
            places: remote.placeCats.map(c => c.color),
            people: remote.people.map(p => p.color),
            merged: merged.cats.map(c => c.color),
            jsonRound: json.cats.map(c => c.color)
          };
        }""")
        check('v1.1.7 · 동기화 문서 — ID 그대로', compat117['cats'][:2] == ['a1:plum', 'a2:#f4a3b6'], compat117['cats'])
        check('v1.1.7 · 동기화 문서 — 리뷰·사람 색', compat117['places'][0] == 'aqua' and 'magenta' in compat117['people'], compat117)
        check('v1.1.7 · 병합해도 24색 ID 유지', 'plum' in compat117['merged'], compat117['merged'])
        check('v1.1.7 · 백업 JSON 왕복 유지', compat117['jsonRound'][:2] == ['plum', '#f4a3b6'], compat117['jsonRound'])
        check('v1.1.7 · 옛 앱이 읽어도 안 깨지는 값', pg.evaluate("() => CoupleCore.safeColor('plum', 'fallback')") == 'fallback')
        check('v1.1.7 콘솔 오류 없음', len(app_errors()) == 0, app_errors()[:3])
        reset(pg)
        vp(pg, 390, 844)

        check('v1.1.3 콘솔 오류 없음', len(app_errors()) == 0, app_errors()[:3])

        check('v1.1.7 앱 버전', pg.evaluate("() => CoupleCore.APP_VERSION") == '1.1.7', pg.evaluate("() => CoupleCore.APP_VERSION"))
        vp(pg, 1024, 900); pg.wait_for_timeout(300)
        no_toast(pg); pg.screenshot(path=str(SHOTS / '22-v112-pc.png'), full_page=True)
        vp(pg, 390, 844); pg.wait_for_timeout(200)

        check('v1.1.2 콘솔 오류 없음', len(app_errors()) == 0, app_errors()[:3])

        check('최종 콘솔 오류 0', len(app_errors()) == 0, app_errors()[:3])
    finally:
        try: browser.close()
        except Exception: pass

httpd.shutdown()

# ---------------------------------------------------------------- report
total = len(results)
passed = sum(1 for _, ok, _ in results if ok)
failed = [(n, d) for n, ok, d in results if not ok]
print('\n==================================')
print(f'PASS {passed}/{total}')
if failed:
    print('실패:')
    for n, d in failed: print(' -', n, d)

md = []
md.append('# 우리 둘 v1.1.7 · QA 결과\n')
md.append(f'- 실행: {time.strftime("%Y-%m-%d %H:%M")} (Asia/Seoul)\n')
md.append(f'- 결과: **{passed}/{total} 통과**' + (f' · 실패 {len(failed)}' if failed else ' · 실패 0') + '\n')
md.append('- 환경: Chromium (headless, Playwright) · 390/360 모바일, 1024 PC · 라이트/다크\n')
md.append('- Google Drive · Supabase는 실제 서버 대신 네트워크 모킹으로 경로를 검증했습니다(Auth 가입/로그인/갱신·user_id 1행·RLS 차단 포함). 실서버 확인은 아래 “검증 범위” 참고.\n')
md.append('\n## 항목\n\n| # | 검사 | 결과 | 비고 |\n| --- | --- | --- | --- |')
for i, (n, ok, d) in enumerate(results, 1):
    md.append(f'| {i} | {n} | {"✅" if ok else "❌"} | {d.replace("|", "/")} |')
guard = app_errors()
md.append('\n## 콘솔 오류\n')
md.append(f'- 앱 오류: **{len(guard)}건**' + (' — ' + str(guard[:6]) if guard else ' (0건)') + '\n')
md.append('- 참고: 사진은 서명 썸네일(lh3) → 실패 시 `Authorization: Bearer` 원본으로 받아 `blob:` 로 표시합니다. 403 응답은 폴백 과정의 정상 상태이며 페이지 오류가 아닙니다.\n')
md.append('\n## 검증 범위\n')
md.append('- Google Drive·Supabase는 실제 키 대신 네트워크 모킹으로 **코드 경로**를 검증했습니다.\n')
md.append('- 실제 Google 계정 로그인/동의 화면·Drive 업로드/휴지통, 실제 couple-diary Supabase 프로젝트에서의 가입/로그인·두 기기 간 실시간 반영은 SQL 실행과 Confirm email OFF 설정을 마친 뒤 실기기에서 한 번 확인해 주세요.\n')
md.append('\n## 스크린샷\n')
for f in sorted(SHOTS.glob('*.png')):
    md.append(f'- `qa/screenshots/{f.name}`')
(ROOT / 'qa' / '결과.md').write_text('\n'.join(md) + '\n', encoding='utf-8')
print('wrote qa/결과.md')
sys.exit(0 if not failed else 1)

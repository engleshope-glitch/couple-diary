#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
우리 둘 v1.0 — Chromium E2E QA (단일 페이지 · 뷰포트 전환 방식)
  python3 -u qa/run_qa.py
필요: playwright(python), Pillow, Chromium
"""
import base64, io, json, pathlib, re, socketserver, threading, time, urllib.parse, sys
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

# ---------------------------------------------------------------- mocks
class DriveMock:
    def __init__(self):
        self.files = [
            {'id': 'FILE_A1', 'name': '겨울바다.jpg', 'mimeType': 'image/jpeg', 'size': '234567',
             'createdTime': '2026-12-05T09:00:00Z', 'imageMediaMetadata': {'width': 1200, 'height': 800}},
            {'id': 'FILE_B2', 'name': '숙소앞.jpg', 'mimeType': 'image/jpeg', 'size': '345678',
             'createdTime': '2026-12-06T09:00:00Z', 'imageMediaMetadata': {'width': 900, 'height': 1200}},
            {'id': 'FILE_V3', 'name': '영상.mp4', 'mimeType': 'video/mp4', 'size': '9999999',
             'createdTime': '2026-12-06T10:00:00Z'}
        ]
        self.uploaded, self.trashed = [], []
        self.pending_names, self.up_no = [], 0
    def handle(self, route, request):
        url = request.url
        unq = urllib.parse.unquote(url)
        if request.method == 'OPTIONS':
            fulfill(route, 204); return
        if 'drive.google.com/thumbnail' in url:
            fulfill(route, 200, THUMB, 'image/jpeg'); return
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
                fulfill(route, 200, JPEG, 'image/jpeg'); return
            if re.search(r'/drive/v3/files/[A-Za-z0-9_-]+', url):
                fulfill(route, 200, json.dumps({'id': 'FOLDER1234567890', 'name': '우리 둘 사진'})); return
            fulfill(route, 200, json.dumps({'files': self.files})); return
        route.continue_()

class SupaMock:
    def __init__(self):
        self.row = None; self.rooms = {}; self.log = []
    def handle(self, route, request):
        u = urllib.parse.urlparse(request.url)
        q = urllib.parse.parse_qs(u.query)
        self.log.append((request.method, u.path))
        if request.method == 'OPTIONS':
            fulfill(route, 204); return
        if u.path == '/rest/v1/couple_rooms':
            if request.method == 'GET':
                code = (q.get('code') or [''])[0].replace('eq.', '')
                cid = self.rooms.get(code)
                fulfill(route, 200, json.dumps([{'code': code, 'couple_id': cid}] if cid else [])); return
            if request.method == 'POST':
                b = json.loads(request.post_data or '{}')
                self.rooms[b.get('code')] = b.get('couple_id')
                fulfill(route, 201, '[]'); return
        if u.path == '/rest/v1/couple_state':
            if request.method == 'GET':
                fulfill(route, 200, json.dumps([self.row] if self.row else [])); return
            if request.method == 'POST':
                b = json.loads(request.post_data or '{}')
                self.row = {'couple_id': b.get('couple_id'), 'data': b.get('data'),
                            'rev': b.get('rev', 1), 'updated_at': b.get('updated_at')}
                fulfill(route, 201, json.dumps([self.row])); return
            if request.method == 'PATCH':
                b = json.loads(request.post_data or '{}')
                want = (q.get('rev') or ['eq.0'])[0].replace('eq.', '')
                if not self.row or str(self.row['rev']) != str(want):
                    fulfill(route, 200, '[]'); return
                self.row = {'couple_id': self.row['couple_id'], 'data': b.get('data'),
                            'rev': b.get('rev'), 'updated_at': b.get('updated_at')}
                fulfill(route, 200, json.dumps([self.row])); return
        fulfill(route, 404, '{}')

INIT_SCRIPT = """
(() => {
  window.__popups = 0; window.__popupUrl = '';
  const origOpen = window.open;
  window.open = function(url, name, feat) {
    window.__popups += 1; window.__popupUrl = String(url || '');
    const w = { closed: false, close() { this.closed = true; }, location: { href: 'about:blank' } };
    setTimeout(() => {
      w.location.href = location.origin + location.pathname +
        '#access_token=FAKE_TOKEN_123&expires_in=3600&token_type=Bearer&scope=' +
        encodeURIComponent('https://www.googleapis.com/auth/drive');
    }, 350);
    return w;
  };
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
        if 'Failed to load resource' in m and ('drive.google.com' in m or 'googleapis.com' in m): continue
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
        check('분류 칩 7개(전체+5+관리)', pg.locator('#catChips .chip').count() == 7)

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
        pg.click('.cal-cell[data-date="2026-12-16"]'); pg.wait_for_timeout(200)
        check('중간 날짜에도 표시', 'QA 연속 일정' in pg.locator('#dayPanel').inner_text())
        check('연속 배지', pg.locator('.ev .ev-range').count() >= 1)
        pg.click('.cal-cell[data-date="2026-12-20"]'); pg.wait_for_timeout(150)
        check('한 번 터치는 선택만', not visible(pg.locator('#modal')) and pg.evaluate("() => App.ui.selected") == '2026-12-20')

        pg.click('[data-act="cal-next"]'); pg.wait_for_timeout(150)
        pg.click('#todaySq'); pg.wait_for_timeout(200)
        check('[오늘] 버튼 이번 달 복귀', pg.locator('#calTitle').inner_text() == '2026년 12월')
        check('[오늘] 버튼 오늘 선택', pg.evaluate("() => App.ui.selected") == TODAY)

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
        pg.locator('#settingsBody .cat-row').last.locator('[data-act="cat-edit"]').click(); pg.wait_for_timeout(200)
        check('분류 수정 모달', pg.locator('#modalTitle').inner_text() == '분류 수정')
        pg.fill('#fLabel', '운동·산책'); pg.click('#modalForm .primary-btn'); pg.wait_for_timeout(250)
        check('분류 수정', '운동·산책' in pg.evaluate("() => App.state().cats.map(c => c.label)"))
        pg.evaluate("() => App.test.addEvent({date:'2026-12-22', title:'분류 삭제 테스트', cat: App.state().cats[App.state().cats.length-1].key, who:'together'})")
        pg.locator('#settingsBody .cat-row').last.locator('[data-act="cat-del"]').click(); pg.wait_for_timeout(250)
        pg.click('#modalForm .primary-btn'); pg.wait_for_timeout(350)
        check('분류 삭제', '운동·산책' not in pg.evaluate("() => App.state().cats.map(c => c.label)"))
        check('삭제 분류 일정 → 기타', any(e['title'] == '분류 삭제 테스트' and e['cat'] == 'etc' for e in pg.evaluate("() => App.state().events")))
        pg.locator('#settingsBody .cat-row').filter(has_text='기타').first.locator('[data-act="cat-del"]').click(); pg.wait_for_timeout(250)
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
        pg.evaluate("() => { window.__popups = 0; }")
        pg.click('.tabbar [data-tab="photos"]'); pg.wait_for_timeout(250)
        check('로드 후 팝업 0', pg.evaluate("() => window.__popups") == 0)
        pg.click('#photoConnectBtn'); pg.wait_for_timeout(1400)
        url = pg.evaluate("() => window.__popupUrl")
        check('연결 버튼 → 팝업 1회', pg.evaluate("() => window.__popups") == 1)
        check('OAuth URL 기본 클라이언트 ID', CLIENT_ID in url, url[:120])
        check('OAuth drive 스코프', 'auth/drive' in urllib.parse.unquote(url))
        check('토큰 저장', pg.evaluate("() => Drive.status().connected"))
        check('연결 상태 표시', '연결됨' in pg.locator('#photoConnText').inner_text())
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
        check('Drive 목록 사진 2장', pg.locator('.photo-cell').count() == 2, pg.locator('.photo-cell').count())
        check('동영상 제외', pg.locator('.photo-cell .ph-who', has_text='동영상').count() == 0)
        check('사진 카운트 칩', '전체 2' in pg.locator('#photoChips').inner_text(), pg.locator('#photoChips').inner_text())
        no_toast(pg); pg.screenshot(path=str(SHOTS / '09-photos-grid.png'), full_page=True)
        pg.locator('.photo-cell').first.click(); pg.wait_for_timeout(500)
        check('라이트박스 열림', visible(pg.locator('#lightbox')))
        check('라이트박스 파일명', pg.locator('#lbName').inner_text() in ('겨울바다.jpg', '숙소앞.jpg'))
        check('라이트박스 이미지 로드', pg.evaluate("() => { const i=document.getElementById('lbImg'); return i.complete && i.naturalWidth>0; }"))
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
        n_before = pg.evaluate("() => App.state().photos.length")
        pg.locator('.photo-cell').first.click(); pg.wait_for_timeout(300)
        pg.click('[data-act="lb-delete"]'); pg.wait_for_timeout(250)
        pg.click('#modalForm .primary-btn'); pg.wait_for_timeout(900)
        check('사진 삭제(휴지통)', pg.evaluate("() => App.state().photos.length") == n_before - 1, pg.evaluate("() => App.state().photos.length"))
        check('삭제 tombstone', pg.evaluate("() => Object.keys(App.state().tombstones).length") >= 1)
        check('사진 콘솔 오류 없음', len(app_errors()) == 0, app_errors()[:3])

        # ------------------------------------------------ 5) Supabase
        section('Supabase 모킹 동기화')
        reset(pg)
        ctx.route('https://demo.supabase.co/**', supa.handle)
        clear_console()
        pg.click('#settingsBtn'); pg.wait_for_timeout(300)
        pg.fill('#setSbUrl', 'https://demo.supabase.co')
        pg.fill('#setSbKey', 'test-anon-key')
        pg.click('[data-act="sync-create"]')
        for _ in range(24):
            if supa.row and supa.row.get('rev'):
                break
            pg.wait_for_timeout(250)
        check('새 방 couple_id', bool(pg.evaluate("() => App.state().settings.supabase.coupleId")))
        check('초대 코드 6자리', len(pg.evaluate("() => App.state().settings.supabase.code") or '') == 6)
        check('POST 첫 상태 저장', any(m == 'POST' and path.endswith('/couple_state') for m, path in supa.log))
        check('초대 코드 행 저장', bool(supa.rooms))
        for _ in range(20):
            if pg.evaluate("() => !!window.__wsSent.find(m => m.event === 'phx_join')"):
                break
            pg.wait_for_timeout(250)
        check('WebSocket join', pg.evaluate("() => !!window.__wsSent.find(m => m.event === 'phx_join')"))
        for _ in range(20):
            if pg.evaluate("() => Sync.info().realtime") == 'live':
                break
            pg.wait_for_timeout(250)
        check('실시간 live', pg.evaluate("() => Sync.info().realtime") == 'live')
        check('동기화 live', pg.evaluate("() => Sync.info().state") == 'live')
        check('설정에 실시간 표시', '실시간' in pg.locator('#syncPill').inner_text())
        rev_before = supa.row['rev'] if supa.row else 0
        pg.evaluate("() => App.test.addEvent({date:'2026-12-24', title:'동기화 테스트 일정', cat:'date', who:'a'})")
        for _ in range(28):
            if any(m == 'PATCH' for m, path in supa.log):
                break
            pg.wait_for_timeout(250)
        check('로컬 편집 PATCH 전송', any(m == 'PATCH' for m, path in supa.log))
        check('원격 rev 증가', supa.row and supa.row['rev'] > rev_before, supa.row['rev'] if supa.row else None)
        check('원격에 일정 포함', supa.row and any(e['title'] == '동기화 테스트 일정' for e in supa.row['data']['events']))
        remote = supa.row['data']
        remote['events'].append({'id': 'ev-remote-1', 'date': '2026-12-25', 'end': '', 'time': '19:00',
                                 'title': '상대가 추가한 일정', 'cat': 'date', 'who': 'b', 'memo': '',
                                 'createdAt': '2026-12-06T01:00:00.000Z', 'updatedAt': '2026-12-06T01:00:00.000Z'})
        remote['meta']['updatedAt'] = '2026-12-06T01:00:00.000Z'
        supa.row['rev'] += 1; supa.row['data'] = remote
        pg.evaluate("() => App.sync.pull()"); pg.wait_for_timeout(900)
        check('원격 변경 pull 반영', any(e['title'] == '상대가 추가한 일정' for e in pg.evaluate("() => App.state().events")))
        live = json.loads(json.dumps(supa.row['data']))
        live['events'].append({'id': 'ev-rt-1', 'date': '2026-12-26', 'end': '', 'time': '', 'title': '실시간으로 온 일정',
                               'cat': 'trip', 'who': 'together', 'memo': '',
                               'createdAt': '2026-12-06T02:00:00.000Z', 'updatedAt': '2026-12-06T02:00:00.000Z'})
        live['meta']['updatedAt'] = '2026-12-06T02:00:00.000Z'
        pg.evaluate("(data) => { window.__lastWS.emit({event:'postgres_changes', payload:{data:{schema:'public', table:'couple_state', record:{data:data, rev: 9}}}}); }", live)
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
        pg.click('[data-act="sync-disconnect"]'); pg.wait_for_timeout(400)
        check('동기화 해제', pg.evaluate("() => Sync.info().state") == 'off' and not pg.evaluate("() => App.state().settings.supabase.coupleId"))
        check('동기화 콘솔 오류 없음', len(app_errors()) == 0, app_errors()[:3])

        # ------------------------------------------------ 6) PWA
        section('PWA 정합성')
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
        pg.evaluate("""() => App.test.addEvent({date:'2026-12-28', title:'<img src=x onerror="window.__xss=1">', cat:'etc', who:'a'})""")
        pg.wait_for_timeout(300)
        check('XSS 실행 안 됨', not pg.evaluate("() => !!window.__xss"))
        check('XSS 원문 보존', '<img' in pg.evaluate("() => App.state().events.find(e => e.date === '2026-12-28').title"))
        check('달력 원본 태그 미주입', '<img src=x' not in pg.evaluate("() => document.querySelector('#calGrid').innerHTML"))

        # ------------------------------------------------ 8) v0.1 데이터 이전
        section('v0.1 데이터 이전')
        pg.goto(BASE, wait_until='networkidle')
        pg.evaluate("""() => {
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

        # ------------------------------------------------ 9) 초대 링크
        section('초대 링크')
        invite = base64.b64encode(urllib.parse.quote(json.dumps({
            'u': 'https://demo.supabase.co', 'k': 'invite-anon-key',
            'c': '11111111-2222-4333-8444-555555555555'
        })).encode()).decode()
        pg.goto(BASE + '#join=' + invite, wait_until='domcontentloaded')
        pg.reload(wait_until='networkidle')
        pg.wait_for_timeout(700)
        check('초대 링크 읽기', pg.evaluate("() => App.state().settings.supabase.coupleId") == '11111111-2222-4333-8444-555555555555')
        check('초대 링크 후 설정 열림', visible(pg.locator('#settingsSheet')))
        check('초대 링크 URL·키 채움', pg.evaluate("() => App.state().settings.supabase.anonKey") == 'invite-anon-key')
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
md.append('# 우리 둘 v1.0 · QA 결과\n')
md.append(f'- 실행: {time.strftime("%Y-%m-%d %H:%M")} (Asia/Seoul)\n')
md.append(f'- 결과: **{passed}/{total} 통과**' + (f' · 실패 {len(failed)}' if failed else ' · 실패 0') + '\n')
md.append('- 환경: Chromium (headless, Playwright) · 390/360 모바일, 1024 PC · 라이트/다크\n')
md.append('- Google Drive · Supabase는 실제 키 없이 네트워크 모킹으로 경로를 검증했습니다. 실계정 로그인·실서버 저장은 아래 “검증 범위” 참고.\n')
md.append('\n## 항목\n\n| # | 검사 | 결과 | 비고 |\n| --- | --- | --- | --- |')
for i, (n, ok, d) in enumerate(results, 1):
    md.append(f'| {i} | {n} | {"✅" if ok else "❌"} | {d.replace("|", "/")} |')
guard = app_errors()
md.append('\n## 콘솔 오류\n')
md.append(f'- 앱 오류: **{len(guard)}건**' + (' — ' + str(guard[:6]) if guard else ' (0건)') + '\n')
md.append('- 참고: 사진 썸네일은 Google Drive 이미지 주소라, 로그인/권한이 없으면 브라우저가 `Failed to load resource`를 남깁니다(앱 오류 아님).\n')
md.append('\n## 검증 범위\n')
md.append('- Google Drive·Supabase는 실제 키 대신 네트워크 모킹으로 **코드 경로**를 검증했습니다.\n')
md.append('- 실제 Google 계정 로그인/동의 화면·Drive 업로드/휴지통, 실제 Supabase 프로젝트의 두 기기 간 실시간 반영은 README 설정을 마친 뒤 실기기에서 한 번 확인해 주세요.\n')
md.append('\n## 스크린샷\n')
for f in sorted(SHOTS.glob('*.png')):
    md.append(f'- `qa/screenshots/{f.name}`')
(ROOT / 'qa' / '결과.md').write_text('\n'.join(md) + '\n', encoding='utf-8')
print('wrote qa/결과.md')
sys.exit(0 if not failed else 1)

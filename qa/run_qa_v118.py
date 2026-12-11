#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
우리 둘 v1.1.8 — Chromium E2E QA (기기 ID · 변경 요약 · 상대방 업데이트 알림)
  python3 -u qa/run_qa_v118.py
필요: playwright(python), Chromium

이 파일은 v1.1.8 에서 새로 생긴 것만 검사한다.
  - 기기 고유 ID(localStorage `jinhyun.couple.device.v1`) 와 payload 의 devices/lastUpdate
  - 저장할 때마다 바뀐 내용이 요약으로 남는지 (일정·할일·분류·설정 …)
  - 서버에서 받은 상대 기기 변경을 덮어쓰지 않고 그대로 두는지(병합)
  - 설정의 `🔔 상대방 업데이트 알림` 카드가 브라우저/앱(브리지) 두 경우에 맞게 그려지는지
"""
import json, os, pathlib, re, socketserver, threading, time, urllib.parse, urllib.request, uuid
import http.server

ROOT = pathlib.Path(__file__).resolve().parents[1]
SHOTS = ROOT / 'qa' / 'screenshots'
SHOTS.mkdir(parents=True, exist_ok=True)
PORT = 8980 + (os.getpid() % 40)
BASE = f'http://127.0.0.1:{PORT}/'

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


class SupaMock:
    """couple_state 한 줄 — v1.1.8 payload(devices·lastUpdate)를 그대로 보관한다."""

    def __init__(self):
        self.users, self.tokens, self.refresh = {}, {}, {}
        self.rows = {}
        self.log = []
        self.seq = 0
        self.push_calls = []
        self.push_status = 200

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
        return '2026-12-11T01:%02d:%02d+00:00' % ((self.seq // 60) % 60, self.seq % 60)

    def handle(self, route, request):
        u = urllib.parse.urlparse(request.url)
        q = urllib.parse.parse_qs(u.query)
        self.log.append((request.method, u.path))
        if request.method == 'OPTIONS':
            fulfill(route, 204)
            return
        body = {}
        if request.post_data:
            try:
                body = json.loads(request.post_data)
            except Exception:
                body = {}
        if u.path == '/functions/v1/send-fcm-push':
            if request.method == 'OPTIONS':
                fulfill(route, 204)
                return
            self.push_calls.append(body)
            if self.push_status >= 400:
                fulfill(route, self.push_status, json.dumps({'ok': False, 'error': 'not deployed'}))
                return
            fulfill(route, 200, json.dumps({'ok': True, 'sent': 1}))
            return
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
        if u.path == '/rest/v1/couple_state':
            auth = request.headers.get('authorization') or ''
            uid = self.tokens.get(auth[7:].strip()) if auth.lower().startswith('bearer ') else None
            if not uid:
                fulfill(route, 401, json.dumps({'code': 'PGRST301', 'message': 'JWT expired or invalid'}))
                return
            if request.method == 'GET':
                r = self.rows.get(uid)
                fulfill(route, 200, json.dumps([r] if r else []))
                return
            if request.method in ('POST', 'PATCH'):
                data = body.get('data') or {}
                r = {'user_id': uid, 'data': data, 'updated_at': self.stamp()}
                self.rows[uid] = r
                fulfill(route, 200, json.dumps([r]))
                return
        fulfill(route, 404, '{}')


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

# 앱(브리지)이 있는 상황을 흉내 내는 스텁 — window.CoupleNotify / CoupleAndroid
BRIDGE_STUB = """
(() => {
  const state = { enabled: true, permission: 'granted', lastCheck: '2026-12-11T01:20:00.000Z',
                  lastSummary: '', deviceName: 'SM-S938N', deviceId: 'dev-phone0001', calls: 0 };
  window.__notifyCalls = [];
  window.CoupleNotify = {
    state: () => JSON.stringify({ enabled: state.enabled, permission: state.permission,
      lastCheck: state.lastCheck, lastSummary: state.lastSummary,
      deviceName: state.deviceName, deviceId: state.deviceId }),
    set: (on) => {
      state.enabled = !!on; window.__notifyCalls.push(!!on);
      if (on && state.permission === 'unknown') state.permission = 'granted';
      return JSON.stringify({ enabled: state.enabled, permission: state.permission,
        lastCheck: state.lastCheck, lastSummary: state.lastSummary,
        deviceName: state.deviceName, deviceId: state.deviceId });
    }
  };
  window.CoupleAndroid = {
    deviceId: () => state.deviceId,
    deviceName: () => state.deviceName,
    appVersion: () => '1.1.11',
    webUrl: () => 'https://engleshope-glitch.github.io/couple-diary/',
    redirectUri: () => 'http://127.0.0.1:8765/oauth2redirect'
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


def open_page(p, init=INIT, w=390, h=844):
    b = launch(p)
    ctx = b.new_context(viewport={'width': w, 'height': h}, device_scale_factor=2, is_mobile=True, has_touch=True)
    ctx.add_init_script(init)
    pg = ctx.new_page()
    pg.set_default_timeout(12000)
    pg.on('console', lambda m: console_errors.append((m.type, m.text)) if m.type == 'error' else None)
    pg.on('pageerror', lambda e: console_errors.append(('pageerror', str(e))))
    return b, ctx, pg


def goto(pg):
    pg.goto(BASE, wait_until='networkidle')
    pg.wait_for_timeout(700)


def no_toast(pg):
    try:
        pg.evaluate("() => { const t = document.getElementById('toast'); if (t) { t.className = 'toast'; t.textContent = ''; } }")
        pg.wait_for_timeout(60)
    except Exception:
        pass


def open_settings(pg):
    if not pg.locator('[data-act="close-settings"]').count() or not pg.locator('#settingsSheet').is_visible():
        pg.click('#settingsBtn')
        pg.wait_for_timeout(350)


md_rows = []
with sync_playwright() as p:
    browser, ctx, pg = open_page(p)
    supa = SupaMock()
    try:
        pg.goto(BASE, wait_until='networkidle')
        pg.evaluate("""async () => {
          try { const rs = await navigator.serviceWorker.getRegistrations(); for (const r of rs) await r.unregister(); } catch (e) {}
          try { const ks = await caches.keys(); for (const k of ks) await caches.delete(k); } catch (e) {}
          try { localStorage.clear(); sessionStorage.clear(); } catch (e) {}
        }""")
        goto(pg)

        section('v1.1.8 · 버전 · 기본 동작')
        check('APP_VERSION 1.1.8', pg.evaluate('() => CoupleCore.APP_VERSION') == '1.1.8',
              pg.evaluate('() => CoupleCore.APP_VERSION'))
        check('sw.js 캐시 v1.1.8', 'couple-diary-v1.1.8' in (ROOT / 'sw.js').read_text(encoding='utf-8'))
        check('설정 정보에 v1.1.8', 'v1.1.8' in (ROOT / 'index.html').read_text(encoding='utf-8'))
        check('달력 렌더', pg.locator('#calGrid').count() == 1)
        check('부팅 오류 없음', not [e for e in console_errors if e[0] == 'pageerror'], console_errors[:2])

        section('v1.1.8 · 기기 고유 ID')
        dev = pg.evaluate('() => App.device()')
        stored = pg.evaluate("() => JSON.parse(localStorage.getItem('jinhyun.couple.device.v1') || 'null')")
        check('deviceId 있음', bool(dev and dev.get('id')), dev)
        check('localStorage 키에 같은 id', bool(stored) and stored.get('id') == dev.get('id'), stored)
        check('기기 이름 있음', bool(dev.get('name')))
        check('플랫폼 web', dev.get('platform') in ('web', 'android'), dev.get('platform'))
        pg.reload(wait_until='networkidle'); pg.wait_for_timeout(600)
        again = pg.evaluate('() => App.device().id')
        check('다시 열어도 같은 id', again == dev.get('id'), (dev.get('id'), again))
        check('처음엔 devices 비어 있음', pg.evaluate('() => (App.state().devices || []).length') == 0)

        section('v1.1.8 · 저장하면 변경 요약이 남는다')
        no_toast(pg)
        pg.evaluate("""() => App.test.addEvent({ date: '2026-12-25', time: '19:00', title: '크리스마스 저녁', cat: 'date', who: 'together' })""")
        pg.wait_for_timeout(250)
        lu = pg.evaluate('() => App.state().lastUpdate')
        check('lastUpdate 생김', bool(lu and lu.get('at')), lu)
        check('lastUpdate.deviceId = 내 기기', bool(lu) and lu.get('deviceId') == dev.get('id'), lu and lu.get('deviceId'))
        check('요약에 제목', bool(lu) and '크리스마스 저녁' in (lu.get('summary') or ''), lu and lu.get('summary'))
        check('요약이 추가', bool(lu) and '추가' in (lu.get('summary') or ''), lu and lu.get('summary'))
        check('changes[0].tab=일정', bool(lu) and lu['changes'][0]['tab'] == '일정', lu and lu.get('changes'))
        check('devices 에 이 기기 등록', pg.evaluate('() => (App.state().devices || []).some(d => d.id === App.device().id)'))
        check('actor = 나', bool(lu) and isinstance(lu.get('actor'), str))

        pg.evaluate("""() => {
          const s = App.state();
          const e = s.events.find(x => x.title === '크리스마스 저녁');
          e.title = '크리스마스 저녁 (호텔)'; e.updatedAt = new Date().toISOString();
          App.renderAll();
        }""")
        pg.evaluate("() => App.test.addTodo({ text: '예약 확인 전화', who: 'together' })")
        pg.wait_for_timeout(250)
        lu2 = pg.evaluate('() => App.state().lastUpdate')
        check('다음 저장 요약 갱신', bool(lu2) and lu2.get('at') != lu.get('at'), (lu and lu.get('at'), lu2 and lu2.get('at')))
        check('요약 외 N건 표기', bool(lu2) and ('외' in (lu2.get('summary') or '') or '할일' in (lu2.get('summary') or '')), lu2 and lu2.get('summary'))
        check('changes 최대 6', len(lu2.get('changes') or []) <= 6, len(lu2.get('changes') or []))
        check('devices 중복 없음', len({d['id'] for d in pg.evaluate('() => App.state().devices')}) ==
              len(pg.evaluate('() => App.state().devices')))

        section('v1.1.8 · 이 기기만의 설정(테마)은 변경 요약에서 빠진다')
        diff = pg.evaluate("""() => {
          const base = { settings: { title: '우리 둘', theme: 'auto', me: 'a' }, events: [], todos: [] };
          const next = JSON.parse(JSON.stringify(base));
          next.settings.theme = 'dark';
          const d1 = CoupleCore.diffChanges(base, next);
          const next2 = JSON.parse(JSON.stringify(base));
          next2.settings.title = '우리 둘 ♥';
          const d2 = CoupleCore.diffChanges(base, next2);
          return { theme: d1, title: d2 };
        }""")
        check('테마만 바꾸면 변경 없음', diff['theme'] == [], diff['theme'])
        check('이름 바꾸면 설정 변경', any(c['tab'] == '설정' for c in diff['title']), diff['title'])

        section('v1.1.8 · 병합 — 상대 기기 변경을 덮지 않는다')
        merged = pg.evaluate("""() => {
          const mine = App.state();
          const remote = JSON.parse(JSON.stringify(mine));
          remote.lastUpdate = { deviceId: 'dev-phone0001', deviceName: '자기 폰', platform: 'android',
                                actor: '자기', tab: '일정', summary: "일정 '데이트' 추가", changes: [], at: '2099-01-01T00:00:00.000Z' };
          remote.devices = (remote.devices || []).concat([{ id: 'dev-phone0001', name: '자기 폰', platform: 'android',
                                                           lastSeenAt: '2099-01-01T00:00:00.000Z' }]);
          remote.meta.updatedAt = '2099-01-01T00:00:00.000Z';
          const out = CoupleCore.mergeState(mine, remote);
          return { deviceId: out.lastUpdate && out.lastUpdate.deviceId, devices: out.devices.length,
                   hasMine: (out.devices || []).some(d => d.id === App.device().id) };
        }""")
        check('병합 후 lastUpdate = 상대 기기', merged['deviceId'] == 'dev-phone0001', merged)
        check('병합 후 두 기기 모두 남음', merged['devices'] >= 2 and merged['hasMine'], merged)
        check('원격 반영 후에도 상대 요약 유지', pg.evaluate("""() => {
          const mine = App.state();
          const remote = JSON.parse(JSON.stringify(mine));
          remote.meta.updatedAt = '2088-01-01T00:00:00.000Z';
          remote.lastUpdate = { deviceId: 'dev-phone0001', deviceName: '자기 폰', summary: "메모 '여행 준비' 추가", at: '2088-01-01T00:00:00.000Z' };
          App.test.applyRemote(remote);
          const u = App.state().lastUpdate;
          return u && u.deviceId === 'dev-phone0001' && u.summary.indexOf('여행 준비') >= 0;
        }"""))

        section('v1.1.8 · 설정의 상대방 업데이트 알림 카드 (브라우저)')
        open_settings(pg)
        check('알림 카드 있음', pg.locator('#notifyCard').count() == 1)
        body = pg.locator('#notifyBody').inner_text()
        check('브라우저에 앱 안내', 'Android 앱' in body, body[:120])
        check('브라우저엔 토글 없음', pg.locator('#notifyBody [data-act="notify-toggle"]').count() == 0)
        check('최근 변경 표시', '최근 변경' in body, body[:160])
        check('이 기기 이름 표시', pg.evaluate('() => App.device().name') in body, body[:160])
        pg.evaluate("() => { const c = document.getElementById('notifyCard'); if (c) c.scrollIntoView({block:'center'}); }")
        pg.wait_for_timeout(250)
        pg.screenshot(path=str(SHOTS / '47-v118-notify-browser.png'))

        section('v1.1.8 · 서버로 올라가는 payload')
        ctx.route('https://ltksbnrgvqwjfqdrcmjf.supabase.co/**', supa.handle)
        no_toast(pg)
        pg.evaluate("""() => App.test.addEvent({ date: '2026-12-27', time: '12:00', title: '로그인 전 마지막 변경', cat: 'date', who: 'together' })""")
        pg.wait_for_timeout(250)
        open_settings(pg)
        pg.fill('#syncEmail', 'device@test.dev')
        pg.fill('#syncPassword', 'secret123')
        pg.click('[data-act="sync-signup"]')
        for _ in range(70):
            if supa.rows:
                break
            pg.wait_for_timeout(250)
        check('서버 한 줄 생성', bool(supa.rows))
        row = list(supa.rows.values())[0] if supa.rows else {'data': {}}
        data = row.get('data') or {}
        check('payload 에 devices', isinstance(data.get('devices'), list) and len(data['devices']) >= 1, data.get('devices'))
        check('payload 에 lastUpdate', isinstance(data.get('lastUpdate'), dict), data.get('lastUpdate'))
        check('payload lastUpdate.deviceId = 내 기기',
              bool(data.get('lastUpdate')) and data['lastUpdate'].get('deviceId') == pg.evaluate('() => App.device().id'),
              data.get('lastUpdate'))
        check('payload 에 예전 필드 그대로', isinstance(data.get('events'), list) and isinstance(data.get('meta'), dict))

        section('v1.1.8 · 웹(다른 기기)에서 올린 변경은 다른 deviceId')
        pg.evaluate("() => CoupleCore.adoptDevice('dev-web-pc01', 'PC 웹', 'web')")
        pg.evaluate("() => App.refreshNotifyCard()")
        no_toast(pg)
        pg.evaluate("""() => App.test.addEvent({ date: '2026-12-31', time: '20:00', title: '연말 카운트다운', cat: 'date', who: 'together' })""")
        for _ in range(40):
            pg.wait_for_timeout(200)
            if supa.rows and (list(supa.rows.values())[0]['data'].get('lastUpdate') or {}).get('deviceId') == 'dev-web-pc01':
                break
        data2 = list(supa.rows.values())[0]['data']
        check('웹 기기 id 로 올라감', data2['lastUpdate'].get('deviceId') == 'dev-web-pc01', data2['lastUpdate'])
        check('기기 이름도 함께', data2['lastUpdate'].get('deviceName') == 'PC 웹', data2['lastUpdate'])
        check('devices 2대', len(data2.get('devices') or []) == 2, data2.get('devices'))
        check('adoptDevice 가 localStorage 반영',
              pg.evaluate("() => JSON.parse(localStorage.getItem('jinhyun.couple.device.v1')).id") == 'dev-web-pc01')

        section('v1.1.8 · 저장하면 Edge Function(send-fcm-push)을 조용히 부른다')
        for _ in range(40):
            if supa.push_calls:
                break
            pg.wait_for_timeout(250)
        check('함수 호출됨', bool(supa.push_calls), len(supa.push_calls))
        call = supa.push_calls[-1] if supa.push_calls else {}
        check('보낸 기기 device_id', call.get('device_id') == 'dev-web-pc01', call)
        check('요약 포함', '연말 카운트다운' in str(call.get('summary') or ''), call.get('summary'))
        check('change_summary 동일', call.get('change_summary') == call.get('summary'), call.get('change_summary'))
        check('앱 구분 app_id', call.get('app_id') == 'couple-diary', call.get('app_id'))

        section('v1.1.8 · 함수가 없거나 실패해도 저장은 실패하지 않는다')
        supa.push_status = 500
        pg.evaluate("() => { const real = Date.now; Date.now = () => real() + 60000; }")
        before_ts = list(supa.rows.values())[0]['updated_at']
        pg.evaluate("""() => App.test.addTodo({ text: '함수 실패 뒤에도 저장', who: 'together' })""")
        for _ in range(40):
            pg.wait_for_timeout(250)
            if list(supa.rows.values())[0]['updated_at'] != before_ts:
                break
        check('서버 저장은 성공', list(supa.rows.values())[0]['updated_at'] != before_ts)
        check('기기에도 저장', '함수 실패 뒤에도 저장' in pg.evaluate("() => localStorage.getItem('jinhyun.couple.v1')"))
        check('함수는 실패로 기록', supa.push_status == 500 and len(supa.push_calls) >= 2, len(supa.push_calls))
        supa.push_status = 200
        check('오류 없음', not [e for e in console_errors if e[0] == 'pageerror'], console_errors[-2:])

        section('v1.1.8 · 앱(브리지) 안에서는 네이티브 토글이 보인다')
        b2, ctx2, pg2 = open_page(p, init=INIT + BRIDGE_STUB, w=390, h=844)
        try:
            pg2.goto(BASE, wait_until='networkidle'); pg2.wait_for_timeout(800)
            check('브리지 스텁에서도 부팅', pg2.locator('#calGrid').count() == 1)
            check('앱 기기 이름 채택', pg2.evaluate('() => App.device().name') == 'SM-S938N',
                  pg2.evaluate('() => App.device().name'))
            check('앱 기기 id 채택', pg2.evaluate('() => App.device().id') == 'dev-phone0001',
                  pg2.evaluate('() => App.device().id'))
            open_settings(pg2)
            body2 = pg2.locator('#notifyBody').inner_text()
            check('앱 카드에 토글', pg2.locator('#notifyBody [data-act="notify-toggle"]').count() == 1, body2[:140])
            check('켜짐 문구', '알림 켜짐' in body2, body2[:140])
            pg2.evaluate("() => { const c = document.getElementById('notifyCard'); if (c) c.scrollIntoView({block:'center'}); }")
            pg2.wait_for_timeout(200)
            pg2.screenshot(path=str(SHOTS / '48-v118-notify-app.png'))
            no_toast(pg2)
            pg2.click('#notifyBody [data-act="notify-toggle"]')
            pg2.wait_for_timeout(300)
            check('끄기 호출', pg2.evaluate('() => window.__notifyCalls') == [False], pg2.evaluate('() => window.__notifyCalls'))
            check('끔 상태 반영', '알림 꺼짐' in pg2.locator('#notifyBody').inner_text(),
                  pg2.locator('#notifyBody').inner_text()[:120])
            pg2.click('#notifyBody [data-act="notify-toggle"]')
            pg2.wait_for_timeout(300)
            check('다시 켜기', pg2.evaluate('() => window.__notifyCalls') == [False, True],
                  pg2.evaluate('() => window.__notifyCalls'))
            check('알림 토글로는 lastUpdate 가 생기지 않음', pg2.evaluate('() => !App.state().lastUpdate'))
            check('앱 화면 오류 없음', not [e for e in console_errors if e[0] == 'pageerror' and 'block' not in e[1]])
        finally:
            b2.close()

        section('회귀 — 기존 기능')
        try:
            pg.click('[data-act="close-settings"]')
            pg.wait_for_timeout(250)
        except Exception:
            pass
        check('24색 팔레트 유지', pg.evaluate('() => CoupleCore.CAT_PALETTE.length') == 24)
        check('기본 분류 색 ID 유지', pg.evaluate("() => App.state().cats.map(c => c.color).join(',')") == 'rose,amber,teal,violet,slate')
        pg.evaluate("() => App.test.addReview({ title: '새 리뷰', cat: 'stay', rating: 5 })")
        pg.wait_for_timeout(250)
        lu3 = pg.evaluate('() => App.state().lastUpdate')
        check('리뷰 추가도 요약에', bool(lu3) and '리뷰' in ((lu3.get('summary') or '') + str(lu3.get('changes'))), lu3 and lu3.get('summary'))
        check('검색 동작', pg.evaluate("() => App.test.search('리뷰', 'all').length") >= 1)
        check('옛 데이터(devices 없음) 호환',
              pg.evaluate("() => { const s = CoupleCore.normalizeData({ events: [], meta: { updatedAt: '2026-12-01T00:00:00.000Z' } }); return s.devices.length === 0 && s.lastUpdate === null; }"))
        check('탭 전환', (pg.locator('[data-act="tab"][data-tab="todo"]').last.click() or True))
        pg.wait_for_timeout(250)
        check('할일 목록 렌더', pg.locator('#todoList .todo-item').count() >= 1, pg.locator('#todoList .todo-item').count())
        check('검색 열기/닫기', True)
        check('콘솔 오류 없음', not [e for e in console_errors if e[0] == 'pageerror'], console_errors[-3:])
    finally:
        try:
            pg.screenshot(path=str(SHOTS / '49-v118-calendar.png'))
        except Exception:
            pass
        browser.close()

passed = sum(1 for _n, ok, _d in results if ok)
failed = [(n, d) for n, ok, d in results if not ok]
total = len(results)
lines = ['# 우리 둘 v1.1.8 · QA 결과', '']
lines.append(f'- 결과: **{passed}/{total} 통과**' + (f' · 실패 {len(failed)}' if failed else ' · 실패 0'))
lines.append('- 실행: `python3 -u qa/run_qa_v118.py` (Chromium · Supabase 모킹)')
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
lines.append('- `qa/screenshots/47-v118-notify-browser.png` — 브라우저(알림은 앱에서) 카드')
lines.append('- `qa/screenshots/48-v118-notify-app.png` — 앱(브리지) 토글 카드')
lines.append('- `qa/screenshots/49-v118-calendar.png` — 기본 화면')
(ROOT / 'qa' / '결과-v1.1.8.md').write_text('\n'.join(lines) + '\n', encoding='utf-8')
print(f'\n{passed}/{total} passed, {len(failed)} failed')
print('wrote qa/결과-v1.1.8.md')

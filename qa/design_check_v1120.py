#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""우리 둘 v1.1.20 — 실제 렌더 검증 (Chromium / Playwright) — v1.1.20 레이아웃 회귀
  python3 qa/design_check_v1120.py
  · 좌우 16px 기준선(헤더 · D-day · 본문 · 시트) · 카드 패딩(모바일 16 / 데스크톱 20)
  · 탭바 라벨 11px(360 이하 10px) · 필터 칩 32px 균일 + 한 줄 가로 스크롤
  · v1.1.20: 위시 필터 칩(전체 · 가고 싶어요 · 다녀왔어요) 아래 → 첫 위시 카드 간격 16px(390×844 실측)
  · 이모지 고정폭 span(.em) · 가로 넘침 없음 · JS 오류 없음
"""
import http.server, socketserver, threading, pathlib, sys, json, os
os.environ['LD_LIBRARY_PATH'] = '/workspace/tmp/sysroot/usr/lib/x86_64-linux-gnu:' + os.environ.get('LD_LIBRARY_PATH', '')
from playwright.sync_api import sync_playwright

ROOT = pathlib.Path(__file__).resolve().parents[1]
SHOTS = ROOT / 'qa' / 'screenshots'
PORT = 9291

class H(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *a, **kw): super().__init__(*a, directory=str(ROOT), **kw)
    def log_message(self, *a): pass

socketserver.TCPServer.allow_reuse_address = True
httpd = socketserver.TCPServer(('127.0.0.1', PORT), H)
threading.Thread(target=httpd.serve_forever, daemon=True).start()

results = []
def check(name, cond, detail=''):
    ok = bool(cond)
    results.append((name, ok, str(detail)[:200]))
    print(('PASS ' if ok else 'FAIL ') + name + ((' · ' + str(detail)[:160]) if detail else ''), flush=True)

errors = []
with sync_playwright() as p:
    b = p.chromium.launch(args=['--disable-gpu', '--disable-dev-shm-usage'])
    for label, w, h, mobile in [('mobile', 390, 844, True), ('narrow', 360, 720, True), ('pc', 1280, 900, False)]:
        print('\n== ' + label, flush=True)
        ctx = b.new_context(viewport={'width': w, 'height': h}, is_mobile=mobile, has_touch=mobile, device_scale_factor=1)
        pg = ctx.new_page()
        pg.on('dialog', lambda d: d.accept())
        pg.on('pageerror', lambda e: errors.append(f'{label} pageerror {e}'))
        pg.on('console', lambda m: errors.append(f'{label} console {m.text}') if m.type == 'error' and 'favicon' not in m.text and 'Failed to load resource' not in m.text else None)
        pg.goto(f'http://127.0.0.1:{PORT}/index.html', wait_until='load')
        pg.wait_for_timeout(900)

        check('버전 1.1.20', pg.evaluate('() => CoupleCore.APP_VERSION') == '1.1.20', pg.evaluate('() => CoupleCore.APP_VERSION'))

        # 기준선 16px
        m = pg.evaluate("""() => {
          const g = (sel) => { const el = document.querySelector(sel); if (!el) return null; const c = getComputedStyle(el); const r = el.getBoundingClientRect(); return {pl: c.paddingLeft, pr: c.paddingRight, pt: c.paddingTop, pb: c.paddingBottom, left: r.left, w: r.width, fs: c.fontSize}; };
          return {topbar: g('.topbar-inner'), dday: g('.dday-wrap'), main: g('.app-main'), card: g('.view.active .card'), ddayCard: g('.dday-card'), ddayHead: g('.dday-head'), track: g('.dday-track'), tab: g('.tabbar button'), tabbar: g('.tabbar')};
        }""")
        check('topbar 좌우 16px', m['topbar']['pl'] == '16px' and m['topbar']['pr'] == '16px', m['topbar'])
        check('D-day 좌우 16px', m['dday']['pl'] == '16px' and m['dday']['pr'] == '16px', m['dday'])
        check('app-main 좌우 16px', m['main']['pl'] == '16px' and m['main']['pr'] == '16px', m['main'])
        check('D-day 카드·본문 카드 왼쪽 기준선 일치', abs(m['ddayCard']['left'] - m['card']['left']) < 0.6, (m['ddayCard']['left'], m['card']['left']))
        check('D-day 머리·트랙 16px 기준선 일치', abs(m['ddayHead']['left'] - (m['dday']['left'] + 16)) < 0.6 and abs(m['track']['left'] - (m['dday']['left'] + 16)) < 0.6, (m['dday']['left'], m['ddayHead']['left'], m['track']['left']))
        exp_pad = '20px' if label == 'pc' else '16px'
        check(f'카드 패딩 {exp_pad} (.card)', m['card']['pl'] == exp_pad and m['card']['pt'] == exp_pad, m['card'])
        check(f'D-day 카드 패딩 {exp_pad}', m['ddayCard']['pl'] == exp_pad and m['ddayCard']['pt'] == exp_pad, m['ddayCard'])

        # 탭바 라벨
        if label == 'pc':
            check('PC 탭바 숨김', m['tabbar']['w'] == 0, m['tabbar'])
        elif label == 'narrow':
            check('탭바 라벨 10px (360 이하)', m['tab']['fs'] == '10px', m['tab']['fs'])
        else:
            check('탭바 라벨 11px', m['tab']['fs'] == '11px', m['tab']['fs'])

        # 일정 탭: 분류·참여자 칩 32px + 이모지 고정폭
        chips = pg.evaluate("""() => {
          const rows = (sel) => Array.from(document.querySelectorAll(sel)).map(el => { const r = el.getBoundingClientRect(); const em = el.querySelector('.em'); return {h: Math.round(r.height * 100) / 100, top: Math.round(r.top), w: em ? Math.round(em.getBoundingClientRect().width * 100) / 100 : null, fs: getComputedStyle(el).fontSize}; });
          return {cat: rows('#catChips .chip'), who: rows('#whoChips .chip'), catWrap: getComputedStyle(document.querySelector('#catChips')).flexWrap, whoWrap: getComputedStyle(document.querySelector('#whoChips')).flexWrap};
        }""")
        check('일정 분류 칩 높이 32px 균일', all(abs(c['h'] - 32) < 0.6 for c in chips['cat']) and len(chips['cat']) > 0, [c['h'] for c in chips['cat']])
        check('참여자 칩 높이 32px 균일', all(abs(c['h'] - 32) < 0.6 for c in chips['who']) and len(chips['who']) > 0, [c['h'] for c in chips['who']])
        check('분류 칩 이모지 고정폭 span(.em)', all(c['w'] is not None and c['w'] > 10 for c in chips['cat'][1:]), [c['w'] for c in chips['cat'][1:]])
        check('분류 칩 이모지 폭 균일', len(set(c['w'] for c in chips['cat'][1:])) == 1, set(c['w'] for c in chips['cat'][1:]))
        check('분류 칩 한 줄 가로 스크롤', chips['catWrap'] == 'nowrap', chips['catWrap'])
        check('참여자 칩 한 줄', chips['whoWrap'] == 'nowrap', chips['whoWrap'])

        # 탭별 필터 칩: 한 줄(같은 top) + 32px
        def go_tab(tab):
            pg.evaluate("""(t) => { const b = Array.from(document.querySelectorAll('[data-act="tab"][data-tab="' + t + '"]')).filter(x => x.offsetParent !== null); (b[0] || document.querySelector('[data-tab="' + t + '"]')).click(); }""", tab)
            pg.wait_for_timeout(450)

        go_tab('todo')
        todo = pg.evaluate("""() => {
          const rows = (sel) => Array.from(document.querySelectorAll(sel)).map(el => { const r = el.getBoundingClientRect(); return {h: Math.round(r.height * 100) / 100, top: Math.round(r.top)}; });
          const wf = document.querySelector('#todoWhoFilter');
          return {chips: rows('#todoWhoFilter .chip'), wrap: wf ? getComputedStyle(wf).flexWrap : null, scrollable: wf ? wf.scrollWidth >= wf.clientWidth : null};
        }""")
        check('할일 참여자 필터 칩 32px', len(todo['chips']) > 0 and all(abs(c['h'] - 32) < 0.6 for c in todo['chips']), [c['h'] for c in todo['chips']])
        check('할일 참여자 필터 한 줄', todo['wrap'] == 'nowrap' and len(set(c['top'] for c in todo['chips'])) == 1, (todo['wrap'], [c['top'] for c in todo['chips']]))

        # 위시리스트 세그먼트
        pg.evaluate("""() => { const b = document.querySelector('[data-act="seg"][data-seg="wish"]'); if (b) b.click(); }""")
        pg.wait_for_timeout(350)
        wish = pg.evaluate("""() => {
          const box = document.querySelector('#wishChips'); const cs = Array.from(box.querySelectorAll('.chip')).map(el => { const r = el.getBoundingClientRect(); return {h: Math.round(r.height * 100) / 100, top: Math.round(r.top)}; });
          const row = box.getBoundingClientRect();
          const card = document.querySelector('#wishList .wish');
          const cr = card ? card.getBoundingClientRect() : null;
          const chipBottom = Math.max.apply(null, Array.from(box.querySelectorAll('.chip')).map(el => el.getBoundingClientRect().bottom));
          const head = document.querySelector('#wishPane .section-head').getBoundingClientRect();
          const comp = getComputedStyle(box);
          return {chips: cs, wrap: comp.flexWrap, mb: comp.marginBottom, pb: comp.paddingBottom,
            gapRowToCard: cr ? Math.round((cr.top - row.bottom) * 100) / 100 : null,
            gapChipToCard: cr ? Math.round((cr.top - chipBottom) * 100) / 100 : null,
            gapHeadToRow: Math.round((row.top - head.bottom) * 100) / 100};
        }""")
        check('위시 필터 칩 32px 한 줄', wish['wrap'] == 'nowrap' and len(wish['chips']) > 0 and all(abs(c['h'] - 32) < 0.6 for c in wish['chips']) and len(set(c['top'] for c in wish['chips'])) == 1, wish)
        check('v1.1.20 · 위시 필터 칩 아래 여백 margin-bottom 14px', wish['mb'] == '14px' and wish['pb'] == '2px', (wish['mb'], wish['pb']))
        check('v1.1.20 · 위시 필터 칩 줄 아래 → 첫 위시 카드 14px', wish['gapRowToCard'] is not None and abs(wish['gapRowToCard'] - 14) < 0.6, wish['gapRowToCard'])
        check('v1.1.20 · 칩 실제 아래 → 첫 위시 카드 16px(시인 간격)', wish['gapChipToCard'] is not None and abs(wish['gapChipToCard'] - 16) < 0.6 and wish['gapChipToCard'] >= 14, wish['gapChipToCard'])
        check('v1.1.20 · 머리 → 칩 줄 간격은 그대로 11px', abs(wish['gapHeadToRow'] - 11) < 0.6, wish['gapHeadToRow'])
        if label == 'mobile':
            for val, name in [('want', '가고 싶어요'), ('visited', '다녀왔어요'), ('all', '전체')]:
                pg.evaluate("""(v) => { const b = document.querySelector('#wishChips .chip[data-val=\"' + v + '\"]'); if (b) b.click(); }""", val)
                pg.wait_for_timeout(220)
                gv = pg.evaluate("""() => {
                  const box = document.querySelector('#wishChips');
                  const chipBottom = Math.max.apply(null, Array.from(box.querySelectorAll('.chip')).map(el => el.getBoundingClientRect().bottom));
                  const card = document.querySelector('#wishList .wish');
                  return card ? Math.round((card.getBoundingClientRect().top - chipBottom) * 100) / 100 : null;
                }""")
                check(f'v1.1.20 · 「{name}」 필터에서도 칩 → 카드 16px 유지', gv is not None and abs(gv - 16) < 0.6, gv)
            pg.screenshot(path=str(SHOTS / f'112-v1120-wish-{label}.png'))

        go_tab('review')
        rev = pg.evaluate("""() => {
          const box = document.querySelector('#reviewChips'); const cs = Array.from(box.querySelectorAll('.chip')).map(el => { const r = el.getBoundingClientRect(); return {h: Math.round(r.height * 100) / 100, top: Math.round(r.top), w: el.querySelector('.em') ? Math.round(el.querySelector('.em').getBoundingClientRect().width * 100) / 100 : null}; });
          return {chips: cs, wrap: getComputedStyle(box).flexWrap};
        }""")
        check('리뷰 필터 칩 32px 한 줄', rev['wrap'] == 'nowrap' and len(rev['chips']) > 0 and all(abs(c['h'] - 32) < 0.6 for c in rev['chips']) and len(set(c['top'] for c in rev['chips'])) == 1, rev)
        check('리뷰 칩 이모지 고정폭 span(.em)', all(c['w'] is not None and c['w'] > 10 for c in rev['chips'][1:]), [c['w'] for c in rev['chips'][1:]])

        go_tab('photos')
        ph = pg.evaluate("""() => {
          const box = document.querySelector('#photoChips'); const cs = Array.from(box.querySelectorAll('.chip')).map(el => { const r = el.getBoundingClientRect(); return {h: Math.round(r.height * 100) / 100, top: Math.round(r.top)}; });
          return {chips: cs, wrap: getComputedStyle(box).flexWrap};
        }""")
        check('사진 필터 칩 32px 한 줄', ph['wrap'] == 'nowrap' and len(ph['chips']) > 0 and all(abs(c['h'] - 32) < 0.6 for c in ph['chips']) and len(set(c['top'] for c in ph['chips'])) == 1, ph)

        go_tab('memo')
        note = pg.evaluate("""() => {
          const box = document.querySelector('#noteWhoChips'); const cs = Array.from(box.querySelectorAll('.chip')).map(el => { const r = el.getBoundingClientRect(); return {h: Math.round(r.height * 100) / 100, top: Math.round(r.top)}; });
          const card = document.querySelector('.memo-head'); const r = card.getBoundingClientRect();
          return {chips: cs, wrap: getComputedStyle(box).flexWrap, pad: getComputedStyle(card).paddingLeft, left: r.left};
        }""")
        check('메모 사람 필터 칩 32px 한 줄', note['wrap'] == 'nowrap' and len(note['chips']) > 0 and all(abs(c['h'] - 32) < 0.6 for c in note['chips']) and len(set(c['top'] for c in note['chips'])) == 1, note)
        check(f'메모 머리 카드 패딩 {exp_pad}', note['pad'] == exp_pad, note['pad'])

        # 가로 넘침 없음
        overflow = pg.evaluate('() => document.documentElement.scrollWidth - window.innerWidth')
        check('가로 넘침 없음', overflow <= 0, overflow)

        go_tab('calendar')
        pg.wait_for_timeout(300)
        pg.screenshot(path=str(SHOTS / f'111-v1120-{label}.png'))
        ctx.close()
    b.close()
httpd.shutdown()

check('콘솔·페이지 오류 없음', not errors, errors[:3])

fails = [r for r in results if not r[1]]
print(f'\n결과: {len(results) - len(fails)}/{len(results)} 통과')
sys.exit(1 if fails else 0)

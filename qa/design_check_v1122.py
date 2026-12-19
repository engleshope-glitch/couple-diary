#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""우리 둘 v1.1.22 — 실제 렌더 검증 (Chromium / Playwright) — v1.1.22 레이아웃 회귀
  python3 qa/design_check_v1122.py
  · 좌우 16px 기준선(헤더 · D-day · 본문 · 시트) · 카드 패딩(모바일 16 / 데스크톱 20)
  · 탭바 라벨 11px(360 이하 10px) · 필터 칩 32px 균일 + 한 줄 가로 스크롤
  · v1.1.20: 위시 필터 칩(전체 · 가고 싶어요 · 다녀왔어요) 아래 → 첫 위시 카드 간격 16px(390×844 실측)
  · v1.1.21: Pretendard Variable 실제 로드/렌더(CDP) · SVG 탭바 아이콘(이모지 0 · 활성/비활성)
             · 토스트가 탭바 위 12px
  · v1.1.22: D-day 카드+다가오는 기념일 좌우 2열 나란히(폭 반반 · 위 정렬 · 10px 간격 · 오른쪽 16px 기준선)
             · 달력 한 달 전체가 폰 한 화면에(390×844 5·6주 달 · 360×720 5주 달) · 범례 한 줄 · 칸 44px 이상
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
        font_reqs = []
        pg.on('response', lambda r: font_reqs.append((r.status, r.url.rsplit('/', 1)[-1])) if '/fonts/' in r.url else None)
        pg.on('pageerror', lambda e: errors.append(f'{label} pageerror {e}'))
        pg.on('console', lambda m: errors.append(f'{label} console {m.text}') if m.type == 'error' and 'favicon' not in m.text and 'Failed to load resource' not in m.text else None)
        pg.goto(f'http://127.0.0.1:{PORT}/index.html', wait_until='load')
        pg.wait_for_timeout(900)

        check('버전 1.1.22', pg.evaluate('() => CoupleCore.APP_VERSION') == '1.1.22', pg.evaluate('() => CoupleCore.APP_VERSION'))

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
            pg.screenshot(path=str(SHOTS / f'112-v1122-anniv-{label}.png'))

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

        # ── v1.1.21 · Pretendard 실제 로드/렌더 ──
        pf_state = pg.evaluate("""async () => {
          try { await document.fonts.ready; } catch (e) {}
          let loaded = [];
          try { loaded = await document.fonts.load('800 20px "Pretendard Variable"', '우리 둘 100일 2주년'); } catch (e) {}
          return { check: document.fonts.check('16px "Pretendard Variable"', '우리 둘 100일'), loaded: loaded.map(f => f.status), bodyFont: getComputedStyle(document.body).fontFamily };
        }""")
        check('v1.1.21 · Pretendard Variable 로드', pf_state['check'] is True and len(pf_state['loaded']) >= 1 and all(x == 'loaded' for x in pf_state['loaded']), pf_state)
        check('v1.1.21 · body 글꼴 = Pretendard Variable', pf_state['bodyFont'].split(',')[0].strip().strip('"\'') == 'Pretendard Variable', pf_state['bodyFont'][:50])
        css_reqs = [x for x in font_reqs if x[1] == 'pretendard-variable.css']
        woff_reqs = [x for x in font_reqs if x[1].endswith('.woff2')]
        check('v1.1.21 · font CSS 200 · woff2 조각 200(font/woff2)', css_reqs and css_reqs[0][0] == 200 and len(woff_reqs) >= 2 and all(s == 200 for s, _ in woff_reqs), (css_reqs[:1], len(woff_reqs), woff_reqs[:3]))
        cdp = ctx.new_cdp_session(pg)
        cdp.send('DOM.enable'); cdp.send('CSS.enable')
        cdoc = cdp.send('DOM.getDocument', {'depth': 1})
        cnode = cdp.send('DOM.querySelector', {'nodeId': cdoc['root']['nodeId'], 'selector': '.brand-t'})
        cpf = cdp.send('CSS.getPlatformFontsForNode', {'nodeId': cnode['nodeId']}) if cnode.get('nodeId') else {'fonts': []}
        fams = [f.get('familyName') for f in cpf.get('fonts', [])]
        check('v1.1.21 · 실제 렌더 글꼴 Pretendard Variable (CDP)', len(fams) >= 1 and all(f == 'Pretendard Variable' for f in fams), cpf)
        try:
            cdp.detach()
        except Exception:
            pass

        # ── v1.1.21 · SVG 탭바 아이콘 ──
        go_tab('calendar')
        pg.wait_for_timeout(250)
        tb = pg.evaluate("""() => {
          const emojiRe = /[\\u{1F000}-\\u{1FAFF}\\u{2600}-\\u{27BF}\\u{FE0F}]/u;
          const btns = [...document.querySelectorAll('#tabbar button')];
          return btns.map(b => {
            const svg = b.querySelector('.tb-ic svg');
            const use = svg ? svg.querySelector('use') : null;
            return { text: b.textContent.trim(), emoji: emojiRe.test(b.textContent), href: use ? use.getAttribute('href') : '',
              w: svg ? Math.round(svg.getBoundingClientRect().width * 100) / 100 : 0,
              sw: svg ? getComputedStyle(svg).strokeWidth : '', color: getComputedStyle(b).color, on: b.classList.contains('on'),
              filter: svg ? getComputedStyle(b.querySelector('.tb-ic')).filter : '' };
          });
        }""")
        if label == 'pc':
            check('v1.1.21 · PC 탭바 숨김 · PC 탭 SVG 5개', m['tabbar']['w'] == 0 and pg.evaluate("() => [...document.querySelectorAll('.pc-tab')].filter(b => b.querySelector('svg')).length") == 5)
        else:
            exp_icon = 21 if label == 'narrow' else 23
            check(f'v1.1.21 · 탭바 SVG 5개 · 이모지 0 ({label})', len(tb) == 5 and all((not t['emoji']) and t['href'].startswith('#i-tab-') for t in tb), [t['text'] for t in tb])
            check(f'v1.1.21 · 탭 아이콘 {exp_icon}px · grayscale 필터 없음 ({label})', all(t['w'] == exp_icon for t in tb) and all(t['filter'] == 'none' for t in tb), [(t['w'], t['filter']) for t in tb])
            check(f'v1.1.21 · 활성/비활성 색·굵기 구분 ({label})', tb[0]['on'] and tb[0]['color'] == 'rgb(192, 95, 120)' and tb[0]['sw'] == '2.15px' and all((not t['on']) and t['color'] == 'rgb(118, 102, 109)' and t['sw'] == '1.75px' for t in tb[1:]), [(t['color'], t['sw']) for t in tb])

        # ── v1.1.22 · D-day 카드 + 다가오는 기념일 좌우 2열 나란히 ──
        ann = pg.evaluate("""() => {
          const box = document.getElementById('annivSuggest');
          const r = box.getBoundingClientRect();
          const card = document.querySelector('.dday-card').getBoundingClientRect();
          const track = document.getElementById('ddayTrack').getBoundingClientRect();
          const dots = document.getElementById('ddayDots').getBoundingClientRect();
          const wrap = document.querySelector('.dday-wrap').getBoundingClientRect();
          const items = [...box.querySelectorAll('.anniv-item')].map(el => {
            const b = el.querySelector('.an-add').getBoundingClientRect();
            const ir = el.getBoundingClientRect();
            const sub = el.querySelector('.an-sub');
            return { h: Math.round(ir.height * 100) / 100, w: Math.round(ir.width * 100) / 100, btnH: Math.round(b.height), btnW: Math.round(b.width), left: Math.round(ir.left * 100) / 100, right: Math.round(ir.right * 100) / 100, subClip: sub.scrollWidth > sub.clientWidth + 0.5 };
          });
          const fs = (el) => el ? parseFloat(getComputedStyle(el).fontSize) : null;
          return { hidden: box.hidden, left: Math.round(r.left * 100) / 100, right: Math.round(r.right * 100) / 100, top: Math.round(r.top * 100) / 100, bottom: Math.round(r.bottom * 100) / 100,
            cardLeft: Math.round(card.left * 100) / 100, cardRight: Math.round(card.right * 100) / 100, cardTop: Math.round(card.top * 100) / 100, cardW: Math.round(card.width * 100) / 100, boxW: Math.round(r.width * 100) / 100,
            dotsBottom: Math.round(dots.bottom * 100) / 100, trackRight: Math.round(track.right * 100) / 100, trackBottom: Math.round(track.bottom * 100) / 100,
            wrapRight: Math.round(wrap.right * 100) / 100, vw: window.innerWidth,
            fonts: { lbl: fs(box.querySelector('.an-lbl')), sub: fs(box.querySelector('.an-sub')), cap: fs(box.querySelector('.anniv-cap')) },
            items };
        }""")
        check('v1.1.22 · 제안 카드 보임 · 1~2개', ann['hidden'] is False and 1 <= len(ann['items']) <= 2, ann['items'])
        if label == 'pc':
            check('v1.1.22 · 제안 카드 D-day 오른쪽 나란히 (PC)', ann['left'] >= ann['trackRight'] + 8 and abs(ann['top'] - ann['cardTop']) < 0.6 and abs(ann['bottom'] - ann['trackBottom']) < 0.6, (ann['left'], ann['trackRight'], ann['top'], ann['cardTop']))
        else:
            check(f'v1.1.22 · D-day 카드·제안 카드 좌우 2열 나란히 ({label})', abs(ann['left'] - (ann['cardRight'] + 10)) < 0.6 and abs(ann['top'] - ann['cardTop']) < 0.6 and abs(ann['boxW'] - ann['cardW']) < 0.6, (ann['cardRight'], ann['left'], ann['top'], ann['cardTop'], ann['cardW'], ann['boxW']))
        check(f'v1.1.22 · 제안 카드 오른쪽 16px 기준선 ({label})', abs(ann['right'] - (ann['wrapRight'] - 16)) < 0.6, (ann['right'], ann['wrapRight']))
        check(f'v1.1.22 · 제안 항목 간격 · 32px 추가 버튼 · 안쪽 배치 · 날짜/D-day 잘림 없음 ({label})', all(it['h'] >= 30 and it['btnH'] == 32 and it['left'] >= ann['left'] - 0.6 and it['right'] <= ann['right'] + 0.6 and not it['subClip'] for it in ann['items']), ann['items'])
        check(f'v1.1.22 · 제안 카드 가로 넘침 없음 ({label})', ann['right'] <= ann['vw'] - 16 + 0.6, (ann['right'], ann['vw']))
        check(f'v1.1.22 · 제안 글자 최소 10px 이상 ({label})', all(v is not None and v >= 10 for v in ann['fonts'].values()), ann['fonts'])

        # ── v1.1.22 · 달력 한 달 전체가 폰 한 화면에 ──
        def cal_geom():
            return pg.evaluate("""() => {
              const q = (s) => document.querySelector(s);
              const rb = (el) => { const r = el.getBoundingClientRect(); return {t: Math.round(r.top*100)/100, b: Math.round(r.bottom*100)/100, h: Math.round(r.height*100)/100, l: Math.round(r.left*100)/100, r: Math.round(r.right*100)/100}; };
              const weeks = [...document.querySelectorAll('.cal-week')];
              const lg = q('.cal-legend'); const tab = q('.tabbar'); const cell = q('.cal-cell');
              const span = lg.querySelector('span');
              return { title: q('#calTitle').textContent, weeks: weeks.length, card: rb(q('.cal-card')), lastWeekBottom: Math.round(weeks[weeks.length-1].getBoundingClientRect().bottom*100)/100,
                legend: rb(lg), legendWrap: getComputedStyle(lg).flexWrap, legendScrollW: lg.scrollWidth, legendClientW: lg.clientWidth, legendFont: parseFloat(getComputedStyle(span).fontSize),
                tabTop: Math.round(tab.getBoundingClientRect().top*100)/100, tabW: Math.round(tab.getBoundingClientRect().width), cellH: Math.round(cell.getBoundingClientRect().height*100)/100, cellW: Math.round(cell.getBoundingClientRect().width*100)/100,
                overflowX: document.documentElement.scrollWidth - innerWidth };
            }""")
        cg = cal_geom()
        check(f'v1.1.22 · 범례 한 줄(nowrap) · 글자 10px 이상 ({label})', cg['legendWrap'] == 'nowrap' and cg['legend']['h'] <= 26 and cg['legendFont'] >= 10, (cg['legend'], cg['legendWrap'], cg['legendFont']))
        check(f'v1.1.22 · 달력 칸 높이 44px 이상 · 가로 넘침 없음 ({label})', cg['cellH'] >= 44 and cg['overflowX'] <= 0, (cg['cellH'], cg['overflowX']))
        if label != 'pc':
            check(f'v1.1.22 · 현재 달({cg["weeks"]}주) 달력 카드·마지막 주·범례가 탭바 위 ({label})', cg['card']['b'] <= cg['tabTop'] - 1 and cg['lastWeekBottom'] <= cg['tabTop'] - 1 and cg['legend']['b'] <= cg['tabTop'] - 1, (cg['card']['b'], cg['lastWeekBottom'], cg['legend']['b'], cg['tabTop']))
        if label == 'mobile':
            check('v1.1.22 · 390px 범례 가로 넘침 없음', cg['legendScrollW'] <= cg['legendClientW'] + 0.6, (cg['legendScrollW'], cg['legendClientW']))
            pg.evaluate("() => { const t = document.getElementById('toast'); if (t) { t.className = 'toast'; t.textContent = ''; } }")
            for _ in range(24):
                if pg.evaluate("() => document.getElementById('calTitle').textContent") == '2027년 1월':
                    break
                pg.click('[data-act="cal-next"]'); pg.wait_for_timeout(220)
            pg.wait_for_timeout(200)
            cg6 = cal_geom()
            check('v1.1.22 · 6주 달(2027년 1월) 카드·마지막 주·범례 탭바 위 (390×844)', cg6['title'] == '2027년 1월' and cg6['weeks'] == 6 and cg6['card']['b'] <= cg6['tabTop'] - 1 and cg6['lastWeekBottom'] <= cg6['tabTop'] - 1 and cg6['legend']['b'] <= cg6['tabTop'] - 1, (cg6['title'], cg6['weeks'], cg6['card']['b'], cg6['lastWeekBottom'], cg6['legend']['b'], cg6['tabTop']))
            pg.screenshot(path=str(SHOTS / '112-v1122-6week-mobile.png'))
            pg.set_viewport_size({'width': 390, 'height': 800}); pg.wait_for_timeout(300)
            cg800 = cal_geom()
            check('v1.1.22 · 6주 달 한 화면에 (390×800)', cg800['card']['b'] <= cg800['tabTop'] - 1 and cg800['lastWeekBottom'] <= cg800['tabTop'] - 1 and cg800['legend']['b'] <= cg800['tabTop'] - 1, (cg800['card']['b'], cg800['lastWeekBottom'], cg800['legend']['b'], cg800['tabTop']))
            pg.set_viewport_size({'width': 390, 'height': 844}); pg.wait_for_timeout(300)
            pg.click('[data-act="cal-today"]'); pg.wait_for_timeout(320)
            cg0 = cal_geom()
            check('v1.1.22 · 오늘 달로 복귀', cg0['weeks'] in (5, 6) and cg0['card']['b'] <= cg0['tabTop'] - 1, (cg0['title'], cg0['weeks'], cg0['card']['b'], cg0['tabTop']))
            pg.screenshot(path=str(SHOTS / '113-v1122-mobile.png'))
            pg.evaluate("() => { document.documentElement.setAttribute('data-theme', 'dark'); }"); pg.wait_for_timeout(220)
            pg.evaluate("() => { const t = document.getElementById('toast'); if (t) { t.className = 'toast'; t.textContent = ''; } }")
            cgd = cal_geom()
            check('v1.1.22 · 다크 모드에서도 한 달 전체 탭바 위 (390×844)', cgd['card']['b'] <= cgd['tabTop'] - 1 and cgd['lastWeekBottom'] <= cgd['tabTop'] - 1, (cgd['card']['b'], cgd['tabTop']))
            pg.screenshot(path=str(SHOTS / '114-v1122-dark-mobile.png'))
            pg.evaluate("() => { document.documentElement.setAttribute('data-theme', 'light'); }"); pg.wait_for_timeout(150)

        # ── v1.1.21 · 토스트 위치(탭바 위 12px) ──
        pg.evaluate("() => { const b = document.getElementById('themeBtn'); if (b) b.click(); }")
        pg.wait_for_timeout(420)
        tst = pg.evaluate("""() => {
          const t = document.getElementById('toast');
          const tr = t.getBoundingClientRect();
          const tbEl = document.querySelector('.tabbar');
          const tb = tbEl.getBoundingClientRect();
          return { on: t.classList.contains('on'), bottom: tr.bottom, gap: Math.round((tb.top - tr.bottom) * 100) / 100,
            fromBottom: Math.round((window.innerHeight - tr.bottom) * 100) / 100, w: tr.width, maxW: getComputedStyle(t).maxWidth, pe: getComputedStyle(t).pointerEvents };
        }""")
        if label == 'pc':
            check('v1.1.21 · PC 토스트 바닥 32px · 폭 340 이하', tst['on'] and tst['fromBottom'] == 32 and tst['w'] <= 340 and tst['pe'] == 'none', tst)
        else:
            check('v1.1.21 · 토스트 탭바 위 12px(겹침 없음)', tst['on'] and 11.4 <= tst['gap'] <= 12.6 and tst['w'] <= 340 and tst['pe'] == 'none', tst)
        pg.evaluate("() => { const b = document.getElementById('themeBtn'); if (b) b.click(); }")
        pg.wait_for_timeout(120)

        go_tab('calendar')
        pg.wait_for_timeout(300)
        pg.screenshot(path=str(SHOTS / f'111-v1122-{label}.png'))
        ctx.close()
    b.close()
httpd.shutdown()

check('콘솔·페이지 오류 없음', not errors, errors[:3])

fails = [r for r in results if not r[1]]
print(f'\n결과: {len(results) - len(fails)}/{len(results)} 통과')
sys.exit(1 if fails else 0)

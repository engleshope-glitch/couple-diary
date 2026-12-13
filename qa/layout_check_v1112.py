#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""v1.1.12 레이아웃 확인 — 모바일(390)·PC(1280)에서 월별 폴더·날짜별 섹션·전체 날짜별 화면을 캡처한다.
Drive 없이 App.test.setPhotos 로 사진만 채워 그리드 배치를 본다."""
import http.server, socketserver, threading, pathlib, functools
from playwright.sync_api import sync_playwright

ROOT = pathlib.Path(__file__).resolve().parents[1]
SHOTS = ROOT / 'qa' / 'screenshots'
PORT = 9188
Handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(ROOT))
socketserver.TCPServer.allow_reuse_address = True
httpd = socketserver.TCPServer(('127.0.0.1', PORT), Handler)
threading.Thread(target=httpd.serve_forever, daemon=True).start()

PHOTOS = """() => {
  const out = [];
  const pad = (n) => (n < 10 ? '0' + n : '' + n);
  for (let i = 0; i < 40; i += 1) {
    const m = i < 26 ? 12 : 11;
    const d = (i % 26) + 1;
    out.push({ id: 'ph' + i, fileId: 'F' + i, name: '사진' + i + '.jpg', mime: 'image/jpeg', size: 900000 + i,
      w: 800, h: 600, desc: '', by: [i % 2 ? 'b' : 'a'], takenAt: '2026-' + pad(m) + '-' + pad(d),
      dateSrc: i % 3 === 0 ? 'exif' : (i % 3 === 1 ? 'name' : 'upload'), createdAt: '2026-12-01T00:00:00Z',
      updatedAt: '2026-12-01T00:00:00Z' });
  }
  return out;
}"""

errors = []
with sync_playwright() as p:
    b = p.chromium.launch(args=['--disable-gpu', '--disable-dev-shm-usage'])
    for label, w, h, mobile in [('mobile', 390, 844, True), ('pc', 1280, 900, False)]:
        ctx = b.new_context(viewport={'width': w, 'height': h}, is_mobile=mobile, has_touch=mobile,
                            device_scale_factor=2 if mobile else 1)
        pg = ctx.new_page()
        pg.on('pageerror', lambda e: errors.append(str(e)))
        pg.goto(f'http://127.0.0.1:{PORT}/', wait_until='networkidle')
        pg.wait_for_timeout(800)
        pg.evaluate("() => { const b = Array.from(document.querySelectorAll('[data-act=\"tab\"][data-tab=\"photos\"]')).filter(x => x.offsetParent !== null); (b[0] || document.querySelector('[data-tab=photos]')).click(); }")
        pg.wait_for_timeout(400)
        pg.evaluate('(list) => App.test.setPhotos(list)', pg.evaluate(PHOTOS))
        pg.wait_for_timeout(500)
        pg.screenshot(path=str(SHOTS / f'87-v1112-{label}-months.png'))
        print(label, 'months', pg.evaluate('() => App.test.monthFolders()'))
        pg.evaluate("() => document.querySelector('#photoGrid .photo-month[data-month=\"2026-12\"]').click()")
        pg.wait_for_timeout(400)
        pg.screenshot(path=str(SHOTS / f'88-v1112-{label}-sections.png'))
        heads = pg.evaluate('() => App.test.dayHeads()')
        print(label, 'heads', len(heads), heads[:2], 'cells', pg.evaluate('() => App.test.photoView().cells'))
        pg.evaluate("() => document.querySelector('#photoViewSeg button[data-val=\"day\"]').click()")
        pg.wait_for_timeout(400)
        pg.screenshot(path=str(SHOTS / f'89-v1112-{label}-alldays.png'))
        print(label, 'alldays months', pg.evaluate('() => App.test.photoView().monthDivs'))
        ctx.close()
    b.close()
httpd.shutdown()
print('errors', errors)

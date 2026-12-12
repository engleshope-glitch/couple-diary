#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""배포 확인 — GitHub Pages 실사이트를 Chromium 으로 열어 v1.1.12 렌더·콘솔 오류 0 을 본다."""
import pathlib
from playwright.sync_api import sync_playwright

URL = 'https://engleshope-glitch.github.io/couple-diary/?v=1112'
OUT = pathlib.Path('/workspace/deliverables/couple-diary/qa/screenshots')
errors = []
with sync_playwright() as p:
    b = p.chromium.launch(args=['--disable-gpu', '--disable-dev-shm-usage'])
    ctx = b.new_context(viewport={'width': 390, 'height': 844}, is_mobile=True, has_touch=True)
    pg = ctx.new_page()
    pg.on('console', lambda m: errors.append((m.type, m.text)) if m.type == 'error' else None)
    pg.on('pageerror', lambda e: errors.append(('pageerror', str(e))))
    pg.goto(URL, wait_until='networkidle')
    pg.wait_for_timeout(2500)
    print('title', pg.title())
    print('version', pg.evaluate('() => CoupleCore.APP_VERSION'))
    print('calendar', pg.locator('#calGrid').count())
    pg.locator('[data-act="tab"][data-tab="photos"]').last.click()
    pg.wait_for_timeout(900)
    print('view switch', pg.locator('#photoViewSeg button').count())
    print('month pressed', pg.locator('#photoViewSeg button[data-val="month"]').get_attribute('aria-pressed'))
    print('photo tab', pg.locator('#photoSub').inner_text())
    pg.screenshot(path=str(OUT / '86-v1112-live-pages.png'))
    print('errors', [e for e in errors if 'favicon' not in e[1]])
    b.close()

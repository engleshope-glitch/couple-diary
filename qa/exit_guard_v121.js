#!/usr/bin/env node
/*
 * 우리 둘 v1.2.1 — 뒤로가기 2번 종료 가드 공통 사양 정적 검사
 *
 *   node qa/exit_guard_v121.js
 *
 * 확인하는 것
 *   · 버전 1.2.1 · sw.js 캐시 couple-diary-v1.2.1 · README v1.2.1
 *   · 첫 뒤로가기: 가드 { __dbExit: 1 } 를 현재 URL·해시로 다시 pushState + 토스트 '한 번 더 누르면 종료됩니다'(2초, db-exit)
 *   · 2초 안 두 번째 뒤로가기: 가드를 다시 쌓지 않고 history.back() 으로 종료
 *   · 모달·시트·라이트박스·달 폴더가 열려 있으면 닫기 우선(종료 토스트 없음)
 *   · 다크 반투명 알약 CSS · pointer-events:none · 앱(WebView)에서는 가드 없음
 */
'use strict';

const fs = require('fs');
const path = require('path');

const ROOT = path.resolve(__dirname, '..');
const html = fs.readFileSync(path.join(ROOT, 'index.html'), 'utf8');
const sw = fs.readFileSync(path.join(ROOT, 'sw.js'), 'utf8');
const readme = fs.readFileSync(path.join(ROOT, 'README.md'), 'utf8');
const results = [];

function check(name, cond, detail) {
  results.push({ name, ok: !!cond });
  console.log((cond ? 'PASS ' : 'FAIL ') + name + (!cond && detail !== undefined ? ' · ' + String(detail).slice(0, 200) : ''));
}
function sliceBetween(src, startToken, endToken, from) {
  const at = src.indexOf(startToken, from || 0);
  if (at < 0) return '';
  const end = src.indexOf(endToken, at + startToken.length);
  return src.slice(at, end > at ? end : at + 3000);
}

/* ── 버전 · 캐시 ─────────────────────────────────── */
check("버전: APP_VERSION 1.2.4", html.indexOf("var APP_VERSION = '1.2.4'") >= 0 && html.indexOf("var APP_VERSION = '1.2.1'") < 0);
check("캐시: sw.js couple-diary-v1.2.4", sw.indexOf("const CACHE = 'couple-diary-v1.2.4'") >= 0 && sw.indexOf("const CACHE = 'couple-diary-v1.2.1'") < 0);
check('README v1.2.4', readme.indexOf('커플 다이어리 v1.2.4') >= 0 && readme.indexOf('뒤로가기 2번 종료') >= 0);

/* ── 공통 사양 ───────────────────────────────────── */
check('종료 토스트 문구 「한 번 더 누르면 종료됩니다」', html.indexOf("var EXIT_GUARD_TOAST = '한 번 더 누르면 종료됩니다';") >= 0);
check('옛 토스트 문구 없음', html.indexOf('한 번 더 뒤로가기를 누르면 종료됩니다') < 0);
check('가드 노출 EXIT_GUARD_MS = 2000', html.indexOf('var EXIT_GUARD_MS = 2000;') >= 0);
check("가드 state { __dbExit: 1, t: 1 } + 현재 URL·해시 유지", html.indexOf("history.pushState({ __dbExit: 1, t: 1 }, '', location.href);") >= 0);
check('옛 가드 state(__backExitGuard) 없음', html.indexOf('__backExitGuard') < 0);
check('토스트 2초·db-exit 클래스로 호출', html.indexOf("toast(EXIT_GUARD_TOAST, EXIT_GUARD_MS, 'db-exit');") >= 0);

const toastFn = sliceBetween(html, 'function toast(msg, ms, cls) {', '\n  function find(');
check('toast(): 시간·클래스 인자 지원', toastFn.indexOf("'toast' + (cls ? ' ' + cls : '') + ' on'") >= 0 && toastFn.indexOf('ms || 2600') >= 0, toastFn.slice(0, 120));

const armFn = sliceBetween(html, 'function exitGuardArm() {', '\n  /* 겹의 열림');
check('exitGuardArm: 토스트 후 2초 타이머는 armed 해제만', armFn.indexOf('backNav.armed = false;') >= 0 && armFn.indexOf('exitGuardPush') < 0, armFn);

const popFn = sliceBetween(html, 'function onBackPop() {', '\n  function bindBack()');
const popMain = popFn.slice(popFn.indexOf('if (backNav.armed) {'));
const armedBlock = popMain.slice(0, popMain.indexOf('history.back();'));
check('두 번째 뒤로가기: 가드를 다시 쌓지 않고 history.back()', popMain.indexOf('if (backNav.armed) {') === 0 && popMain.indexOf('history.back();') >= 0 && armedBlock.indexOf('exitGuardPush') < 0, armedBlock);
check('첫 뒤로가기: 가드 재설치 + 토스트(arm)', popMain.indexOf('history.back();') >= 0 && popMain.indexOf('exitGuardPush(true);') > popMain.indexOf('history.back();') && popMain.indexOf('exitGuardArm();') > popMain.indexOf('exitGuardPush(true);'), popMain);
check('열린 겹(모달·시트·라이트박스·달 폴더) 우선 — 닫기 분기가 armed 보다 먼저', popFn.indexOf('if (backNav.pushed || backCanStep()) {') >= 0 && popFn.indexOf('if (backNav.pushed || backCanStep()) {') < popFn.indexOf('if (backNav.armed) {'), popFn);

const syncFn = sliceBetween(html, 'function backSync() {', '\n  /* 브라우저·PWA 뒤로가기');
check('backSync: 겹이 열리면 가드 { __dbExit: 1 } 보장 · 닫으면 표시 정리', syncFn.indexOf('exitGuardPush();') >= 0 && syncFn.indexOf('history.pushState({ coupleBack: 1 }') >= 0 && syncFn.indexOf('__backExitGuard') < 0);

check('APK(WebView)에서는 가드 없음(backNative)', (() => {
  const pushFn = sliceBetween(html, 'function exitGuardPush(trusted) {', '\n  function exitGuardDisarm()');
  return pushFn.indexOf('if (backNative()) return;') >= 0 && popFn.indexOf('if (backNative()) return;') >= 0;
})());

/* ── 스타일: 다크 반투명 알약 · pointer-events:none · 하단 중앙 ── */
const toastCss = html.slice(html.indexOf('.toast{'), html.indexOf('.toast{') + 420);
check('토스트 CSS: pointer-events:none · 하단 중앙(left:50% · translate -50%)', toastCss.indexOf('pointer-events:none') >= 0 && toastCss.indexOf('left:50%') >= 0 && toastCss.indexOf('translate(-50%') >= 0);
check('다크 반투명 알약(.toast.db-exit): rgba(17,24,39,.88) · border-radius:999px · 다크 테마도 동일', /\.toast\.db-exit\{[^}]*background:rgba\(17,24,39,\.88\)[^}]*border-radius:999px/.test(html) && /:root\[data-theme="dark"\] \.toast\.db-exit\{[^}]*background:rgba\(17,24,39,\.88\)/.test(html));

/* ── 인라인 스크립트 문법 ─────────────────────────── */
check('인라인 <script> 문법', (() => {
  const re = /<script(?![^>]*\bsrc=)([^>]*)>([\s\S]*?)<\/script>/gi;
  let m, n = 0;
  while ((m = re.exec(html))) {
    if (/type=["'](application\/(ld\+)?json|text\/template)["']/i.test(m[1])) continue;
    n += 1;
    try { new Function(m[2]); } catch (e) { return false; }
  }
  return n > 0;
})());

const failed = results.filter(r => !r.ok).length;
console.log('\n결과: ' + (results.length - failed) + '/' + results.length + ' 통과 · 실패 ' + failed);
process.exit(failed ? 1 : 0);

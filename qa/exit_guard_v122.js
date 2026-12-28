#!/usr/bin/env node
/*
 * 우리 둘 v1.2.2 — 뒤로가기 2번 종료 가드: 실제 사용자 입력(e.isTrusted)에서만 가드 쌓기 정적 + 동작 검사
 *
 *   node qa/exit_guard_v122.js
 *
 * 확인하는 것
 *   · 버전 1.2.2 · sw.js 캐시 couple-diary-v1.2.2 · README v1.2.2 · 변경사항-v1.2.2.md
 *   · 페이지 로드 때 pushState 없음 · 입력 5종(pointerdown·touchstart·touchend·click·keydown) trusted만 쌓음
 *   · 로드 직후 trusted:false → 첫 신뢰 입력에서 trusted:true + history.length 정확히 +1 → 2차 입력 중복 push 0
 *   · 1차 뒤로가기 토스트·가드 재설치·유지 → 2차 뒤로가기 history.back() 이탈 → 2초 경과 시 재안내
 */
'use strict';

const fs = require('fs');
const path = require('path');
const vm = require('vm');

const ROOT = path.resolve(__dirname, '..');
const html = fs.readFileSync(path.join(ROOT, 'index.html'), 'utf8');
const sw = fs.readFileSync(path.join(ROOT, 'sw.js'), 'utf8');
const readme = fs.readFileSync(path.join(ROOT, 'README.md'), 'utf8');
const results = [];

function check(name, cond, detail) {
  results.push({ name, ok: !!cond });
  console.log((cond ? 'PASS ' : 'FAIL ') + name + (!cond && detail !== undefined ? ' · ' + String(detail).slice(0, 240) : ''));
}
function sliceBetween(src, startToken, endToken, from) {
  const at = src.indexOf(startToken, from || 0);
  if (at < 0) return '';
  const end = src.indexOf(endToken, at + startToken.length);
  return src.slice(at, end > at ? end : at + 3000);
}

/* ── 버전 · 캐시 ─────────────────────────────────── */
check("버전: APP_VERSION 1.2.2", html.indexOf("var APP_VERSION = '1.2.2'") >= 0 && html.indexOf("var APP_VERSION = '1.2.1'") < 0);
check("캐시: sw.js couple-diary-v1.2.2", sw.indexOf("const CACHE = 'couple-diary-v1.2.2'") >= 0 && sw.indexOf("const CACHE = 'couple-diary-v1.2.1'") < 0);
check('README v1.2.2', readme.indexOf('커플 다이어리 v1.2.2') >= 0 && readme.indexOf('뒤로가기 2번 종료') >= 0);
check('변경사항-v1.2.2.md 있음', fs.existsSync(path.join(ROOT, '변경사항-v1.2.2.md')));

/* ── 정적 규칙 ───────────────────────────────────── */
check('backNav.guardTrusted 초기값 false', html.indexOf("var backNav = { pushed: false, skip: 0, guard: false, guardTrusted: false, armed: false, exitTimer: null };") >= 0);
check("입력 목록 5종: pointerdown · touchstart · touchend · click · keydown", html.indexOf("var EXIT_GUARD_INPUTS = ['pointerdown', 'touchstart', 'touchend', 'click', 'keydown'];") >= 0);
check("가드 state { __dbExit: 1, t: 1 }", html.indexOf("history.pushState({ __dbExit: 1, t: 1 }, '', location.href);") >= 0);
check('exitGuardOnInput: isTrusted:false 무시 + 이미 trusted 가드면 중복 없음 + userActivation 확인', (() => {
  const body = sliceBetween(html, 'function exitGuardOnInput(ev) {', '\n  /* 사용자 입력·창 열기 때');
  return body.indexOf('if (!ev || ev.isTrusted === false) return;') >= 0
    && body.indexOf('if (backNav.guard && backNav.guardTrusted) return;') >= 0
    && body.indexOf('navigator.userActivation') >= 0
    && body.indexOf('exitGuardActivated()') >= 0
    && body.indexOf('exitGuardPush(true);') >= 0;
})(), sliceBetween(html, 'function exitGuardOnInput(ev) {', '\n  /* 사용자 입력·창 열기 때', 0).slice(0, 400));
check('입력 리스너 5종 capture·passive 등록', html.indexOf("document.addEventListener(EXIT_GUARD_INPUTS[gi], exitGuardOnInput, { capture: true, passive: true });") >= 0);
check('exitGuardPush: 사용자 활성화 없는 pushState 금지', (() => {
  const body = sliceBetween(html, 'function exitGuardPush(trusted) {', '\n  function exitGuardDisarm()');
  return body.indexOf('if (!trusted && !exitGuardActivated()) return;') >= 0 && body.indexOf('backNav.guardTrusted = true;') >= 0;
})());
check('로드(부팅) 때 exitGuardEnsure/pushState 를 부르지 않는다', (() => {
  const at = html.indexOf('applyTheme();\n    bind();');
  const body = html.slice(at, at + 400);
  return at >= 0 && body.indexOf('exitGuardEnsure();') < 0 && body.indexOf('exitGuardPush(') < 0 && body.indexOf('exitGuardOnInput') >= 0;
})());
check('backState 훅에 guardTrusted 노출', html.indexOf('guardTrusted: !!backNav.guardTrusted,') >= 0);

/* ── 동작 검사: 가상 history · navigator 로 가드 블록 실행 ── */
function loadGuard(initialActivated) {
  const start = html.indexOf('function exitGuardActivated() {');
  const end = html.indexOf('\n  function bindBack() {', start);
  if (start < 0 || end <= start) throw new Error('가드 블록을 찾지 못함');
  const code = html.slice(start, end) + '\n;({ backNav, exitGuardActivated, exitGuardPush, exitGuardDisarm, exitGuardOnInput, exitGuardEnsure, exitGuardArm, backSync, onBackPop });';
  const hist = {
    stack: [{ state: null, url: 'https://engleshope-glitch.github.io/couple-diary/' }],
    idx: 0,
    length: 1,
    pushCalls: 0,
    backCalls: 0,
  };
  hist.pushState = function (st, title, url) {
    hist.stack = hist.stack.slice(0, hist.idx + 1);
    hist.stack.push({ state: st, url: String(url) });
    hist.idx = hist.stack.length - 1;
    hist.length = hist.stack.length;
    hist.pushCalls += 1;
  };
  hist.back = function () { hist.backCalls += 1; if (hist.idx > 0) hist.idx -= 1; };
  const timers = [];
  const toasts = [];
  const nav = { userActivation: { hasBeenActive: !!initialActivated } };
  const ctx = {
    backNav: { pushed: false, skip: 0, guard: false, guardTrusted: false, armed: false, exitTimer: null },
    backNative: () => false,
    backCanStep: () => false,
    backStep: () => false,
    $: () => ({ hidden: true }),
    toast: (msg, ms, cls) => { toasts.push({ msg, ms, cls }); },
    location: { href: 'https://engleshope-glitch.github.io/couple-diary/' },
    history: hist,
    window: { history: hist, addEventListener: function () {} },
    navigator: nav,
    setTimeout: (fn, ms) => { timers.push({ fn, ms }); return timers.length; },
    clearTimeout: () => {},
    EXIT_GUARD_MS: 2000,
    EXIT_GUARD_TOAST: '한 번 더 누르면 종료됩니다',
  };
  vm.createContext(ctx);
  vm.runInContext(code, ctx);
  return { g: ctx, hist, nav, timers, toasts };
}
function fire(env, type, trusted) {
  env.g.exitGuardOnInput({ type, isTrusted: trusted === undefined ? true : trusted });
}

check('로드 직후: guardTrusted:false · guard:false · pushState 0(history.length 1)', (() => {
  const env = loadGuard(false);
  return env.g.backNav.guard === false && env.g.backNav.guardTrusted === false && env.hist.pushCalls === 0 && env.hist.length === 1;
})());
check('isTrusted:false 합성 이벤트는 쌓지 않음', (() => {
  const env = loadGuard(true);
  fire(env, 'click', false);
  fire(env, 'pointerdown', false);
  return env.hist.pushCalls === 0 && env.g.backNav.guardTrusted === false;
})());
check('hasBeenActive:false pointerdown 은 건너뛰고 touchend 에서 쌓음', (() => {
  const env = loadGuard(false);
  fire(env, 'pointerdown', true);
  const skipped = env.hist.pushCalls === 0 && env.g.backNav.guardTrusted === false;
  env.nav.userActivation.hasBeenActive = true;
  fire(env, 'touchend', true);
  return skipped && env.hist.pushCalls === 1 && env.g.backNav.guard === true && env.g.backNav.guardTrusted === true;
})());
check('첫 신뢰 click: guardTrusted:true + history.length 정확히 +1 + state {__dbExit:1,t:1}', (() => {
  const env = loadGuard(false);
  env.nav.userActivation.hasBeenActive = true;
  fire(env, 'click', true);
  const st = env.hist.stack[env.hist.idx].state || {};
  return env.g.backNav.guard === true && env.g.backNav.guardTrusted === true && env.hist.length === 2 && st.__dbExit === 1 && st.t === 1;
})());
check('2차·3차 신뢰 입력 중복 push 0', (() => {
  const env = loadGuard(true);
  fire(env, 'pointerdown', true);
  const calls = env.hist.pushCalls;
  const len = env.hist.length;
  fire(env, 'click', true);
  fire(env, 'keydown', true);
  fire(env, 'touchend', true);
  return env.hist.pushCalls === calls && env.hist.length === len;
})());
check('1차 뒤로가기: 가드 재설치·trusted 유지·토스트 · 2차 뒤로가기: history.back() 이탈', (() => {
  const env = loadGuard(true);
  fire(env, 'click', true);
  const calls0 = env.hist.pushCalls;
  /* 1차 뒤로가기 — popstate */
  env.hist.idx -= 1;
  env.g.onBackPop();
  const first = env.g.backNav.guard === true && env.g.backNav.guardTrusted === true && env.g.backNav.armed === true
    && env.hist.pushCalls === calls0 + 1 && env.hist.idx === 1
    && env.toasts.length === 1 && env.toasts[0].msg === '한 번 더 누르면 종료됩니다' && env.toasts[0].ms === 2000 && env.toasts[0].cls === 'db-exit';
  /* 2차 뒤로가기 — 2초 안 */
  env.hist.idx -= 1;
  env.g.onBackPop();
  const second = env.hist.backCalls === 1 && env.g.backNav.armed === false && env.hist.pushCalls === calls0 + 1;
  return first && second;
})());
check('2초가 지나면 다시 첫 뒤로가기로 취급(토스트 재표시)', (() => {
  const env = loadGuard(true);
  fire(env, 'click', true);
  env.hist.idx -= 1;
  env.g.onBackPop();
  env.timers[0].fn();
  const disarmed = env.g.backNav.armed === false;
  env.hist.idx -= 1;
  env.g.onBackPop();
  return disarmed && env.toasts.length === 2 && env.g.backNav.armed === true;
})());
check('열린 겹(라이트박스·창·달 폴더) 뒤로가기: 한 겹만 닫고 가드 재설치', (() => {
  const env = loadGuard(true);
  fire(env, 'click', true);
  /* 겹 열기 — backSync 가 coupleBack 표시를 하나 쌓는다 */
  env.g.backCanStep = () => true;
  env.g.backStep = () => { env.g.backCanStep = () => false; return true; };
  env.g.backSync();
  const layerOpen = env.g.backNav.pushed === true && env.hist.stack[env.hist.idx].state && env.hist.stack[env.hist.idx].state.coupleBack === 1;
  env.hist.idx -= 1;
  env.g.onBackPop();
  const closedOne = env.g.backNav.pushed === false && env.g.backNav.guard === true && env.toasts.length === 0;
  env.hist.idx -= 1;
  env.g.onBackPop();
  const firstBackToast = env.g.backNav.armed === true && env.toasts.length === 1;
  return layerOpen && closedOne && firstBackToast;
})());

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

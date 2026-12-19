#!/usr/bin/env node
/*
 * 우리 둘 v1.1.21 — 자동 기념일 제안 규칙 검사
 *
 *   .toolchain/node/bin/node qa/anniv_check_v1121.js
 *
 * index.html 의 `CoupleCore` 블록만 그대로 떼어 내 Node 에서 돌린다(브라우저·네트워크 없이).
 *
 * 확인하는 것
 *   · '사귄 날' D-day(그날부터)를 기준으로 100일 배수 · 주년을 찾는다
 *   · 사귄 날 당일이 1일째 → 100일 = 시작일 + 99일 (sinceCount 와 같은 셈)
 *   · 100일 당일이면 D-DAY(0)로 제안 · 200일 · 1주년 · 2주년 …
 *   · 주년은 같은 달·일, 윤년 2월 29일은 그해 마지막 날로 맞춘다
 *   · 이미 등록한 D-day 와 같은 날짜는 다시 제안하지 않는다 · 최대 2개 · 다가오는 순
 */
'use strict';

const fs = require('fs');
const path = require('path');
const vm = require('vm');

const ROOT = path.resolve(__dirname, '..');
const today = '2026-12-07';
const results = [];

function check(name, cond, detail) {
  results.push({ name, ok: !!cond, detail: String(detail === undefined ? '' : detail).slice(0, 180) });
  console.log((cond ? 'PASS ' : 'FAIL ') + name + (!cond && detail !== undefined ? ' · ' + String(detail).slice(0, 180) : ''));
}

function loadCore() {
  const html = fs.readFileSync(path.join(ROOT, 'index.html'), 'utf8');
  const start = html.indexOf('var CoupleCore = (function () {');
  const end = html.indexOf('\n})();', start);
  if (start < 0 || end < 0) throw new Error('CoupleCore 블록을 찾지 못했어요');
  const code = html.slice(start, end + '\n})();'.length);
  const store = () => ({ getItem: () => null, setItem: () => {}, removeItem: () => {}, key: () => null, length: 0 });
  const sandbox = {
    document: {
      addEventListener() {},
      documentElement: { setAttribute() {}, getAttribute: () => null, style: {} },
      querySelector: () => null,
      querySelectorAll: () => [],
      getElementById: () => null,
      createElement: () => ({ style: {}, setAttribute() {}, appendChild() {} }),
    },
    localStorage: store(),
    sessionStorage: store(),
    navigator: { userAgent: 'node' },
    location: { href: 'http://127.0.0.1/', search: '', hash: '' },
    console,
    setTimeout,
    clearTimeout,
    setInterval,
    clearInterval,
    URL,
    URLSearchParams,
    Promise,
    Date,
    Math,
    JSON,
    Intl,
  };
  sandbox.window = sandbox;
  vm.createContext(sandbox);
  vm.runInContext(code + '\n;this.__C = CoupleCore;', sandbox, { filename: 'index.html#CoupleCore' });
  return sandbox.__C;
}

function main() {
  const C = loadCore();
  const dd = (o) => Object.assign({ id: 'x', emoji: '💗', label: '사귄 날', date: '2026-01-01', mode: 'since', repeat: 'none' }, o || {});

  /* ── 기준 D-day ('사귄 날') 찾기 ───────────────────────────── */
  check('기준: 이름이 사귄 날인 그날부터 D-day', (C.annivAnchor([dd()]) || {}).id === 'x');
  const both = [dd({ id: 'first', label: '처음 만난 날', date: '2025-01-01' }), dd({ id: 'saju', label: '사귄 날', date: '2026-01-01' })];
  check('기준: 여러 개면 사귄 날을 우선', (C.annivAnchor(both) || {}).id === 'saju', C.annivAnchor(both));
  check('기준: 사귄 날이 없으면 처음 만난 날(그날부터)', (C.annivAnchor([dd({ id: 'first', label: '처음 만난 날' })]) || {}).id === 'first');
  check('기준: 사귄이 아닌 그날까지 D-day 는 기준이 아니다', C.annivAnchor([dd({ label: '처음 여행', mode: 'until' })]) === null);
  check('기준: D-day 가 없으면 제안 없음', C.annivSuggestions([], today).length === 0);
  check('기준: 사귄 날 외 D-day 만 있으면 제안 없음', C.annivSuggestions([dd({ label: '겨울 여행', mode: 'until', date: '2027-01-01' })], today).length === 0);

  /* ── 100일 = 시작일 + 99일 (시작일이 1일째) ───────────────── */
  check('셈: addDays(2026-01-01, 99) = 2026-04-10 (100일)', C.addDays('2026-01-01', 99) === '2026-04-10', C.addDays('2026-01-01', 99));
  const s1 = C.annivSuggestions([dd({ date: '2026-01-01' })], today);
  check('제안: 최대 2개', s1.length === 2, s1.length);
  check('제안: 다가오는 순 — 1주년(2027-01-01, D-25) 먼저', s1[0] && s1[0].label === '1주년' && s1[0].date === '2027-01-01' && s1[0].daysUntil === 25, s1[0]);
  check('제안: 다음은 400일(2027-02-04, D-59) · 시작일 + 399일', s1[1] && s1[1].label === '400일' && s1[1].date === '2027-02-04' && s1[1].daysUntil === 59 && C.addDays('2026-01-01', 399) === '2027-02-04', s1[1]);

  /* ── 100일 당일이면 D-DAY 로 제안 ─────────────────────────── */
  const s2 = C.annivSuggestions([dd({ date: '2026-08-30' })], today);
  check('제안: 100일 당일(2026-12-07) = 100일 · D-0', s2[0] && s2[0].label === '100일' && s2[0].date === '2026-12-07' && s2[0].daysUntil === 0, s2[0]);
  check('제안: 그다음은 200일 (시작일 + 199일 = 2027-03-17)', s2[1] && s2[1].label === '200일' && s2[1].date === C.addDays('2026-08-30', 199), s2[1]);

  /* ── 이미 등록한 날짜는 다시 제안하지 않는다 ───────────────── */
  const s3 = C.annivSuggestions([dd({ date: '2026-08-30' }), dd({ id: 'd100', label: '100일', date: '2026-12-07', mode: 'until' })], today);
  check('거르기: 이미 등록한 100일은 건너뛴다', s3.length === 2 && s3.every((x) => x.date !== '2026-12-07') && s3[0].label === '200일', s3);
  const s4 = C.annivSuggestions([
    dd({ date: '2026-01-01' }),
    dd({ id: 'a1', label: '1주년', date: '2027-01-01', mode: 'until' }),
    dd({ id: 'a2', label: '400일', date: '2027-02-04', mode: 'until' }),
  ], today);
  check('거르기: 둘 다 있으면 그다음 후보를 2개(중복 날짜 없음)', s4.length === 2 && new Set(s4.map((x) => x.date)).size === 2 && s4.every((x) => x.date !== '2027-01-01' && x.date !== '2027-02-04'), s4);
  check('거르기: 후보 모두 오늘 이후', s4.every((x) => x.daysUntil >= 0), s4);

  /* ── 윤년 2월 29일 기준 주년 ───────────────────────────────── */
  const leap = C.annivSuggestions([dd({ date: '2024-02-29' })], today);
  const leapAnniv = leap.find((x) => x.kind === 'year');
  check('윤년: 2024-02-29 시작 → 3주년은 2027-02-28', leapAnniv && leapAnniv.label === '3주년' && leapAnniv.date === '2027-02-28', leapAnniv);
  check('윤년: annivDateY(2024-02-29, 4) = 2028-02-29 (윤년은 그날)', C.annivDateY('2024-02-29', 4) === '2028-02-29', C.annivDateY('2024-02-29', 4));

  /* ── 시작일이 미래면 제안하지 않는다 ───────────────────────── */
  check('미래 시작일: 제안 없음', C.annivSuggestions([dd({ date: '2027-01-01' })], today).length === 0);

  /* ── 예시 데이터의 사귄 날 ─────────────────────────────────── */
  const sample = C.sampleData(today);
  const saju = sample.ddays.find((d) => d.label === '사귄 날');
  check('예시 데이터: 사귄 날이 기준', saju && (C.annivAnchor(sample.ddays) || {}).id === saju.id);
  const ss = C.annivSuggestions(sample.ddays, today);
  check('예시 데이터: 제안 1~2개 · 모두 오늘 이후', ss.length >= 1 && ss.length <= 2 && ss.every((x) => x.daysUntil >= 0), ss);

  const failed = results.filter((r) => !r.ok);
  console.log('\n결과: ' + (results.length - failed.length) + '/' + results.length + ' 통과 · 실패 ' + failed.length);
  return failed.length ? 1 : 0;
}

process.exit(main());

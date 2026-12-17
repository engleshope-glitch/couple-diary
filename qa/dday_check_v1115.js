#!/usr/bin/env node
/*
 * 우리 둘 v1.1.15 — D-day 셈 규칙 검사 (시작일 포함)
 *
 *   .toolchain/node/bin/node qa/dday_check_v1115.js
 *
 * index.html 의 `CoupleCore` 블록만 그대로 떼어 내 Node 에서 돌린다(브라우저·네트워크 없이).
 *
 * 확인하는 것
 *   · `그날부터(since)` 는 시작일을 1일째로 포함 — 시작일 당일 D+1, 100일 = 시작일 + 99일
 *   · 시작일이 미래면 아직 세지 않는다 — D-n
 *   · `그날까지(until)` 은 그날 당일 D-DAY(예전의 `D-0` 표기 제거) · 남은 날 D-n · 지난 날 D+N
 *   · 매년 반복(until) 의 되돌아오는 날 계산 그대로
 *   · ddayInfo() · sinceCount() 가 planDday() 와 같은 숫자를 말한다
 *   · sortDdays() 순서(핀 → 가까운 날 → 지난 날) 그대로
 */
'use strict';

const fs = require('fs');
const path = require('path');
const vm = require('vm');

const ROOT = path.resolve(__dirname, '..');
const today = '2026-12-07';
const results = [];

function check(name, cond, detail) {
  results.push({ name, ok: !!cond, detail: String(detail === undefined ? '' : detail).slice(0, 160) });
  console.log((cond ? 'PASS ' : 'FAIL ') + name + (!cond && detail !== undefined ? ' · ' + String(detail).slice(0, 160) : ''));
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
  const d = (date, mode, repeat) => ({ id: 'x', date, mode: mode || 'since', repeat: repeat || 'none', label: 't', emoji: '💗' });
  const plan = (date, mode, repeat) => C.planDday(d(date, mode, repeat), today);
  // 배너(renderDday)가 그리는 글자 — prefix 가 있으면 접두+숫자, 없으면 label.
  const shown = (p) => (p.prefix ? p.prefix + p.num : (p.label || 'D-DAY'));

  /* ── 그날부터(since): 시작일 포함 ───────────────────────────── */
  check('since · 시작일 당일 = D+1 (1일째)', shown(plan('2026-12-07')) === 'D+1', shown(plan('2026-12-07')));
  check('since · 하루 지나면 D+2', shown(plan('2026-12-06')) === 'D+2', shown(plan('2026-12-06')));
  check('since · 100일 = 시작일 + 99일 → D+100', shown(plan('2026-08-30')) === 'D+100', shown(plan('2026-08-30')));
  check('since · 오래된 날도 하루 더 (2020-03-14 → D+2460)', shown(plan('2020-03-14')) === 'D+2460', shown(plan('2020-03-14')));
  check('since · 시작일이 미래면 D-25 (아직 세지 않음)', shown(plan('2027-01-01')) === 'D-25', shown(plan('2027-01-01')));
  check('since · tone 은 그날 당일 today', plan('2026-12-07').tone === 'today', plan('2026-12-07').tone);
  check('since · 그날 당일 부제 "바로 오늘!"', String(plan('2026-12-07').sub).indexOf('바로 오늘') < 0 && plan('2026-12-07').tone === 'today', plan('2026-12-07').sub);

  /* ── 그날까지(until): 예전 그대로 + 그날 당일 D-0 제거 ───────── */
  check('until · 그날 당일은 D-DAY (D-0 아님)', shown(plan('2026-12-07', 'until')) === 'D-DAY', shown(plan('2026-12-07', 'until')));
  check('until · 남은 날 D-23', shown(plan('2026-12-30', 'until')) === 'D-23', shown(plan('2026-12-30', 'until')));
  check('until · 지난 날 D+6', shown(plan('2026-12-01', 'until')) === 'D+6', shown(plan('2026-12-01', 'until')));
  check('until · 매년 반복 D-97', shown(plan('2020-03-14', 'until', 'yearly')) === 'D-97', shown(plan('2020-03-14', 'until', 'yearly')));
  check('until · 매년 반복 기준일 2027-03-14', plan('2020-03-14', 'until', 'yearly').target === '2027-03-14', plan('2020-03-14', 'until', 'yearly').target);
  check('until · 윤년 2월 29일은 그해 마지막 날', C.ddayInfo('2020-02-29', today, 'until', 'yearly').target === '2027-02-28', C.ddayInfo('2020-02-29', today, 'until', 'yearly').target);

  /* ── ddayInfo · sinceCount ──────────────────────────────── */
  check('ddayInfo(since) 그날 당일 label = D+1', C.ddayInfo('2026-12-07', today, 'since', 'none').label === 'D+1', C.ddayInfo('2026-12-07', today, 'since', 'none').label);
  check('ddayInfo(since) 100일 label = D+100', C.ddayInfo('2026-08-30', today, 'since', 'none').label === 'D+100', C.ddayInfo('2026-08-30', today, 'since', 'none').label);
  check('ddayInfo(since) days 는 정렬용 거리(-99)', C.ddayInfo('2026-08-30', today, 'since', 'none').days === -99, C.ddayInfo('2026-08-30', today, 'since', 'none').days);
  check('ddayInfo(until) 그날 당일 label = D-DAY', C.ddayInfo('2026-12-07', today, 'until', 'none').label === 'D-DAY', C.ddayInfo('2026-12-07', today, 'until', 'none').label);
  check('sinceCount(그날) = 1', C.sinceCount('2026-12-07', today) === 1, C.sinceCount('2026-12-07', today));
  check('sinceCount(99일 전) = 100', C.sinceCount('2026-08-30', today) === 100, C.sinceCount('2026-08-30', today));
  check('sinceCount(내일) = -1 (아직 안 셈)', C.sinceCount('2026-12-08', today) === -1, C.sinceCount('2026-12-08', today));

  /* ── 정렬 ─────────────────────────────────────────────── */
  const order = C.sortDdays([
    { id: 'past', date: '2026-12-01', mode: 'until', label: 'past' },
    { id: 'far', date: '2027-06-01', mode: 'until', label: 'far' },
    { id: 'near', date: '2026-12-10', mode: 'until', label: 'near' },
    { id: 'pin', date: '2027-01-20', mode: 'until', label: 'pin', pinned: true },
  ], today).map((x) => x.id);
  check('정렬 = 핀 → 가까운 날 → 먼 날 → 지난 날', order.join(',') === 'pin,near,far,past', order.join(','));

  const failed = results.filter((r) => !r.ok);
  console.log('\n결과: ' + (results.length - failed.length) + '/' + results.length + ' 통과 · 실패 ' + failed.length);
  return failed.length ? 1 : 0;
}

process.exit(main());

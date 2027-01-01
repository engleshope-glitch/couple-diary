#!/usr/bin/env node
/*
 * 우리 둘 v1.2.0 — PC(≥900px) 2열 대시보드 정적 검사
 *
 *   node qa/pc_dashboard_v120.js
 *
 * 확인하는 것
 *   · 버전 1.2.1 · sw.js 캐시 couple-diary-v1.2.1 · README v1.2.1 (PC 2열 대시보드 v1.2.0 유지)
 *   · 셸: @media(min-width:900px) 에서 topbar·pc-tabs·dday·app-main 최대 1160px
 *   · 공용 지출 2열: 왼쪽(정산 요약 + 카테고리 비중) / 오른쪽(빠른 입력 + 내역 + 월별 추이)
 *   · 모바일(<900px): 새 PC 요소는 모두 숨김 · DOM 순서는 v1.1.28 과 같다(요약 → 입력 → 내역 → 추이)
 *   · 정산 요약: 내 부담/상대 부담 배지(PC) · 정산 방향 한 줄(PC 전용, netA 부호) · 총 지출·두 사람 부담 금액 유지
 *   · 카테고리 비중: C.sumMonth.byCat 기반 · 상위 6개 + 그 외 · C.colorVars 색 · 외부 라이브러리 없음
 *   · 내역: PC 전용 검색·카테고리 필터·수정 버튼 · 모바일에서는 숨겨 기존 목록과 동일
 *   · 밤티 방지: 새 CSS 에 그라데이션·하드코딩 hex 없음 · 기존 팔레트 변수만 사용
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
  results.push({ name, ok: !!cond, detail: String(detail === undefined ? '' : detail).slice(0, 200) });
  console.log((cond ? 'PASS ' : 'FAIL ') + name + (!cond && detail !== undefined ? ' · ' + String(detail).slice(0, 200) : ''));
}

function loadCore() {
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
    console, setTimeout, clearTimeout, setInterval, clearInterval, URL, URLSearchParams, Promise, Date, Math, JSON, Intl,
  };
  sandbox.window = sandbox;
  vm.createContext(sandbox);
  vm.runInContext(code + '\n;this.__C = CoupleCore;', sandbox, { filename: 'index.html#CoupleCore' });
  return sandbox.__C;
}

function main() {
  const iVer = html.indexOf('/* ---------- v1.2.0 · PC');
  const pcCss = iVer >= 0 ? html.slice(iVer, html.indexOf('</style>', iVer)) : '';
  const iMedia = pcCss.indexOf('@media(min-width:900px){');
  const pcBase = iMedia >= 0 ? pcCss.slice(0, iMedia) : '';
  const pcWide = iMedia >= 0 ? pcCss.slice(iMedia) : '';

  /* ── 버전 · 캐시 ─────────────────────────────────── */
  check("버전: APP_VERSION 1.2.3", html.indexOf("var APP_VERSION = '1.2.3'") >= 0 && html.indexOf("var APP_VERSION = '1.1.28'") < 0);
  check("캐시: sw.js couple-diary-v1.2.3", sw.indexOf("const CACHE = 'couple-diary-v1.2.3'") >= 0 && sw.indexOf('couple-diary-v1.1.28') < 0);
  check('README v1.2.3 + v1.2.0 요약', readme.indexOf('커플 다이어리 v1.2.3') >= 0 && readme.indexOf('PC(≥900px) 2열 대시보드') >= 0);

  /* ── PC 셸 1160px ─────────────────────────────────── */
  check('PC 셸: topbar·pc-tabs·status-stack·dday-wrap·app-main 최대 1160px (@media 900px)',
    pcWide.indexOf('.topbar-inner,.pc-tabs,.status-stack,.dday-wrap,.app-main{max-width:1160px}') >= 0);
  check('PC 에서도 하단 탭바 숨김 유지 · 상단 pc-tabs 사용 (760px 규칙 그대로)',
    html.indexOf('@media(min-width:760px){\n  .tabbar{display:none}') >= 0 && pcWide.indexOf('.tabbar{display:') < 0);
  check('다른 탭 PC 정렬: 달력 2열 유지 · 할일 좌우 2열(.todo-card) · 할일 카드 클래스',
    html.indexOf('class="card todo-card"') >= 0 && pcWide.indexOf('.todo-card{display:grid;grid-template-columns:minmax(300px,380px) minmax(0,1fr);column-gap:24px;align-items:start}') >= 0 &&
    pcWide.indexOf('.todo-card #todoList{grid-column:2;grid-row:1 / span 4}') >= 0);

  /* ── 공용 지출 2열 구조 ───────────────────────────── */
  const iGrid = html.indexOf('<div class="exp-pc-grid">');
  const iLeft = html.indexOf('<div class="exp-pc-left">', iGrid);
  const iRight = html.indexOf('<div class="exp-pc-right">', iGrid);
  const iCard = html.indexOf('id="expCard"', iGrid);
  const iShareCard = html.indexOf('id="expCatShareCard"', iGrid);
  const iShare = html.indexOf('id="expCatShare"', iGrid);
  const iForm = html.indexOf('id="expenseForm"', iGrid);
  const iTools = html.indexOf('class="exp-list-tools"', iGrid);
  const iSearch = html.indexOf('id="expSearch"', iGrid);
  const iFilter = html.indexOf('id="expFilterCat"', iGrid);
  const iList = html.indexOf('id="expList"', iGrid);
  const iTrend = html.indexOf('id="expTrend"', iGrid);
  check('DOM: .exp-pc-grid > (.exp-pc-left + .exp-pc-right) 래퍼', iGrid > 0 && iLeft > iGrid && iRight > iLeft && iCard > iLeft && iCard < iRight);
  check('DOM: 왼쪽 = 정산 요약(#expCard) → 카테고리 비중(#expCatShareCard > #expCatShare)',
    iCard > 0 && iShareCard > iCard && iShareCard < iRight && iShare > iShareCard);
  check('DOM: 오른쪽 = 빠른 입력 폼 → 지출 내역(도구줄 → 목록) → 월별 추이 (v1.1.28 순서 그대로)',
    iForm > iRight && iList > iForm && iTrend > iList &&
    iTools > iForm && iTools < iList && iSearch > iTools && iSearch < iList && iFilter > iTools && iFilter < iList);
  check('DOM: 모바일 선형 순서는 v1.1.28 과 동일 (요약 → 입력 → 내역 → 추이) — 래퍼는 display:block', iCard < iForm && iForm < iList && iList < iTrend &&
    /\.exp-pc-grid,\.exp-pc-left,\.exp-pc-right\{display:block;min-width:0\}/.test(pcBase));
  check('모바일: PC 전용 요소 전부 숨김 (비중 카드·역할 배지·정산 줄·도구줄·수정 버튼)',
    /\.exp-cat-share-card\{display:none\}/.test(pcBase) && /\.exp-paid-role\{display:none\}/.test(pcBase) &&
    /\.exp-settle\.exp-settle-pc\{display:none\}/.test(pcBase) && /\.exp-list-tools\{display:none\}/.test(pcBase) &&
    /\.exp-edit\{display:none\}/.test(pcBase));
  check('모바일: 래퍼 구조에서도 요약→입력 카드 간격 12px 유지 (.exp-pc-right > .exp-form-card)',
    /\.exp-pc-right > \.exp-form-card\{margin-top:12px\}/.test(pcBase) && /\.exp-pc-right > \.exp-form-card\{margin-top:0\}/.test(pcWide));

  /* ── PC 2열 CSS ───────────────────────────────────── */
  check('PC 2열: 왼쪽 clamp(300px,33vw,400px) + 오른쪽 1fr · gap 16px · align-items:start',
    pcWide.indexOf('.exp-pc-grid{display:grid;grid-template-columns:clamp(300px,33vw,400px) minmax(0,1fr);gap:16px;align-items:start}') >= 0);
  check('PC 왼쪽 컬럼: flex 세로 배치 · 화면 높이 780px 이상에서만 sticky(110px)',
    pcWide.indexOf('.exp-pc-left{display:flex;flex-direction:column;gap:16px;min-width:0}') >= 0 &&
    pcCss.indexOf('@media(min-width:900px) and (min-height:780px){\n  .exp-pc-left{position:sticky;top:110px}') >= 0);
  check('PC 비중 카드: 900px 이상에서 표시 · 가로 바(.exp-share-bar) CSS',
    pcWide.indexOf('.exp-cat-share-card{display:block}') >= 0 && pcBase.indexOf('.exp-share-track{height:8px;border-radius:99px;background:var(--card-2);overflow:hidden}') >= 0 &&
    pcBase.indexOf('.exp-share-bar{display:block;height:100%;border-radius:99px;background:var(--c,var(--rose));min-width:4px}') >= 0);
  check('PC 요약 카드: 총 지출 36px · 이름 부담 배지 · 낸 금액 접미 숨김 · 정산 줄 flex',
    pcWide.indexOf('.exp-pc-left .exp-total{font-size:36px}') >= 0 && pcWide.indexOf('.exp-pc-left .exp-paid-suffix{display:none}') >= 0 &&
    pcWide.indexOf('.exp-pc-left .exp-paid-role{display:inline-flex') >= 0 && pcWide.indexOf('.exp-pc-left .exp-settle-pc{display:flex') >= 0);
  check('PC 빠른 입력: 금액 열 clamp(150px,16vw,190px) · 항목명 1fr · 날짜 150px (760px 190/1fr/160 규칙은 유지)',
    pcWide.indexOf('.exp-pc-right .exp-main-row{grid-template-columns:clamp(150px,16vw,190px) minmax(0,1fr) 150px;gap:12px}') >= 0 &&
    /\.exp-main-row\{grid-template-columns:190px minmax\(0,1fr\) 160px/.test(html));
  check('PC 내역: 도구줄 flex · 행 그리드 48/28/1fr/auto · 수정 버튼 grid · 삭제 40px',
    pcWide.indexOf('.exp-list-tools{display:flex;align-items:center;gap:8px;margin-bottom:12px}') >= 0 &&
    pcWide.indexOf('.exp-pc-right .exp-item-main{grid-template-columns:48px 28px minmax(0,1fr) auto;gap:8px;padding:10px 8px 10px 4px}') >= 0 &&
    pcWide.indexOf('.exp-pc-right .exp-edit{display:grid') >= 0 && pcWide.indexOf('.exp-pc-right .exp-del{width:40px}') >= 0);

  /* ── 밤티 방지: 그라데이션·하드코딩 hex 없음 ──────────── */
  check('v1.2.0 새 CSS: 그라데이션 0 · 하드코딩 hex 0 (기존 팔레트 변수만)',
    pcCss.indexOf('gradient') < 0 && !/#[0-9a-fA-F]{3,8}\b/.test(pcCss), (pcCss.match(/#[0-9a-fA-F]{3,8}\b/) || [''])[0]);
  check('v1.2.0 새 CSS: 다크 모드 비중 바는 --cd 토큰으로 밝은 톤',
    pcBase.indexOf(':root[data-theme="dark"] .exp-share-bar{background:var(--cd,var(--c,var(--rose)))}') >= 0);

  /* ── JS: 렌더 ──────────────────────────────────────── */
  const iRenderExpenses = html.indexOf('function renderExpenses() {');
  const renderBlock = html.slice(iRenderExpenses, html.indexOf('function addExpenseQuick()', iRenderExpenses));
  check('renderExpenses: 요약 → 비중 → 목록 → 추이 (renderExpenseCatShare 호출)',
    renderBlock.indexOf('renderExpenseCard();') >= 0 &&
    renderBlock.indexOf('renderExpenseCatShare();') > renderBlock.indexOf('renderExpenseCard();') &&
    renderBlock.indexOf('renderExpenseCatShare();') < renderBlock.indexOf('renderExpenseList();'));

  const iCardFn = html.indexOf('function renderExpenseCard()');
  const cardFn = html.slice(iCardFn, html.indexOf('function expSettlePcHtml(', iCardFn));
  check('요약 카드: 총 지출·burdenA·burdenB 유지 + 이름 부담 배지(진현 부담 · 희연 부담, meKey 로 내 쪽 강조)',
    cardFn.indexOf("' 총 지출</div>'") >= 0 && cardFn.indexOf('C.formatKrw(s.burdenA)') >= 0 && cardFn.indexOf('C.formatKrw(s.burdenB)') >= 0 &&
    cardFn.indexOf("esc(nameA) + ' 부담</span>") >= 0 && cardFn.indexOf("esc(nameB) + ' 부담</span>") >= 0 &&
    cardFn.indexOf("(meKey === 'a' ? ' me' : '')") >= 0 && cardFn.indexOf("(meKey === 'b' ? ' me' : '')") >= 0 &&
    cardFn.indexOf('내 부담') < 0 && cardFn.indexOf('상대 부담') < 0 &&
    cardFn.indexOf('expSettlePcHtml(s, cap, nameA, nameB)') >= 0);

  const iSettle = html.indexOf('function expSettlePcHtml(');
  const settleFn = html.slice(iSettle, html.indexOf('function renderExpenseCatShare()', iSettle));
  check('정산 방향: netA > 0 → nameB → nameA · netA < 0 → nameA → nameB · 0 → 정산할 금액이 없어요 · 첫 기록 안내',
    settleFn.indexOf('exp-settle exp-settle-pc') >= 0 && settleFn.indexOf('s.netA > 0') >= 0 && settleFn.indexOf('s.netA < 0') >= 0 &&
    settleFn.indexOf('보내면 정산 끝') >= 0 && settleFn.indexOf('정산할 금액이 없어요') >= 0 && settleFn.indexOf('첫 지출을 기록해 보세요') >= 0 &&
    settleFn.indexOf('C.formatKrw(s.netA)') >= 0 && settleFn.indexOf('C.formatKrw(-s.netA)') >= 0);

  const iShareFn = html.indexOf('function renderExpenseCatShare()');
  const shareFn = html.slice(iShareFn, html.indexOf('function renderExpenseList()', iShareFn));
  check('카테고리 비중: C.sumMonth(month).byCat 기반 · 큰 금액 순 · 상위 6개 + 그 외 · % · C.colorVars · C.formatKrw',
    shareFn.indexOf('C.sumMonth(state.expenses, ym, state.expenseCategories)') >= 0 && shareFn.indexOf('s.byCat[c.id]') >= 0 &&
    shareFn.indexOf('rows.slice(0, 6)') >= 0 && shareFn.indexOf('그 외 ') >= 0 && shareFn.indexOf("Math.round(r.amount / s.total * 100)") >= 0 &&
    shareFn.indexOf('C.colorVars(r.color)') >= 0 && shareFn.indexOf('C.formatKrw(r.amount)') >= 0 && shareFn.indexOf('exp-share-bar') >= 0);
  check('카테고리 비중: 외부 라이브러리 없음 (새 script src·CDN 참조 0)',
    (html.match(/<script[^>]+src=/g) || []).length === 0 && html.indexOf('chart.js') < 0 && html.indexOf('cdn.') < 0);

  const iListFn = html.indexOf('function renderExpenseList()');
  const listFn = html.slice(iListFn, html.indexOf('function renderExpenseTrend()', iListFn));
  check('내역: 검색어(ui.expQuery)·카테고리(ui.expCatFilter) 필터 · 기본 빈 값이면 전체 · 조건 없음 안내',
    listFn.indexOf('ui.expQuery') >= 0 && listFn.indexOf('ui.expCatFilter') >= 0 && listFn.indexOf('조건에 맞는 지출이 없어요') >= 0 &&
    listFn.indexOf("'건 / 전체 '") >= 0);
  check('내역: 항목마다 수정 버튼(.exp-edit, data-act="edit-expense") + 삭제 버튼 유지',
    listFn.indexOf('class="exp-edit"') >= 0 && (listFn.match(/data-act="edit-expense"/g) || []).length >= 2 &&
    listFn.indexOf('class="exp-del"') >= 0 && listFn.indexOf("ic('edit')") >= 0);
  check('이벤트: #expSearch input · #expFilterCat change → renderExpenseList',
    html.indexOf("if (t.id === 'expSearch') { ui.expQuery = t.value; renderExpenseList(); }") >= 0 &&
    html.indexOf("if (t.id === 'expFilterCat') { ui.expCatFilter = t.value || ''; renderExpenseList(); return; }") >= 0);
  check('사운드: ui 기본값 expQuery·expCatFilter 빈 문자열 (모바일 기본 동작 그대로)',
    html.indexOf("expQuery: '',") >= 0 && html.indexOf("expCatFilter: '',") >= 0);

  /* ── 코어: 비중·정산 방향 계산 근거 (기존 로직 그대로) ── */
  const C = loadCore();
  const cats = C.EXPENSE_CATS.map((c, i) => ({ id: c.key, label: c.label, emoji: c.emoji, color: c.color, createdAt: '2026-01-01T00:00:00.000Z', updatedAt: '2026-01-01T00:00:00.000Z' }));
  const ex = [
    { id: 'e1', date: '2026-12-27', amount: 58400, title: '파스타', cat: 'food', payer: 'a', split: 'half', memo: '' },
    { id: 'e2', date: '2026-12-26', amount: 12400, title: '라떼', cat: 'cafe', payer: 'b', split: 'half', memo: '' },
    { id: 'e3', date: '2026-12-24', amount: 210000, title: '숙소', cat: 'trip', payer: 'a', split: 'exclude', memo: '' },
    { id: 'e4', date: '2026-12-23', amount: 45000, title: '선물', cat: 'gift', payer: 'b', split: 'exclude', memo: '' },
  ];
  const s = C.sumMonth(ex, '2026-12', cats);
  const byCatSum = Object.keys(s.byCat).reduce((n, k) => n + s.byCat[k], 0);
  check('코어: sumMonth byCat 합 = total · 카테고리별 금액(식비 58,400 · 카페 12,400 · 여행 210,000 · 선물 45,000)',
    byCatSum === s.total && s.byCat.food === 58400 && s.byCat.cafe === 12400 && s.byCat.trip === 210000 && s.byCat.gift === 45000, JSON.stringify(s.byCat));
  check('코어: 정산 방향 netA — 반반 58,400(진현 냄) → +29,200 (희연→진현) · 12,400(희연 냄) → −6,200 · 정산 제외 0',
    s.netA === 29200 - 6200 && s.burdenA + s.burdenB === s.total, s.netA);
  const onlyB = C.sumMonth([{ id: 'x', date: '2026-12-01', amount: 10000, title: 'x', cat: 'food', payer: 'b', split: 'half', memo: '' }], '2026-12', cats);
  check('코어: netA 음수(진현이 희연에게) — 희연이 10,000 반반 냈을 때 netA −5,000', onlyB.netA === -5000, onlyB.netA);
  check('코어: colorVars(카테고리 색 id) → --c·--cd 인라인 변수 (라이트/다크)',
    /^--c:#[0-9a-f]{6};--cd:#[0-9a-f]{6}$/i.test(C.colorVars('coral')) && C.colorVars('coral').indexOf('--c:#') === 0, C.colorVars('coral'));

  const fails = results.filter((r) => !r.ok).length;
  console.log('\n결과: ' + (results.length - fails) + '/' + results.length + ' 통과 · 실패 ' + fails);
  process.exit(fails ? 1 : 0);
}

main();

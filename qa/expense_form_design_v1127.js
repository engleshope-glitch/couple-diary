#!/usr/bin/env node
/*
 * 우리 둘 v1.1.27 — 빠른 지출 입력 디자인 개편 정적 검사 (v1.2.1 버전 반영 · 금액칸 ₩ 접두 제거 v1.1.28 유지)
 *
 *   node qa/expense_form_design_v1127.js
 *
 * 확인하는 것
 *   · 버전 1.2.1 · sw.js 캐시 couple-diary-v1.2.1
 *   · 폼 구조: 헤더(서브문구 없음) · 금액 박스(₩ 접두 없음 · placeholder 금액) · 금액/항목명/날짜 행 · 카테고리 라벨 줄 관리 버튼 · 4버튼 세그먼트 · 모드별 힌트 · 메모+기록하기 하단 줄
 *   · 카테고리 칩 컬러 점 제거 · 긴 설명줄(exp-hint) 제거
 *   · 수정 모달 exp-modal 톤(열고 닫을 때 클래스 토글)
 *   · v1.1.26 저장·정산 로직 함수는 그대로 유지
 */
'use strict';

const fs = require('fs');
const path = require('path');

const ROOT = path.resolve(__dirname, '..');
const html = fs.readFileSync(path.join(ROOT, 'index.html'), 'utf8');
const sw = fs.readFileSync(path.join(ROOT, 'sw.js'), 'utf8');
const results = [];

function check(name, cond, detail) {
  results.push({ name, ok: !!cond, detail: String(detail === undefined ? '' : detail).slice(0, 200) });
  console.log((cond ? 'PASS ' : 'FAIL ') + name + (!cond && detail !== undefined ? ' · ' + String(detail).slice(0, 200) : ''));
}

function main() {
  const iForm = html.indexOf('id="expenseForm"');
  const formBlock = html.slice(iForm, html.indexOf('</form>', iForm));

  /* ── 버전 · 캐시 ─────────────────────────────────── */
  check('버전: APP_VERSION 1.2.4', html.indexOf("var APP_VERSION = '1.2.4'") >= 0);
  check('캐시: sw.js couple-diary-v1.2.4', sw.indexOf("const CACHE = 'couple-diary-v1.2.4'") >= 0 && sw.indexOf('couple-diary-v1.1.28') < 0);
  check('README v1.2.4', fs.readFileSync(path.join(ROOT, 'README.md'), 'utf8').indexOf('v1.2.4') >= 0);

  /* ── 헤더 · 서브문구 제거 ───────────────────────────── */
  check('헤더: exp-form-head · 「빠른 지출 입력」 · 서브문구 없음',
    html.indexOf('class="exp-form-head"') >= 0 && html.indexOf('class="exp-form-title">빠른 지출 입력</div>') >= 0 &&
    formBlock.indexOf('card-sub') < 0 && html.indexOf('둘이 같이 쓴 돈을 바로 적어 둬요') < 0);

  /* ── 금액 + 항목명 + 날짜 행 ─────────────────────────── */
  const iAmt = formBlock.indexOf('id="expAmount"');
  const iTitle = formBlock.indexOf('id="expTitle"');
  const iDate = formBlock.indexOf('id="expDate"');
  check('메인 행: 금액 → 항목명 → 날짜 순서', iAmt > 0 && iTitle > iAmt && iDate > iTitle, [iAmt, iTitle, iDate]);
  check('금액: exp-amount-box + exp-amount-in 만 · ₩ 접두 없음 (v1.1.28) · placeholder 금액 · 왼쪽 정렬·tabular-nums CSS',
    formBlock.indexOf('class="exp-amount-box"') >= 0 && formBlock.indexOf('exp-won') < 0 &&
    formBlock.indexOf('class="exp-amount-in"') >= 0 && formBlock.indexOf('placeholder="금액"') >= 0 &&
    /\.exp-amount-in\{[^}]*text-align:left/.test(html) && /\.exp-amount-in\{[^}]*font-variant-numeric:tabular-nums/.test(html));
  check('금액: 과하게 늘리지 않는 데스크톱 열(190px) · 날짜 160px',
    /\.exp-main-row\{grid-template-columns:190px minmax\(0,1fr\) 160px/.test(html));
  const iMain = formBlock.indexOf('<div class="exp-main-row">');
  const iCatBlock = formBlock.indexOf('카테고리</span>');
  const mainBlock = formBlock.slice(iMain, iCatBlock);
  check('메인 행에 버튼 없음 (날짜 옆 기록 버튼 금지)', iMain > 0 && iCatBlock > iMain && mainBlock.indexOf('<button') < 0);

  /* ── 카테고리: 라벨 우측 관리 · 컬러 점 제거 ───────────── */
  const iCat = formBlock.indexOf('카테고리</span>');
  const iManage = formBlock.indexOf('class="exp-cat-manage"');
  const iChips = formBlock.indexOf('id="expCatChips"');
  check('카테고리 라벨 줄 오른쪽에 관리 버튼 (칩 줄 앞)',
    iCat > 0 && iManage > iCat && iChips > iManage && formBlock.indexOf('data-act="exp-cat-manage"') > iCat && formBlock.indexOf('data-act="exp-cat-manage"') < iChips);
  check('관리 버튼은 pill(chip 클래스) 아님 · 기어 SVG + 「관리」',
    /class="exp-cat-manage"[^>]*><svg class="ic"><use href="#i-gear"\/><\/svg> 관리<\/button>/.test(formBlock));
  const renderChips = html.slice(html.indexOf('function renderExpenseChips()'), html.indexOf('function syncExpSplitHint()'));
  check('카테고리 칩 렌더에 컬러 점(dot) 없음', renderChips.indexOf('class=\\"dot\\"') < 0 && renderChips.indexOf("<i class=\"dot\"") < 0 && renderChips.indexOf('exp-cat-chip') >= 0);
  check('이전 pill 스타일 잔재 없음 (exp-cat-row · chip.exp-cat-manage · exp-form-foot · exp-form-row · exp-hint)',
    html.indexOf('.exp-cat-row') < 0 && html.indexOf('.exp-cat-row .chip.exp-cat-manage') < 0 && html.indexOf('.exp-form-foot') < 0 &&
    html.indexOf('.exp-form-row') < 0 && html.indexOf('class="exp-hint"') < 0 && html.indexOf('.exp-hint') < 0);

  /* ── 4버튼 세그먼트 · 모드별 짧은 힌트 ──────────────── */
  check('세그먼트: 4버튼 44px · 활성 솔리드 액센트',
    /\.exp-seg button\{[^}]*height:44px/.test(html) && /\.exp-seg button\.on\{background:var\(--exp-accent\);color:var\(--exp-accent-ink\)/.test(html));
  check('세그먼트: 데스크톱 520px 이하 제한',
    /\.exp-split-block,\.exp-custom\{max-width:520px\}/.test(html));
  check('힌트: exp-split-hint · 긴 설명줄 제거',
    formBlock.indexOf('id="expSplitHint"') >= 0 && formBlock.indexOf('반반 = 둘이 절반씩') < 0);
  const iOpts = html.indexOf('var EXPENSE_SPLIT_OPTIONS = [');
  const optBlock = html.slice(iOpts, html.indexOf('];', iOpts));
  check('모드별 short 힌트 4종 (v1.2.3 이름 자리표시자 {me} · {other})', optBlock.indexOf("short: '둘이 절반씩'") >= 0 && optBlock.indexOf("short: '{me} 전액'") >= 0 &&
    optBlock.indexOf("short: '{other} 전액'") >= 0 && optBlock.indexOf("short: '{me} 낸 금액 기준으로 자동 계산'") >= 0);
  check('syncExpSplitHint 가 expSplitHint 를 채우고 exp-split·초기 렌더에서 불린다',
    html.indexOf('function syncExpSplitHint()') >= 0 && html.indexOf("var el = $('expSplitHint')") >= 0 &&
    (html.match(/syncExpSplitHint\(\)/g) || []).length >= 2);

  /* ── 메모 + 기록하기 하단 줄 ────────────────────────── */
  const iFoot = formBlock.indexOf('class="exp-foot-row"');
  check('하단 줄: 메모 다음 exp-submit 「기록하기」 (＋ SVG)',
    iFoot > 0 && formBlock.indexOf('id="expMemo"', iFoot) > iFoot && formBlock.indexOf('class="exp-submit"', iFoot) > iFoot &&
    formBlock.indexOf('기록하기</button>') > iFoot && formBlock.indexOf('use href="#i-plus"') > iFoot);
  const iSub = html.indexOf('.exp-submit{');
  const subRule = html.slice(iSub, html.indexOf('}', iSub) + 1);
  check('기록하기: 그라디언트 없이 솔리드 액센트 · 높이 48px · 모바일 전체 너비',
    iSub > 0 && subRule.indexOf('linear-gradient') < 0 && /height:48px/.test(subRule) && /width:100%/.test(subRule) && /background:var\(--exp-accent\)/.test(subRule), subRule.slice(0, 220));
  check('기록하기: 데스크톱 min-width 132px · auto',
    /\.exp-submit\{width:auto;min-width:132px\}/.test(html));
  check('하단 줄 반응형: 데스크톱 1fr+auto · 모바일 1열',
    /@media\(min-width:620px\)\{[\s\S]*?\.exp-foot-row\{grid-template-columns:minmax\(0,1fr\) auto/.test(html) &&
    /\.exp-foot-row\{display:grid;grid-template-columns:minmax\(0,1fr\);gap:8px\}/.test(html));

  /* ── 표면 대비 · 토큰 ──────────────────────────────── */
  check('라이트/다크 표면 토큰 (exp-field-bg · exp-line · exp-accent)',
    html.indexOf('--exp-field-bg:#ffffff') >= 0 && html.indexOf('--exp-field-bg:#1d1724') >= 0 &&
    html.indexOf('--exp-accent:#a84763') >= 0 && html.indexOf('--exp-accent:var(--rose)') >= 0);
  check('입력 포커스 링 (focus-within / field:focus / custom-in:focus)',
    html.indexOf('.exp-amount-box:focus-within') >= 0 && html.indexOf('.exp-form-card .field:focus') >= 0 && html.indexOf('.exp-custom-in:focus') >= 0);

  /* ── 수정 모달 톤 ──────────────────────────────────── */
  check('수정 모달: exp-modal 클래스 열기/닫기 토글 + 픽커 44px · 4버튼 한 줄 · 톤 CSS',
    html.indexOf("mEl.classList.toggle('exp-modal', kind === 'expense')") >= 0 &&
    html.indexOf("$('modal').classList.remove('exp-modal')") >= 0 &&
    html.indexOf('.exp-modal .picker button{height:44px') >= 0 &&
    html.indexOf('.exp-modal .picker[data-picker="fSplit"]{display:grid;grid-template-columns:repeat(4,minmax(0,1fr))') >= 0 &&
    html.indexOf('.exp-modal .modal-foot .primary-btn{background:var(--exp-accent)') >= 0);

  /* ── v1.1.26 저장·정산 로직 유지 ────────────────────── */
  check('v1.1.26 정산 로직 유지 (expenseSplitSave · expenseCustomToOtherShare · otherShare)',
    html.indexOf('function expenseSplitSave(') >= 0 && html.indexOf('function expenseCustomToOtherShare(') >= 0 &&
    html.indexOf('if (split === \'custom\') item.otherShare = otherShare;') >= 0);
  check('특정 금액 입력칸 이름 「{내 이름} 낸 금액」 유지',
    html.indexOf("lbl.textContent = meName + ' 낸 금액'") >= 0 && html.indexOf("esc(meName) + ' 낸 금액</label>'") >= 0);

  const fails = results.filter((r) => !r.ok).length;
  console.log('\n결과: ' + (results.length - fails) + '/' + results.length + ' 통과 · 실패 ' + fails);
  process.exit(fails ? 1 : 0);
}

main();

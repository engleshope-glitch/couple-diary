#!/usr/bin/env node
/*
 * 우리 둘 v1.1.28 — 금액 입력칸 정리 정적 검사
 *
 *   node qa/expense_amount_input_v1128.js
 *
 * 확인하는 것
 *   · 버전 1.2.1 · sw.js 캐시 couple-diary-v1.2.1 · README v1.2.1 (v1.1.28 금액칸 정리 유지)
 *   · 빠른 지출 입력 금액칸: 고정 ₩ 접두(exp-won) 제거 · placeholder 「금액」 하나만 · padding 0 14px(일반 입력칸과 동일) · 왼쪽 정렬·tabular-nums 유지
 *   · 특정 금액(expCustom) 입력칸 · 수정 모달(fAmount) 금액칸에도 ₩ 접두 없음
 *   · v1.1.26 저장·정산 로직과 v1.1.27 레이아웃(190px 금액 열 등) 유지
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
  results.push({ name, ok: !!cond, detail: String(detail === undefined ? '' : detail).slice(0, 200) });
  console.log((cond ? 'PASS ' : 'FAIL ') + name + (!cond && detail !== undefined ? ' · ' + String(detail).slice(0, 200) : ''));
}

function main() {
  const iForm = html.indexOf('id="expenseForm"');
  const formBlock = html.slice(iForm, html.indexOf('</form>', iForm));
  const iAmt = formBlock.indexOf('id="expAmount"');
  const amtBoxStart = formBlock.lastIndexOf('<div class="exp-amount-box">', iAmt);
  const amtBox = formBlock.slice(amtBoxStart, formBlock.indexOf('</div>', iAmt) + 6);

  /* ── 버전 · 캐시 ─────────────────────────────────── */
  check("버전: APP_VERSION 1.2.4", html.indexOf("var APP_VERSION = '1.2.4'") >= 0 && html.indexOf("var APP_VERSION = '1.1.28'") < 0);
  check("캐시: sw.js couple-diary-v1.2.4", sw.indexOf("const CACHE = 'couple-diary-v1.2.4'") >= 0 && sw.indexOf('couple-diary-v1.1.28') < 0);
  check('README v1.2.4', readme.indexOf('v1.2.4') >= 0 && readme.indexOf('커플 다이어리 v1.2.4') >= 0);

  /* ── 빠른 지출 입력 금액칸 ───────────────────────── */
  check('금액 박스: ₩ 접두(span.exp-won) 없음 · CSS .exp-won 규칙도 제거', amtBox.indexOf('exp-won') < 0 && amtBox.indexOf('₩') < 0 && html.indexOf('.exp-won') < 0 && html.indexOf('class="exp-won"') < 0, amtBox.slice(0, 200));
  check('금액 박스: input#expAmount 하나만 (placeholder="금액" · aria-label="금액" · inputmode="numeric")',
    amtBoxStart >= 0 && (amtBox.match(/<input/g) || []).length === 1 &&
    formBlock.indexOf('class="exp-amount-in" id="expAmount" type="text" inputmode="numeric" placeholder="금액" maxlength="10" aria-label="금액"') >= 0, amtBox);
  check('금액 박스: 좌우 패딩 0 14px (일반 입력칸 .field 와 동일) · 높이 54px 유지',
    /\.exp-amount-box\{[^}]*padding:0 14px/.test(html) && /\.exp-amount-box\{[^}]*height:54px/.test(html) &&
    /\.exp-form-card \.field\{[^}]*height:54px;padding:0 14px/.test(html));
  check('금액 입력: 왼쪽 정렬 · tabular-nums · 24px/800 유지',
    /\.exp-amount-in\{[^}]*font-variant-numeric:tabular-nums/.test(html) && /\.exp-amount-in\{[^}]*text-align:left/.test(html) && /\.exp-amount-in\{[^}]*font-size:24px/.test(html));
  check('금액 placeholder: 입력칸 안에 혼자 (15px muted, ₩ 없음)',
    /\.exp-amount-in::placeholder\{font-size:15px/.test(html) && formBlock.indexOf('placeholder="금액"') >= 0);

  /* ── 특정 금액 · 수정 모달 금액칸 ─────────────────── */
  const iCustom = formBlock.indexOf('id="expCustom"');
  const customBlock = formBlock.slice(formBlock.lastIndexOf('<div class="exp-custom"', iCustom), formBlock.indexOf('</div>', formBlock.indexOf('exp-custom-unit')) + 6);
  check('특정 금액 입력칸(expCustom): ₩ 접두 없음 · 라벨 「{내 이름} 낸 금액」 유지', iCustom > 0 && customBlock.indexOf('₩') < 0 && formBlock.indexOf('id="expCustomLabel"') >= 0 && html.indexOf("lbl.textContent = meName + ' 낸 금액'") >= 0);
  const iFAmt = html.indexOf('id="fAmount"');
  const fAmtBlock = html.slice(iFAmt - 200, iFAmt + 400);
  check('수정 모달 금액칸(fAmount): ₩ 접두 없음 · 라벨 「금액」 · placeholder 0', iFAmt > 0 && fAmtBlock.indexOf('₩') < 0 && fAmtBlock.indexOf('for="fAmount">금액</label>') >= 0 && fAmtBlock.indexOf('placeholder="0"') >= 0);

  /* ── v1.1.27 레이아웃 · v1.1.26 로직 유지 ────────── */
  check('v1.1.27 레이아웃 유지: 금액 190px 열 · 금액/항목명/날짜 순서', /\.exp-main-row\{grid-template-columns:190px minmax\(0,1fr\) 160px/.test(html) && formBlock.indexOf('id="expAmount"') < formBlock.indexOf('id="expTitle"') && formBlock.indexOf('id="expTitle"') < formBlock.indexOf('id="expDate"'));
  check('v1.1.26 저장·정산 로직 유지 (expenseSplitSave · expenseCustomToOtherShare · otherShare)', html.indexOf('function expenseSplitSave(') >= 0 && html.indexOf('function expenseCustomToOtherShare(') >= 0 && html.indexOf("if (split === 'custom') item.otherShare = otherShare;") >= 0);
  check('금액 파싱·포맷 로직 유지 (parseWon · formatKrw)', html.indexOf('function formatKrw(n) { return \'₩ \' + formatWon(n); }') >= 0 && html.indexOf('원₩') >= 0);

  const fails = results.filter((r) => !r.ok).length;
  console.log('\n결과: ' + (results.length - fails) + '/' + results.length + ' 통과 · 실패 ' + fails);
  process.exit(fails ? 1 : 0);
}

main();

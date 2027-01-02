#!/usr/bin/env node
/*
 * 우리 둘 v1.1.26 — 공용 지출 「누가 냈나요?」 4버튼 + 내가 낸 금액 · 낸 사람 선택칸 제거 검사
 *
 *   node qa/expense_split_myshare_v1126.js
 *
 * 확인하는 것
 *   · 버전 1.1.26 · 화면에 「낸 사람」 선택칸이 없다(빠른 입력·수정 모달) · 「누가 냈나요?」 · 정산 부채 줄 제거
 *   · 4모드(반반 · 나 · 상대 · 특정 금액) × 이 기기 me=a/b → 각자 낸(부담한) 금액이 맞고 합 = 총액
 *     · 반반 홀수 1원은 나(me) 부담 · 나 = 내가 전액 · 상대 = 상대가 전액 · 특정 금액 = 내가 낸 금액 + 나머지 자동
 *   · 특정 금액 미리보기 숫자(진현 {a}원 · 희연 {b}원) 와 저장 otherShare = 총액 − 내가 낸 금액
 *   · 옛 기록(v1.1.23~25 half/other/exclude/custom) 부담액이 그대로 · 수정 모달에서 열면 맞는 버튼 · 저장해도 부담 그대로
 *   · 입력 검증 경계 — 0 · 총액 · 총액+1 · 음수 · 빈 값 · 숫자 아님 · 금액 0
 *   · 달 전체: 진현 + 희연 = 총 지출 (네 모드·옛 기록 섞어도)
 */
'use strict';

const fs = require('fs');
const path = require('path');
const vm = require('vm');

const ROOT = path.resolve(__dirname, '..');
const html = fs.readFileSync(path.join(ROOT, 'index.html'), 'utf8');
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
  const C = loadCore();
  const S = { personA: '진현', personB: '희연' };
  const mk = (o) => Object.assign({ id: 'e1', date: '2026-12-27', amount: 17400, title: '저녁', cat: 'food', memo: '' }, o || {});
  /* 저장된 한 건을 두 사람 몫으로 — sumMonth 의 burdenA / burdenB */
  const shares = (e) => {
    const s = C.sumMonth([Object.assign({}, e, { date: '2026-12-01' })], '2026-12');
    return [s.burdenA, s.burdenB, s.total];
  };

  /* ── 버전 · 정적 화면 ───────────────────────────────── */
  check('버전: APP_VERSION 1.2.4', C.APP_VERSION === '1.2.4', C.APP_VERSION);
  check('화면: 빠른 입력·수정 모달에 낸 사람 선택칸이 없다 (expPayer / fPayer / exp-payer 없음)',
    html.indexOf('id="expPayer"') < 0 && html.indexOf('expPayerChips') < 0 && html.indexOf('id="fPayer"') < 0 &&
    html.indexOf('exp-payer') < 0 && html.indexOf("'fPayer'") < 0 && html.indexOf('picker(\'fPayer\'') < 0);
  check('화면: 「누가 냈나요?」 라벨이 빠른 입력과 수정 모달에 있다',
    (html.match(/누가 냈나요\?/g) || []).length >= 2, (html.match(/누가 냈나요\?/g) || []).length);
  check('화면: 특정 금액 입력칸은 「내 이름 + 낸 금액」', html.indexOf("meName + ' 낸 금액'") >= 0 && html.indexOf("esc(meName) + ' 낸 금액</label>'") >= 0 && html.indexOf('부담 금액') < 0);
  /* v1.2.0 — 정산 방향 한 줄은 PC(≥900px) 전용(.exp-settle-pc)으로만 돌아왔다 · 모바일(<900px)은 숨김 */
  check('화면: 정산 방향 줄은 PC 전용 (.exp-settle-pc 기본 숨김 · @media 900px 이상에서만 flex)',
    /\.exp-settle\.exp-settle-pc\{display:none\}/.test(html) && /\.exp-pc-left \.exp-settle-pc\{display:flex/.test(html) &&
    html.indexOf('expSettlePcHtml') >= 0 && html.indexOf('@media(min-width:900px)') >= 0);
  check('화면: 요약 카드는 「총 지출」 · 두 사람 「낸 금액」 (burdenA · burdenB)',
    html.indexOf("' 총 지출</div>'") >= 0 && html.indexOf('C.formatKrw(s.burdenA)') >= 0 && html.indexOf('C.formatKrw(s.burdenB)') >= 0);
  check('화면: 특정 금액 칸은 기본 숨김 · 모드별 짧은 힌트(긴 설명줄 없음)', C.expenseSplitOptions(S, 'a')[3].short === '진현 낸 금액 기준으로 자동 계산' && html.indexOf('exp-hint') < 0 && html.indexOf('반반 = 둘이 절반씩') < 0);

  /* ── 4모드 × me=a/b — 실제 저장 모양 → 두 사람 몫 ───────── */
  const AMT = 17400, ODD = 12501;
  const save = (intent, me, amount, myAmount) => {
    const s = C.expenseSplitSave(intent, me);
    const e = mk({ amount: amount, payer: s.payer, split: s.split });
    if (s.split === 'custom') e.otherShare = C.expenseCustomToOtherShare(myAmount, amount, s.payer, me);
    return e;
  };
  check('반반 me=a (17,400): 진현 8,700 · 희연 8,700 · payer=a split=half',
    JSON.stringify(shares(save('half', 'a', AMT))) === JSON.stringify([8700, 8700, AMT]) && save('half', 'a', AMT).payer === 'a');
  check('반반 me=b (17,400): 진현 8,700 · 희연 8,700 · payer=b split=half',
    JSON.stringify(shares(save('half', 'b', AMT))) === JSON.stringify([8700, 8700, AMT]) && save('half', 'b', AMT).payer === 'b');
  check('반반 홀수 me=a (12,501): 1원은 나(진현) → 진현 6,251 · 희연 6,250',
    JSON.stringify(shares(save('half', 'a', ODD))) === JSON.stringify([6251, 6250, ODD]), shares(save('half', 'a', ODD)));
  check('반반 홀수 me=b (12,501): 1원은 나(희연) → 진현 6,250 · 희연 6,251',
    JSON.stringify(shares(save('half', 'b', ODD))) === JSON.stringify([6250, 6251, ODD]), shares(save('half', 'b', ODD)));
  check('나 me=a: 진현 17,400 · 희연 0 · payer=a split=exclude',
    JSON.stringify(shares(save('me', 'a', AMT))) === JSON.stringify([AMT, 0, AMT]) && save('me', 'a', AMT).payer === 'a' && save('me', 'a', AMT).split === 'exclude');
  check('나 me=b: 진현 0 · 희연 17,400 · payer=b split=exclude',
    JSON.stringify(shares(save('me', 'b', AMT))) === JSON.stringify([0, AMT, AMT]) && save('me', 'b', AMT).payer === 'b' && save('me', 'b', AMT).split === 'exclude');
  check('상대 me=a: 진현 0 · 희연 17,400 · payer=b split=exclude',
    JSON.stringify(shares(save('you', 'a', AMT))) === JSON.stringify([0, AMT, AMT]) && save('you', 'a', AMT).payer === 'b' && save('you', 'a', AMT).split === 'exclude');
  check('상대 me=b: 진현 17,400 · 희연 0 · payer=a split=exclude',
    JSON.stringify(shares(save('you', 'b', AMT))) === JSON.stringify([AMT, 0, AMT]) && save('you', 'b', AMT).payer === 'a' && save('you', 'b', AMT).split === 'exclude');
  const ca = save('custom', 'a', AMT, 10000), cb = save('custom', 'b', AMT, 10000);
  check('특정 금액 me=a: 내가 낸 10,000 → 진현 10,000 · 희연 7,400 · payer=a split=custom otherShare=7,400',
    JSON.stringify(shares(ca)) === JSON.stringify([10000, 7400, AMT]) && ca.payer === 'a' && ca.split === 'custom' && ca.otherShare === 7400, ca);
  check('특정 금액 me=b: 내가 낸 10,000 → 진현 7,400 · 희연 10,000 · payer=b split=custom otherShare=7,400',
    JSON.stringify(shares(cb)) === JSON.stringify([7400, 10000, AMT]) && cb.payer === 'b' && cb.split === 'custom' && cb.otherShare === 7400, cb);
  check('특정 금액 0원(me=a): 진현 0 · 희연 17,400 (otherShare=17,400)', JSON.stringify(shares(save('custom', 'a', AMT, 0))) === JSON.stringify([0, AMT, AMT]));
  check('특정 금액 총액(me=a): 진현 17,400 · 희연 0 (otherShare=0)', JSON.stringify(shares(save('custom', 'a', AMT, AMT))) === JSON.stringify([AMT, 0, AMT]));
  check('특정 금액 홀수(me=b · 6,000): 진현 6,501 · 희연 6,000 · 합 12,501', JSON.stringify(shares(save('custom', 'b', ODD, 6000))) === JSON.stringify([6501, 6000, ODD]), shares(save('custom', 'b', ODD, 6000)));
  for (const me of ['a', 'b']) for (const intent of ['half', 'me', 'you', 'custom']) {
    const e = save(intent, me, ODD, 5000);
    const sh = shares(e);
    check(`합 = 총액 · ${intent} · me=${me}`, sh[0] + sh[1] === ODD && sh[2] === ODD, sh);
    check(`저장 왕복 · ${intent} · me=${me}`, C.expenseSplitEditIntent(e.split, e.payer, me) === intent, C.expenseSplitEditIntent(e.split, e.payer, me));
  }

  /* ── 특정 금액 미리보기 숫자 (화면 계산과 같은 순수 함수) ───── */
  const prev = (amount, my, me) => {
    const otherShare = C.expenseCustomToOtherShare(my, amount, me, me);
    const sh = C.expenseCustomShares(amount, otherShare);
    const a = me === 'a' ? sh.payerShare : sh.otherShare;
    const b = me === 'a' ? sh.otherShare : sh.payerShare;
    return S.personA + ' ' + C.formatWon(a) + '원 · ' + S.personB + ' ' + C.formatWon(b) + '원';
  };
  check('미리보기 me=a · 17,400 중 10,000 → 진현 10,000원 · 희연 7,400원', prev(17400, 10000, 'a') === '진현 10,000원 · 희연 7,400원', prev(17400, 10000, 'a'));
  check('미리보기 me=b · 17,400 중 10,000 → 진현 7,400원 · 희연 10,000원', prev(17400, 10000, 'b') === '진현 7,400원 · 희연 10,000원', prev(17400, 10000, 'b'));

  /* ── 옛 기록(v1.1.23~25) — 부담액 그대로 ───────────────── */
  const legacy = [
    { id: 'h-a', date: '2026-12-01', amount: 12501, payer: 'a', split: 'half', want: [6251, 6250] },
    { id: 'h-b', date: '2026-12-01', amount: 12501, payer: 'b', split: 'half', want: [6250, 6251] },
    { id: 'o-a', date: '2026-12-01', amount: 17400, payer: 'a', split: 'other', want: [0, 17400] },
    { id: 'o-b', date: '2026-12-01', amount: 17400, payer: 'b', split: 'other', want: [17400, 0] },
    { id: 'x-a', date: '2026-12-01', amount: 17400, payer: 'a', split: 'exclude', want: [17400, 0] },
    { id: 'x-b', date: '2026-12-01', amount: 17400, payer: 'b', split: 'exclude', want: [0, 17400] },
    { id: 'c-a', date: '2026-12-01', amount: 17400, payer: 'a', split: 'custom', otherShare: 7400, want: [10000, 7400] },
    { id: 'c-b', date: '2026-12-01', amount: 17400, payer: 'b', split: 'custom', otherShare: 7400, want: [7400, 10000] },
  ];
  for (const e of legacy) {
    const sh = shares(e);
    check(`옛 기록 부담 그대로: ${e.id} (${e.split} · payer ${e.payer}) → ${e.want[0]} / ${e.want[1]}`, sh[0] === e.want[0] && sh[1] === e.want[1] && sh[0] + sh[1] === e.amount, sh);
  }
  /* 수정 모달에서 열고 그대로 저장해도 두 사람 몫이 바뀌지 않는다 */
  for (const me of ['a', 'b']) for (const e of legacy) {
    const intent = C.expenseSplitEditIntent(e.split, e.payer, me);
    const s = C.expenseSplitSave(intent, me);
    const out = mk({ amount: e.amount, payer: s.payer, split: s.split });
    if (s.split === 'custom') {
      const my = C.expenseCustomEditValue(e, me);
      out.otherShare = C.expenseCustomToOtherShare(my, e.amount, s.payer, me);
    }
    const before = shares(e), after = shares(out);
    /* 반반 홀수 1원은 「기록한 사람(나)」 몫 — 상대 기기에서 수정 저장하면 1원 부담자가 바뀔 수 있다(합은 그대로) */
    const halfOddOther = e.split === 'half' && (e.amount % 2 === 1) && e.payer !== me;
    const same = halfOddOther
      ? (Math.abs(before[0] - after[0]) <= 1 && Math.abs(before[1] - after[1]) <= 1 && after[0] + after[1] === e.amount)
      : (before[0] === after[0] && before[1] === after[1]);
    check(`옛 기록 수정 저장 → 부담 그대로: ${e.id} · me=${me} (${intent})`, same && before[0] + before[1] === e.amount, [before, after]);
  }
  check('옛 custom 을 희연 기기에서 열면 내가 낸 금액: payer=a 기록 → 희연 몫 7,400', C.expenseCustomEditValue({ amount: 17400, payer: 'a', split: 'custom', otherShare: 7400 }, 'b') === 7400);
  check('옛 custom 을 희연 기기에서 열면 내가 낸 금액: payer=b 기록 → 희연 몫 10,000', C.expenseCustomEditValue({ amount: 17400, payer: 'b', split: 'custom', otherShare: 7400 }, 'b') === 10000);
  check('옛 non-custom 기록의 내가 낸 금액 값은 0', C.expenseCustomEditValue({ amount: 17400, payer: 'a', split: 'half' }, 'a') === 0);

  /* ── 입력 검증 경계 ─────────────────────────────────── */
  const AMT2 = 17400;
  const v0 = C.expenseCustomValidate('0', AMT2);
  check('검증: 0 허용', v0.ok === true && v0.value === 0, v0);
  const vFull = C.expenseCustomValidate('17,400', AMT2);
  check('검증: 총액 허용', vFull.ok === true && vFull.value === AMT2, vFull);
  const vOver = C.expenseCustomValidate('17,401', AMT2);
  check('검증: 총액 + 1 → «총액보다 클 수 없어요»', vOver.ok === false && vOver.error === '총액보다 클 수 없어요', vOver);
  const vNeg = C.expenseCustomValidate('-1', AMT2);
  check('검증: 음수 → «0~총액 사이 금액을 입력해 주세요»', vNeg.ok === false && vNeg.error === '0~총액 사이 금액을 입력해 주세요', vNeg);
  const vNeg2 = C.expenseCustomValidate('-0', AMT2);
  check('검증: -0 은 0', vNeg2.ok === true && vNeg2.value === 0, vNeg2);
  const vEmpty = C.expenseCustomValidate('   ', AMT2);
  check('검증: 빈 값 → «낸 금액을 넣어 주세요»', vEmpty.ok === false && vEmpty.error === '낸 금액을 넣어 주세요', vEmpty);
  const vNan = C.expenseCustomValidate('만원', AMT2);
  check('검증: 숫자 아님 → «숫자만 넣어 주세요»', vNan.ok === false && vNan.error === '숫자만 넣어 주세요', vNan);
  const vWon = C.expenseCustomValidate('₩ 10,000원', AMT2);
  check('검증: ₩·원·콤마 섞여도 10,000', vWon.ok === true && vWon.value === 10000, vWon);
  const vNo = C.expenseCustomValidate('1000', 0);
  check('검증: 총액 0 → «금액을 먼저 넣어 주세요»', vNo.ok === false && vNo.error === '금액을 먼저 넣어 주세요', vNo);

  /* ── 텍스트 백업: 정산 부채 문구 없음 ───────────────── */
  const txt26 = C.exportText({ settings: S, expenses: [save('half', 'a', 17400)] });
  const monthLine = txt26.split('\n').filter((l) => l.indexOf('2026년 12월') >= 0)[0] || '';
  check('텍스트 백업: 월 줄은 합계만 — 정산 화살표 없음', txt26.indexOf(' → ') < 0 && monthLine.indexOf('— 합계 ₩ 17,400') >= 0, monthLine);

  /* ── 달 합계: 진현 + 희연 = 총 지출 ──────────────────── */
  const month = [
    save('half', 'a', 30000),                 // 진현 15,000 · 희연 15,000
    save('me', 'a', 12000),                   // 진현 12,000
    save('you', 'b', 8000),                   // 진현 8,000
    save('custom', 'a', 17400, 10000),        // 진현 10,000 · 희연 7,400
    save('custom', 'b', 20000, 5000),         // 진현 15,000 · 희연 5,000
    { amount: 10000, payer: 'a', split: 'other' },   // 옛 기록: 희연 10,000
    { amount: 7000, payer: 'b', split: 'half' },     // 옛 반반: 진현 3,500 · 희연 3,500
  ].map((e, i) => Object.assign({ id: 'm' + i, date: '2026-12-1' + i, title: 't' + i, cat: 'food' }, e));
  const sm = C.sumMonth(month, '2026-12');
  const wantA = 15000 + 12000 + 8000 + 10000 + 15000 + 0 + 3500;
  const wantB = 15000 + 0 + 0 + 7400 + 5000 + 10000 + 3500;
  check('월 합계: 진현 + 희연 = 총 지출 (104,400)', sm.burdenA + sm.burdenB === sm.total && sm.total === 104400, [sm.burdenA, sm.burdenB, sm.total]);
  check('월 합계: 진현 63,500 · 희연 40,900', sm.burdenA === wantA && sm.burdenB === wantB, [sm.burdenA, wantA, sm.burdenB, wantB]);

  const failed = results.filter((r) => !r.ok);
  console.log('\n결과: ' + (results.length - failed.length) + '/' + results.length + ' 통과 · 실패 ' + failed.length);
  return failed.length ? 1 : 0;
}

process.exit(main());

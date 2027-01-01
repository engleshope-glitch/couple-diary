#!/usr/bin/env node
/*
 * 우리 둘 v1.1.25~1.1.26 — 공용 지출 「누가 냈나요?」 4버튼(반반 · 나 · 상대 · 특정 금액) 규칙 검사
 *
 *   node qa/expense_split_check_v1125.js
 *
 * index.html 의 `CoupleCore` 블록만 그대로 떼어 내 Node 에서 돌린다(브라우저·네트워크 없이).
 * v1.1.26 에서 낸 사람 선택칸이 없어지고 「누가 냈나요?」 4버튼만 고르게 바뀌어 입력·저장 규칙을 맞췄다.
 *
 * 확인하는 것
 *   · 버전 1.1.25 이상 · 정산 버튼 4종(반반 · 나 · 상대 · 특정 금액) · 저장값(half/other/exclude/custom)
 *   · 4버튼 → 저장 { payer, split } × 이 기기(me=a/b) · 수정 모달 신규·옛 기록 열기 왕복
 *   · 특정 금액(custom) 정산 — 0 · 일부 · 전액 · 홀수 · otherShare 없음 · 넘침 보정, 두 낸 사람 모두
 *   · 특정 금액 입력(내가 낸 금액) ↔ 저장값(otherShare) 변환 · 미리보기 나눔(payerShare + otherShare = amount)
 *   · 입력 검증 — 빈 값 · 숫자 아님 · 음수 · 총액 초과 · 금액 0 · 0원/총액 허용
 *   · 목록·텍스트 정산 문구(반반 / 진현 부담 / 희연 7,400원)
 *   · 월 합계(sumMonth) — 4종 섞음 · 두 낸 사람 · 부담액 합 = 총액
 *   · normalizeData — custom 보존·보정 · old half/other/exclude 그대로(하위 호환) · 두 번 해도 같음
 *   · 수정 왕복 · 병합 · 백업/복원 · 텍스트 내보내기
 */
'use strict';

const fs = require('fs');
const path = require('path');
const vm = require('vm');

const ROOT = path.resolve(__dirname, '..');
const results = [];

function check(name, cond, detail) {
  results.push({ name, ok: !!cond, detail: String(detail === undefined ? '' : detail).slice(0, 200) });
  console.log((cond ? 'PASS ' : 'FAIL ') + name + (!cond && detail !== undefined ? ' · ' + String(detail).slice(0, 200) : ''));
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
    console, setTimeout, clearTimeout, setInterval, clearInterval, URL, URLSearchParams, Promise, Date, Math, JSON, Intl,
  };
  sandbox.window = sandbox;
  vm.createContext(sandbox);
  vm.runInContext(code + '\n;this.__C = CoupleCore;', sandbox, { filename: 'index.html#CoupleCore' });
  return sandbox.__C;
}

function main() {
  const C = loadCore();
  const ex = (o) => Object.assign({
    id: 'ex-1', date: '2026-12-24', amount: 48000, title: '저녁 파스타',
    cat: 'food', payer: 'a', split: 'half', memo: '',
  }, o || {});
  const S = { personA: '진현', personB: '희연' };

  /* ── 버전 · 옵션 ─────────────────────────────────────── */
  const ver = String(C.APP_VERSION || '').split('.').map(Number);
  check('버전: APP_VERSION 1.1.25 이상', ver[0] > 1 || (ver[0] === 1 && (ver[1] > 1 || (ver[1] === 1 && ver[2] >= 25))), C.APP_VERSION);
  check('저장 버전: version 2 유지', C.VERSION === 2);
  check('정산 버튼 4종: 반반 · 진현 · 희연 · 특정 금액 (v1.2.3 이름)',
    C.EXPENSE_SPLIT_OPTIONS.map((s) => s.key).join(',') === 'half,me,you,custom' &&
    C.expenseSplitOptions(S, 'a').map((s) => s.label).join(',') === '반반,진현,희연,특정 금액' &&
    C.expenseSplitOptions(S, 'b').map((s) => s.label).join(',') === '반반,희연,진현,특정 금액', C.expenseSplitOptions(S, 'a'));
  check('저장값 4종: half · other · exclude · custom (기존 키 유지)',
    C.EXPENSE_SPLITS.map((s) => s.key).join(',') === 'half,other,exclude,custom', C.EXPENSE_SPLITS.map((s) => s.key));
  check('expSplitIntent: 모르는 값은 half', C.expSplitIntent('zzz') === 'half' && C.expSplitIntent('') === 'half' && C.expSplitIntent(null) === 'half');
  check('expSplitIntent: 4가지 버튼 값 그대로', ['half', 'me', 'you', 'custom'].every((k) => C.expSplitIntent(k) === k));
  check('expenseSplit: 모르는 저장값은 반반', C.expenseSplit('zzz').key === 'half' && C.expenseSplit('custom').label === '특정 금액');

  /* ── 「누가 냈나요?」 4버튼 → 저장 { payer, split } (이 기기 me=a/b) ───── */
  const sv = (intent, me) => C.expenseSplitSave(intent, me);
  const sa = sv('half', 'a'), sb = sv('half', 'b');
  check('반반: me=a → payer a · split half', sa.payer === 'a' && sa.split === 'half', sa);
  check('반반: me=b → payer b · split half', sb.payer === 'b' && sb.split === 'half', sb);
  check('나: me=a → payer a · split exclude', sv('me', 'a').payer === 'a' && sv('me', 'a').split === 'exclude', sv('me', 'a'));
  check('나: me=b → payer b · split exclude', sv('me', 'b').payer === 'b' && sv('me', 'b').split === 'exclude', sv('me', 'b'));
  check('상대: me=a → payer b · split exclude', sv('you', 'a').payer === 'b' && sv('you', 'a').split === 'exclude', sv('you', 'a'));
  check('상대: me=b → payer a · split exclude', sv('you', 'b').payer === 'a' && sv('you', 'b').split === 'exclude', sv('you', 'b'));
  check('특정 금액: me=a → payer a · split custom', sv('custom', 'a').payer === 'a' && sv('custom', 'a').split === 'custom', sv('custom', 'a'));
  check('특정 금액: me=b → payer b · split custom', sv('custom', 'b').payer === 'b' && sv('custom', 'b').split === 'custom', sv('custom', 'b'));
  check('expenseSplitCanon: 4버튼 × me=a/b', C.expenseSplitCanon('half', 'a') === 'half' && C.expenseSplitCanon('me', 'a') === 'exclude' && C.expenseSplitCanon('you', 'a') === 'exclude' && C.expenseSplitCanon('custom', 'b') === 'custom');
  for (const me of ['a', 'b']) for (const intent of ['half', 'me', 'you', 'custom']) {
    const s = sv(intent, me);
    check(`저장 왕복 ${intent} · me=${me} → 수정 모달에서 같은 버튼`, C.expenseSplitEditIntent(s.split, s.payer, me) === intent, C.expenseSplitEditIntent(s.split, s.payer, me));
  }
  check('수정 모달 열기: 옛 other 는 부담하는 쪽으로 (진현 기기)',
    C.expenseSplitEditIntent('other', 'a', 'a') === 'you' && C.expenseSplitEditIntent('other', 'b', 'a') === 'me' &&
    C.expenseSplitEditIntent('exclude', 'a', 'a') === 'me' && C.expenseSplitEditIntent('exclude', 'b', 'a') === 'you', 'a');
  check('수정 모달 열기: 옛 other/exclude (희연 기기)',
    C.expenseSplitEditIntent('other', 'a', 'b') === 'me' && C.expenseSplitEditIntent('other', 'b', 'b') === 'you' &&
    C.expenseSplitEditIntent('exclude', 'a', 'b') === 'you' && C.expenseSplitEditIntent('exclude', 'b', 'b') === 'me', 'b');

  /* ── 정산 규칙 — 기존 3종 그대로 ───────────────────── */
  check('반반: A가 48,000 → +24,000', C.expenseDelta(ex({ amount: 48000, payer: 'a', split: 'half' })) === 24000);
  check('반반 홀수: A가 12,501 → floor 6,250 (낸 사람 부담)', C.expenseDelta(ex({ amount: 12501, payer: 'a', split: 'half' })) === 6250);
  check('반반 홀수: B가 12,501 → −6,250', C.expenseDelta(ex({ amount: 12501, payer: 'b', split: 'half' })) === -6250);
  check('other(낸 사람이 아닌 쪽 전액): A가 35,000 → +35,000', C.expenseDelta(ex({ amount: 35000, payer: 'a', split: 'other' })) === 35000);
  check('other: B가 35,000 → −35,000', C.expenseDelta(ex({ amount: 35000, payer: 'b', split: 'other' })) === -35000);
  check('exclude(낸 사람 전액): A여도 B여도 0', C.expenseDelta(ex({ split: 'exclude', payer: 'a' })) === 0 && C.expenseDelta(ex({ split: 'exclude', payer: 'b' })) === 0);
  check('모르는 split 은 반반 취급', C.expenseDelta({ amount: 10000, payer: 'a', split: 'weird' }) === 5000);

  /* ── 특정 금액(custom) 정산 ─────────────────────────── */
  check('custom: A가 17,400 · otherShare 7,400 → +7,400', C.expenseDelta(ex({ amount: 17400, payer: 'a', split: 'custom', otherShare: 7400 })) === 7400);
  check('custom: B가 17,400 · otherShare 7,400 → −7,400', C.expenseDelta(ex({ amount: 17400, payer: 'b', split: 'custom', otherShare: 7400 })) === -7400);
  check('custom 0: A가 17,400 · 0 → 0 (낸 사람 전액)', C.expenseDelta(ex({ amount: 17400, payer: 'a', split: 'custom', otherShare: 0 })) === 0 && C.expenseDelta(ex({ amount: 17400, payer: 'b', split: 'custom', otherShare: 0 })) === 0);
  check('custom 전액: A가 17,400 · 17,400 → +17,400', C.expenseDelta(ex({ amount: 17400, payer: 'a', split: 'custom', otherShare: 17400 })) === 17400 && C.expenseDelta(ex({ amount: 17400, payer: 'b', split: 'custom', otherShare: 17400 })) === -17400);
  check('custom 홀수: 12,501 · 6,250 → 낸 사람이 6,251 부담', C.expenseDelta(ex({ amount: 12501, payer: 'a', split: 'custom', otherShare: 6250 })) === 6250);
  check('custom otherShare 없음 → 0 (낸 사람 전액, 기본값)', C.expenseDelta(ex({ amount: 17400, payer: 'a', split: 'custom' })) === 0 && C.expenseOtherShare({ amount: 17400, split: 'custom' }) === 0);
  check('custom otherShare 음수 → 0 · 총액 초과 → 총액으로 보정', C.expenseDelta(ex({ amount: 17400, payer: 'a', split: 'custom', otherShare: -500 })) === 0 && C.expenseDelta(ex({ amount: 17400, payer: 'a', split: 'custom', otherShare: 99999 })) === 17400);
  check('custom otherShare 반올림 · 문자열도 숫자로', C.expenseDelta(ex({ amount: 17400, payer: 'a', split: 'custom', otherShare: '7400' })) === 7400 && C.expenseDelta(ex({ amount: 17400, payer: 'a', split: 'custom', otherShare: 7400.4 })) === 7400);
  const sh1 = C.expenseCustomShares(17400, 7400);
  check('나눔: payerShare 10,000 · otherShare 7,400 · 합 = 총액', sh1.payerShare === 10000 && sh1.otherShare === 7400 && sh1.total === 17400 && sh1.payerShare + sh1.otherShare === sh1.total, sh1);
  const sh2 = C.expenseCustomShares(17400, 99999);
  check('나눔: 넘치면 총액에서 멈춘다 (payerShare 0)', sh2.payerShare === 0 && sh2.otherShare === 17400, sh2);

  /* ── 특정 금액 입력(내가 낸 금액) ↔ 저장값(otherShare) ─────────── */
  check('입력: 진현 기기(me=a) · 내가 낸 금액 10,000 → otherShare 7,400', C.expenseCustomToOtherShare(10000, 17400, 'a', 'a') === 7400 && C.expenseCustomFromOtherShare(7400, 17400, 'a', 'a') === 10000);
  check('입력: 희연 기기(me=b) · 내가 낸 금액 10,000 → otherShare 7,400', C.expenseCustomToOtherShare(10000, 17400, 'b', 'b') === 7400 && C.expenseCustomFromOtherShare(7400, 17400, 'b', 'b') === 10000);
  check('옛 기록 읽기: payer 가 상대(b) · 진현 기기 → 내 몫 = otherShare 그대로', C.expenseCustomFromOtherShare(7400, 17400, 'b', 'a') === 7400 && C.expenseCustomToOtherShare(7400, 17400, 'b', 'a') === 7400);
  check('입력 변환: 0 ~ 총액 밖은 보정', C.expenseCustomToOtherShare(-1, 17400, 'a', 'a') === 17400 && C.expenseCustomToOtherShare(99999, 17400, 'a', 'a') === 0 && C.expenseCustomToOtherShare(99999, 17400, 'b', 'a') === 17400);

  /* ── 입력 검증 ──────────────────────────────────────── */
  const vEmpty = C.expenseCustomValidate('', 17400);
  check('검증: 빈 값 → error', vEmpty.ok === false && vEmpty.error === '낸 금액을 넣어 주세요', vEmpty);
  const vNan = C.expenseCustomValidate('abc', 17400);
  check('검증: 숫자 아님 → error', vNan.ok === false && vNan.error === '숫자만 넣어 주세요', vNan);
  const vOver = C.expenseCustomValidate('17,401', 17400);
  check('검증: 총액 초과 → error «총액보다 클 수 없어요»', vOver.ok === false && vOver.error === '총액보다 클 수 없어요', vOver);
  const vNeg = C.expenseCustomValidate('-100', 17400);
  check('검증: 음수 → error «0~총액 사이 금액을 입력해 주세요»', vNeg.ok === false && vNeg.error === '0~총액 사이 금액을 입력해 주세요', vNeg);
  const vEdge = C.expenseCustomValidate('17,400', 17400);
  check('검증: 총액과 같은 값(전액) → 통과', vEdge.ok === true && vEdge.value === 17400, vEdge);
  const vZero = C.expenseCustomValidate('0', 17400);
  check('검증: 0원 → 통과 (상대 전액)', vZero.ok === true && vZero.value === 0, vZero);
  const vWon = C.expenseCustomValidate('₩ 7,400원', 17400);
  check('검증: ₩·원·콤마가 섞여도 숫자만 읽는다', vWon.ok === true && vWon.value === 7400, vWon);
  const vNoAmt = C.expenseCustomValidate('5000', 0);
  check('검증: 총액이 0 이면 먼저 금액을 요구', vNoAmt.ok === false && vNoAmt.error === '금액을 먼저 넣어 주세요', vNoAmt);

  /* ── 목록·텍스트 정산 문구 ───────────────────────────── */
  check('문구: 반반', C.expenseSplitText(ex({ payer: 'a', split: 'half' }), S) === '반반');
  check('문구: exclude = 낸 사람 부담 (진현 / 희연)', C.expenseSplitText(ex({ payer: 'a', split: 'exclude' }), S) === '진현 부담' && C.expenseSplitText(ex({ payer: 'b', split: 'exclude' }), S) === '희연 부담');
  check('문구: other = 낸 사람이 아닌 쪽 부담 (희연 / 진현)', C.expenseSplitText(ex({ payer: 'a', split: 'other' }), S) === '희연 부담' && C.expenseSplitText(ex({ payer: 'b', split: 'other' }), S) === '진현 부담');
  check('문구: custom 일부 = 희연 7,400원 / 진현 7,400원', C.expenseSplitText(ex({ payer: 'a', amount: 17400, split: 'custom', otherShare: 7400 }), S) === '희연 7,400원' && C.expenseSplitText(ex({ payer: 'b', amount: 17400, split: 'custom', otherShare: 7400 }), S) === '진현 7,400원');
  check('문구: custom 0 = 낸 사람 부담 · 전액 = 상대 부담', C.expenseSplitText(ex({ payer: 'a', amount: 17400, split: 'custom', otherShare: 0 }), S) === '진현 부담' && C.expenseSplitText(ex({ payer: 'a', amount: 17400, split: 'custom', otherShare: 17400 }), S) === '희연 부담');
  check('문구: 설정이 없으면 기본 이름(진현 · 자기)', C.expenseSplitText(ex({ payer: 'a', split: 'exclude' }), {}) === '진현 부담' && C.expenseSplitText(ex({ payer: 'b', split: 'exclude' }), {}) === '자기 부담');

  /* ── 월 합계 — 4종 섞음 · 두 낸 사람 ─────────────────── */
  const month = [
    { date: '2026-12-20', amount: 180000, title: '여행 숙소', cat: 'trip', payer: 'a', split: 'half' },
    { date: '2026-12-21', amount: 40000, title: '꽃', cat: 'gift', payer: 'a', split: 'other' },
    { date: '2026-12-22', amount: 9000, title: '택시', cat: 'etc', payer: 'a', split: 'exclude' },
    { date: '2026-12-23', amount: 17400, title: '저녁', cat: 'food', payer: 'a', split: 'custom', otherShare: 7400 },
    { date: '2026-12-24', amount: 28000, title: '영화', cat: 'date', payer: 'b', split: 'half' },
    { date: '2026-12-25', amount: 20000, title: '카페', cat: 'cafe', payer: 'b', split: 'custom', otherShare: 12500 },
    { date: '2026-12-26', amount: 15000, title: '선물', cat: 'gift', payer: 'b', split: 'exclude' },
  ];
  const sm = C.sumMonth(month, '2026-12');
  const wantNet = 90000 + 40000 + 0 + 7400 - 14000 - 12500 + 0;
  check('월 합계: 총액 = 309,400 (정산 제외 포함)', sm.total === 309400, sm.total);
  check('월 합계: 진현 낸 돈 246,400 · 희연 낸 돈 63,000', sm.paidA === 246400 && sm.paidB === 63000, [sm.paidA, sm.paidB]);
  check('월 합계: netA = +110,900 (희연 → 진현)', sm.netA === wantNet && sm.netA === 110900, [sm.netA, wantNet]);
  check('월 합계: 부담액 합 = 총액 (진현 135,500 · 희연 173,900)', sm.burdenA === 135500 && sm.burdenB === 173900 && sm.burdenA + sm.burdenB === sm.total, [sm.burdenA, sm.burdenB]);
  const one = C.sumMonth([{ date: '2026-12-01', amount: 17400, cat: 'food', payer: 'b', split: 'custom', otherShare: 7400 }], '2026-12');
  check('custom 한 건(B가 냄 · otherShare 7,400): 진현 7,400 · 희연 10,000 부담', one.burdenA === 7400 && one.burdenB === 10000 && one.netA === -7400 && one.total === 17400, one);

  /* ── normalizeData — 하위 호환 · 보정 ───────────────── */
  const n = C.normalizeData({
    settings: { personA: '진현', personB: '희연' },
    expenses: [
      { id: 'old-half', date: '2026-12-01', amount: 10000, title: '옛 반반', cat: 'food', payer: 'a', split: 'half' },
      { id: 'old-other', date: '2026-12-02', amount: 20000, title: '옛 전액 상대', cat: 'food', payer: 'a', split: 'other' },
      { id: 'old-exclude', date: '2026-12-03', amount: 9000, title: '옛 정산 제외', cat: 'etc', payer: 'b', split: 'exclude' },
      { id: 'cus-ok', date: '2026-12-04', amount: 17400, title: '특정', cat: 'food', payer: 'a', split: 'custom', otherShare: 7400 },
      { id: 'cus-miss', date: '2026-12-05', amount: 17400, title: '금액 없음', cat: 'food', payer: 'a', split: 'custom' },
      { id: 'cus-over', date: '2026-12-06', amount: 17400, title: '넘침', cat: 'food', payer: 'b', split: 'custom', otherShare: 99999 },
      { id: 'cus-neg', date: '2026-12-07', amount: 17400, title: '음수', cat: 'food', payer: 'a', split: 'custom', otherShare: -100 },
      { id: 'cus-str', date: '2026-12-08', amount: 17400, title: '문자', cat: 'food', payer: 'a', split: 'custom', otherShare: '7,400' },
      { id: 'bad-split', date: '2026-12-09', amount: 10000, title: '모르는 값', cat: 'food', payer: 'a', split: 'weird', otherShare: 5000 },
    ],
  });
  const byId = {}; n.expenses.forEach((e) => { byId[e.id] = e; });
  check('정규화: 옛 half/other/exclude 그대로 (하위 호환)', byId['old-half'].split === 'half' && byId['old-other'].split === 'other' && byId['old-exclude'].split === 'exclude' && !('otherShare' in byId['old-half']) && !('otherShare' in byId['old-other']) && !('otherShare' in byId['old-exclude']));
  check('정규화: 옛 기록 정산 금액 그대로 (반반 +5,000 · other +20,000 · exclude 0)', C.expenseDelta(byId['old-half']) === 5000 && C.expenseDelta(byId['old-other']) === 20000 && C.expenseDelta(byId['old-exclude']) === 0);
  check('정규화: custom otherShare 보존', byId['cus-ok'].split === 'custom' && byId['cus-ok'].otherShare === 7400);
  check('정규화: custom otherShare 없으면 0 · 넘치면 총액 · 음수는 0', byId['cus-miss'].otherShare === 0 && byId['cus-over'].otherShare === 17400 && byId['cus-neg'].otherShare === 0, [byId['cus-miss'].otherShare, byId['cus-over'].otherShare, byId['cus-neg'].otherShare]);
  check('정규화: 문자열 otherShare 도 숫자로', byId['cus-str'].otherShare === 7400, byId['cus-str'].otherShare);
  check('정규화: 모르는 split 은 half 이고 otherShare 는 버린다', byId['bad-split'].split === 'half' && !('otherShare' in byId['bad-split']), byId['bad-split']);
  const n2 = C.normalizeData(JSON.parse(JSON.stringify(n)));
  check('정규화: 두 번 해도 같다', JSON.stringify(n2.expenses) === JSON.stringify(n.expenses));

  /* ── 수정 왕복 — 부담이 그대로 ───────── */
  const orig = { amount: 17400, payer: 'a', split: 'custom', otherShare: 7400 };
  const seenIntent = C.expenseSplitEditIntent(orig.split, orig.payer, 'a');
  const seenEntered = C.expenseCustomEditValue(orig, 'a');
  check('수정: 진현 기기 custom(내 몫 10,000 · otherShare 7,400) → 「특정 금액」 10,000', seenIntent === 'custom' && seenEntered === 10000, [seenIntent, seenEntered]);
  check('수정: 희연 기기에서 같은 기록 → 내 몫 7,400', C.expenseCustomEditValue(orig, 'b') === 7400);
  const reSaved = C.expenseSplitSave(seenIntent, 'a');
  const reOther = C.expenseCustomToOtherShare(seenEntered, orig.amount, reSaved.payer, 'a');
  check('수정: 다시 저장해도 payer=a · split=custom · otherShare 7,400 그대로', reSaved.payer === 'a' && reSaved.split === 'custom' && reOther === 7400, [reSaved, reOther]);
  const chIntent = 'you';
  const chSave = C.expenseSplitSave(chIntent, 'a');
  check('수정: 「상대」로 바꾸면 payer=b · split=exclude (희연 전액 부담)', chSave.payer === 'b' && chSave.split === 'exclude');
  check('수정: custom → 반반으로 바꾸면 otherShare 는 쓰지 않는다', C.expenseSplitCanon('half', 'a') === 'half');
  check('수정: 옛 other(진현이 냄) 열면 「상대」 · 저장하면 희연 전액 부담 그대로', C.expenseSplitEditIntent('other', 'a', 'a') === 'you' && C.expenseSplitSave('you', 'a').payer === 'b' && C.expenseSplitSave('you', 'a').split === 'exclude');

  /* ── 병합 — custom 항목도 updatedAt 최신 쪽 ───────────── */
  const t1 = '2026-12-24T10:00:00.000Z', t2 = '2026-12-24T11:00:00.000Z';
  const mLocal = C.normalizeData({ expenses: [{ id: 'c1', date: '2026-12-04', amount: 17400, title: '옛 금액', cat: 'food', payer: 'a', split: 'custom', otherShare: 5000, createdAt: t1, updatedAt: t1 }] });
  const mRemote = C.normalizeData({ expenses: [{ id: 'c1', date: '2026-12-04', amount: 17400, title: '새 금액', cat: 'food', payer: 'a', split: 'custom', otherShare: 7400, createdAt: t1, updatedAt: t2 }] });
  const mm = C.mergeState(mLocal, mRemote);
  check('병합: custom 도 updatedAt 이 새 쪽(otherShare 7,400)이 이긴다', mm.expenses.length === 1 && mm.expenses[0].otherShare === 7400 && mm.expenses[0].title === '새 금액', mm.expenses[0]);

  /* ── 백업 · 복원 · 텍스트 ──────────────────────────── */
  const payload = JSON.stringify({ app: 'jinhyun-couple', version: 2, data: { settings: { personA: '진현', personB: '희연' }, expenses: [
    { id: 'e1', date: '2026-12-04', amount: 17400, title: '저녁', cat: 'food', payer: 'a', split: 'custom', otherShare: 7400 },
    { id: 'e2', date: '2026-12-03', amount: 9000, title: '택시', cat: 'etc', payer: 'b', split: 'exclude' },
  ] } });
  const imp = C.parseImport(payload);
  check('복원: custom 기록 otherShare 까지 그대로', imp.ok && imp.data.expenses.length === 2 && imp.data.expenses.some((e) => e.id === 'e1' && e.split === 'custom' && e.otherShare === 7400), imp.error || (imp.data && imp.data.expenses));
  const txt = C.exportText({ settings: { personA: '진현', personB: '희연' }, expenses: [
    { id: 'e1', date: '2026-12-04', amount: 17400, title: '저녁', cat: 'food', payer: 'a', split: 'custom', otherShare: 7400 },
    { id: 'e2', date: '2026-12-04', amount: 9000, title: '택시', cat: 'etc', payer: 'b', split: 'exclude' },
    { id: 'e3', date: '2026-12-04', amount: 10000, title: '커피', cat: 'cafe', payer: 'a', split: 'half' },
  ] });
  check('텍스트 백업: custom 줄에 「희연 7,400원」·exclude 줄에 「희연 부담」', txt.indexOf('- 2026-12-04 · 🍽️ 저녁 [식비 · 진현 · 희연 7,400원] ₩ 17,400') >= 0 && txt.indexOf('[기타 · 희연 · 희연 부담] ₩ 9,000') >= 0, txt.split('\n').filter((l) => l.indexOf('- 2026-12-04') >= 0));
  check('텍스트 백업: 반반 줄은 그대로 「진현 · 반반」', txt.indexOf('[카페·간식 · 진현 · 반반] ₩ 10,000') >= 0);
  check('텍스트 백업: 월 줄은 합계만 (v1.1.26 정산 부채 문구 없음)', txt.indexOf('· 2026년 12월 — 합계 ₩ 36,400') >= 0 && txt.indexOf(' → ') < 0, txt.split('\n').filter((l) => l.indexOf('2026년 12월') >= 0));

  const failed = results.filter((r) => !r.ok);
  console.log('\n결과: ' + (results.length - failed.length) + '/' + results.length + ' 통과 · 실패 ' + failed.length);
  return failed.length ? 1 : 0;
}

process.exit(main());

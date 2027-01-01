#!/usr/bin/env node
/*
 * 우리 둘 v1.1.23 — 공용 지출 규칙 검사
 *
 *   node qa/expense_check_v1123.js
 *
 * index.html 의 `CoupleCore` 블록만 그대로 떼어 내 Node 에서 돌린다(브라우저·네트워크 없이).
 *
 * 확인하는 것
 *   · 카테고리 6종 고정 · 정산 3옵션(반반 / 전액 상대 / 정산 제외)
 *   · 정산 규칙 — 반반 홀수 1원은 낸 사람 부담(floor) · 전액 상대는 낸 사람이 전액 받음 · 제외는 0
 *   · 월 합계(총액·각자 낸 돈·netA·부담액) — 설계안 검산 예시 312,500 / 128,750
 *   · 월 경계(YYYY-MM) · 월별 추이 최근 6개월(빠진 달 0 · 해 넘어감)
 *   · normalizeData 정규화(금액 반올림·0 이하 버림·상한·날짜 없음 버림·재목 기본값·미지 값 대체)
 *   · 기존 데이터(dday·일정·할일·위시·리뷰·메모·사진) 보존 · expenses 없는 예전 문서 호환
 *   · 병합(항목별 updatedAt · tombstone · 합집합) · 변경 요약("지출 '…' 추가") · dataSignature
 *   · 백업/복원(parseImport · exportText 지출 섹션·합계) · 예시 데이터(sample id)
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

  /* ── 카테고리 · 정산 옵션 ─────────────────────────────── */
  check('카테고리: 6종 고정 키', C.EXPENSE_CATS.length === 6 && C.EXPENSE_CATS.map((c) => c.key).join(',') === 'food,cafe,date,trip,gift,etc', C.EXPENSE_CATS.map((c) => c.key));
  check('카테고리: 라벨 = 식비·카페·간식·데이트·여행·선물·기타',
    C.EXPENSE_CATS.map((c) => c.label).join('|') === '식비|카페·간식|데이트|여행|선물|기타', C.EXPENSE_CATS.map((c) => c.label));
  check('카테고리: 색은 기존 CAT_PALETTE id 만 쓴다', C.EXPENSE_CATS.every((c) => C.CAT_PALETTE_IDS.indexOf(c.color) >= 0), C.EXPENSE_CATS.map((c) => c.color));
  check('카테고리: 모르는 키는 기타', C.expenseCat('nope').key === 'etc' && C.expenseCat('cafe').label === '카페·간식');
  check('정산 옵션(저장값): 반반 · 상대 전액 · 정산 제외 · 특정 금액', C.EXPENSE_SPLITS.map((s) => s.key).join(',') === 'half,other,exclude,custom' && C.EXPENSE_SPLITS.map((s) => s.label).join(',') === '반반,상대 전액,정산 제외,특정 금액', C.EXPENSE_SPLITS);
  /* v1.1.25 · 화면 버튼 4종 */
  const splitOptsA = C.expenseSplitOptions({ personA: '진현', personB: '희연' }, 'a');
  const splitOptsB = C.expenseSplitOptions({ personA: '진현', personB: '희연' }, 'b');
  check('정산 버튼(v1.1.25 · v1.2.3 두 사람 이름): 반반 · 진현 · 희연 · 특정 금액 (me=b 면 반반 · 희연 · 진현 · 특정 금액)', C.EXPENSE_SPLIT_OPTIONS.map((s) => s.key).join(',') === 'half,me,you,custom' && splitOptsA.map((s) => s.label).join(',') === '반반,진현,희연,특정 금액' && splitOptsB.map((s) => s.label).join(',') === '반반,희연,진현,특정 금액', splitOptsA);
  check('정산 옵션: 모르는 키는 반반', C.expenseSplit('zzz').key === 'half');
  check('목록 키: LIST_KEYS 에 expenses 포함', C.LIST_KEYS.indexOf('expenses') >= 0 && C.LIST_KEYS[C.LIST_KEYS.length - 1] === 'expenses');
  const ver = String(C.APP_VERSION || '').split('.').map(Number);
  /* v1.1.24 부터는 새 버전이 더 높다 — 이 검사는 「1.1.23 이상」을 본다. */
  check('버전: APP_VERSION 1.1.23 이상', ver[0] > 1 || (ver[0] === 1 && (ver[1] > 1 || (ver[1] === 1 && ver[2] >= 23))), C.APP_VERSION);
  check('저장 버전: version 2 유지', C.VERSION === 2);

  /* ── 정산 규칙 ─────────────────────────────────────── */
  check('반반: A가 48,000 → +24,000', C.expenseDelta(ex({ amount: 48000, payer: 'a', split: 'half' })) === 24000);
  check('반반: B가 12,500 → −6,250', C.expenseDelta(ex({ amount: 12500, payer: 'b', split: 'half' })) === -6250);
  check('반반 홀수: A가 12,501 → floor 6,250 (낸 사람 부담)', C.expenseDelta(ex({ amount: 12501, payer: 'a', split: 'half' })) === 6250);
  check('반반 홀수: B가 12,501 → −6,250', C.expenseDelta(ex({ amount: 12501, payer: 'b', split: 'half' })) === -6250);
  check('전액 상대: A가 35,000 → +35,000', C.expenseDelta(ex({ amount: 35000, payer: 'a', split: 'other' })) === 35000);
  check('전액 상대: B가 35,000 → −35,000', C.expenseDelta(ex({ amount: 35000, payer: 'b', split: 'other' })) === -35000);
  check('정산 제외: A여도 B여도 0', C.expenseDelta(ex({ split: 'exclude', payer: 'a' })) === 0 && C.expenseDelta(ex({ split: 'exclude', payer: 'b' })) === 0);

  /* ── 설계안 검산 예시 ─────────────────────────────── */
  const design = [
    { date: '2026-12-20', amount: 180000, title: '여행 숙소', cat: 'trip', payer: 'a', split: 'half' },
    { date: '2026-12-22', amount: 35000, title: '선물', cat: 'gift', payer: 'a', split: 'other' },
    { date: '2026-12-23', amount: 28000, title: '영화', cat: 'date', payer: 'b', split: 'half' },
    { date: '2026-12-24', amount: 48000, title: '저녁 파스타', cat: 'food', payer: 'a', split: 'half' },
    { date: '2026-12-24', amount: 12500, title: '카페', cat: 'cafe', payer: 'b', split: 'half' },
    { date: '2026-12-25', amount: 9000, title: '택시', cat: 'etc', payer: 'a', split: 'exclude' },
  ];
  const s = C.sumMonth(design, '2026-12');
  check('예시: 총액 312,500', s.total === 312500, s.total);
  check('예시: A(진현) 낸 돈 272,000', s.paidA === 272000, s.paidA);
  check('예시: B(자기) 낸 돈 40,500', s.paidB === 40500, s.paidB);
  check('예시: netA +128,750 (자기 → 진현)', s.netA === 128750, s.netA);
  check('예시: 6건 · 카테고리 합계', s.count === 6 && s.byCat.trip === 180000 && s.byCat.gift === 35000 && s.byCat.date === 28000 && s.byCat.food === 48000 && s.byCat.cafe === 12500 && s.byCat.etc === 9000, s.byCat);
  check('예시: 실제 부담액 A 143,250 · B 169,250 (합 = 총액)', s.burdenA === 143250 && s.burdenB === 169250 && s.burdenA + s.burdenB === s.total, [s.burdenA, s.burdenB]);

  /* ── 월 경계 · 음수/0 정산 ───────────────────────── */
  const cross = design.concat([{ date: '2026-11-30', amount: 10000, title: '지난달', payer: 'a', split: 'half' }, { date: '2027-01-01', amount: 20000, title: '새해', payer: 'b', split: 'other' }]);
  check('월 경계: 12월 합계에 11월·1월 항목 없음', C.sumMonth(cross, '2026-12').total === 312500 && C.sumMonth(cross, '2026-12').count === 6);
  check('월 경계: 11월 합계 10,000', C.sumMonth(cross, '2026-11').total === 10000 && C.sumMonth(cross, '2026-11').netA === 5000);
  check('월 경계: 데이터 없는 달은 0 · count 0', C.sumMonth(cross, '2026-08').total === 0 && C.sumMonth(cross, '2026-08').count === 0);
  const neg = C.sumMonth([{ date: '2026-12-02', amount: 28000, cat: 'date', payer: 'b', split: 'half' }], '2026-12');
  check('음수 정산: B만 냈으면 netA −14,000', neg.netA === -14000, neg.netA);
  const zero = C.sumMonth([{ date: '2026-12-02', amount: 9000, cat: 'etc', payer: 'a', split: 'exclude' }], '2026-12');
  check('제외만 있으면: 총액에는 넣고 netA 0', zero.total === 9000 && zero.netA === 0 && zero.count === 1);
  check('모르는 split 항목도 합계에서 제외로 안 새지 않는다(half 취급)', C.expenseDelta({ amount: 10000, payer: 'a', split: 'weird' }) === 5000);

  /* ── 월별 추이 ───────────────────────────────────── */
  const list = [
    { date: '2026-07-10', amount: 100000, cat: 'trip', payer: 'a', split: 'half' },
    { date: '2026-09-03', amount: 50000, cat: 'food', payer: 'b', split: 'half' },
    { date: '2026-12-24', amount: 48000, cat: 'food', payer: 'a', split: 'half' },
    { date: '2026-12-24', amount: 12500, cat: 'cafe', payer: 'b', split: 'half' },
    { date: '2027-01-01', amount: 20000, cat: 'etc', payer: 'a', split: 'exclude' },
  ];
  const tr = C.monthTrend(list, '2026-12', 6);
  check('추이: 6개월 · 오래된→최신 (2026-07 … 2026-12)', tr.length === 6 && tr.map((t) => t.ym).join(',') === '2026-07,2026-08,2026-09,2026-10,2026-11,2026-12', tr.map((t) => t.ym));
  check('추이: 값 = 100000, 0, 50000, 0, 0, 60500', tr.map((t) => t.total).join(',') === '100000,0,50000,0,0,60500', tr.map((t) => t.total));
  const tr2 = C.monthTrend(list, '2027-02', 6);
  check('추이: 해 넘어감 (2026-09 … 2027-02)', tr2.map((t) => t.ym).join(',') === '2026-09,2026-10,2026-11,2026-12,2027-01,2027-02', tr2.map((t) => t.ym));
  check('추이: 2027-01 = 20,000', tr2[4].total === 20000, tr2[4]);
  check('추이: 잘못된 ym 이면 이번 달로', C.monthTrend(list, 'bad', 3).length === 3 && C.monthTrend(list, 'bad', 3)[2].ym === C.todayKey().slice(0, 7));
  check('추이: 항목 없으면 전부 0', C.monthTrend([], '2026-12', 6).every((t) => t.total === 0));

  /* ── 목록 정렬 ───────────────────────────────────── */
  const sorted = C.sortExpenses([
    { id: 'a', date: '2026-12-02', createdAt: '2026-12-02T01:00:00.000Z' },
    { id: 'b', date: '2026-12-24', createdAt: '2026-12-24T01:00:00.000Z' },
    { id: 'c', date: '2026-12-24', createdAt: '2026-12-24T05:00:00.000Z' },
    { id: 'd', date: '2026-12-10', createdAt: '2026-12-10T01:00:00.000Z' },
  ]);
  check('정렬: 날짜 내림차순 · 같은 날은 나중에 적은 것부터', sorted.map((x) => x.id).join(',') === 'c,b,d,a', sorted.map((x) => x.id));
  check('정렬: 원본을 바꾸지 않는다', C.sortExpenses(list).length === list.length && list[0].id === undefined);

  /* ── 금액 표시 · 입력 파싱 ────────────────────────── */
  check('표시: formatWon(312500) = 312,500', C.formatWon(312500) === '312,500', C.formatWon(312500));
  check('표시: formatWon(0) = 0 · 음수 -1,500', C.formatWon(0) === '0' && C.formatWon(-1500) === '-1,500', C.formatWon(-1500));
  check('표시: formatKrw(128750) = ₩ 128,750', C.formatKrw(128750) === '₩ 128,750', C.formatKrw(128750));
  check('파싱: "₩ 1,234,567" → 1234567', C.parseAmount('₩ 1,234,567') === 1234567, C.parseAmount('₩ 1,234,567'));
  check('파싱: 숫자만 아니면 0 · 빈 값 0', C.parseAmount('') === 0 && C.parseAmount('abc') === 0 && C.parseAmount(null) === 0);
  check('파싱: 상한 99,999,999', C.parseAmount('123456789') === 99999999, C.parseAmount('123456789'));

  /* ── normalizeData ──────────────────────────────── */
  const n = C.normalizeData({
    settings: { me: 'b' },
    expenses: [
      { id: 'ex-ok', date: '2026-12-24', amount: 48000.4, title: '  저녁 파스타  ', cat: 'food', payer: 'a', split: 'half', memo: ' 메모 ' },
      { date: '2026-12-25', amount: 0, title: '영', cat: 'food', payer: 'a', split: 'half' },
      { date: '2026-12-25', amount: -500, title: '음수', cat: 'food', payer: 'a', split: 'half' },
      { date: '2026-13-01', amount: 1000, title: '날짜 오류', cat: 'food', payer: 'a', split: 'half' },
      { date: '2026-12-25', amount: 1234.6, title: '', cat: 'nope', payer: 'x', split: 'nope' },
      { date: '2026-12-26', amount: 999999999, title: 'x'.repeat(60), cat: 'cafe', payer: 'b', split: 'other', memo: 'y'.repeat(200) },
    ],
  });
  const ok = n.expenses.find((e) => e.id === 'ex-ok');
  check('정규화: 정상 항목 필드 보존', ok && ok.date === '2026-12-24' && ok.amount === 48000 && ok.title === '저녁 파스타' && ok.cat === 'food' && ok.payer === 'a' && ok.split === 'half' && ok.memo === '메모', ok);
  check('정규화: 금액 0·음수·날짜 오류 항목은 버림 (6개 중 3개 생존)', n.expenses.length === 3, n.expenses.length);
  const fb = n.expenses.find((e) => e.date === '2026-12-25');
  check('정규화: 항목명 없으면 카테고리 라벨 · 모르는 cat → etc → "기타"', fb && fb.title === '기타' && fb.cat === 'etc', fb);
  check('정규화: 모르는 payer → settings.me (b) · 모르는 split → half', fb && fb.payer === 'b' && fb.split === 'half', fb && [fb.payer, fb.split]);
  check('정규화: 금액 반올림 1234.6 → 1235', fb && fb.amount === 1235, fb && fb.amount);
  const caps = n.expenses.find((e) => e.cat === 'cafe');
  check('정규화: 금액 상한 99,999,999 · 제목 40자 · 메모 120자', caps && caps.amount === 99999999 && caps.title.length === 40 && caps.memo.length === 120, caps && [caps.amount, caps.title.length, caps.memo.length]);
  check('정규화: 빈 id 는 ex- 로 발급', fb && /^ex/.test(fb.id), fb && fb.id);
  const dup = C.normalizeData({ expenses: [{ id: 'same', date: '2026-12-01', amount: 1000 }, { id: 'same', date: '2026-12-02', amount: 2000 }] });
  check('정규화: 중복 id 는 새로 발급', dup.expenses.length === 2 && dup.expenses[0].id !== dup.expenses[1].id, dup.expenses.map((e) => e.id));
  check('정규화: 기본 payer = me (설정 없으면 a)', C.normalizeData({ expenses: [{ date: '2026-12-01', amount: 1000 }] }).expenses[0].payer === 'a');

  const legacy = {
    settings: { personA: '진현', personB: '자기' },
    ddays: [{ id: 'dd-1', label: '사귄 날', date: '2025-01-01', mode: 'since' }],
    events: [{ id: 'ev-1', date: '2026-12-24', title: '약속' }],
    todos: [{ id: 'td-1', text: '할 일', who: 'a' }],
    wishes: [{ id: 'ws-1', title: '위시', cat: 'etc' }],
    reviews: [{ id: 'rv-1', title: '리뷰', cat: 'etc', visitedOn: '2026-12-01' }],
    notes: [{ id: 'nt-1', title: '메모', body: '본문' }],
    photos: [{ id: 'ph-1', fileId: 'AAA', name: 'a.jpg', mime: 'image/jpeg' }],
    expenses: [{ id: 'ex-1', date: '2026-12-24', amount: 48000, title: '저녁 파스타', cat: 'food', payer: 'a', split: 'half' }],
  };
  const both = C.normalizeData(legacy);
  check('기존 데이터 보존: dday·일정·할일·위시·리뷰·메모·사진 + 지출 모두 남는다',
    both.ddays.length === 1 && both.events.length === 1 && both.todos.length === 1 && both.wishes.length === 1 && both.reviews.length === 1 && both.notes.length === 1 && both.photos.length === 1 && both.expenses.length === 1);
  const oldDoc = Object.assign({}, legacy); delete oldDoc.expenses;
  const oldOut = C.normalizeData(oldDoc);
  check('예전 문서(expenses 없음): expenses [] · 나머지 그대로', Array.isArray(oldOut.expenses) && oldOut.expenses.length === 0 && oldOut.events.length === 1 && oldOut.todos.length === 1);
  const idem = C.normalizeData(normalizeRound(n));
  check('정규화: 두 번 해도 같다', JSON.stringify(idem.expenses) === JSON.stringify(n.expenses));
  function normalizeRound(doc) { return JSON.parse(JSON.stringify(doc)); }

  /* ── 병합 · tombstone ───────────────────────────── */
  const t1 = '2026-12-24T10:00:00.000Z', t2 = '2026-12-24T11:00:00.000Z', t3 = '2026-12-24T12:00:00.000Z';
  const local = C.normalizeData({ expenses: [
    { id: 'e1', date: '2026-12-24', amount: 10000, title: '옛 제목', payer: 'a', split: 'half', createdAt: t1, updatedAt: t1 },
    { id: 'e2', date: '2026-12-24', amount: 20000, title: '로컬만', payer: 'a', split: 'half', createdAt: t1, updatedAt: t1 },
    { id: 'e4', date: '2026-12-24', amount: 40000, title: '지울 것', payer: 'a', split: 'half', createdAt: t1, updatedAt: t1 },
    { id: 'e5', date: '2026-12-24', amount: 50000, title: '삭제보다 새 수정', payer: 'a', split: 'half', createdAt: t1, updatedAt: t3 },
  ], tombstones: { e5: t2 } });
  const remote = C.normalizeData({ expenses: [
    { id: 'e1', date: '2026-12-24', amount: 10000, title: '새 제목', payer: 'a', split: 'half', createdAt: t1, updatedAt: t2 },
    { id: 'e3', date: '2026-12-25', amount: 30000, title: '원격만', payer: 'b', split: 'other', createdAt: t2, updatedAt: t2 },
    { id: 'e4', date: '2026-12-24', amount: 40000, title: '지울 것', payer: 'a', split: 'half', createdAt: t1, updatedAt: t1 },
  ], tombstones: { e4: t2 } });
  const m = C.mergeState(local, remote);
  const byId = {}; m.expenses.forEach((e) => { byId[e.id] = e; });
  check('병합: 항목별 updatedAt 최신 쪽 (e1 = 새 제목)', byId.e1 && byId.e1.title === '새 제목', byId.e1);
  check('병합: 서로 다른 항목은 합집합 (e2 · e3)', !!byId.e2 && !!byId.e3 && m.expenses.length === 4, m.expenses.map((e) => e.id));
  check('병합: tombstone 이 더 새 것 보다 새면 삭제 승리 (e4)', !byId.e4);
  check('병합: 수정이 tombstone 보다 새로우면 부활 (e5)', !!byId.e5 && byId.e5.title === '삭제보다 새 수정');
  const m2 = C.mergeState({ events: [{ id: 'ev-1', date: '2026-12-24', title: 'A' }], expenses: [{ id: 'e1', date: '2026-12-24', amount: 1000, updatedAt: t1 }] },
    { events: [{ id: 'ev-2', date: '2026-12-25', title: 'B' }], expenses: [{ id: 'e2', date: '2026-12-25', amount: 2000, updatedAt: t1 }] });
  check('병합: 기존 일정 목록도 그대로 합쳐진다', m2.events.length === 2 && m2.expenses.length === 2, [m2.events.length, m2.expenses.length]);

  /* ── 변경 요약 · 서명 ──────────────────────────── */
  const prevState = { expenses: [] };
  const nextState = { expenses: [{ id: 'e9', date: '2026-12-24', amount: 48000, title: '저녁 파스타' }] };
  const changes = C.diffChanges(prevState, nextState);
  check('변경 요약: 지출 추가', changes.length === 1 && changes[0].tab === '지출' && changes[0].action === 'add' && changes[0].label === '저녁 파스타', changes);
  check('변경 요약: 문구 "지출 \'저녁 파스타\' 추가"', C.summarizeChanges(changes) === "지출 '저녁 파스타' 추가", C.summarizeChanges(changes));
  const upd = C.diffChanges(nextState, { expenses: [{ id: 'e9', date: '2026-12-24', amount: 49000, title: '저녁 파스타' }] });
  check('변경 요약: 지출 변경', upd[0] && upd[0].action === 'update' && upd[0].tab === '지출', upd);
  const rem = C.diffChanges(nextState, { expenses: [] });
  check('변경 요약: 지출 삭제', rem[0] && rem[0].action === 'remove' && rem[0].tab === '지출', rem);
  check('서명: 지출 개수가 바뀌면 dataSignature 가 바뀐다', C.dataSignature({ expenses: [] }) !== C.dataSignature({ expenses: [{ id: 'e1', updatedAt: t1 }] }));

  /* ── 백업 · 복원 ───────────────────────────────── */
  const payload = { app: 'jinhyun-couple', version: 2, data: { settings: { personA: '진현', personB: '자기' }, expenses: [
    { id: 'e1', date: '2026-12-24', amount: 48000, title: '저녁 파스타', cat: 'food', payer: 'a', split: 'half' },
    { id: 'e2', date: '2026-12-24', amount: 12500, title: '카페', cat: 'cafe', payer: 'b', split: 'half' },
  ] } };
  const imp = C.parseImport(JSON.stringify(payload));
  check('복원: 지출만 있는 백업 파일도 받는다', imp.ok && imp.data.expenses.length === 2 && imp.preview.counts.expenses === 2, imp.error || imp.preview);
  const impOld = C.parseImport(JSON.stringify({ app: 'jinhyun-couple', data: { events: [{ id: 'ev-1', date: '2026-12-24', title: 'A' }] } }));
  check('복원: 지출 없는 예전 백업도 그대로 받는다', impOld.ok && impOld.data.expenses.length === 0 && impOld.data.events.length === 1);
  check('복원: 커플 앱 백업이 아니면 거절', C.parseImport('{"hello":1}').ok === false);

  const txt = C.exportText({ settings: { personA: '진현', personB: '자기' }, expenses: payload.data.expenses });
  check('텍스트 백업: 지출 섹션 · 전체 합계', txt.indexOf('【 공용 지출 】') >= 0 && txt.indexOf('전체 합계 ₩ 60,500 · 2건') >= 0, txt.split('\n').filter((l) => l.indexOf('지출') >= 0 || l.indexOf('합계') >= 0).slice(0, 6));
  check('텍스트 백업: 월 합계 한 줄 (v1.1.26 정산 부채 문구 없음)', txt.indexOf('2026년 12월 — 합계 ₩ 60,500') >= 0 && txt.indexOf(' → ') < 0, txt.split('\n').filter((l) => l.indexOf('2026년 12월') >= 0));
  check('텍스트 백업: 항목 줄(날짜 · 이모지 제목 · [카테고리 · 낸 사람 · 정산])', txt.indexOf('- 2026-12-24 · 🍽️ 저녁 파스타 [식비 · 진현 · 반반] ₩ 48,000') >= 0);
  check('텍스트 백업: 지출 없으면 (없음)', C.exportText({}).indexOf('【 공용 지출 】\n(없음)') >= 0);

  /* ── 예시 데이터 ──────────────────────────────── */
  const sample = C.sampleData('2026-12-07');
  check('예시: 지출 3건 · 모두 sample id (hasRealItem 제외 대상)', sample.expenses.length === 3 && sample.expenses.every((e) => e.id.indexOf('sample') >= 0), sample.expenses.map((e) => e.id));
  check('예시: 금액 > 0 · 날짜 유효 · 합계 계산 가능', sample.expenses.every((e) => e.amount > 0 && C.parseDateKey(e.date) === e.date) && C.sumMonth(sample.expenses, '2026-12').count >= 1, sample.expenses.map((e) => e.date));

  const failed = results.filter((r) => !r.ok);
  console.log('\n결과: ' + (results.length - failed.length) + '/' + results.length + ' 통과 · 실패 ' + failed.length);
  return failed.length ? 1 : 0;
}

process.exit(main());

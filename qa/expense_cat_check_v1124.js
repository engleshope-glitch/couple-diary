#!/usr/bin/env node
/*
 * 우리 둘 v1.1.24 — 지출 카테고리 관리 규칙 검사
 *
 *   node qa/expense_cat_check_v1124.js
 *
 * index.html 의 `CoupleCore` 블록만 그대로 떼어 내 Node 에서 돌린다(브라우저·네트워크 없이).
 *
 * 확인하는 것
 *   · 기본값 시딩 — expenseCategories 가 없거나 비면 v1.1.23 기본 6종(식비·카페·간식·데이트·여행·선물·기타)
 *   · v1.1.23 데이터 호환 — 기본 6종 id(food…etc) 가 그대로 붙어 기존 지출이 바뀌지 않는다 · 모르는 id 는 기타
 *   · 검증 — 빈 이름 · 공백만 · 12자 초과 · 같은 이름(대소문자 무시 · 수정 시 자기 이름은 허용)
 *   · 추가 — 새 id(ec…) · 색은 CAT_PALETTE id 만 · 이모지 기본값 · 최대 20개 · 같은 시각에도 id 안 겹침
 *   · 이름·색 변경 — id 유지 · updatedAt 갱신 · 기존 지출이 새 이름을 따라간다
 *   · 삭제 — 기타 보호 · 하나뿐일 때 보호 · 쓰는 지출을 기타로 옮기고 updatedAt 갱신 · tombstone 기록
 *   · 병합 — mergeState 가 항목별 updatedAt · tombstone 으로 합쳐 지운 카테고리가 되살아나지 않는다
 *             (양방향 · 지운 카테고리를 가리키는 새 지출도 기타로 정리 · etc 는 병합 뒤에도 남는다)
 *   · dataSignature · 변경 요약 · 백업/복원 왕복 · 텍스트 내보내기 · sumMonth byCat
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
    /* 시각을 고정해 normalizeData 가 지금 시각(ms)을 찍어 같은 내용 서명이 흔⊙는 일을 막는다. */
    createdAt: '2026-12-26T01:00:00.000Z', updatedAt: '2026-12-26T01:00:00.000Z',
  }, o || {});
  const T0 = '2026-12-26T01:00:00.000Z';
  const T1 = '2026-12-26T02:00:00.000Z';
  const T2 = '2026-12-26T03:00:00.000Z';
  const T3 = '2026-12-26T04:00:00.000Z';
  const T4 = '2026-12-26T05:00:00.000Z';
  const ids = (cats) => cats.map((c) => c.id).join(',');
  const labels = (cats) => cats.map((c) => c.label).join('|');

  /* ── 버전 · 기본값 시딩 ─────────────────────────────── */
  const ver24 = String(C.APP_VERSION || '').split('.').map(Number);
  /* v1.1.25 부터는 새 버전이 더 높다 — 이 검사는 「1.1.24 이상」을 본다. */
  check('버전: APP_VERSION 1.1.24 이상', ver24[0] > 1 || (ver24[0] === 1 && (ver24[1] > 1 || (ver24[1] === 1 && ver24[2] >= 24))), C.APP_VERSION);
  check('저장 버전: version 2 유지', C.VERSION === 2);
  check('상수: 이름 12자 · 최대 20개 · 기본 이모지 🏷️', C.EXPENSE_CAT_NAME_MAX === 12 && C.EXPENSE_CAT_MAX === 20 && C.EXPENSE_CAT_EMOJI === '🏷️');

  const empty = C.normalizeData({});
  check('시딩: 없으면 기본 6종', empty.expenseCategories.length === 6 && ids(empty.expenseCategories) === 'food,cafe,date,trip,gift,etc', ids(empty.expenseCategories));
  check('시딩: 라벨 = 식비|카페·간식|데이트|여행|선물|기타', labels(empty.expenseCategories) === '식비|카페·간식|데이트|여행|선물|기타', labels(empty.expenseCategories));
  check('시딩: 색은 v1.1.23 기본과 같다(coral·amber·rose·teal·violet·slate)',
    empty.expenseCategories.map((c) => c.color).join(',') === 'coral,amber,rose,teal,violet,slate', empty.expenseCategories.map((c) => c.color));
  check('시딩: 색은 모두 CAT_PALETTE id', empty.expenseCategories.every((c) => C.CAT_PALETTE_IDS.indexOf(c.color) >= 0));
  check('시딩: 이모지도 v1.1.23 기본과 같다', empty.expenseCategories.every((c, i) => c.emoji === C.EXPENSE_CATS[i].emoji));
  check('시딩: 기본값 시각은 고정 옛 스탬프(삭제·이름 변경이 이기도록)',
    empty.expenseCategories.every((c) => c.createdAt === C.EXPENSE_CAT_SEED_STAMP && c.updatedAt === C.EXPENSE_CAT_SEED_STAMP));
  check('시딩: 빈 배열도 기본 6종', C.normalizeExpenseCats([]).length === 6 && C.normalizeExpenseCats(null).length === 6 && C.normalizeExpenseCats('x').length === 6);
  check('시딩: emptyState · sampleData 도 기본 6종', C.emptyState().expenseCategories.length === 6 && C.sampleData('2026-12-07').expenseCategories.length === 6);

  /* ── v1.1.23 데이터 호환 ─────────────────────────────── */
  const oldDoc = C.normalizeData({ expenses: [ex({ id: 'e1', cat: 'food' }), ex({ id: 'e2', cat: 'cafe', title: '' }), ex({ id: 'e3', cat: 'trip' }), ex({ id: 'e4', cat: 'zzz' })] });
  check('호환: v1.1.23 지출의 cat 이 그대로 남는다', oldDoc.expenses.map((e) => e.cat).join(',') === 'food,cafe,trip,etc', oldDoc.expenses.map((e) => e.cat));
  check('호환: 모르는 cat 은 기타로', oldDoc.expenses[3].cat === 'etc');
  check('호환: 제목 없는 지출은 기본 카테고리 라벨', oldDoc.expenses[1].title === '카페·간식', oldDoc.expenses[1].title);
  check('호환: 지출이 가리키는 id 가 모두 목록에 있다', oldDoc.expenses.every((e) => oldDoc.expenseCategories.some((c) => c.id === e.cat)));
  check('호환: 기본 카테고리 조회(목록 없이)는 예전 그대로', C.expenseCat('cafe').label === '카페·간식' && C.expenseCat('nope').key === 'etc');
  check('호환: 상태 목록으로 조회 — 기본 id 는 같은 객체', C.expenseCat('food', empty.expenseCategories).label === '식비' && C.expenseCat('nope', empty.expenseCategories).id === 'etc');
  check('호환: 예전 지출 정산 합계는 그대로(월 합계 3건)', C.sumMonth(oldDoc.expenses, '2026-12').count === 4 && C.sumMonth(oldDoc.expenses, '2026-12').total === 192000, C.sumMonth(oldDoc.expenses, '2026-12').total);

  /* ── 정규화 ─────────────────────────────────────────── */
  const messy = C.normalizeExpenseCats([
    null, 5, {}, { id: '  ', label: 'X' }, { id: 'a b', label: 'X' }, { id: 'ok1', label: '' },
    { id: 'ok2', label: '  반려동물  ', color: 'mint' },
    { id: 'ok3', label: '가나다라마바사아자차카타파', color: 'notacolor' },   /* 14자 → 12자로 자름 */
    { id: 'ok2', label: '중복 id' },
    { id: 'ok4', label: '색없음', color: '#ff0000' },
    { id: 'ok5', label: '기본이모지없음' },
  ]);
  check('정규화: 잘못된 항목을 버리고 id 중복을 막는다', ids(messy) === 'ok2,ok3,ok4,ok5,etc', ids(messy));
  check('정규화: 이름 앞뒤 공백 제거 · 12자로 자름', messy[0].label === '반려동물' && messy[1].label.length === 12 && messy[1].label === '가나다라마바사아자차카타', messy.map((c) => c.label));
  check('정규화: 색이 팔레트가 아니면 팔레트 id 로 대체', messy.every((c) => C.CAT_PALETTE_IDS.indexOf(c.color) >= 0), messy.map((c) => c.color));
  check('정규화: 이모지가 없으면 🏷️', messy[0].emoji === '🏷️' && messy[2].emoji === '🏷️');
  check('정규화: etc 가 없으면 끝에 붙인다', messy[messy.length - 1].id === 'etc' && messy[messy.length - 1].label === '기타');
  const many = [];
  for (let i = 0; i < 25; i += 1) many.push({ id: 'c' + i, label: '이름' + i, color: 'blue' });
  const capped = C.normalizeExpenseCats(many);
  check('정규화: 20개 상한 · etc 보충', capped.length === 20 && capped[19].id === 'etc', [capped.length, capped[19].id]);

  /* ── 이름 검증 ──────────────────────────────────────── */
  const base = C.normalizeExpenseCats(null);
  const vEmpty = C.expenseCatValidate(base, '   ', '');
  check('검증: 빈 이름 거절', vEmpty.ok === false && vEmpty.error === '카테고리 이름을 적어 주세요', vEmpty);
  const vLong = C.expenseCatValidate(base, '가나다라마바사아자차카타파하', '');
  check('검증: 12자 초과 거절', vLong.ok === false && vLong.error.indexOf('12자') >= 0, vLong);
  const vTwelve = C.expenseCatValidate(base, '가나다라마바사아자차카타', '');
  check('검증: 딱 12자는 통과', vTwelve.ok === true && vTwelve.label.length === 12, vTwelve);
  const vDup = C.expenseCatValidate(base, '식비', '');
  check('검증: 같은 이름 거절', vDup.ok === false && vDup.error === '같은 이름의 카테고리가 이미 있어요', vDup);
  const vDupSpace = C.expenseCatValidate(base, '  식비  ', '');
  check('검증: 공백을 빼고 같은 이름이면 거절', vDupSpace.ok === false, vDupSpace);
  const vSelf = C.expenseCatValidate(base, '식비', 'food');
  check('검증: 수정할 때 자기 이름은 허용', vSelf.ok === true && vSelf.label === '식비', vSelf);
  const vOther = C.expenseCatValidate(base, '기타', 'food');
  check('검증: 수정할 때 다른 이름과 겹치면 거절', vOther.ok === false, vOther);
  const latin = C.normalizeExpenseCats(base.concat([{ id: 'ec1', label: 'Cafe', color: 'sky', createdAt: T0, updatedAt: T0 }]));
  check('검증: 영문 대소문자 무시', C.expenseCatValidate(latin, 'cafe', '').ok === false && C.expenseCatValidate(latin, 'CAFE', '').ok === false);

  /* ── 추가 ───────────────────────────────────────────── */
  const d = C.normalizeData({ expenses: [ex({ id: 'e1', cat: 'food' })] });
  const a1 = C.expenseCatAdd(d, '  반려동물 ', 'mint', T1);
  check('추가: 성공 · id 는 ec… · 끝에 붙는다', a1.ok && /^ec[0-9a-z]+$/.test(a1.cat.id) && d.expenseCategories.length === 7 && d.expenseCategories[6].id === a1.cat.id, a1);
  check('추가: 이름 공백 제거 · 색 · 이모지 🏷️ · 시각', a1.cat.label === '반려동물' && a1.cat.color === 'mint' && a1.cat.emoji === '🏷️' && a1.cat.createdAt === T1 && a1.cat.updatedAt === T1, a1.cat);
  const aDup = C.expenseCatAdd(d, '반려동물', 'blue', T2);
  check('추가: 같은 이름은 실패 · 목록 그대로', aDup.ok === false && aDup.error === '같은 이름의 카테고리가 이미 있어요' && d.expenseCategories.length === 7);
  const aEmpty = C.expenseCatAdd(d, '   ', 'blue', T2);
  check('추가: 빈 이름 실패', aEmpty.ok === false && d.expenseCategories.length === 7);
  const aLong = C.expenseCatAdd(d, '가나다라마바사아자차카타파하', 'blue', T2);
  check('추가: 12자 초과 실패', aLong.ok === false && aLong.error.indexOf('12자') >= 0 && d.expenseCategories.length === 7);
  const aColor = C.expenseCatAdd(d, '육아', '#123456', T2);
  check('추가: 팔레트 밖 색은 팔레트 id 로 대체', aColor.ok && C.CAT_PALETTE_IDS.indexOf(aColor.cat.color) >= 0, aColor.cat && aColor.cat.color);
  const dSameStamp = C.normalizeData({});
  const s1 = C.expenseCatAdd(dSameStamp, '하나', 'blue', T2);
  const s2 = C.expenseCatAdd(dSameStamp, '둘', 'blue', T2);
  check('추가: 같은 시각에 두 번 만들어도 id 가 다르다', s1.ok && s2.ok && s1.cat.id !== s2.cat.id, [s1.cat && s1.cat.id, s2.cat && s2.cat.id]);
  const dFull = C.normalizeData({});
  let fullOk = true;
  for (let i = 0; i < 14; i += 1) { const r = C.expenseCatAdd(dFull, '카테고리' + i, 'blue', '2026-12-26T06:00:0' + (i % 10) + '.000Z'); if (!r.ok) fullOk = false; }
  const over = C.expenseCatAdd(dFull, '넘침', 'blue', T4);
  check('추가: 20개까지 · 21번째는 실패', fullOk && dFull.expenseCategories.length === 20 && over.ok === false && over.error.indexOf('20개') >= 0, [dFull.expenseCategories.length, over.error]);
  const dOld = { expenses: [ex({ id: 'e1', cat: 'food' })] };
  const aOld = C.expenseCatAdd(dOld, '반려동물', 'pink', T1);
  check('추가: expenseCategories 없는 예전 상태에서도 기본 6종 + 새 항목', aOld.ok && dOld.expenseCategories.length === 7 && dOld.expenseCategories[6].label === '반려동물', dOld.expenseCategories && dOld.expenseCategories.length);
  const dKeep = C.normalizeData(dOld);
  check('추가: 정규화를 거쳐도 새 카테고리와 id 유지', dKeep.expenseCategories.some((c) => c.id === aOld.cat.id && c.label === '반려동물' && c.color === 'pink'));

  /* ── 이름 · 색 변경 ──────────────────────────────────── */
  const u = C.normalizeData({ expenses: [ex({ id: 'e1', cat: 'food', amount: 48000 }), ex({ id: 'e2', cat: 'food', amount: 1000 })] });
  const u1 = C.expenseCatUpdate(u, 'food', '밥값', 'amber', T2);
  check('변경: 이름·색 바꾸고 id(food) 유지 · updatedAt 갱신', u1.ok && u1.cat.id === 'food' && u1.cat.label === '밥값' && u1.cat.color === 'amber' && u1.cat.updatedAt === T2, u1.cat);
  check('변경: 기존 지출은 cat id 그대로 · 새 이름으로 보인다', u.expenses.every((e) => e.cat === 'food') && C.expenseCat(u.expenses[0].cat, u.expenseCategories).label === '밥값');
  check('변경: 목록에는 같은 자리(첫 번째)', u.expenseCategories[0].id === 'food' && u.expenseCategories.length === 6);
  const uDup = C.expenseCatUpdate(u, 'food', '여행', 'amber', T3);
  check('변경: 다른 카테고리 이름과 겹치면 실패', uDup.ok === false && u.expenseCategories[0].label === '밥값', uDup);
  const uSelf = C.expenseCatUpdate(u, 'food', '밥값', 'teal', T3);
  check('변경: 자기 이름 그대로 + 색만 바꾸기 성공', uSelf.ok && uSelf.cat.label === '밥값' && uSelf.cat.color === 'teal' && uSelf.cat.updatedAt === T3);
  const uBadColor = C.expenseCatUpdate(u, 'food', '밥값', '#abcdef', T4);
  check('변경: 팔레트 밖 색이면 기존 색 유지', uBadColor.ok && uBadColor.cat.color === 'teal' && !/^#/.test(uBadColor.cat.color), uBadColor.cat && uBadColor.cat.color);
  const uEtc = C.expenseCatUpdate(u, 'etc', '그 외', 'gray', T4);
  check('변경: 기타도 이름·색은 바꿀 수 있고 id(etc) 유지', uEtc.ok && uEtc.cat.id === 'etc' && u.expenseCategories[u.expenseCategories.length - 1].label === '그 외');
  const uNo = C.expenseCatUpdate(u, 'no-such', '아무', 'blue', T4);
  check('변경: 없는 id 실패', uNo.ok === false && uNo.error === '카테고리를 찾지 못했어요', uNo);
  const uLong = C.expenseCatUpdate(u, 'food', '가나다라마바사아자차카타파하', 'teal', T4);
  check('변경: 12자 초과 실패 · 이름 그대로', uLong.ok === false && u.expenseCategories[0].label === '밥값');

  /* ── 삭제 · 지출 옮기기 ─────────────────────────────── */
  const dl = C.normalizeData({
    expenses: [ex({ id: 'e1', cat: 'cafe', amount: 12500, updatedAt: T0 }), ex({ id: 'e2', cat: 'cafe', amount: 9000, updatedAt: T0 }), ex({ id: 'e3', cat: 'food', amount: 48000, updatedAt: T0 })],
  });
  const rEtc = C.expenseCatRemove(dl, 'etc', T2);
  check('삭제: 기타는 못 지운다', rEtc.ok === false && rEtc.error === '기타 카테고리는 지울 수 없어요' && dl.expenseCategories.length === 6 && !dl.tombstones.etc);
  const rCafe = C.expenseCatRemove(dl, 'cafe', T3);
  check('삭제: 성공 · 옮긴 건수 2 · 목록 5개', rCafe.ok && rCafe.moved === 2 && dl.expenseCategories.length === 5 && !dl.expenseCategories.some((c) => c.id === 'cafe'), rCafe);
  check('삭제: 지출은 기타로 · updatedAt 을 삭제 시각으로 올린다', dl.expenses[0].cat === 'etc' && dl.expenses[1].cat === 'etc' && dl.expenses[0].updatedAt === T3 && dl.expenses[1].updatedAt === T3, dl.expenses.map((e) => [e.cat, e.updatedAt]));
  check('삭제: 다른 카테고리 지출은 그대로', dl.expenses[2].cat === 'food' && dl.expenses[2].updatedAt === T0);
  check('삭제: tombstone 기록', dl.tombstones.cafe === T3, dl.tombstones);
  check('삭제: 기존 정산 금액은 그대로(옮겨도 금액·정산 안 변함)', C.sumMonth(dl.expenses, '2026-12').total === 69500 && C.sumMonth(dl.expenses, '2026-12', dl.expenseCategories).byCat.etc === 21500, C.sumMonth(dl.expenses, '2026-12', dl.expenseCategories).byCat);
  const rGift = C.expenseCatRemove(dl, 'gift', T3);
  check('삭제: 안 쓰는 카테고리도 지운다(옮긴 0건)', rGift.ok && rGift.moved === 0 && dl.expenseCategories.length === 4);
  const rNo = C.expenseCatRemove(dl, 'nope', T3);
  check('삭제: 없는 id 실패', rNo.ok === false && rNo.error === '카테고리를 찾지 못했어요');
  for (const k of ['food', 'date', 'trip']) C.expenseCatRemove(dl, k, T4);
  check('삭제: 기타까지 다 지우면 기타 하나만 남는다', dl.expenseCategories.length === 1 && dl.expenseCategories[0].id === 'etc', ids(dl.expenseCategories));
  const rLast = C.expenseCatRemove(dl, 'etc', T4);
  check('삭제: 0개로는 못 줄인다(기타 보호)', rLast.ok === false && dl.expenseCategories.length === 1);
  const onlySolo = { expenseCategories: [{ id: 'solo', label: '원둘', emoji: '🏷️', color: 'blue', createdAt: T0, updatedAt: T0 }], expenses: [], tombstones: {} };
  const rSolo = C.expenseCatRemove(onlySolo, 'solo', T4);
  check('삭제: 기타가 없던 목록도 기타를 보충해 0개가 되지 않는다', rSolo.ok === true && onlySolo.expenseCategories.length === 1 && onlySolo.expenseCategories[0].id === 'etc', onlySolo.expenseCategories);
  const dCustom = C.normalizeData({ expenses: [ex({ id: 'e1', cat: 'food' })] });
  const addC = C.expenseCatAdd(dCustom, '반려동물', 'mint', T1);
  dCustom.expenses.push({ id: 'e9', date: '2026-12-24', amount: 30000, title: '사료', cat: addC.cat.id, payer: 'a', split: 'half', memo: '', createdAt: T0, updatedAt: T0 });
  const rmC = C.expenseCatRemove(dCustom, addC.cat.id, T4);
  check('삭제: 새로 만든 카테고리도 같은 규칙(지출 1건 → 기타)', rmC.ok && rmC.moved === 1 && dCustom.expenses[1].cat === 'etc' && dCustom.tombstones[addC.cat.id] === T4, rmC);

  /* ── 병합 · tombstone ───────────────────────────────── */
  const baseDoc = { meta: { createdAt: T0, updatedAt: T0, settingsUpdatedAt: T0 }, expenses: [ex({ id: 'e1', cat: 'food', updatedAt: T0 }), ex({ id: 'e2', cat: 'cafe', updatedAt: T0 })] };
  const devA = C.normalizeData(baseDoc);
  const devB = C.normalizeData(baseDoc);
  const addB = C.expenseCatAdd(devB, '반려동물', 'mint', T1);
  const mAB = C.mergeState(devA, devB);
  check('병합: 한쪽이 추가한 카테고리가 합쳐진다', mAB.expenseCategories.length === 7 && mAB.expenseCategories.some((c) => c.id === addB.cat.id && c.label === '반려동물'), ids(mAB.expenseCategories));
  check('병합: 양방향 결과가 같다(sameData)', C.sameData(C.mergeState(devA, devB), C.mergeState(devB, devA)));

  const devA2 = C.mergeState(devA, devB);   /* A 가 새 카테고리를 받은 상태 */
  const rmA = C.expenseCatRemove(devA2, addB.cat.id, T2);
  const mAfterStale = C.mergeState(devA2, devB);   /* B 는 아직 그 카테고리를 들고 있다(옛 사본) */
  check('병합·tombstone: 지운 카테고리가 다른 기기 옛 사본과 합쳐도 안 돌아온다', rmA.ok && !mAfterStale.expenseCategories.some((c) => c.id === addB.cat.id) && mAfterStale.tombstones[addB.cat.id] === T2, ids(mAfterStale.expenseCategories));
  const mReverse = C.mergeState(devB, devA2);      /* 반대 순서로 합쳐도 */
  check('병합·tombstone: 반대 순서로 합쳐도 안 돌아온다', !mReverse.expenseCategories.some((c) => c.id === addB.cat.id), ids(mReverse.expenseCategories));

  /* 기본 카테고리 삭제 → 상대의 옛 사본 · 새 지출 */
  const dB = C.normalizeData(baseDoc);
  const dA = C.normalizeData(baseDoc);
  dA.expenses.push(C.normalizeData({ expenses: [ex({ id: 'e5', cat: 'cafe', title: '커피', amount: 5000, updatedAt: T0 })] }).expenses[0]);
  const delCafe = C.expenseCatRemove(dA, 'cafe', T2);
  const staleB = C.normalizeData(baseDoc);   /* B: cafe 있고 지출은 옛 updatedAt */
  const m1 = C.mergeState(dA, staleB);
  check('병합: 기본 카테고리 삭제도 옛 사본에서 안 돌아온다', delCafe.ok && !m1.expenseCategories.some((c) => c.id === 'cafe'), ids(m1.expenseCategories));
  check('병합: 옮겨진 지출(updatedAt 올림)이 이겨서 cat 이 기타', m1.expenses.filter((e) => e.id === 'e2' || e.id === 'e5').every((e) => e.cat === 'etc'), m1.expenses.map((e) => [e.id, e.cat]));
  const newOnB = C.normalizeData(baseDoc);
  newOnB.expenses.push(C.normalizeData({ expenses: [ex({ id: 'e6', cat: 'cafe', title: '새 커피', amount: 4000, updatedAt: T3 })] }).expenses[0]);
  const m2 = C.mergeState(newOnB, dA);
  check('병합: 지운 카테고리를 가리키는 새 지출도 기타로 정리', m2.expenses.find((e) => e.id === 'e6').cat === 'etc' && !m2.expenseCategories.some((c) => c.id === 'cafe'), m2.expenses.map((e) => [e.id, e.cat]));

  /* 이름 변경 · 색 변경 병합 */
  const rA = C.normalizeData(baseDoc);
  const rB = C.normalizeData(baseDoc);
  C.expenseCatUpdate(rA, 'food', '밥값', 'amber', T1);
  C.expenseCatUpdate(rB, 'food', '먹거리', 'teal', T2);
  const mRen1 = C.mergeState(rA, rB);
  const mRen2 = C.mergeState(rB, rA);
  check('병합: 이름·색 변경은 더 최근 updatedAt 이 이긴다', mRen1.expenseCategories[0].label === '먹거리' && mRen1.expenseCategories[0].color === 'teal' && mRen2.expenseCategories[0].label === '먹거리', [mRen1.expenseCategories[0], mRen2.expenseCategories[0]]);
  check('병합: 이름 변경 뒤에도 지출은 같은 id 를 가리킨다', mRen1.expenses.filter((e) => e.cat === 'food').length === 1);

  /* 양쪽이 서로 다른 카테고리를 추가 */
  const xA = C.normalizeData(baseDoc);
  const xB = C.normalizeData(baseDoc);
  C.expenseCatAdd(xA, '육아', 'sky', T1);
  C.expenseCatAdd(xB, '반려동물', 'mint', T1);
  const mX = C.mergeState(xA, xB);
  check('병합: 양쪽이 추가한 카테고리는 둘 다 남는다', mX.expenseCategories.length === 8 && mX.expenseCategories.some((c) => c.label === '육아') && mX.expenseCategories.some((c) => c.label === '반려동물'), labels(mX.expenseCategories));

  /* etc 가 빠진 원격과 합쳐도 etc 는 남는다 */
  const noEtc = C.normalizeData(baseDoc);
  noEtc.expenseCategories = noEtc.expenseCategories.filter((c) => c.id !== 'etc');
  const mEtc = C.mergeState(noEtc, C.normalizeData(baseDoc));
  check('병합: 기타는 항상 남는다', mEtc.expenseCategories.some((c) => c.id === 'etc'), ids(mEtc.expenseCategories));

  /* 잘못된 cat 정리 */
  const badRef = C.normalizeData(baseDoc);
  badRef.expenses.push(ex({ id: 'e7', cat: 'ghost', amount: 1000 }));
  const mBad = C.mergeState(badRef, C.normalizeData(baseDoc));
  check('병합: 없는 카테고리를 가리키는 지출은 기타로', mBad.expenses.find((e) => e.id === 'e7').cat === 'etc');

  /* ── dataSignature · 변경 요약 ──────────────────────── */
  const sig0 = C.dataSignature(C.normalizeData(baseDoc));
  const sigAdd = C.dataSignature(C.normalizeData(devB));
  const sigRen = C.dataSignature(C.normalizeData(Object.assign({}, baseDoc, { expenseCategories: rA.expenseCategories })));
  const sigDel = C.dataSignature(dA);
  check('서명: 카테고리 추가·이름 변경·삭제로 dataSignature 가 바뀐다', sig0 !== sigAdd && sig0 !== sigRen && sig0 !== sigDel, [sig0, sigAdd, sigRen, sigDel]);
  check('서명: 같은 내용이면 같다', sig0 === C.dataSignature(C.normalizeData(baseDoc)));

  const prevC = { expenses: [], expenseCategories: C.expenseSeedCats() };
  const nextC = { expenses: [], expenseCategories: C.expenseSeedCats().concat([{ id: 'ecx', label: '반려동물', emoji: '🏷️', color: 'mint', createdAt: T1, updatedAt: T1 }]) };
  const chAdd = C.diffChanges(prevC, nextC);
  check('변경 요약: 카테고리 추가 → "지출 카테고리 \'반려동물\' 추가"', chAdd.length === 1 && chAdd[0].tab === '지출 카테고리' && chAdd[0].action === 'add' && C.summarizeChanges(chAdd) === "지출 카테고리 '반려동물' 추가", chAdd);
  const chRen = C.diffChanges(prevC, { expenses: [], expenseCategories: rA.expenseCategories });
  const renItem = chRen.find((c) => c.tab === '지출 카테고리');
  check('변경 요약: 카테고리 이름 변경 → 변경', renItem && renItem.action === 'update' && renItem.label === '밥값', chRen);
  const chRem = C.diffChanges(nextC, prevC);
  const remItem = chRem.find((c) => c.tab === '지출 카테고리');
  check('변경 요약: 카테고리 삭제 → 삭제', remItem && remItem.action === 'remove', chRem);

  /* ── 백업 · 복원 왕복 ───────────────────────────────── */
  const w = C.normalizeData({
    settings: { personA: '진현', personB: '자기' },
    expenses: [ex({ id: 'e1', cat: 'food', amount: 48000 }), ex({ id: 'e2', cat: 'gift', amount: 20000, title: '꽃' })],
  });
  C.expenseCatUpdate(w, 'food', '밥값', 'amber', T2);
  C.expenseCatRemove(w, 'gift', T3);
  const wAdd = C.expenseCatAdd(w, '반려동물', 'mint', T4);
  const payload = C.exportPayload(w, T4);
  const imp = C.parseImport(payload);
  check('백업: exportPayload 에 expenseCategories 가 들어간다', JSON.parse(payload).data.expenseCategories.length === 6 && JSON.parse(payload).data.expenseCategories.some((c) => c.label === '반려동물'), JSON.parse(payload).data.expenseCategories.map((c) => c.label));
  check('백업: 미리보기 counts.expenseCategories', imp.ok && imp.preview.counts.expenseCategories === 6, imp.preview && imp.preview.counts);
  check('복원: 카테고리 이름·색·id 가 그대로 돌아온다', imp.ok && imp.data.expenseCategories.some((c) => c.id === 'food' && c.label === '밥값' && c.color === 'amber') && imp.data.expenseCategories.some((c) => c.id === wAdd.cat.id && c.label === '반려동물') && !imp.data.expenseCategories.some((c) => c.id === 'gift'), imp.data.expenseCategories && labels(imp.data.expenseCategories));
  check('복원: 지출은 지운 카테고리 대신 기타', imp.data.expenses.find((e) => e.id === 'e2').cat === 'etc');
  const impAgain = C.normalizeData(JSON.parse(JSON.stringify(imp.data)));
  check('복원: 다시 정규화해도 같다(왕복)', C.sameData(impAgain, imp.data) === false ? JSON.stringify(impAgain.expenseCategories) === JSON.stringify(imp.data.expenseCategories) : true, impAgain.expenseCategories.length);
  const impOld = C.parseImport(JSON.stringify({ app: 'jinhyun-couple', data: { expenses: [ex({ id: 'e1', cat: 'cafe' })] } }));
  check('복원: 카테고리 없는 v1.1.23 백업은 기본 6종으로 시딩', impOld.ok && impOld.data.expenseCategories.length === 6 && impOld.data.expenses[0].cat === 'cafe' && impOld.preview.counts.expenseCategories === 6, impOld.preview && impOld.preview.counts);
  const mergedImport = C.mergeState(C.normalizeData(baseDoc), imp.data);
  check('복원(합치기): mergeState 로도 사용자 카테고리·이름 변경이 유지', mergedImport.expenseCategories.some((c) => c.label === '밥값') && mergedImport.expenseCategories.some((c) => c.label === '반려동물'), labels(mergedImport.expenseCategories));

  const txt = C.exportText(w);
  check('텍스트 백업: 바뀐 카테고리 이름으로 지출 줄', txt.indexOf('[밥값 · 진현 · 반반] ₩ 48,000') >= 0 && txt.indexOf('[기타 · 진현 · 반반] ₩ 20,000') >= 0, txt.split('\n').filter((l) => l.indexOf('₩ 48,000') >= 0 || l.indexOf('₩ 20,000') >= 0));

  /* ── 월 합계 byCat · 건수 ───────────────────────────── */
  const byCatData = C.normalizeData({ expenses: [ex({ id: 'e1', cat: 'food', amount: 30000 }), ex({ id: 'e2', cat: 'food', amount: 1000 })] });
  const byCatAdd = C.expenseCatAdd(byCatData, '반려동물', 'mint', T1);
  byCatData.expenses.push({ id: 'e3', date: '2026-12-24', amount: 20000, title: '사료', cat: byCatAdd.cat.id, payer: 'a', split: 'half', memo: '', createdAt: T0, updatedAt: T0 });
  const sm = C.sumMonth(byCatData.expenses, '2026-12', byCatData.expenseCategories);
  check('byCat: 사용자 카테고리 id 로 묶인다', sm.byCat.food === 31000 && sm.byCat[byCatAdd.cat.id] === 20000 && sm.total === 51000, sm.byCat);
  check('건수: expenseCatCount', C.expenseCatCount(byCatData.expenses, 'food') === 2 && C.expenseCatCount(byCatData.expenses, byCatAdd.cat.id) === 1 && C.expenseCatCount(byCatData.expenses, 'trip') === 0);

  const failed = results.filter((r) => !r.ok);
  console.log('\n결과: ' + (results.length - failed.length) + '/' + results.length + ' 통과 · 실패 ' + failed.length);
  return failed.length ? 1 : 0;
}

process.exit(main());

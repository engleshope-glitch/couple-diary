#!/usr/bin/env node
/*
 * 우리 둘 v1.2.4 — 지출 카테고리 아이콘(이모지) 변경·추가 검사
 *
 *   node qa/expense_cat_icon_v124.js
 *
 * index.html 의 `CoupleCore` 블록만 그대로 떼어 내 Node 에서 돌린다(브라우저·네트워크 없이).
 *
 * 확인하는 것
 *   · 버전 1.2.4 · sw.js 캐시 couple-diary-v1.2.4 · README v1.2.4 · 변경사항-v1.2.4.md
 *   · 추천 이모지 40개(중복 0 · 기본 6종 아이콘 포함 · 저장 가능한 한 글자)
 *   · expenseCatEmoji — 앞뒤 공백 · 여러 글자 붙여넣기 → 첫 이모지 하나 · ZWJ 가족·변형선택자·피부톤 유지 · 빈 값은 fallback
 *   · 정규화 — 아이콘 보존 · 없으면 🏷️ · 예전 데이터 호환
 *   · 추가 — 아이콘 지정 추가(없으면 🏷️) · id 는 ec… · 기존 지출·정산 그대로
 *   · 수정 — 아이콘만 바꾸기 · 이름·색·아이콘 함께 · id 유지 · 빈 값이면 지금 아이콘 유지 · 기존 지출이 새 아이콘을 따라간다
 *   · 정산 금액(sumMonth · expenseDelta)은 아이콘 변경 전후로 같다
 *   · 병합 — 아이콘 변경은 더 최근 updatedAt 이 이긴다 · tombstone 그대로 · 양방향 sameData
 *   · dataSignature · JSON 백업/복원 왕복 · 텍스트 백업
 *   · 화면 연결(정적) — 모달의 큰 미리보기 · 추천 그리드 · 직접 입력칸 · 칩·수정 모달·목록·요약 카드가 c.emoji 를 쓴다 · 44px 터치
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
  const C = loadCore();
  const ex = (o) => Object.assign({
    id: 'ex-1', date: '2026-12-24', amount: 48000, title: '저녁 파스타',
    cat: 'food', payer: 'a', split: 'half', memo: '',
    createdAt: '2026-12-26T01:00:00.000Z', updatedAt: '2026-12-26T01:00:00.000Z',
  }, o || {});
  const T0 = '2026-12-26T01:00:00.000Z';
  const T1 = '2026-12-26T02:00:00.000Z';
  const T2 = '2026-12-26T03:00:00.000Z';
  const T3 = '2026-12-26T04:00:00.000Z';
  const T4 = '2026-12-26T05:00:00.000Z';

  /* ── 버전 · 파일 ─────────────────────────────────────── */
  check('버전: APP_VERSION 1.2.4', C.APP_VERSION === '1.2.4' && html.indexOf("var APP_VERSION = '1.2.4'") >= 0, C.APP_VERSION);
  check('캐시: sw.js couple-diary-v1.2.4', sw.indexOf("const CACHE = 'couple-diary-v1.2.4'") >= 0 && sw.indexOf("couple-diary-v1.2.3'") < 0);
  check('README v1.2.4 · 변경사항-v1.2.4.md 있음', readme.indexOf('커플 다이어리 v1.2.4') >= 0 && fs.existsSync(path.join(ROOT, '변경사항-v1.2.4.md')));
  check('저장 버전: version 2 유지 · 기본 이모지 🏷️', C.VERSION === 2 && C.EXPENSE_CAT_EMOJI === '🏷️');

  /* ── 추천 이모지 목록 ────────────────────────────────── */
  const E = C.EXPENSE_CAT_EMOJIS;
  check('추천 목록: 40개', Array.isArray(E) && E.length === 40, E && E.length);
  check('추천 목록: 중복 0', new Set(E).size === E.length, E.length - new Set(E).size);
  check('추천 목록: 기본 6종 아이콘(🍽️ ☕ 💑 ✈️ 🎁 📦) 모두 포함', ['🍽️', '☕', '💑', '✈️', '🎁', '📦'].every((e) => E.indexOf(e) >= 0));
  check('추천 목록: 모두 한 글자(정리해도 그대로) · 빈 값 없음', E.every((e) => typeof e === 'string' && e.length > 0 && C.expenseCatEmoji(e) === e));

  /* ── 아이콘 값 정리 expenseCatEmoji ──────────────────── */
  check('정리: 앞뒤 공백 제거', C.expenseCatEmoji('  🐶  ') === '🐶', C.expenseCatEmoji('  🐶  '));
  check('정리: 여러 글자 붙여넣기 → 첫 이모지 하나', C.expenseCatEmoji('🐶 강아지') === '🐶' && C.expenseCatEmoji('강아지 🐶') === '강', [C.expenseCatEmoji('🐶 강아지'), C.expenseCatEmoji('강아지 🐶')]);
  check('정리: 변형선택자 포함(🍽️) 유지', C.expenseCatEmoji('🍽️') === '🍽️' && C.expenseCatEmoji('🍽️밥') === '🍽️', C.expenseCatEmoji('🍽️밥'));
  check('정리: ZWJ 가족 이모지(👨‍👩‍👧‍👦) 통째로 유지', C.expenseCatEmoji('👨‍👩‍👧‍👦') === '👨‍👩‍👧‍👦', C.expenseCatEmoji('👨‍👩‍👧‍👦'));
  check('정리: 피부톤(👍🏽) 유지', C.expenseCatEmoji('👍🏽') === '👍🏽', C.expenseCatEmoji('👍🏽'));
  check('정리: 국기(🇰🇷) 두 글자 유지', C.expenseCatEmoji('🇰🇷') === '🇰🇷', C.expenseCatEmoji('🇰🇷'));
  check('정리: 빈 값·공백·비문자열은 fallback(기본 🏷️)', C.expenseCatEmoji('') === '🏷️' && C.expenseCatEmoji('   ') === '🏷️' && C.expenseCatEmoji(null) === '🏷️' && C.expenseCatEmoji(undefined, '🐱') === '🐱');
  check('정리: 빈 값에 fallback 을 주면 그 값', C.expenseCatEmoji('', '🍽️') === '🍽️');

  /* ── 정규화 · 하위 호환 ──────────────────────────────── */
  const seed = C.normalizeExpenseCats(null);
  check('정규화: 기본 6종 아이콘은 v1.1.23 그대로', seed.length === 6 && seed.every((c, i) => c.emoji === C.EXPENSE_CATS[i].emoji), seed.map((c) => c.emoji));
  const kept = C.normalizeExpenseCats([{ id: 'pet', label: '반려동물', emoji: '🐶', color: 'mint' }]);
  check('정규화: 저장된 아이콘 보존', kept[0].id === 'pet' && kept[0].emoji === '🐶', kept[0]);
  const noEmoji = C.normalizeExpenseCats([{ id: 'pet', label: '반려동물', color: 'mint' }]);
  check('정규화: 아이콘 없는 예전 항목은 🏷️', noEmoji[0].emoji === '🏷️', noEmoji[0]);
  const withFamily = C.normalizeExpenseCats([{ id: 'fam', label: '가족', emoji: '👨‍👩‍👧‍👦', color: 'sky' }]);
  check('정규화: 긴 ZWJ 이모지도 잘리지 않는다', withFamily[0].emoji === '👨‍👩‍👧‍👦', withFamily[0].emoji);
  const messyEmoji = C.normalizeExpenseCats([{ id: 'm', label: '정리', emoji: '  🐱 고양이 ', color: 'rose' }]);
  check('정규화: 여러 글자 아이콘은 첫 이모지 하나로', messyEmoji[0].emoji === '🐱', messyEmoji[0].emoji);
  const oldDoc = C.normalizeData({ expenses: [ex({ id: 'e1', cat: 'food' })] });
  check('호환: 아이콘 없는 v1.1.23 저장분 → 기본 6종 아이콘 · 지출 유지', oldDoc.expenseCategories.length === 6 && oldDoc.expenseCategories[0].emoji === '🍽️' && oldDoc.expenses[0].cat === 'food');

  /* ── 추가 ───────────────────────────────────────────── */
  const d = C.normalizeData({ expenses: [ex({ id: 'e1', cat: 'food', amount: 48000 }), ex({ id: 'e2', cat: 'cafe', amount: 12500 })] });
  const beforeTot = C.sumMonth(d.expenses, '2026-12', d.expenseCategories);
  const a1 = C.expenseCatAdd(d, '반려동물', 'mint', T1, '🐶');
  check('추가: 아이콘 지정해 추가 · id ec… · 끝에 붙는다', a1.ok && /^ec[0-9a-z]+$/.test(a1.cat.id) && d.expenseCategories.length === 7 && d.expenseCategories[6].id === a1.cat.id, a1);
  check('추가: 저장된 아이콘 🐶 · 이름·색·시각', a1.cat.emoji === '🐶' && a1.cat.label === '반려동물' && a1.cat.color === 'mint' && a1.cat.createdAt === T1 && a1.cat.updatedAt === T1, a1.cat);
  const a2 = C.expenseCatAdd(d, '육아', 'sky', T2);
  check('추가: 아이콘 안 주면 기본 🏷️ (예전 호출 호환)', a2.ok && a2.cat.emoji === '🏷️', a2.cat);
  const a3 = C.expenseCatAdd(d, '커피값', 'amber', T2, '  ☕ 아메리카노 ');
  check('추가: 붙여넣은 글자는 첫 이모지 하나만', a3.ok && a3.cat.emoji === '☕', a3.cat);
  const dExpNew = d.expenses.slice();
  d.expenses.push(ex({ id: 'e9', cat: a1.cat.id, title: '사료', amount: 30000 }));
  check('추가: 기존 지출 연결·정산 금액 그대로(총액만 새 지출만큼)', beforeTot.total === 60500 && C.sumMonth(d.expenses, '2026-12', d.expenseCategories).total === 90500 && C.expenseCat('food', d.expenseCategories).emoji === '🍽️', [beforeTot.total, C.sumMonth(d.expenses, '2026-12', d.expenseCategories).total]);
  check('추가: 새 카테고리 아이콘으로 지출이 보인다', C.expenseCat('e9' && d.expenses[d.expenses.length - 1].cat, d.expenseCategories).emoji === '🐶');
  check('추가: 아이콘 지정해도 id·검증 규칙 그대로(같은 이름 실패)', C.expenseCatAdd(d, '반려동물', 'rose', T3, '🐱').ok === false);

  /* ── 수정 ───────────────────────────────────────────── */
  const u = C.normalizeData({ expenses: [ex({ id: 'e1', cat: 'food', amount: 48000, split: 'half' }), ex({ id: 'e2', cat: 'food', amount: 1001, split: 'half' })] });
  const sumBefore = C.sumMonth(u.expenses, '2026-12', u.expenseCategories);
  const deltaBefore = u.expenses.map((e) => C.expenseDelta(e));
  const u1 = C.expenseCatUpdate(u, 'food', '식비', 'coral', T2, '🍚');
  check('수정: 아이콘만 바꾸기 · id(food) 유지 · updatedAt 갱신', u1.ok && u1.cat.id === 'food' && u1.cat.emoji === '🍚' && u1.cat.label === '식비' && u1.cat.color === 'coral' && u1.cat.updatedAt === T2, u1.cat);
  check('수정: 같은 자리(첫 번째) · 개수 그대로', u.expenseCategories[0].id === 'food' && u.expenseCategories.length === 6);
  check('수정: 기존 지출은 cat id 그대로 · 새 아이콘을 따라간다', u.expenses.every((e) => e.cat === 'food') && C.expenseCat(u.expenses[0].cat, u.expenseCategories).emoji === '🍚');
  const sumAfter = C.sumMonth(u.expenses, '2026-12', u.expenseCategories);
  check('수정: 정산·합계는 아이콘 변경 전후로 같다', sumAfter.total === sumBefore.total && sumAfter.burdenA === sumBefore.burdenA && sumAfter.burdenB === sumBefore.burdenB && sumAfter.byCat.food === sumBefore.byCat.food, [sumBefore, sumAfter]);
  check('수정: 지출별 정산 금액도 그대로', JSON.stringify(u.expenses.map((e) => C.expenseDelta(e))) === JSON.stringify(deltaBefore));
  const u2 = C.expenseCatUpdate(u, 'food', '밥값', 'amber', T3, '🍜');
  check('수정: 이름·색·아이콘 함께', u2.ok && u2.cat.label === '밥값' && u2.cat.color === 'amber' && u2.cat.emoji === '🍜' && u2.cat.id === 'food');
  const u3 = C.expenseCatUpdate(u, 'food', '밥값', 'amber', T4);
  check('수정: 아이콘 인자를 안 주면 지금 아이콘 유지', u3.ok && u3.cat.emoji === '🍜', u3.cat);
  const u4 = C.expenseCatUpdate(u, 'food', '밥값', 'amber', T4, '   ');
  check('수정: 빈 아이콘 값이면 지금 아이콘 유지', u4.ok && u4.cat.emoji === '🍜', u4.cat);
  const u5 = C.expenseCatUpdate(u, 'etc', '기타', 'slate', T4, '📦');
  check('수정: 기타도 아이콘 변경 가능 · id etc 유지', u5.ok && u5.cat.emoji === '📦' && u.expenseCategories[u.expenseCategories.length - 1].id === 'etc');
  const u6 = C.expenseCatUpdate(u, 'food', '밥값', 'amber', T4, '🍚🐶');
  check('수정: 여러 글자 아이콘 → 첫 이모지 하나', u6.ok && u6.cat.emoji === '🍚', u6.cat && u6.cat.emoji);
  check('수정: 없는 id 실패', C.expenseCatUpdate(u, 'no-such', '아무', 'blue', T4, '🐶').ok === false);

  const dCustom = C.normalizeData({ expenses: [ex({ id: 'e1', cat: 'food', amount: 20000 })] });
  const addC = C.expenseCatAdd(dCustom, '반려동물', 'mint', T1, '🐶');
  dCustom.expenses.push(ex({ id: 'e9', cat: addC.cat.id, title: '사료', amount: 30000 }));
  const updC = C.expenseCatUpdate(dCustom, addC.cat.id, '반려동물', 'mint', T2, '🐱');
  check('수정: 새로 만든 카테고리 아이콘 변경 · 새 지출이 따라간다', updC.ok && C.expenseCat('whatever', dCustom.expenseCategories).emoji === '📦' && C.expenseCat(dCustom.expenses[1].cat, dCustom.expenseCategories).emoji === '🐱' && dCustom.expenses[1].cat === addC.cat.id);

  /* ── 병합 ───────────────────────────────────────────── */
  const baseDoc = { meta: { createdAt: T0, updatedAt: T0, settingsUpdatedAt: T0 }, expenses: [ex({ id: 'e1', cat: 'food', updatedAt: T0 }), ex({ id: 'e2', cat: 'cafe', amount: 12500, updatedAt: T0 })] };
  const devA = C.normalizeData(baseDoc);
  const devB = C.normalizeData(baseDoc);
  C.expenseCatUpdate(devA, 'food', '식비', 'coral', T1, '🍚');
  C.expenseCatUpdate(devB, 'food', '식비', 'coral', T2, '🍜');
  const mAB = C.mergeState(devA, devB);
  const mBA = C.mergeState(devB, devA);
  check('병합: 아이콘 변경은 더 최근 updatedAt 이 이긴다(양방향)', mAB.expenseCategories[0].emoji === '🍜' && mBA.expenseCategories[0].emoji === '🍜', [mAB.expenseCategories[0].emoji, mBA.expenseCategories[0].emoji]);
  check('병합: 양방향 결과가 같다(sameData)', C.sameData(mAB, mBA));
  check('병합: 지출의 cat 연결·정산 그대로', mAB.expenses.every((e) => ['food', 'cafe'].indexOf(e.cat) >= 0) && C.sumMonth(mAB.expenses, '2026-12', mAB.expenseCategories).total === 60500);
  const devBStale = C.normalizeData(baseDoc);
  const addDevA = C.expenseCatAdd(devA, '반려동물', 'mint', T2, '🐶');
  const mNew = C.mergeState(devA, devBStale);
  check('병합: 아이콘 지정해 추가한 카테고리도 합쳐진다', mNew.expenseCategories.some((c) => c.id === addDevA.cat.id && c.emoji === '🐶'), mNew.expenseCategories.map((c) => c.emoji));
  const mRen = C.mergeState(devA, devBStale);
  check('병합: 다른 기기 옛 아이콘은 새 updatedAt 에 밀린다', mRen.expenseCategories[0].emoji === '🍚', mRen.expenseCategories[0].emoji);

  /* ── 서명 · 백업 · 복원 · 텍스트 ────────────────────── */
  const sBase = C.normalizeData(baseDoc);
  const sIcon = C.normalizeData(baseDoc);
  C.expenseCatUpdate(sIcon, 'food', '식비', 'coral', T2, '🍚');
  check('서명: 아이콘 변경(updatedAt 갱신)으로 dataSignature 가 바뀐다', C.dataSignature(sBase) !== C.dataSignature(sIcon));

  const w = C.normalizeData({ settings: { personA: '진현', personB: '자기' }, expenses: [ex({ id: 'e1', cat: 'food', amount: 48000 })] });
  C.expenseCatUpdate(w, 'food', '밥값', 'amber', T2, '🍚');
  const wAdd = C.expenseCatAdd(w, '반려동물', 'mint', T3, '🐶');
  const payload = C.exportPayload(w, T4);
  const pj = JSON.parse(payload);
  check('백업: exportPayload 에 아이콘이 들어간다', pj.data.expenseCategories.some((c) => c.id === 'food' && c.emoji === '🍚') && pj.data.expenseCategories.some((c) => c.id === wAdd.cat.id && c.emoji === '🐶'), pj.data.expenseCategories.map((c) => c.emoji));
  const imp = C.parseImport(payload);
  check('복원: 아이콘·id·이름·색 그대로 돌아온다', imp.ok && imp.data.expenseCategories.some((c) => c.id === 'food' && c.label === '밥값' && c.emoji === '🍚') && imp.data.expenseCategories.some((c) => c.id === wAdd.cat.id && c.emoji === '🐶') && imp.data.expenses[0].cat === 'food', imp.data && imp.data.expenseCategories.map((c) => c.emoji));
  const impOld = C.parseImport(JSON.stringify({ app: 'jinhyun-couple', data: { expenses: [ex({ id: 'e1', cat: 'cafe' })] } }));
  check('복원: 아이콘 없는 예전 백업은 기본 아이콘으로', impOld.ok && impOld.data.expenseCategories.length === 6 && impOld.data.expenseCategories[1].emoji === '☕');
  const mergedImport = C.mergeState(C.normalizeData(baseDoc), imp.data);
  check('복원(합치기): 아이콘 변경·추가가 유지', mergedImport.expenseCategories.some((c) => c.id === 'food' && c.emoji === '🍚') && mergedImport.expenseCategories.some((c) => c.emoji === '🐶'), mergedImport.expenseCategories.map((c) => c.emoji));
  const txt = C.exportText(w);
  check('텍스트 백업: 새 이름·정산 그대로', txt.indexOf('[밥값 · 진현 · 반반] ₩ 48,000') >= 0);

  /* ── 화면 연결(정적) ─────────────────────────────────── */
  check('화면: 카테고리 수정 모달에 큰 미리보기·추천 그리드·직접 입력칸·hidden', html.indexOf('id="expIconBig"') >= 0 && html.indexOf('id="expIconPreview"') >= 0 && html.indexOf('id="expEmojiGrid"') >= 0 && html.indexOf('id="fEmojiInput"') >= 0 && html.indexOf('id="fEmoji"') >= 0);
  check('화면: 추천 그리드는 CoupleCore.EXPENSE_CAT_EMOJIS 로 그린다', html.indexOf('C.EXPENSE_CAT_EMOJIS.map') >= 0 && html.indexOf("data-act=\"exp-emoji-pick\"") >= 0);
  check('화면: 큰 아이콘 탭 → 그리드 열고 닫기(exp-icon-toggle)', html.indexOf("'exp-icon-toggle'") >= 0 && html.indexOf('function toggleExpEmojiGrid') >= 0 && html.indexOf('function setExpCatIcon') >= 0);
  check('화면: 직접 입력 input·change 이벤트가 아이콘을 맞춘다', html.indexOf("t.id === 'fEmojiInput'") >= 0 && html.indexOf("setExpCatIcon(t.value, { skipInput: true })") >= 0 && html.indexOf("setExpCatIcon(t.value);") >= 0);
  check('저장: 수정·추가에 아이콘 값을 넘긴다', html.indexOf('C.expenseCatUpdate(state, currentId, val(\'fLabel\'), ecRawColor, nowIso(), ecRawEmoji)') >= 0 && html.indexOf('C.expenseCatAdd(state, val(\'fLabel\'), ecRawColor, nowIso(), ecRawEmoji)') >= 0 && html.indexOf("val('fEmojiInput') || val('fEmoji')") >= 0);
  check('반영: 빠른 입력 칩 · 지출 수정 모달 · 목록 · 요약(비중)이 c.emoji 를 쓴다', html.indexOf('emLabel(c.emoji, c.label)') >= 0 && html.indexOf('esc(cat.emoji)') >= 0 && html.indexOf('emoji: c.emoji') >= 0 && html.indexOf("'<option value=\"' + esc(c.id) + '\">' + esc(c.emoji + ' ' + c.label)") >= 0);
  check('디자인: 추천 그리드 칸 44px · 좁은 화면 6열/넓은 화면 8열 · 큰 미리보기 56px', html.indexOf('.exp-emoji-grid{display:grid;grid-template-columns:repeat(6,minmax(0,1fr));gap:6px}') >= 0 && html.indexOf('.exp-emoji-grid button{height:44px') >= 0 && html.indexOf('@media (min-width:470px){.exp-emoji-grid{grid-template-columns:repeat(8,minmax(0,1fr))}}') >= 0 && html.indexOf('.exp-icon-big{position:relative;width:56px;height:56px') >= 0);
  check('디자인: 다크 모드 토큰 재사용(새 hex 색 없음)', html.slice(html.indexOf('.exp-icon-pick{'), html.indexOf('.exp-emoji-grid button:active')).indexOf('#') < 0);

  const failed = results.filter((r) => !r.ok);
  console.log('\n결과: ' + (results.length - failed.length) + '/' + results.length + ' 통과 · 실패 ' + failed.length);
  return failed.length ? 1 : 0;
}

process.exit(main());

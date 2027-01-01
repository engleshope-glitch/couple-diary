#!/usr/bin/env node
/*
 * 우리 둘 v1.2.3 — 공용 지출 「나 / 상대」 → 두 사람 이름(진현 · 희연) 검사
 *
 *   node qa/expense_names_v123.js
 *
 * 확인하는 것
 *   · 버전 1.2.3 · sw.js 캐시 couple-diary-v1.2.3 · README v1.2.3 · 변경사항-v1.2.3.md
 *   · 「누가 냈나요?」 4버튼 라벨: 반반 · {이 기기 사람 이름} · {다른 사람 이름} · 특정 금액
 *       me=a → 반반 · 진현 · 희연 · 특정 금액 / me=b → 반반 · 희연 · 진현 · 특정 금액
 *   · 버튼 값(key) half/me/you/custom 과 저장값(payer·split)은 v1.1.26 그대로 — 기존 기록 100% 호환
 *   · 힌트·툴팁·특정 금액 라벨도 이름으로 (진현이 전액 냈어요 · 희연 전액 · 진현 낸 금액)
 *   · 빠른 입력 · 수정 모달 · 모드별 힌트가 모두 C.expenseSplitOptions(settings, meKey) 를 쓴다
 *   · 요약 카드 배지: 내 부담/상대 부담 → 진현 부담 · 희연 부담 (내 쪽 me 강조)
 *   · 텍스트 백업의 낸 사람 이름도 설정 이름 · 기본값 fallback(진현 · 자기)
 *   · 이름을 바꾸면(우리 이름 · 호칭) 라벨도 바로 따라 바뀐다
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
  const S = { personA: '진현', personB: '희연' };
  const ex = (o) => Object.assign({
    id: 'ex-1', date: '2026-12-24', amount: 48000, title: '저녁 파스타',
    cat: 'food', payer: 'a', split: 'half', memo: '',
  }, o || {});

  /* ── 버전 · 파일 ─────────────────────────────────────── */
  check('버전: APP_VERSION 1.2.3', C.APP_VERSION === '1.2.3' && html.indexOf("var APP_VERSION = '1.2.3'") >= 0, C.APP_VERSION);
  check('캐시: sw.js couple-diary-v1.2.3', sw.indexOf("const CACHE = 'couple-diary-v1.2.3'") >= 0 && sw.indexOf("couple-diary-v1.2.2'") < 0);
  check('README v1.2.3 · 변경사항-v1.2.3.md 있음', readme.indexOf('커플 다이어리 v1.2.3') >= 0 && fs.existsSync(path.join(ROOT, '변경사항-v1.2.3.md')));

  /* ── 정적: 버튼 라벨·사용처 ──────────────────────────── */
  const iOpts = html.indexOf('var EXPENSE_SPLIT_OPTIONS = [');
  const optBlock = html.slice(iOpts, html.indexOf('];', iOpts));
  check('버튼 정의: key 순서 half,me,you,custom 그대로 · 라벨은 {me} · {other} 자리표시자',
    C.EXPENSE_SPLIT_OPTIONS.map((s) => s.key).join(',') === 'half,me,you,custom' &&
    C.EXPENSE_SPLIT_OPTIONS[1].label === '{me}' && C.EXPENSE_SPLIT_OPTIONS[2].label === '{other}' &&
    optBlock.indexOf("label: '나'") < 0 && optBlock.indexOf("label: '상대'") < 0, C.EXPENSE_SPLIT_OPTIONS.map((s) => s.label));
  check('빠른 입력 칩: C.expenseSplitOptions(state.settings, expMeKey()) 로 그린다',
    html.indexOf('splitBox.innerHTML = C.expenseSplitOptions(state.settings, expMeKey()).map(') >= 0);
  check('모드별 힌트: C.expenseSplitOptions(state.settings, expMeKey()) 에서 short 를 읽는다',
    html.indexOf('var opts = C.expenseSplitOptions(state.settings, expMeKey());') >= 0);
  check('수정 모달: picker(fSplit) 도 C.expenseSplitOptions(state.settings, meKey) 로 라벨을 채운다',
    html.indexOf('var splitOpts = C.expenseSplitOptions(state.settings, meKey).map(') >= 0);
  check('요약 카드 배지: 내 부담/상대 부담 없이 이름 + 부담 (me 쪽은 me 클래스로 강조)',
    html.indexOf("'내 부담'") < 0 && html.indexOf("'상대 부담'") < 0 &&
    html.indexOf("(meKey === 'a' ? ' me' : '')") >= 0 && html.indexOf("(meKey === 'b' ? ' me' : '')") >= 0 &&
    html.indexOf("esc(nameA) + ' 부담</span>") >= 0 && html.indexOf("esc(nameB) + ' 부담</span>") >= 0 &&
    html.indexOf("'내 부담'") < 0 && html.indexOf("'상대 부담'") < 0);
  check('텍스트 백업 낸 사람 fallback 도 설정 이름(PERSON_DEFAULTS) — 나/상대 하드코딩 제거',
    html.indexOf("(s.settings.personB || '상대') : (s.settings.personA || '나')") < 0 &&
    html.indexOf('(s.settings.personB || PERSON_DEFAULTS.b) : (s.settings.personA || PERSON_DEFAULTS.a)') >= 0);

  /* ── Core: 이름 채우기 ───────────────────────────────── */
  const a = C.expenseSplitOptions(S, 'a');
  const b = C.expenseSplitOptions(S, 'b');
  check('me=a: 버튼 라벨 반반 · 진현 · 희연 · 특정 금액', a.map((s) => s.label).join(',') === '반반,진현,희연,특정 금액', a.map((s) => s.label));
  check('me=b: 버튼 라벨 반반 · 희연 · 진현 · 특정 금액', b.map((s) => s.label).join(',') === '반반,희연,진현,특정 금액', b.map((s) => s.label));
  check('me 키 없음/이상값: a 기준으로 라벨', C.expenseSplitOptions(S, null)[1].label === '진현' && C.expenseSplitOptions(S, 'zzz')[1].label === '진현');
  check('툴팁(hint): 진현이 전액 냈어요 · 희연이 전액 냈어요 (받침 이/가)',
    a[1].hint === '진현이 전액 냈어요' && a[2].hint === '희연이 전액 냈어요', [a[1].hint, a[2].hint]);
  check('짧은 힌트(short): 반반=둘이 절반씩 · 진현이 전액 · 희연이 전액 · 특정 금액은 진현 낸 금액 기준',
    a[0].short === '둘이 절반씩' && a[1].short === '진현이 전액' && a[2].short === '희연이 전액' &&
    a[3].short === '진현 낸 금액 기준으로 자동 계산', a.map((s) => s.short));
  check('me=b 이면 short 도 희연이 전액 · 진현이 전액 으로 뒤집힌다',
    b[1].short === '희연이 전액' && b[2].short === '진현이 전액' && b[3].short === '희연 낸 금액 기준으로 자동 계산', b.map((s) => s.short));
  check('특정 금액 hint: 진현 낸 금액을 직접 입력해요', a[3].hint === '진현 낸 금액을 직접 입력해요', a[3].hint);
  check('반반 hint 는 「낸 사람」 그대로 (나/상대 없음)', a[0].hint === '둘이 절반씩 · 홀수 1원은 낸 사람이 부담', a[0].hint);

  /* 이름을 바꾸면 라벨도 따라 바뀐다 */
  const S2 = { personA: '민수', personB: '지우' };
  const c2 = C.expenseSplitOptions(S2, 'a');
  check('설정 이름이 바뀌면 라벨·조사도 따라 바뀐다 (민수 · 지우 / 민수가 · 지우가)',
    c2[1].label === '민수' && c2[2].label === '지우' && c2[1].hint === '민수가 전액 냈어요' && c2[2].hint === '지우가 전액 냈어요',
    [c2[1].label, c2[2].label, c2[1].hint, c2[2].hint]);
  const c0 = C.expenseSplitOptions({}, 'a');
  check('설정이 비면 기본값 진현 · 자기 (빈 문자열도 기본값)',
    c0[1].label === '진현' && c0[2].label === '자기' && C.expenseSplitOptions({ personA: ' ', personB: '' }, 'a')[2].label === '자기', c0.map((s) => s.label));
  check('nameJosaI: 진현·희연 → 이 · 자기·민수 → 가', C.nameJosaI('진현') === '이' && C.nameJosaI('희연') === '이' && C.nameJosaI('자기') === '가' && C.nameJosaI('민수') === '가' && C.nameJosaI('') === '가');

  /* ── 호환: 버튼 값 · 저장값 그대로 ───────────────────── */
  check('버튼 값 4종 그대로: half · me · you · custom', ['half', 'me', 'you', 'custom'].every((k) => C.expSplitIntent(k) === k));
  const svMeA = C.expenseSplitSave('me', 'a'), svYouA = C.expenseSplitSave('you', 'a');
  const svMeB = C.expenseSplitSave('me', 'b'), svYouB = C.expenseSplitSave('you', 'b');
  const svCuA = C.expenseSplitSave('custom', 'a'), svHaA = C.expenseSplitSave('half', 'a');
  check('저장 규칙 그대로: me → payer=이 기기 사람 · split=exclude', svMeA.payer === 'a' && svMeA.split === 'exclude' && svMeB.payer === 'b' && svMeB.split === 'exclude');
  check('저장 규칙 그대로: you → payer=다른 사람 · split=exclude', svYouA.payer === 'b' && svYouA.split === 'exclude' && svYouB.payer === 'a' && svYouB.split === 'exclude');
  check('저장 규칙 그대로: custom → payer=이 기기 사람 · split=custom / half → payer=이 기기 사람 · split=half',
    svCuA.payer === 'a' && svCuA.split === 'custom' && svHaA.payer === 'a' && svHaA.split === 'half');
  check('저장 모양에 이름이 들어가지 않는다 (payer a/b · split half/other/exclude/custom)', ['payer', 'split'].every((k) => k in svMeA) && !('label' in svMeA));
  check('목록·백업 문구는 이름 그대로: 진현 부담 / 희연 부담 / 희연 7,400원',
    C.expenseSplitText(ex({ payer: 'a', split: 'exclude' }), S) === '진현 부담' &&
    C.expenseSplitText(ex({ payer: 'b', split: 'exclude' }), S) === '희연 부담' &&
    C.expenseSplitText(ex({ payer: 'a', amount: 17400, split: 'custom', otherShare: 7400 }), S) === '희연 7,400원');
  const sm = C.sumMonth([ex({ payer: 'a', split: 'half', amount: 17400 })], '2026-12');
  check('기존 기록(반반 17,400 · payer a) 정산 금액 그대로: 진현 8,700 · 희연 8,700', sm.burdenA === 8700 && sm.burdenB === 8700 && sm.total === 17400, sm);
  const sm2 = C.sumMonth([ex({ payer: 'b', split: 'custom', amount: 17400, otherShare: 7400 })], '2026-12');
  check('기존 기록(custom · payer b · otherShare 7,400): 진현 7,400 · 희연 10,000', sm2.burdenA === 7400 && sm2.burdenB === 10000, sm2);

  /* ── 텍스트 백업 ─────────────────────────────────────── */
  const txt = C.exportText({ settings: S, expenses: [ex({ date: '2026-12-04', payer: 'b', split: 'exclude' })] });
  check('텍스트 백업 낸 사람: 희연', txt.indexOf('[식비 · 희연 · 희연 부담]') >= 0, txt.split('\n').filter((l) => l.indexOf('- 2026-12-04') >= 0));
  const txtNoSet = C.exportText({ expenses: [ex({ date: '2026-12-04', payer: 'b', split: 'exclude' })] });
  check('텍스트 백업 설정 없음 fallback: 자기 (나/상대 아님)', txtNoSet.indexOf('[식비 · 자기 · 자기 부담]') >= 0, txtNoSet.split('\n').filter((l) => l.indexOf('- 2026-12-04') >= 0));

  /* ── 상수 불변 ──────────────────────────────────────── */
  const again = C.expenseSplitOptions(S, 'a');
  check('expenseSplitOptions 는 매번 새 배열 · 상수 EXPENSE_SPLIT_OPTIONS 는 자리표시자 그대로 (호출해도 안 바뀜)',
    again !== a && again[1] !== a[1] && C.EXPENSE_SPLIT_OPTIONS[1].label === '{me}' && C.EXPENSE_SPLIT_OPTIONS[2].label === '{other}');

  const failed = results.filter((r) => !r.ok);
  console.log('\n결과: ' + (results.length - failed.length) + '/' + results.length + ' 통과 · 실패 ' + failed.length);
  return failed.length ? 1 : 0;
}

process.exit(main());

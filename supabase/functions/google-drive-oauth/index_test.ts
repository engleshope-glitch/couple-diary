/**
 * google-drive-oauth 단위 테스트 — 구글·Supabase 를 fetch 가로채기로 흉내 낸다.
 *
 *   deno test --allow-net --allow-env index_test.ts
 *
 * 실제로는 일어나지 않아야 하는 것까지 확인한다:
 *   · 로그인 JWT 없는 호출은 401
 *   · 저장되는 refresh_token 은 평문이 아니라 AES-GCM 암호문(v1.…)이고, 응답에는 절대 나가지 않는다
 *   · invalid_grant 면 needs_reconnect 로 바뀌고 status 가 그대로 알려 준다
 *   · 허용되지 않은 redirect_uri 는 400
 */

import { handle } from './index.ts';

const SUPABASE = 'https://test.supabase.co';

const mem = new Map<string, Record<string, unknown>>();
let googleMode: 'ok' | 'invalid_grant' | 'invalid_client' = 'ok';
let googleCalls: Array<Record<string, string>> = [];

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } });
}

const realFetch = globalThis.fetch;

globalThis.fetch = async (input: string | URL | Request, init?: RequestInit): Promise<Response> => {
  const url = typeof input === 'string' ? input : input instanceof URL ? input.href : input.url;
  const method = (init?.method || 'GET').toUpperCase();

  if (url.startsWith(SUPABASE + '/auth/v1/user')) {
    const auth = new Headers(init?.headers as HeadersInit).get('authorization') || '';
    if (auth !== 'Bearer USER_JWT') return jsonResponse({ message: 'invalid jwt' }, 401);
    return jsonResponse({ id: 'user-1', email: 'both@gmail.com' });
  }
  if (url.startsWith(SUPABASE + '/rest/v1/google_drive_tokens')) {
    const u = new URL(url);
    const filter = u.searchParams.get('user_id') || '';
    const uid = filter.replace('eq.', '');
    if (method === 'GET') {
      const row = mem.get(uid);
      return jsonResponse(row ? [row] : []);
    }
    if (method === 'POST') {
      const rows = JSON.parse(String(init?.body || '[]')) as Array<Record<string, unknown>>;
      for (const r of rows) {
        const prev = mem.get(String(r.user_id)) || {};
        mem.set(String(r.user_id), { ...prev, ...r });
      }
      return new Response(null, { status: 201 });
    }
    if (method === 'DELETE') {
      mem.delete(uid);
      return new Response(null, { status: 204 });
    }
    return jsonResponse({}, 400);
  }
  if (url === 'https://oauth2.googleapis.com/token') {
    const form = new URLSearchParams(String(init?.body || ''));
    const rec: Record<string, string> = {};
    form.forEach((v, k) => (rec[k] = v));
    googleCalls.push(rec);
    if (googleMode !== 'ok') return jsonResponse({ error: googleMode, error_description: 'nope' }, 400);
    const idToken = 'x.' + btoa(JSON.stringify({ email: 'drive@gmail.com', email_verified: true }))
      .replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '') + '.y';
    return jsonResponse({
      access_token: 'AT_' + (rec.grant_type === 'authorization_code' ? 'code' : 'refresh'),
      expires_in: 3600,
      refresh_token: rec.grant_type === 'authorization_code' ? 'RT_PLAINTEXT_SECRET' : undefined,
      scope: 'https://www.googleapis.com/auth/drive',
      id_token: idToken,
    });
  }
  if (url === 'https://oauth2.googleapis.com/revoke') return new Response('', { status: 200 });
  return realFetch(input as string, init);
};

Deno.env.set('SUPABASE_URL', SUPABASE);
Deno.env.set('SUPABASE_ANON_KEY', 'ANON');
Deno.env.set('SUPABASE_SERVICE_ROLE_KEY', 'SERVICE_ROLE_FOR_TEST');
Deno.env.set('GOOGLE_CLIENT_ID', 'cid.apps.googleusercontent.com');
Deno.env.set('GOOGLE_CLIENT_SECRET', 'super-secret');
Deno.env.set('DRIVE_REDIRECT_URIS', 'https://engleshope-glitch.github.io/couple-diary/');

const AUTH = { authorization: 'Bearer USER_JWT', 'content-type': 'application/json' };

function post(body: Record<string, unknown>, headers: Record<string, string> = AUTH): Promise<Response> {
  return handle(new Request('http://localhost/google-drive-oauth', {
    method: 'POST',
    headers,
    body: JSON.stringify(body),
  }));
}

function assert(cond: unknown, msg: string) {
  if (!cond) throw new Error('assert: ' + msg);
}

Deno.test('로그인 JWT 가 없으면 401', async () => {
  const res = await post({ action: 'status' }, {});
  assert(res.status === 401, 'status ' + res.status);
});

Deno.test('처음엔 연결 안 됨', async () => {
  const res = await post({ action: 'status' });
  const body = await res.json();
  assert(res.status === 200 && body.connected === false, JSON.stringify(body));
});

Deno.test('허용되지 않은 redirect_uri 는 400', async () => {
  const res = await post({ action: 'exchange', code: 'C', redirect_uri: 'https://evil.example/x' });
  assert(res.status === 400, 'status ' + res.status);
});

Deno.test('exchange — 토큰은 암호문으로만 저장되고 응답에 refresh_token 이 없다', async () => {
  googleCalls = [];
  const res = await post({
    action: 'exchange',
    code: 'CODE1',
    redirect_uri: 'https://engleshope-glitch.github.io/couple-diary/',
    code_verifier: 'verifier-123',
  });
  const body = await res.json();
  assert(res.status === 200, 'status ' + res.status + ' ' + JSON.stringify(body));
  assert(body.access_token === 'AT_code', JSON.stringify(body));
  assert(body.email === 'drive@gmail.com', 'email ' + body.email);
  assert(body.refresh_token === undefined, 'refresh_token 이 응답에 나갔다');
  const call = googleCalls[0];
  assert(call.grant_type === 'authorization_code', 'grant ' + call.grant_type);
  assert(call.code_verifier === 'verifier-123', 'verifier');
  assert(call.client_secret === 'super-secret', 'secret');

  const row = mem.get('user-1')!;
  const stored = String(row.refresh_token);
  assert(stored.startsWith('v1.'), 'stored ' + stored.slice(0, 12));
  assert(!stored.includes('RT_PLAINTEXT_SECRET'), '평문 refresh token 저장됨');
  assert(String(row.access_token).startsWith('v1.'), 'access token 평문 저장됨');
});

Deno.test('status — 연결됨 · 이메일', async () => {
  const body = await (await post({ action: 'status' })).json();
  assert(body.connected === true, JSON.stringify(body));
  assert(body.email === 'drive@gmail.com', body.email);
  assert(body.auto_refresh === true, 'auto');
});

Deno.test('refresh — force 면 새 토큰, 아니면 캐시', async () => {
  const cached = await (await post({ action: 'refresh', force: false })).json();
  assert(cached.cached === true, JSON.stringify(cached));
  const fresh = await (await post({ action: 'refresh', force: true })).json();
  assert(fresh.access_token === 'AT_refresh', JSON.stringify(fresh));
  assert(fresh.refresh_token === undefined, 'refresh_token 노출');
});

Deno.test('invalid_grant → needs_reconnect 409, status 에 표시', async () => {
  googleMode = 'invalid_grant';
  const res = await post({ action: 'refresh', force: true });
  const body = await res.json();
  assert(res.status === 409, 'status ' + res.status);
  assert(body.error === 'needs_reconnect', JSON.stringify(body));
  const st = await (await post({ action: 'status' })).json();
  assert(st.needs_reconnect === true && st.connected === false, JSON.stringify(st));
  googleMode = 'ok';
});

Deno.test('다시 exchange 하면 살아난다', async () => {
  const res = await post({
    action: 'exchange',
    code: 'CODE2',
    redirect_uri: 'http://127.0.0.1:8765/oauth2redirect',
    code_verifier: 'verifier-456',
  });
  assert(res.status === 200, 'status ' + res.status);
  const st = await (await post({ action: 'status' })).json();
  assert(st.connected === true && st.needs_reconnect === false, JSON.stringify(st));
});

Deno.test('disconnect — 줄을 지운다', async () => {
  const body = await (await post({ action: 'disconnect' })).json();
  assert(body.ok === true && body.connected === false, JSON.stringify(body));
  assert(!mem.has('user-1'), '행이 남았다');
  const st = await (await post({ action: 'status' })).json();
  assert(st.connected === false, JSON.stringify(st));
});

Deno.test('알 수 없는 action 은 400', async () => {
  const res = await post({ action: 'nope' });
  assert(res.status === 400, 'status ' + res.status);
});

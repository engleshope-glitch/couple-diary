/**
 * 우리 둘 · 커플 다이어리 v1.1.9 — Google Drive OAuth 중계 Edge Function
 *
 *   이름: google-drive-oauth          (전용 Supabase: ltksbnrgvqwjfqdrcmjf)
 *   배포: supabase functions deploy google-drive-oauth --project-ref ltksbnrgvqwjfqdrcmjf
 *
 * 왜 서버가 필요한가
 *   · Authorization Code Flow 는 code → token 교환에 **클라이언트 보안 비밀번호(client_secret)** 가 필요하다.
 *     브라우저·APK 에 secret 을 넣으면 누구나 꺼내 쓸 수 있으므로, 교환과 갱신을 이 함수 안에서만 한다.
 *   · Refresh Token 은 여기서만 만지고 `public.google_drive_tokens` 에 **AES-GCM 암호문**으로 저장한다.
 *     앱(브라우저·WebView)에는 60분짜리 Access Token 과 연결 상태(이메일·만료 시각)만 내려 준다.
 *
 * 액션 (POST JSON)
 *   { action:"exchange",   code, redirect_uri, code_verifier? }  → code 를 토큰으로 교환하고 저장
 *   { action:"refresh",    force? }                               → 저장된 Refresh Token 으로 Access Token 발급
 *   { action:"status" }                                           → 연결 상태(이메일·만료·자동갱신 여부)
 *   { action:"disconnect" }                                       → 구글 쪽 토큰 폐기 + 저장 줄 삭제
 *
 * 인증
 *   호출자는 앱의 Supabase 로그인 세션(이메일 로그인) JWT 를 `Authorization: Bearer …` 로 보낸다.
 *   함수는 auth/v1/user 로 그 JWT 를 확인하고, **그 사용자(user_id)의 줄만** 읽고 쓴다.
 *   (두 기기가 같은 계정으로 로그인하므로 한 번 연결하면 둘 다 자동 갱신된다.)
 *
 * 필요한 Secrets
 *   GOOGLE_CLIENT_ID       · Google Cloud Console → 사용자 인증 정보 → OAuth 2.0 클라이언트 ID
 *   GOOGLE_CLIENT_SECRET   · 같은 화면의 클라이언트 보안 비밀번호
 *   DRIVE_REDIRECT_URIS    · (선택) 승인된 리디렉션 URI 목록, 쉼표로 구분.
 *                            비워 두면 기본값(웹 GitHub Pages 주소)을 쓴다. localhost 는 항상 허용.
 *   DRIVE_TOKEN_ENC_KEY    · (선택) 토큰 암호화 키. 없으면 SERVICE_ROLE_KEY 에서 유도한다.
 *   DRIVE_ALLOWED_ORIGINS  · (선택) CORS 허용 출처. 기본 "*".
 */

const GOOGLE_TOKEN = 'https://oauth2.googleapis.com/token';
const GOOGLE_REVOKE = 'https://oauth2.googleapis.com/revoke';
const TABLE = 'google_drive_tokens';
const DEFAULT_REDIRECTS = ['https://engleshope-glitch.github.io/couple-diary/'];

type Env = {
  url: string;
  anonKey: string;
  serviceKey: string;
  clientId: string;
  clientSecret: string;
  redirects: string[];
  encKey: string;
  origin: string;
};

function env(): Env {
  const url = (Deno.env.get('SUPABASE_URL') || '').replace(/\/+$/, '');
  const anonKey = Deno.env.get('SUPABASE_ANON_KEY') || Deno.env.get('SUPABASE_PUBLISHABLE_KEY') || '';
  const serviceKey = Deno.env.get('SUPABASE_SERVICE_ROLE_KEY') || Deno.env.get('SUPABASE_SECRET_KEY') || '';
  const redirects = (Deno.env.get('DRIVE_REDIRECT_URIS') || '')
    .split(',')
    .map((s) => s.trim())
    .filter(Boolean);
  return {
    url,
    anonKey,
    serviceKey,
    clientId: (Deno.env.get('GOOGLE_CLIENT_ID') || '').trim(),
    clientSecret: (Deno.env.get('GOOGLE_CLIENT_SECRET') || '').trim(),
    redirects: redirects.length ? redirects : DEFAULT_REDIRECTS,
    encKey: (Deno.env.get('DRIVE_TOKEN_ENC_KEY') || '').trim() || serviceKey,
    origin: (Deno.env.get('DRIVE_ALLOWED_ORIGINS') || '*').trim() || '*',
  };
}

function cors(e: Env): Record<string, string> {
  return {
    'Access-Control-Allow-Origin': e.origin,
    'Access-Control-Allow-Methods': 'POST, OPTIONS',
    'Access-Control-Allow-Headers': 'authorization, apikey, content-type, x-client-info, x-supabase-api-version',
    'Access-Control-Max-Age': '86400',
    'Vary': 'Origin',
  };
}

function json(body: unknown, status: number, e: Env): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: {
      ...cors(e),
      'Content-Type': 'application/json; charset=utf-8',
      'Cache-Control': 'no-store',
    },
  });
}

/* ---------------------------------------------------------------- 암호화 */

function b64url(bytes: Uint8Array): string {
  let s = '';
  for (const b of bytes) s += String.fromCharCode(b);
  return btoa(s).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
}

function unb64url(text: string): Uint8Array {
  const s = text.replace(/-/g, '+').replace(/_/g, '/');
  const pad = s.length % 4 ? '='.repeat(4 - (s.length % 4)) : '';
  const raw = atob(s + pad);
  const out = new Uint8Array(raw.length);
  for (let i = 0; i < raw.length; i++) out[i] = raw.charCodeAt(i);
  return out;
}

const keyCache = new Map<string, CryptoKey>();

async function aesKey(e: Env): Promise<CryptoKey> {
  const hit = keyCache.get(e.encKey);
  if (hit) return hit;
  const digest = await crypto.subtle.digest(
    'SHA-256',
    new TextEncoder().encode('couple-diary-drive-token-v1:' + e.encKey),
  );
  const key = await crypto.subtle.importKey('raw', digest, { name: 'AES-GCM' }, false, ['encrypt', 'decrypt']);
  keyCache.set(e.encKey, key);
  return key;
}

/** `v1.<iv>.<ciphertext>` — 서버 밖으로 나가지 않는 값. */
async function seal(plain: string | null | undefined, e: Env): Promise<string | null> {
  if (!plain) return null;
  const iv = crypto.getRandomValues(new Uint8Array(12));
  const ct = new Uint8Array(
    await crypto.subtle.encrypt(
      { name: 'AES-GCM', iv: iv as unknown as BufferSource },
      await aesKey(e),
      new TextEncoder().encode(plain) as unknown as BufferSource,
    ),
  );
  return 'v1.' + b64url(iv) + '.' + b64url(ct);
}

async function unseal(blob: string | null | undefined, e: Env): Promise<string> {
  if (!blob) return '';
  const parts = String(blob).split('.');
  if (parts.length !== 3 || parts[0] !== 'v1') return '';
  try {
    const iv = unb64url(parts[1]);
    const ct = unb64url(parts[2]);
    const plain = await crypto.subtle.decrypt(
      { name: 'AES-GCM', iv: iv as unknown as BufferSource },
      await aesKey(e),
      ct as unknown as BufferSource,
    );
    return new TextDecoder().decode(plain);
  } catch {
    return '';
  }
}

/* ------------------------------------------------------------------- 표 */

type Row = {
  user_id: string;
  refresh_token: string | null;
  access_token: string | null;
  access_expires_at: string | null;
  email: string | null;
  scope: string | null;
  needs_reconnect: boolean;
  last_error: string | null;
  connected_at: string | null;
  updated_at: string | null;
};

function rest(env0: Env, path: string, init: RequestInit = {}): Promise<Response> {
  return fetch(env0.url + '/rest/v1/' + path, {
    ...init,
    headers: {
      apikey: env0.serviceKey,
      Authorization: 'Bearer ' + env0.serviceKey,
      'Content-Type': 'application/json',
      ...(init.headers || {}),
    },
  });
}

let tableChecked = false;

async function ensureTable(e: Env): Promise<boolean> {
  if (tableChecked) return true;
  const res = await rest(e, TABLE + '?select=user_id&limit=1');
  if (res.ok) {
    tableChecked = true;
    return true;
  }
  return false;
}

async function loadRow(e: Env, userId: string): Promise<Row | null> {
  const res = await rest(e, `${TABLE}?user_id=eq.${encodeURIComponent(userId)}&select=*`);
  if (!res.ok) throw new Error('db_' + res.status);
  const rows = await res.json().catch(() => []);
  return Array.isArray(rows) && rows.length ? (rows[0] as Row) : null;
}

async function saveRow(e: Env, row: Partial<Row> & { user_id: string }): Promise<void> {
  const res = await rest(e, `${TABLE}?on_conflict=user_id`, {
    method: 'POST',
    headers: { Prefer: 'resolution=merge-duplicates,return=minimal' },
    body: JSON.stringify([row]),
  });
  if (!res.ok) throw new Error('db_' + res.status);
}

async function deleteRow(e: Env, userId: string): Promise<void> {
  await rest(e, `${TABLE}?user_id=eq.${encodeURIComponent(userId)}`, { method: 'DELETE' });
}

/* ------------------------------------------------------------------ 인증 */

type User = { id: string; email: string };

async function requireUser(req: Request, e: Env): Promise<User | null> {
  const header = req.headers.get('authorization') || '';
  if (!/^Bearer\s+/i.test(header)) return null;
  const token = header.replace(/^Bearer\s+/i, '').trim();
  if (!token || !e.url) return null;
  try {
    const res = await fetch(e.url + '/auth/v1/user', {
      headers: { apikey: e.anonKey, Authorization: 'Bearer ' + token },
    });
    if (!res.ok) return null;
    const body = await res.json().catch(() => null);
    if (!body || !body.id) return null;
    return { id: String(body.id), email: String(body.email || '') };
  } catch {
    return null;
  }
}

/* --------------------------------------------------------------- 구글 HTTP */

type GoogleToken = {
  access_token?: string;
  expires_in?: number | string;
  refresh_token?: string;
  scope?: string;
  token_type?: string;
  id_token?: string;
  error?: string;
  error_description?: string;
};

async function googleToken(form: URLSearchParams): Promise<{ ok: boolean; status: number; data: GoogleToken }> {
  const res = await fetch(GOOGLE_TOKEN, {
    method: 'POST',
    headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
    body: form.toString(),
  });
  const data = (await res.json().catch(() => ({}))) as GoogleToken;
  return { ok: res.ok, status: res.status, data };
}

/** id_token(JWT) 의 payload 에서 email 만 읽는다. 서명 검증은 필요 없다 — 구글 서버와 직접 주고받은 응답이다. */
function emailOf(idToken: string | undefined): { email: string; verified: boolean } {
  if (!idToken) return { email: '', verified: false };
  const parts = String(idToken).split('.');
  if (parts.length !== 3) return { email: '', verified: false };
  try {
    const payload = JSON.parse(new TextDecoder().decode(unb64url(parts[1])));
    return { email: String(payload.email || ''), verified: payload.email_verified === true };
  } catch {
    return { email: '', verified: false };
  }
}

function allowedRedirect(uri: string, e: Env): boolean {
  let u: URL;
  try {
    u = new URL(uri);
  } catch {
    return false;
  }
  // 앱(Android)의 로컬 서버·개발용 localhost 는 포트가 매번 달라도 허용한다.
  if (u.protocol === 'http:' && (u.hostname === 'localhost' || u.hostname === '127.0.0.1' || u.hostname === '[::1]')) {
    return true;
  }
  for (const ok of e.redirects) {
    try {
      const v = new URL(ok);
      if (v.protocol === u.protocol && v.origin === u.origin && v.pathname === u.pathname) return true;
    } catch {
      // 잘못 적힌 값은 건너뛴다
    }
  }
  return false;
}

function expiresAtOf(data: GoogleToken): string {
  const secs = Number(data.expires_in) > 0 ? Number(data.expires_in) : 3600;
  return new Date(Date.now() + secs * 1000).toISOString();
}

function answer(e: Env, data: GoogleToken, extra: Record<string, unknown> = {}) {
  return {
    ok: true,
    access_token: String(data.access_token || ''),
    expires_in: Number(data.expires_in) > 0 ? Number(data.expires_in) : 3600,
    expires_at: expiresAtOf(data),
    scope: String(data.scope || ''),
    ...extra,
  };
}

/* ------------------------------------------------------------------ 처리 */

export async function handle(req: Request): Promise<Response> {
  const e = env();

  if (req.method === 'OPTIONS') return new Response(null, { status: 204, headers: cors(e) });
  if (req.method === 'GET') {
    return json({ ok: true, service: 'google-drive-oauth', version: '1.1.9' }, 200, e);
  }
  if (req.method !== 'POST') return json({ ok: false, error: 'method_not_allowed' }, 405, e);

  if (!e.clientId || !e.clientSecret) {
    return json(
      {
        ok: false,
        error: 'not_configured',
        message: 'GOOGLE_CLIENT_ID · GOOGLE_CLIENT_SECRET Secrets 가 아직 없습니다. Drive-자동갱신-설정.md 를 따라 등록해 주세요.',
      },
      503,
      e,
    );
  }

  const user = await requireUser(req, e);
  if (!user) {
    return json(
      { ok: false, error: 'unauthorized', message: '둘의 동기화(이메일 로그인) 세션이 필요합니다. 앱에서 먼저 로그인해 주세요.' },
      401,
      e,
    );
  }

  let body: Record<string, unknown> = {};
  try {
    const parsed = await req.json();
    if (parsed && typeof parsed === 'object') body = parsed as Record<string, unknown>;
  } catch {
    body = {};
  }
  const action = String(body.action || 'status');

  if (!(await ensureTable(e))) {
    return json(
      {
        ok: false,
        error: 'not_configured',
        message: 'public.google_drive_tokens 표가 없습니다. drive-tokens.sql 을 SQL Editor 에서 실행해 주세요.',
      },
      503,
      e,
    );
  }

  try {
    /* ---------------------------------------------------------- status */
    if (action === 'status') {
      const row = await loadRow(e, user.id);
      if (!row) return json({ ok: true, connected: false, email: '', auto_refresh: true }, 200, e);
      return json(
        {
          ok: true,
          connected: !!row.refresh_token && !row.needs_reconnect,
          needs_reconnect: !!row.needs_reconnect,
          email: String(row.email || ''),
          scope: String(row.scope || ''),
          expires_at: row.access_expires_at || null,
          connected_at: row.connected_at || null,
          updated_at: row.updated_at || null,
          auto_refresh: true,
        },
        200,
        e,
      );
    }

    /* -------------------------------------------------------- exchange */
    if (action === 'exchange') {
      const code = String(body.code || '').trim();
      const redirect = String(body.redirect_uri || '').trim();
      const verifier = String(body.code_verifier || '').trim();
      if (!code) return json({ ok: false, error: 'missing_code' }, 400, e);
      if (!redirect || !allowedRedirect(redirect, e)) {
        return json(
          {
            ok: false,
            error: 'bad_redirect',
            message: '이 리디렉션 주소는 허용되지 않았습니다: ' + (redirect || '(없음)'),
          },
          400,
          e,
        );
      }

      const form = new URLSearchParams({
        grant_type: 'authorization_code',
        code,
        redirect_uri: redirect,
        client_id: e.clientId,
        client_secret: e.clientSecret,
      });
      if (verifier) form.set('code_verifier', verifier);
      const out = await googleToken(form);
      if (!out.ok || !out.data.access_token) {
        return json(
          {
            ok: false,
            error: out.data.error || 'exchange_failed',
            message: out.data.error_description || 'code 를 토큰으로 바꾸지 못했습니다.',
          },
          400,
          e,
        );
      }

      const prev = await loadRow(e, user.id).catch(() => null);
      const info = emailOf(out.data.id_token);
      const refresh = out.data.refresh_token || (await unseal(prev?.refresh_token, e));
      await saveRow(e, {
        user_id: user.id,
        refresh_token: (await seal(refresh, e)) || prev?.refresh_token || null,
        access_token: await seal(out.data.access_token, e),
        access_expires_at: expiresAtOf(out.data),
        email: info.email || user.email || prev?.email || '',
        scope: out.data.scope || prev?.scope || '',
        needs_reconnect: false,
        last_error: null,
      });

      return json(answer(e, out.data, { email: info.email || user.email || '', auto_refresh: !!refresh }), 200, e);
    }

    /* --------------------------------------------------------- refresh */
    if (action === 'refresh') {
      const force = body.force === true;
      const row = await loadRow(e, user.id);
      if (!row || !row.refresh_token) {
        return json(
          { ok: false, error: 'not_connected', message: '한 번도 연결하지 않았습니다. Google 연결을 먼저 해 주세요.' },
          404,
          e,
        );
      }
      if (row.needs_reconnect) {
        return json(
          { ok: false, error: 'needs_reconnect', message: '다시 Google 연결이 필요합니다.' },
          409,
          e,
        );
      }

      // 아직 쓸 수 있는 Access Token 이 있으면 한 번은 그대로 내려 준다(호출·쿼터 아끼기).
      if (!force) {
        const left = row.access_expires_at ? Date.parse(row.access_expires_at) - Date.now() : -1;
        const cached = await unseal(row.access_token, e);
        if (cached && left > 120000) {
          return json(
            {
              ok: true,
              access_token: cached,
              expires_in: Math.floor(left / 1000),
              expires_at: row.access_expires_at,
              scope: row.scope || '',
              email: row.email || '',
              cached: true,
              auto_refresh: true,
            },
            200,
            e,
          );
        }
      }

      const refreshToken = await unseal(row.refresh_token, e);
      if (!refreshToken) {
        return json(
          { ok: false, error: 'needs_reconnect', message: '저장된 토큰을 열지 못했습니다. 다시 연결해 주세요.' },
          409,
          e,
        );
      }

      const form = new URLSearchParams({
        grant_type: 'refresh_token',
        refresh_token: refreshToken,
        client_id: e.clientId,
        client_secret: e.clientSecret,
      });
      const out = await googleToken(form);
      if (!out.ok || !out.data.access_token) {
        const errCode = String(out.data.error || 'refresh_failed');
        // invalid_grant = 사용자가 액세스를 취소했거나 6개월 이상 쓰지 않아 구글이 폐기한 경우
        const dead = errCode === 'invalid_grant' || errCode === 'invalid_client' || out.status === 400;
        if (dead) {
          await saveRow(e, {
            user_id: user.id,
            needs_reconnect: true,
            last_error: (errCode + ' ' + (out.data.error_description || '')).trim().slice(0, 300),
            access_token: null,
            access_expires_at: null,
          }).catch(() => {});
          return json(
            {
              ok: false,
              error: 'needs_reconnect',
              message: 'Google 연결이 만료되었습니다. 사진 화면에서 ‘Google 다시 연결’을 눌러 주세요.',
            },
            409,
            e,
          );
        }
        return json(
          {
            ok: false,
            error: errCode,
            message: out.data.error_description || 'Access Token 을 새로 받지 못했습니다.',
          },
          502,
          e,
        );
      }

      const info = emailOf(out.data.id_token);
      await saveRow(e, {
        user_id: user.id,
        access_token: await seal(out.data.access_token, e),
        access_expires_at: expiresAtOf(out.data),
        scope: out.data.scope || row.scope || '',
        email: info.email || row.email || user.email || '',
        // 구글이 새 Refresh Token 을 주면(드물다) 그것으로 바꾼다.
        ...(out.data.refresh_token ? { refresh_token: await seal(out.data.refresh_token, e) } : {}),
        last_error: null,
      });

      return json(answer(e, out.data, { email: info.email || row.email || '', auto_refresh: true }), 200, e);
    }

    /* ------------------------------------------------------ disconnect */
    if (action === 'disconnect') {
      const row = await loadRow(e, user.id);
      if (row) {
        const refreshToken = await unseal(row.refresh_token, e);
        const accessToken = await unseal(row.access_token, e);
        const victim = refreshToken || accessToken;
        if (victim) {
          try {
            await fetch(GOOGLE_REVOKE, {
              method: 'POST',
              headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
              body: new URLSearchParams({ token: victim }).toString(),
            });
          } catch {
            // 폐기에 실패해도 저장 줄은 지운다(앱은 더 이상 그 토큰을 쓰지 않는다)
          }
        }
        await deleteRow(e, user.id);
      }
      return json({ ok: true, connected: false }, 200, e);
    }

    return json({ ok: false, error: 'unknown_action', message: '알 수 없는 action 입니다: ' + action }, 400, e);
  } catch (err) {
    const message = err instanceof Error ? err.message : String(err);
    const db = message.startsWith('db_');
    return json(
      {
        ok: false,
        error: db ? 'db_error' : 'server_error',
        message: db
          ? '저장소(google_drive_tokens)에 접근하지 못했습니다. drive-tokens.sql 실행 여부를 확인해 주세요. (' + message + ')'
          : '서버 오류: ' + message,
      },
      db ? 503 : 500,
      e,
    );
  }
}

/* Supabase Edge Runtime 은 이 파일을 실행하고 아래 Deno.serve 로 요청을 받는다. */
Deno.serve(handle);

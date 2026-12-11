// ============================================================================
//  우리 둘 · 상대방 업데이트 푸시 — Supabase Edge Function `send-fcm-push`
//
//  웹앱(v1.1.8)이 저장을 마친 뒤 비동기로 부릅니다.
//  요청 body(JSON):
//    {
//      app_id: "couple-diary",
//      device_id: "dev-xxxx",          // 저장한 기기 — 이 기기에는 보내지 않는다
//      device_name: "SM-S938N",
//      actor: "자기",                   // 사람 이름(있으면)
//      tab: "일정",
//      summary: "일정 '겨울 여행' 추가",  // change_summary 로 와도 된다
//      at: "2026-12-11T01:23:45.000Z"
//    }
//
//  하는 일
//    1) Authorization 의 사용자 토큰을 확인한다(로그인한 그 계정만).
//    2) public.fcm_tokens 에서 **같은 계정·같은 app_id 의 enabled=true 토큰 중
//       발신 device_id 를 뺀** 것들을 고른다.
//    3) Firebase Cloud Messaging HTTP v1 API 로 푸시를 보낸다.
//       - 서비스 계정 JSON 은 Secret `FCM_SERVICE_ACCOUNT` 에 넣는다(문자열 그대로).
//       - 등록 해제된 토큰(UNREGISTERED/404)은 그 줄을 enabled=false 로 내린다.
//
//  배포: `supabase functions deploy send-fcm-push`
//  비밀: `supabase secrets set FCM_SERVICE_ACCOUNT="$(cat service-account.json)"`
//  자세한 순서는 `deliverables/couple-diary/푸시(FCM)-설정.md`
// ============================================================================

import { createClient } from "https://esm.sh/@supabase/supabase-js@2.45.4";

const CORS = {
  "Access-Control-Allow-Origin": "*",
  "Access-Control-Allow-Methods": "POST, OPTIONS",
  "Access-Control-Allow-Headers": "authorization, x-client-info, apikey, content-type",
  "Access-Control-Max-Age": "86400",
};

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { ...CORS, "Content-Type": "application/json; charset=utf-8" },
  });
}

/* ------------------------------------------------------------ 서비스 계정 */
type ServiceAccount = {
  project_id: string;
  client_email: string;
  private_key: string;
  token_uri?: string;
};

function serviceAccount(): ServiceAccount | null {
  const raw = Deno.env.get("FCM_SERVICE_ACCOUNT") ?? "";
  if (!raw.trim()) return null;
  try {
    const parsed = JSON.parse(raw);
    if (!parsed.project_id || !parsed.client_email || !parsed.private_key) return null;
    // 대시보드에 붙여넣을 때 \n 이 문자 그대로 남는 경우를 고친다.
    parsed.private_key = String(parsed.private_key).replace(/\\n/g, "\n");
    return parsed as ServiceAccount;
  } catch {
    return null;
  }
}

function pemToArrayBuffer(pem: string): ArrayBuffer {
  const body = pem
    .replace(/-----BEGIN [^-]+-----/g, "")
    .replace(/-----END [^-]+-----/g, "")
    .replace(/\s+/g, "");
  const bin = atob(body);
  const bytes = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i += 1) bytes[i] = bin.charCodeAt(i);
  return bytes.buffer;
}

function b64url(input: string | Uint8Array): string {
  let text: string;
  if (typeof input === "string") {
    text = btoa(input);
  } else {
    let s = "";
    for (let i = 0; i < input.length; i += 1) s += String.fromCharCode(input[i]);
    text = btoa(s);
  }
  return text.replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}

let cachedToken: { token: string; exp: number } | null = null;

/** 서비스 계정으로 OAuth2 액세스 토큰을 받는다(1시간 캐시). */
async function accessToken(sa: ServiceAccount): Promise<string> {
  const now = Math.floor(Date.now() / 1000);
  if (cachedToken && cachedToken.exp - 60 > now) return cachedToken.token;

  const header = { alg: "RS256", typ: "JWT" };
  const claims = {
    iss: sa.client_email,
    scope: "https://www.googleapis.com/auth/firebase.messaging",
    aud: sa.token_uri || "https://oauth2.googleapis.com/token",
    iat: now,
    exp: now + 3600,
  };
  const unsigned = `${b64url(JSON.stringify(header))}.${b64url(JSON.stringify(claims))}`;
  const key = await crypto.subtle.importKey(
    "pkcs8",
    pemToArrayBuffer(sa.private_key),
    { name: "RSASSA-PKCS1-v1_5", hash: "SHA-256" },
    false,
    ["sign"],
  );
  const signature = new Uint8Array(
    await crypto.subtle.sign("RSASSA-PKCS1-v1_5", key, new TextEncoder().encode(unsigned)),
  );
  const assertion = `${unsigned}.${b64url(signature)}`;

  const res = await fetch(sa.token_uri || "https://oauth2.googleapis.com/token", {
    method: "POST",
    headers: { "Content-Type": "application/x-www-form-urlencoded" },
    body: new URLSearchParams({
      grant_type: "urn:ietf:params:oauth:grant-type:jwt-bearer",
      assertion,
    }),
  });
  const body = await res.json().catch(() => ({}));
  if (!res.ok || !body.access_token) {
    throw new Error(`FCM 인증 실패 (${res.status}) ${JSON.stringify(body).slice(0, 200)}`);
  }
  cachedToken = { token: String(body.access_token), exp: now + Number(body.expires_in || 3600) };
  return cachedToken.token;
}

/* ------------------------------------------------------------------ 푸시 */
type TokenRow = {
  device_id: string;
  device_name: string | null;
  fcm_token: string;
};

type SendResult = { device_id: string; ok: boolean; unregistered: boolean; status: number; error?: string };

async function sendOne(
  projectId: string,
  bearer: string,
  token: TokenRow,
  title: string,
  body: string,
  data: Record<string, string>,
): Promise<SendResult> {
  const res = await fetch(`https://fcm.googleapis.com/v1/projects/${projectId}/messages:send`, {
    method: "POST",
    headers: {
      Authorization: `Bearer ${bearer}`,
      "Content-Type": "application/json",
    },
    body: JSON.stringify({
      message: {
        token: token.fcm_token,
        notification: { title, body },
        data,
        android: {
          priority: "HIGH",
          notification: {
            channel_id: "couple_updates",
            icon: "ic_notify_update",
            tag: "couple_update",
            default_vibrate_timings: true,
          },
        },
      },
    }),
  });
  const text = await res.text();
  let code = "";
  try {
    const parsed = JSON.parse(text);
    code = String(parsed?.error?.details?.[0]?.errorCode || parsed?.error?.status || "");
  } catch { /* 본문이 JSON 이 아닐 수 있다 */ }
  const unregistered = res.status === 404 || code === "UNREGISTERED" || code === "NOT_FOUND";
  return {
    device_id: token.device_id,
    ok: res.ok,
    unregistered,
    status: res.status,
    error: res.ok ? undefined : `${res.status} ${code || text.slice(0, 120)}`,
  };
}

Deno.serve(async (req: Request) => {
  if (req.method === "OPTIONS") return new Response("ok", { headers: CORS });
  if (req.method !== "POST") return json({ ok: false, error: "POST 만 받아요" }, 405);

  const supabaseUrl = Deno.env.get("SUPABASE_URL") ?? "";
  const serviceKey = Deno.env.get("SUPABASE_SERVICE_ROLE_KEY") ?? "";
  if (!supabaseUrl || !serviceKey) return json({ ok: false, error: "서버 설정이 없어요" }, 500);

  const sa = serviceAccount();
  if (!sa) {
    return json({ ok: false, skipped: true, error: "FCM_SERVICE_ACCOUNT Secret 이 없어요" }, 503);
  }

  /* ---- 1) 사용자 확인 ---- */
  const auth = req.headers.get("Authorization") ?? "";
  if (!auth.toLowerCase().startsWith("bearer ")) return json({ ok: false, error: "로그인이 필요해요" }, 401);
  const admin = createClient(supabaseUrl, serviceKey, { auth: { persistSession: false } });
  const { data: userData, error: userError } = await admin.auth.getUser(auth.slice(7).trim());
  const user = userData?.user;
  if (userError || !user) return json({ ok: false, error: "로그인을 확인하지 못했어요" }, 401);

  /* ---- 2) 요청 해석 ---- */
  let body: Record<string, unknown> = {};
  try {
    body = await req.json();
  } catch {
    return json({ ok: false, error: "JSON 본문이 필요해요" }, 400);
  }
  const appId = String(body.app_id || "couple-diary");
  const senderDevice = String(body.device_id || "").trim();
  const senderName = String(body.device_name || "").trim();
  const actor = String(body.actor || "").trim();
  const tab = String(body.tab || "").trim();
  const summary = String(body.summary || body.change_summary || "").trim();
  const at = String(body.at || new Date().toISOString());

  /* ---- 3) 받을 기기 고르기(발신 기기 제외 · enabled 만) ---- */
  const { data: rows, error: tokenError } = await admin
    .from("fcm_tokens")
    .select("device_id, device_name, fcm_token")
    .eq("app_id", appId)
    .eq("user_id", user.id)
    .eq("enabled", true)
    .neq("device_id", senderDevice || "___none___");

  if (tokenError) return json({ ok: false, error: `토큰을 읽지 못했어요: ${tokenError.message}` }, 500);
  const targets = (rows ?? []) as TokenRow[];
  if (targets.length === 0) return json({ ok: true, sent: 0, failed: 0, skipped: true });

  /* ---- 4) 문구 ---- */
  const from = senderName || "상대 기기";
  const title = actor ? `💑 ${actor} · 새 업데이트` : "💑 새 업데이트";
  const text = summary ? `${from}에서 ${summary}` : `${from}에서 기록을 바꿨어요`;
  const data: Record<string, string> = {
    type: "couple_update",
    device_id: senderDevice,
    device_name: senderName,
    actor,
    tab,
    summary,
    at,
    title,
    body: text,
  };

  /* ---- 5) 보내기(5개씩) ---- */
  let bearer = "";
  try {
    bearer = await accessToken(sa);
  } catch (e) {
    return json({ ok: false, error: String((e as Error)?.message || e) }, 500);
  }
  const results: SendResult[] = [];
  for (let i = 0; i < targets.length; i += 5) {
    const chunk = targets.slice(i, i + 5);
    results.push(...(await Promise.all(chunk.map((t) => sendOne(sa.project_id, bearer, t, title, text, data)))));
  }

  /* ---- 6) 죽은 토큰은 enabled=false ---- */
  const dead = results.filter((r) => r.unregistered).map((r) => r.device_id);
  if (dead.length) {
    await admin.from("fcm_tokens").update({ enabled: false }).eq("app_id", appId).in("device_id", dead);
  }

  const sent = results.filter((r) => r.ok).length;
  return json({
    ok: true,
    sent,
    failed: results.length - sent,
    devices: results.map((r) => ({ device_id: r.device_id, ok: r.ok, status: r.status, error: r.error })),
  });
});

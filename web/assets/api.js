// Thin client for the Deskvia account API (same origin). Web sessions: short ltoken + 7-day stoken, kept in sessionStorage.
const CLIENT_VERSION = "1.4.0.0";
const SESSION_KEY = "deskvia.session";
const DEVICE_KEY = "deskvia.webDeviceId";

export const CODES = Object.freeze({
  OK: 0, CAPTCHA_REQUIRED: 100, CHALLENGE_PENDING: 101, TWO_FA_REQUIRED: 102,
  INVALID_EMAIL: 1004, INVALID_PASSWORD: 1005, INVALID_OTP_FORMAT: 1006, INVALID_USERNAME: 1007, PASSWORD_MATCHES_ACCOUNT: 1015, AGREEMENTS_REQUIRED: 1016,
  FORBIDDEN: 2001, INVALID_CREDENTIALS: 2002, EMAIL_ALREADY_REGISTERED: 2003, ACCOUNT_LOCKED: 2005, ACCOUNT_AUTH_REQUIRED: 2010,
  CHALLENGE_EXPIRED: 3001, CHALLENGE_NOT_FOUND: 3002, CAPTCHA_FAILED: 3004, CAPTCHA_UPSTREAM_ERROR: 3005, INVITE_INVALID: 3008,
  TWO_FA_INVALID: 3019, TWO_FA_EXPIRED: 3020, RATE_LIMITED: 4001, CAPTCHA_NOT_CONFIGURED: 5003
});

export class ApiError extends Error {
  constructor(status, code, data) {
    super(`API error ${status}/${code}`);
    this.status = status;
    this.code = code;
    this.data = data;
  }
}

function baseHeaders(extra = {}) {
  return { "X-Client-Version": CLIENT_VERSION, "X-Osmium-Client-Scope": "web", ...extra };
}

async function send(path, { method = "GET", body, headers = {}, signal } = {}) {
  let response;
  try {
    response = await fetch(path, {
      method,
      headers: baseHeaders(body ? { "Content-Type": "application/json", ...headers } : headers),
      body: body ? JSON.stringify(body) : undefined,
      credentials: "omit",
      cache: "no-store",
      signal
    });
  } catch (err) {
    if (err?.name === "AbortError") throw err;
    throw new ApiError(0, -1);
  }
  let json = null;
  try { json = await response.json(); } catch { /* empty or non-JSON body */ }
  return { status: response.status, code: typeof json?.code === "number" ? json.code : -1, data: json?.data ?? null };
}

export function webDeviceId() {
  let id = localStorage.getItem(DEVICE_KEY);
  if (!/^\d{9}$/.test(id || "")) {
    const n = crypto.getRandomValues(new Uint32Array(1))[0] % 900000000 + 100000000;
    id = String(n);
    localStorage.setItem(DEVICE_KEY, id);
  }
  return id;
}

let legalCache;
export async function legalManifest() {
  if (!legalCache) {
    const res = await send("/api/legal");
    if (res.code !== CODES.OK || !res.data) throw new ApiError(res.status, res.code);
    legalCache = res.data;
  }
  return legalCache;
}

async function consentHeaders() {
  const legal = await legalManifest();
  return { "X-Osmium-Terms": legal.terms, "X-Osmium-Privacy": legal.privacy };
}

// Resolves a 202 CAPTCHA_REQUIRED by showing the captcha and long-polling until the server stores the outcome.
async function settleChallenge(res, showCaptcha) {
  if (res.code !== CODES.CAPTCHA_REQUIRED || !res.data?.challenge_id) return res;
  const challenge = res.data;
  const abort = new AbortController();
  const closeCaptcha = showCaptcha(`/captcha/${encodeURIComponent(challenge.challenge_id)}?mode=web`, () => abort.abort());
  try {
    const deadline = Date.now() + (challenge.expires_in || 300) * 1000;
    while (Date.now() < deadline) {
      const polled = await send(`/api/auth/challenge/status?challenge_id=${encodeURIComponent(challenge.challenge_id)}&wait=1`, {
        headers: { "X-Challenge-Secret": challenge.challenge_secret },
        signal: abort.signal
      });
      if (polled.code !== CODES.CHALLENGE_PENDING) return polled;
    }
    return { status: 410, code: CODES.CHALLENGE_EXPIRED, data: null };
  } finally {
    closeCaptcha();
  }
}

function storeSession(data) {
  const session = {
    ltoken: data.ltoken,
    ltokenExpiresAt: Date.now() + (Number(data.ltoken_expires_in || data.expires_in || 900) - 30) * 1000,
    stoken: data.stoken
  };
  sessionStorage.setItem(SESSION_KEY, JSON.stringify(session));
  return session;
}

export function readSession() {
  try { return JSON.parse(sessionStorage.getItem(SESSION_KEY) || "null"); } catch { return null; }
}

export function clearSession() {
  sessionStorage.removeItem(SESSION_KEY);
}

function finishLogin(res) {
  if (res.code === CODES.OK && res.data?.ltoken) {
    storeSession(res.data);
    return { done: true };
  }
  if (res.code === CODES.TWO_FA_REQUIRED && res.data?.two_fa_token) return { done: false, twoFaToken: res.data.two_fa_token };
  throw new ApiError(res.status, res.code, res.data);
}

export async function login(email, password, showCaptcha) {
  const res = await send("/api/auth/login", {
    method: "POST",
    headers: await consentHeaders(),
    body: { email, password, device_id: webDeviceId(), device_name: "Deskvia Web", os_version: "Web" }
  });
  return finishLogin(await settleChallenge(res, showCaptcha));
}

export async function verifyTwoFa(twoFaToken, code, showCaptcha) {
  const res = await send("/api/auth/login/2fa/verify", {
    method: "POST",
    headers: await consentHeaders(),
    body: { two_fa_token: twoFaToken, code }
  });
  return finishLogin(await settleChallenge(res, showCaptcha));
}

async function freshLtoken() {
  const session = readSession();
  if (!session?.stoken) throw new ApiError(401, CODES.ACCOUNT_AUTH_REQUIRED);
  if (session.ltoken && Date.now() < session.ltokenExpiresAt) return session.ltoken;
  const res = await send("/api/auth/ltoken", { method: "POST", headers: { "X-SToken": session.stoken } });
  if (res.code !== CODES.OK || !res.data?.ltoken) {
    clearSession();
    throw new ApiError(res.status || 401, CODES.ACCOUNT_AUTH_REQUIRED);
  }
  return storeSession({ ...res.data, stoken: res.data.stoken || session.stoken }).ltoken;
}

export async function accountGet(path) {
  const res = await send(path, { headers: { "X-LToken": await freshLtoken() } });
  if (res.code === CODES.OK) return res.data;
  if (res.status === 401 || res.code === CODES.ACCOUNT_AUTH_REQUIRED) clearSession();
  throw new ApiError(res.status, res.code, res.data);
}

export async function createAccount(email, username, password) {
  const res = await send("/api/account/create", {
    method: "POST", body: { email, username, password },
    headers: { "X-LToken": await freshLtoken() }
  });
  if (res.code !== CODES.OK || !res.data?.created) throw new ApiError(res.status, res.code);
}

export async function invites(body) {
  const res = await send("/api/account/invites", {
    method: body ? "POST" : "GET", body, headers: { "X-LToken": await freshLtoken() }
  });
  if (res.code !== CODES.OK) throw new ApiError(res.status, res.code);
  return res.data;
}

export async function register(email, username, password, invite) {
  const res = await send("/api/auth/register/invite", {
    method: "POST", headers: await consentHeaders(), body: { email, username, password, invite }
  });
  if (res.code !== CODES.OK || !res.data?.created) throw new ApiError(res.status, res.code);
}

export async function logout() {
  const session = readSession();
  clearSession();
  if (!session?.ltoken) return;
  await send("/api/auth/logout", { method: "POST", headers: { "X-LToken": session.ltoken } }).catch(() => {});
}

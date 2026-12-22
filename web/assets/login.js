import { initLanguageToggle, t } from "./i18n.js?v=inv1";
import { login, register, verifyTwoFa, readSession, ApiError, CODES } from "./api.js?v=inv1";

initLanguageToggle();
if (readSession()?.stoken) location.replace("/account");

const form = document.getElementById("login-form");
const email = document.getElementById("email");
const password = document.getElementById("password");
const agree = document.getElementById("agree");
const submit = document.getElementById("login-submit");
const error = document.getElementById("login-error");
const twofaCard = document.getElementById("twofa-card");
const twofaForm = document.getElementById("twofa-form");
const codeInput = document.getElementById("code");
const twofaSubmit = document.getElementById("twofa-submit");
const twofaError = document.getElementById("twofa-error");
const dialog = document.getElementById("captcha-dialog");
const frame = document.getElementById("captcha-frame");
let cancelCaptcha = null;
let twoFaToken = "";

document.getElementById("captcha-cancel").addEventListener("click", () => cancelCaptcha?.());
dialog.addEventListener("cancel", event => { event.preventDefault(); cancelCaptcha?.(); });

function showCaptcha(url, onCancel) {
  cancelCaptcha = onCancel;
  frame.src = url;
  dialog.showModal();
  return () => {
    cancelCaptcha = null;
    frame.src = "about:blank";
    if (dialog.open) dialog.close();
  };
}

function messageFor(err) {
  if (err?.name === "AbortError") return "";
  if (!(err instanceof ApiError)) return t("err.network");
  switch (err.code) {
    case -1: return err.status === 0 ? t("err.network") : t("err.generic", { code: err.status });
    case CODES.INVALID_CREDENTIALS: case CODES.FORBIDDEN: return t("err.credentials");
    case CODES.INVALID_EMAIL: return t("err.email");
    case CODES.INVALID_PASSWORD: return t("err.credentials");
    case CODES.ACCOUNT_LOCKED: return t("err.locked");
    case CODES.RATE_LIMITED: return t("err.rate");
    case CODES.CAPTCHA_FAILED: return t("err.captcha");
    case CODES.CAPTCHA_UPSTREAM_ERROR: case CODES.CAPTCHA_NOT_CONFIGURED: return t("err.captcha.unavailable");
    case CODES.CHALLENGE_EXPIRED: case CODES.CHALLENGE_NOT_FOUND: case CODES.TWO_FA_EXPIRED: return t("err.expired");
    case CODES.TWO_FA_INVALID: case CODES.INVALID_OTP_FORMAT: return t("err.2fa");
    case CODES.AGREEMENTS_REQUIRED: return t("err.agreements");
    default: return t("err.generic", { code: err.code });
  }
}

function busy(button, on, label) {
  button.disabled = on;
  button.textContent = t(on ? "login.submitting" : label);
}

form.addEventListener("submit", async event => {
  event.preventDefault();
  error.textContent = "";
  const address = email.value.trim();
  if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(address)) { error.textContent = t("err.email"); email.focus(); return; }
  if (!password.value) { error.textContent = t("err.password"); password.focus(); return; }
  if (!agree.checked) { error.textContent = t("err.agree"); agree.focus(); return; }
  busy(submit, true, "login.submit");
  try {
    const result = await login(address, password.value, showCaptcha);
    if (result.done) return location.replace("/account");
    twoFaToken = result.twoFaToken;
    form.closest(".card").hidden = true;
    twofaCard.hidden = false;
    codeInput.focus();
  } catch (err) {
    error.textContent = messageFor(err);
  } finally {
    busy(submit, false, "login.submit");
  }
});

// An invite link is /login#invite=CODE. The part after # never reaches the server or its logs.
const registerForm = document.getElementById("register-form");
const registerError = document.getElementById("register-error");
const registerSubmit = document.getElementById("register-submit");
const field = id => document.getElementById(id);

function route() {
  const invited = location.hash.startsWith("#invite");
  twofaCard.hidden = true;
  form.closest(".card").hidden = invited;
  registerForm.closest(".card").hidden = !invited;
  const code = location.hash.slice("#invite=".length);
  if (invited && code) field("invite").value = code;
}
window.addEventListener("hashchange", route);
route();

function registerMessage(err) {
  switch (err?.code) {
    case CODES.INVITE_INVALID: return t("register.err.invite");
    case CODES.EMAIL_ALREADY_REGISTERED: return t("admin.duplicate");
    case CODES.INVALID_USERNAME: return t("register.err.name");
    case CODES.INVALID_PASSWORD: return t("register.err.password");
    case CODES.PASSWORD_MATCHES_ACCOUNT: return t("register.err.same");
    default: return messageFor(err);
  }
}

registerForm.addEventListener("submit", async event => {
  event.preventDefault();
  if (registerSubmit.disabled) return;
  const fail = (key, id) => { registerError.textContent = t(key); field(id).focus(); };
  registerError.textContent = "";
  const invite = field("invite").value.toUpperCase().replace(/[^A-Z0-9]/g, "");
  const address = field("reg-email").value.trim();
  const name = field("reg-name").value.trim();
  const secret = field("reg-password").value;
  if (!invite) return fail("register.err.invite", "invite");
  if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(address)) return fail("err.email", "reg-email");
  if (!name) return fail("register.err.name", "reg-name");
  if (secret.length < 12) return fail("register.err.password", "reg-password");
  if (secret !== field("reg-repeat").value) return fail("admin.mismatch", "reg-repeat");
  if (!field("reg-agree").checked) return fail("err.agree", "reg-agree");
  registerSubmit.disabled = true;
  try {
    await register(address, name, secret, invite);
  } catch (err) {
    registerError.textContent = registerMessage(err);
    registerSubmit.disabled = false;
    return;
  }
  // The account exists now. If the automatic sign-in fails, leave them on the sign-in form with everything filled in.
  registerForm.reset();
  registerSubmit.disabled = false;
  location.hash = "";
  email.value = address;
  password.value = secret;
  agree.checked = true;
  form.requestSubmit();
});

twofaForm.addEventListener("submit", async event => {
  event.preventDefault();
  twofaError.textContent = "";
  const code = codeInput.value.replace(/\s+/g, "");
  if (!/^\d{6}$/.test(code)) { twofaError.textContent = t("err.2fa"); return; }
  busy(twofaSubmit, true, "login.2fa.submit");
  try {
    const result = await verifyTwoFa(twoFaToken, code, showCaptcha);
    if (result.done) location.replace("/account");
  } catch (err) {
    twofaError.textContent = messageFor(err);
  } finally {
    busy(twofaSubmit, false, "login.2fa.submit");
  }
});

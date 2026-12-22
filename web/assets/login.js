import { initLanguageToggle, t } from "./i18n.js?v=blue1";
import { login, verifyTwoFa, readSession, ApiError, CODES } from "./api.js?v=blue1";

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

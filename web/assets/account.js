import { initLanguageToggle, t } from "./i18n.js?v=inv1";
import { accountGet, logout, readSession, ApiError, createAccount, clearSession, invites } from "./api.js?v=inv1";

initLanguageToggle();
if (!readSession()?.stoken) location.replace("/login");

const list = document.getElementById("devices");
const count = document.getElementById("devices-count");
let devices = [];

function groupedId(id) {
  return String(id).replace(/(\d{3})(?=\d)/g, "$1 ");
}

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

function renderDevices() {
  list.replaceChildren();
  count.textContent = t("account.devices.count", { n: devices.length });
  if (!devices.length) {
    list.append(el("p", "empty", t("account.empty")));
    return;
  }
  for (const d of devices) {
    const row = el("div", "device");
    const lamp = el("span", d.is_online ? "lamp on" : "lamp");
    lamp.setAttribute("aria-label", t(d.is_online ? "account.online" : "account.offline"));
    lamp.setAttribute("role", "img");
    const meta = [d.os_version, t(d.is_online ? "account.online" : "account.offline")];
    if (d.last_ip) meta.push(`${t("account.lastip")} ${d.last_ip}`);
    row.append(lamp, el("span", "name", d.device_name || groupedId(d.device_id)), el("span", "id", groupedId(d.device_id)),
      el("span", "meta", meta.filter(Boolean).join(" · ")));
    list.append(row);
  }
}

async function load() {
  try {
    const [status, devs] = await Promise.all([accountGet("/api/account/status"), accountGet("/api/account/devices")]);
    document.getElementById("account-name").textContent = status.username || t("account.title");
    document.getElementById("account-email").textContent = status.email || "";
    document.getElementById("provision").hidden = status.can_create_accounts !== true;
    if (status.can_create_accounts === true) loadInvites();
    devices = (devs.devices || []).filter(d => d.os_version !== "Web");
    renderDevices();
  } catch (err) {
    if (err instanceof ApiError && (err.status === 401 || err.status === 403)) return location.replace("/login");
    list.replaceChildren(el("p", "empty", t("err.network")));
  }
}

document.getElementById("logout").addEventListener("click", async () => {
  await logout();
  location.replace("/");
});
document.addEventListener("deskvia:lang", renderDevices);

const invitePanel = document.getElementById("invites");
const inviteList = document.getElementById("invite-list");
const inviteResult = document.getElementById("invite-result");
let inviteRows = [];

function inviteButton(key, action) {
  const button = el("button", "link", t(key));
  button.type = "button";
  button.addEventListener("click", action);
  return button;
}

function renderInvites() {
  inviteList.replaceChildren(...inviteRows.map(row => {
    const usable = !row.used_at && row.expires_at > Date.now();
    const line = el("div", usable ? "invite" : "invite spent");
    const date = new Date(row.used_at || row.expires_at).toLocaleDateString(document.documentElement.lang);
    const state = row.used_at ? "invite.used" : usable ? "invite.until" : "invite.expired";
    line.append(el("code", "", row.code.replace(/(.{4})(?=.)/g, "$1-")), el("span", "meta", t(state, { date })));
    if (usable) line.append(
      inviteButton("invite.copy", async () => {
        const text = t("invite.text", { link: `${location.origin}/login#invite=${row.code}` });
        try {
          await navigator.clipboard.writeText(text);
          inviteResult.textContent = t("invite.copied");
        } catch {
          inviteResult.textContent = text;
        }
      }),
      inviteButton("invite.revoke", () => changeInvites({ revoke: row.code }, "invite.revoked")));
    return line;
  }));
}

async function loadInvites() {
  try {
    inviteRows = (await invites()).invites;
    invitePanel.hidden = false;
    renderInvites();
  } catch { /* An older server has no invites; keep the panel hidden. */ }
}

async function changeInvites(body, done) {
  const button = document.getElementById("invite-create");
  if (button.disabled) return;
  button.disabled = true;
  try {
    inviteRows = (await invites(body)).invites;
    renderInvites();
    inviteResult.textContent = t(done);
  } catch (err) {
    if (err.status === 401) return location.replace("/login");
    inviteResult.textContent = t(err.status === 429 ? "invite.limit" : err.status === 0 ? "err.network" : "invite.error");
  } finally {
    button.disabled = false;
  }
}
document.getElementById("invite-create").addEventListener("click", () => changeInvites({}, "invite.created"));
document.addEventListener("deskvia:lang", () => { inviteResult.textContent = ""; renderInvites(); });

const form = document.getElementById("create-account");
const result = document.getElementById("create-result");
function message(key) {
  result.dataset.key = key;
  result.textContent = key ? t(key) : "";
}
document.addEventListener("deskvia:lang", () => message(result.dataset.key || ""));
form.addEventListener("input", () => message(""));
form.addEventListener("submit", async event => {
  event.preventDefault();
  const button = form.querySelector("button");
  if (button.disabled) return;
  const password = form.querySelector("#new-password").value;
  if (password !== form.querySelector("#new-repeat").value) return message("admin.mismatch");
  button.disabled = true;
  message("admin.busy");
  try {
    await createAccount(form.querySelector("#new-email").value.trim(),
      form.querySelector("#new-name").value.trim(), password);
    form.reset();
    message("admin.done");
  } catch (err) {
    if (err.status === 401 || err.code === 2010) {
      clearSession();
      return location.replace("/login");
    }
    const key = { 400: "admin.invalid", 403: "admin.denied", 423: "admin.denied",
      409: "admin.duplicate", 429: "admin.limit", 0: "err.network" }[err.status];
    message(key || "admin.error");
  } finally {
    button.disabled = false;
  }
});
load();

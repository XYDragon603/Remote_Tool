import { initLanguageToggle, t } from "./i18n.js?v=admin1";
import { accountGet, logout, readSession, ApiError, createAccount, clearSession } from "./api.js?v=admin1";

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

import { initLanguageToggle, t } from "./i18n.js";
import { accountGet, logout, readSession, ApiError } from "./api.js";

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

load();

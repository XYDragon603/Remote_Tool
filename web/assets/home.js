import { initLanguageToggle, applyStrings, t } from "./i18n.js?v=ext1";
import { readSession } from "./api.js?v=ext1";

initLanguageToggle();

const accountLink = document.getElementById("nav-account");
if (readSession()?.stoken) {
  accountLink.href = "/account";
  accountLink.dataset.i18n = "nav.account";
  applyStrings(accountLink.parentElement);
}

// WeChat's built-in browser often breaks or renames downloads, so point people to a normal one.
if (/MicroMessenger/i.test(navigator.userAgent)) {
  document.getElementById("in-wechat").hidden = false;
  const button = document.getElementById("wechat-copy");
  button.addEventListener("click", async () => {
    const copied = await copyText(location.origin + "/#download");
    button.dataset.i18n = copied ? "wechat.copied" : "wechat.manual";
    button.textContent = t(button.dataset.i18n, { host: location.host });
  });
  document.addEventListener("deskvia:lang", () => {
    button.textContent = t(button.dataset.i18n, { host: location.host });
  });
}

async function copyText(text) {
  try {
    await navigator.clipboard.writeText(text);
    return true;
  } catch {
    // Older WeChat versions have no clipboard API.
    const box = document.createElement("textarea");
    box.value = text;
    box.readOnly = true;
    box.className = "visually-hidden";
    document.body.append(box);
    box.select();
    box.setSelectionRange(0, text.length);
    const copied = document.execCommand("copy");
    box.remove();
    return copied;
  }
}

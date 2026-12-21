import { initLanguageToggle, applyStrings, t } from "./i18n.js";
import { readSession } from "./api.js";

initLanguageToggle();

const accountLink = document.getElementById("nav-account");
if (readSession()?.stoken) {
  accountLink.href = "/account";
  accountLink.dataset.i18n = "nav.account";
  applyStrings(accountLink.parentElement);
}

// Signature moment: the consent prompt is accepted once, then the session lamp lights and a timer runs.
const ticket = document.getElementById("ticket");
const title = document.getElementById("prompt-title");
const timer = document.getElementById("ticket-timer");
const reduced = matchMedia("(prefers-reduced-motion: reduce)").matches;

function goLive() {
  ticket.dataset.state = "live";
  title.dataset.i18n = "ticket.live";
  title.textContent = t("ticket.live");
  const started = Date.now() - (reduced ? 12000 : 0);
  const tick = () => {
    const s = Math.floor((Date.now() - started) / 1000);
    timer.textContent = `${String(Math.floor(s / 60)).padStart(2, "0")}:${String(s % 60).padStart(2, "0")}`;
  };
  tick();
  if (!reduced) setInterval(tick, 1000);
}

if (reduced) goLive();
else setTimeout(goLive, 2600);

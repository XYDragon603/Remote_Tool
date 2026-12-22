import { initLanguageToggle, applyStrings } from "./i18n.js?v=blue1";
import { readSession } from "./api.js?v=blue1";

initLanguageToggle();

const accountLink = document.getElementById("nav-account");
if (readSession()?.stoken) {
  accountLink.href = "/account";
  accountLink.dataset.i18n = "nav.account";
  applyStrings(accountLink.parentElement);
}

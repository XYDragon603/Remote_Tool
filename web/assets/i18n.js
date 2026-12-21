// Deskvia site strings. Elements carry data-i18n="key"; text is replaced on load and on language switch.
const STRINGS = {
  zh: {
    "nav.how": "怎么用",
    "nav.download": "下载",
    "nav.login": "登录",
    "nav.account": "账号",
    "lang.switch": "English",

    "hero.eyebrow": "Windows 远程协助 · 内测中",
    "hero.title": "帮朋友看电脑，不用先教他注册账号。",
    "hero.lede": "朋友打开 Deskvia，把设备 ID 和临时密码告诉你。他点“允许”后会话才开始，随时可以结束。你自己的电脑也能加进账号，人在外地照样连回家。",
    "hero.download": "下载 Windows 版",
    "hero.login": "受邀用户登录",
    "ticket.label": "本机设备 ID",
    "ticket.password": "临时密码",
    "ticket.password.note": "每次会话后更换",
    "ticket.request": "林晓 请求协助这台电脑",
    "ticket.live": "林晓 正在协助这台电脑",
    "ticket.deny": "拒绝",
    "ticket.allow": "允许本次",
    "ticket.timer": "会话进行中",
    "ticket.end": "结束",
    "ticket.caption": "示意图：被协助的一方会看到这样的确认提示。",

    "how.title": "协助一次，三步",
    "how.intro": "被协助的一方不需要账号，也不需要改任何设置。",
    "how.1.title": "朋友打开 Deskvia",
    "how.1.body": "免安装版双击就能运行，界面上显示本机的设备 ID 和临时密码。",
    "how.2.title": "把设备 ID 和密码告诉你",
    "how.2.body": "微信、电话都行。临时密码只对这一次会话有效。",
    "how.3.title": "他点允许，你开始操作",
    "how.3.body": "会话期间屏幕边缘一直有提示。任何一方都可以随时结束。",

    "uses.title": "两种用法",
    "uses.friend.tag": "不需要账号",
    "uses.friend.title": "协助朋友和家人",
    "uses.friend.body": "适合帮长辈装软件、帮朋友排查问题。",
    "uses.friend.1": "每次协助都要对方当场确认",
    "uses.friend.2": "结束后旧密码失效，不能再连",
    "uses.friend.3": "默认不开放文件传输和无人值守",
    "uses.own.tag": "登录账号",
    "uses.own.title": "连回自己的电脑",
    "uses.own.body": "把家里、公司的电脑登录到同一个账号，在设备列表里直接连接。",
    "uses.own.1": "每台设备单独授权，可以随时移除",
    "uses.own.2": "网络中断后自动恢复会话",
    "uses.own.3": "主动断开后不会自动重连",

    "facts.title": "画面不经过我们的服务器",
    "facts.intro": "Deskvia 的服务器只帮两台电脑找到对方。",
    "facts.1.title": "优先直连",
    "facts.1.body": "两台电脑能直接连通时，画面、键盘和文件只在它们之间传输。",
    "facts.2.title": "中继尚未开放",
    "facts.2.body": "无法直连的网络暂时连不上。中继服务正在测试，开放前会在这里说明。",
    "facts.3.title": "加密传输",
    "facts.3.body": "客户端和服务器之间的通信全部经过 TLS 加密。",

    "download.title": "Windows 客户端",
    "download.intro": "安装后桌面会出现 Deskvia 图标。接受别人帮助不需要账号；发起协助需要受邀账号。",
    "download.setup": "下载安装版",
    "download.portable": "免安装版 ZIP",
    "download.note": "测试版暂未签名。如果 Windows 提示“已保护你的电脑”，点“更多信息”，再点“仍要运行”。",
    "download.status.label": "状态",
    "download.status": "测试版 1.4.0",
    "download.system.label": "系统",
    "download.system": "Windows 10 / 11，64 位",
    "download.lang.label": "语言",
    "download.lang": "简体中文、English",
    "download.format.label": "大小",
    "download.format": "约 100 MB，无需管理员权限",

    "footer.terms": "用户协议",
    "footer.privacy": "隐私政策",
    "footer.crossborder": "跨境传输告知",
    "footer.recipients": "第三方服务清单",

    "login.title": "登录 Deskvia",
    "login.sub": "用你的 Deskvia 账号登录，管理已登录的设备。",
    "login.email": "邮箱",
    "login.password": "密码",
    "login.agree.before": "我已阅读并同意",
    "login.agree.and": "和",
    "login.submit": "登录",
    "login.submitting": "正在登录…",
    "login.notice": "Deskvia 内测中，暂不开放注册。需要账号请联系邀请你的人。",
    "login.2fa.title": "两步验证",
    "login.2fa.sub": "打开验证器应用，输入 6 位验证码。",
    "login.2fa.code": "验证码",
    "login.2fa.submit": "验证",
    "captcha.title": "确认你不是自动程序",
    "captcha.body": "完成下面的验证后会自动继续登录。",
    "captcha.cancel": "取消",

    "account.title": "我的账号",
    "account.logout": "退出登录",
    "account.devices": "我的设备",
    "account.devices.count": "{n} 台",
    "account.loading": "正在加载…",
    "account.empty": "还没有设备。在 Windows 客户端登录这个账号后，电脑会出现在这里。",
    "account.online": "在线",
    "account.offline": "离线",
    "account.lastip": "最近 IP",

    "err.credentials": "邮箱或密码不正确。",
    "err.email": "请输入有效的邮箱地址。",
    "err.password": "请输入密码。",
    "err.agree": "请先阅读并勾选同意用户协议和隐私政策。",
    "err.locked": "这个账号已被锁定，请联系运营方。",
    "err.rate": "尝试次数太多，请稍后再试。",
    "err.captcha": "人机验证没有通过，请重新登录。",
    "err.captcha.unavailable": "人机验证服务暂时不可用，请稍后再试。",
    "err.expired": "验证已超时，请重新登录。",
    "err.2fa": "验证码不正确。",
    "err.agreements": "协议已更新，请刷新页面后重新登录。",
    "err.network": "连接服务器失败，请检查网络后重试。",
    "err.session": "登录已过期，请重新登录。",
    "err.generic": "登录失败（错误 {code}），请稍后再试。"
  },
  en: {
    "nav.how": "How it works",
    "nav.download": "Download",
    "nav.login": "Sign in",
    "nav.account": "Account",
    "lang.switch": "中文",

    "hero.eyebrow": "Remote help for Windows · Private beta",
    "hero.title": "Help a friend with their PC. No sign-up on their side.",
    "hero.lede": "Your friend opens Deskvia and reads you their device ID and one-time password. The session starts only after they click Allow, and either of you can end it at any time. Add your own PCs to your account and reach them from anywhere.",
    "hero.download": "Download for Windows",
    "hero.login": "Sign in (invited users)",
    "ticket.label": "This device's ID",
    "ticket.password": "One-time password",
    "ticket.password.note": "Changes after every session",
    "ticket.request": "Lin wants to help with this PC",
    "ticket.live": "Lin is helping with this PC",
    "ticket.deny": "Decline",
    "ticket.allow": "Allow once",
    "ticket.timer": "Session in progress",
    "ticket.end": "End",
    "ticket.caption": "Illustration: this is the prompt the person being helped sees.",

    "how.title": "One session, three steps",
    "how.intro": "The person you help doesn't need an account or any settings changes.",
    "how.1.title": "Your friend opens Deskvia",
    "how.1.body": "The portable version runs with a double-click and shows the device ID and a one-time password.",
    "how.2.title": "They read you the ID and password",
    "how.2.body": "Over chat or a call. The password only works for this one session.",
    "how.3.title": "They click Allow, you take over",
    "how.3.body": "A notice stays on their screen during the session. Either side can end it at any time.",

    "uses.title": "Two ways to use it",
    "uses.friend.tag": "No account needed",
    "uses.friend.title": "Helping friends and family",
    "uses.friend.body": "For installing software for your parents or troubleshooting a friend's PC.",
    "uses.friend.1": "They confirm every session on the spot",
    "uses.friend.2": "The old password stops working when the session ends",
    "uses.friend.3": "File transfer and unattended access are off by default",
    "uses.own.tag": "With your account",
    "uses.own.title": "Reaching your own PCs",
    "uses.own.body": "Sign in to the same account at home and at work, then connect from your device list.",
    "uses.own.1": "Each device is authorized separately and can be removed at any time",
    "uses.own.2": "Sessions recover after a network drop",
    "uses.own.3": "A session you end yourself stays ended",

    "facts.title": "Your screen doesn't pass through our servers",
    "facts.intro": "Deskvia's server only helps the two PCs find each other.",
    "facts.1.title": "Direct first",
    "facts.1.body": "When the two PCs can reach each other, screen, keyboard and files travel only between them.",
    "facts.2.title": "Relay not yet available",
    "facts.2.body": "Networks that block direct connections can't connect yet. Relay is in testing and will be announced here.",
    "facts.3.title": "Encrypted",
    "facts.3.body": "All traffic between the app and the server is encrypted with TLS.",

    "download.title": "Windows app",
    "download.intro": "Setup adds a Deskvia icon to your desktop. Getting help needs no account; offering help needs an invited account.",
    "download.setup": "Download installer",
    "download.portable": "Portable ZIP",
    "download.note": "This beta isn't signed yet. If Windows says it protected your PC, choose More info, then Run anyway.",
    "download.status.label": "Status",
    "download.status": "Beta 1.4.0",
    "download.system.label": "System",
    "download.system": "Windows 10 / 11, 64-bit",
    "download.lang.label": "Languages",
    "download.lang": "English, Simplified Chinese",
    "download.format.label": "Size",
    "download.format": "About 100 MB, no admin rights needed",

    "footer.terms": "Terms of service (Chinese)",
    "footer.privacy": "Privacy policy (Chinese)",
    "footer.crossborder": "Cross-border notice (Chinese)",
    "footer.recipients": "Third-party services (Chinese)",

    "login.title": "Sign in to Deskvia",
    "login.sub": "Use your Deskvia account to manage your signed-in devices.",
    "login.email": "Email",
    "login.password": "Password",
    "login.agree.before": "I have read and agree to the",
    "login.agree.and": "and the",
    "login.submit": "Sign in",
    "login.submitting": "Signing in…",
    "login.notice": "Deskvia is in private beta and sign-up is closed. Ask the person who invited you for an account.",
    "login.2fa.title": "Two-step verification",
    "login.2fa.sub": "Open your authenticator app and enter the 6-digit code.",
    "login.2fa.code": "Code",
    "login.2fa.submit": "Verify",
    "captcha.title": "Confirm you're not a bot",
    "captcha.body": "Sign-in continues automatically once this check is done.",
    "captcha.cancel": "Cancel",

    "account.title": "Your account",
    "account.logout": "Sign out",
    "account.devices": "Your devices",
    "account.devices.count": "{n} total",
    "account.loading": "Loading…",
    "account.empty": "No devices yet. Sign in to this account in the Windows app and your PC will show up here.",
    "account.online": "Online",
    "account.offline": "Offline",
    "account.lastip": "Last IP",

    "err.credentials": "That email or password is incorrect.",
    "err.email": "Enter a valid email address.",
    "err.password": "Enter your password.",
    "err.agree": "Tick the box to agree to the terms and privacy policy first.",
    "err.locked": "This account is locked. Contact the operator.",
    "err.rate": "Too many attempts. Try again later.",
    "err.captcha": "The bot check failed. Sign in again.",
    "err.captcha.unavailable": "The bot check is unavailable right now. Try again later.",
    "err.expired": "The check timed out. Sign in again.",
    "err.2fa": "That code is incorrect.",
    "err.agreements": "The terms were updated. Reload the page and sign in again.",
    "err.network": "Couldn't reach the server. Check your connection and try again.",
    "err.session": "Your session expired. Sign in again.",
    "err.generic": "Sign-in failed (error {code}). Try again later."
  }
};

const LANG_KEY = "deskvia.lang";

export function currentLang() {
  const saved = localStorage.getItem(LANG_KEY);
  if (saved === "zh" || saved === "en") return saved;
  return (navigator.language || "").toLowerCase().startsWith("zh") ? "zh" : "en";
}

export function t(key, vars = {}) {
  const table = STRINGS[currentLang()];
  const text = table[key] ?? STRINGS.zh[key] ?? key;
  return text.replace(/\{(\w+)\}/g, (_, name) => String(vars[name] ?? ""));
}

export function applyStrings(root = document) {
  const lang = currentLang();
  document.documentElement.lang = lang === "zh" ? "zh-CN" : "en";
  for (const el of root.querySelectorAll("[data-i18n]")) el.textContent = t(el.dataset.i18n);
  for (const el of root.querySelectorAll("[data-i18n-title]")) document.title = t(el.dataset.i18nTitle);
}

export function initLanguageToggle() {
  applyStrings();
  for (const button of document.querySelectorAll(".lang-toggle")) {
    button.addEventListener("click", () => {
      localStorage.setItem(LANG_KEY, currentLang() === "zh" ? "en" : "zh");
      applyStrings();
      document.dispatchEvent(new CustomEvent("deskvia:lang"));
    });
  }
}

// by Nuria: the dashboard. Plain JavaScript, no build step.
const $ = (sel, el = document) => el.querySelector(sel);
const $$ = (sel, el = document) => [...el.querySelectorAll(sel)];
const app = $("#app");

// ---------------------------------------------------------------- helpers
const dl = (url) => url + (url.includes("?") ? "&" : "?") + "download=1";
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

// Thin loading bar at the top of the window while an action (anything but a plain read) is running.
const loader = { n: 0, t: null };
function loading(on) {
  let bar = $("#loadbar");
  if (!bar) { document.body.insertAdjacentHTML("beforeend", '<div id="loadbar"><span></span></div>'); bar = $("#loadbar"); }
  loader.n = Math.max(0, loader.n + (on ? 1 : -1));
  clearTimeout(loader.t);
  if (loader.n) { loader.t = setTimeout(() => bar.className = "on", 120); }
  else if (bar.className === "on") { bar.className = "done"; loader.t = setTimeout(() => (bar.className = ""), 450); }
  else bar.className = "";
}

async function api(path, opts = {}) {
  const action = opts.method && opts.method !== "GET";
  if (action) loading(true);
  try { return await request(path, opts); } finally { if (action) loading(false); }
}

async function request(path, opts) {
  const o = { headers: {}, credentials: "same-origin", ...opts };
  if (o.body && !(o.body instanceof FormData)) { o.headers["Content-Type"] = "application/json"; o.body = JSON.stringify(o.body); }
  const r = await fetch(path, o);
  if (r.status === 401 && !path.startsWith("/api/login")) { state.authed = false; renderAuth(false); throw new Error("Please log in"); }
  const data = r.headers.get("content-type")?.includes("json") ? await r.json() : {};
  if (!r.ok) throw new Error(typeof data.detail === "string" ? data.detail : `Error ${r.status}`);
  return data;
}

function toast(msg, err = false) {
  const t = document.createElement("div");
  t.className = "toast" + (err ? " err" : "");
  t.innerHTML = `<span class="toast-ic">${icon(err ? "x" : "check")}</span><span class="toast-msg"></span><i class="toast-line"></i>`;
  t.querySelector(".toast-msg").textContent = msg;
  const box = $("#toasts");
  box.appendChild(t);
  while (box.children.length > 4) box.firstElementChild.remove();
  let left = err ? 6000 : 4200, t0 = Date.now(), timer;
  const out = () => { t.classList.add("out"); setTimeout(() => t.remove(), 300); };
  const run = () => { t0 = Date.now(); timer = setTimeout(out, left); };
  t.querySelector(".toast-line").style.animationDuration = left + "ms";
  t.addEventListener("pointerenter", () => { clearTimeout(timer); left -= Date.now() - t0; t.querySelector(".toast-line").style.animationPlayState = "paused"; });
  t.addEventListener("pointerleave", () => { t.querySelector(".toast-line").style.animationPlayState = "running"; run(); });
  t.addEventListener("click", out);
  run();
}

const ago = (iso) => {
  if (!iso) return "";
  const s = (Date.now() - new Date(iso).getTime()) / 1000;
  if (s < 60) return "just now";
  if (s < 3600) return `${Math.floor(s / 60)} min ago`;
  if (s < 86400) return `${Math.floor(s / 3600)} h ago`;
  return `${Math.floor(s / 86400)} d ago`;
};
const mmss = (sec) => (sec ? `${Math.floor(sec / 60)}:${String(Math.floor(sec % 60)).padStart(2, "0")}` : "");

const I = {
  quiz: '<circle cx="12" cy="12" r="9.5"/><path d="M9.3 9.2a2.8 2.8 0 0 1 5.4 1c0 1.9-2.7 2.4-2.7 4"/><path d="M12 17.4h.01"/>',
  book: '<path d="M12 6.5C10 5 7 4.5 3.5 5v13.5C7 18 10 18.5 12 20c2-1.5 5-2 8.5-1.5V5C17 4.5 14 5 12 6.5z"/><path d="M12 6.5V20"/>',
  wand: '<path d="m4 20 11-11"/><path d="m13 7 4 4"/><path d="M18 3v3M16.5 4.5h3M20 9v2M19 10h2M10 2v2M9 3h2"/>',
  home: '<path d="M3 10.5 12 3l9 7.5V20a1 1 0 0 1-1 1h-5v-6H9v6H4a1 1 0 0 1-1-1z"/>',
  idea: '<path d="M9 18h6M10 22h4M12 2a7 7 0 0 0-4 12.7c.6.5 1 1.3 1 2.1V17h6v-.2c0-.8.4-1.6 1-2.1A7 7 0 0 0 12 2z"/>',
  review: '<rect x="3" y="4" width="18" height="14" rx="2"/><path d="m10 8.5 5 2.5-5 2.5z"/><path d="M8 21h8"/>',
  channels: '<path d="m12 2 9 5-9 5-9-5z"/><path d="m3 12 9 5 9-5"/><path d="m3 17 9 5 9-5"/>',
  settings: '<circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1z"/>',
  plus: '<path d="M12 5v14M5 12h14"/>',
  mic: '<rect x="9" y="2" width="6" height="12" rx="3"/><path d="M5 10a7 7 0 0 0 14 0M12 17v5"/>',
  stop: '<rect x="6" y="6" width="12" height="12" rx="2"/>',
  upload: '<path d="M12 16V4M7 9l5-5 5 5M4 20h16"/>',
  trash: '<path d="M3 6h18M8 6V4h8v2M6 6l1 14h10l1-14"/>',
  refresh: '<path d="M21 12a9 9 0 1 1-2.6-6.4L21 8M21 3v5h-5"/>',
  logout: '<path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4M16 17l5-5-5-5M21 12H9"/>',
  spark: '<path d="M12 3v4M12 17v4M3 12h4M17 12h4M5.6 5.6l2.8 2.8M15.6 15.6l2.8 2.8M5.6 18.4l2.8-2.8M15.6 8.4l2.8-2.8"/>',
  arrow: '<path d="M5 12h14M13 6l6 6-6 6"/>',
  back: '<path d="M19 12H5M11 18l-6-6 6-6"/>',
  check: '<path d="M20 6 9 17l-5-5"/>',
  x: '<path d="M18 6 6 18M6 6l12 12"/>',
  bot: '<rect x="4" y="8" width="16" height="12" rx="3"/><path d="M12 4v4M9 13h.01M15 13h.01"/>',
  info: '<circle cx="12" cy="12" r="9"/><path d="M12 11v5M12 8h.01"/>',
  film: '<rect x="3" y="3" width="18" height="18" rx="2"/><path d="M7 3v18M17 3v18M3 7.5h4M3 12h18M3 16.5h4M17 7.5h4M17 16.5h4"/>',
  download: '<path d="M12 4v12M7 11l5 5 5-5M4 20h16"/>',
  play: '<path d="M8 5v14l11-7z"/>',
  send: '<path d="M22 2 11 13M22 2l-7 20-4-9-9-4z"/>',
  link: '<path d="M10 13a5 5 0 0 0 7.5.5l3-3a5 5 0 0 0-7-7l-1.7 1.7M14 11a5 5 0 0 0-7.5-.5l-3 3a5 5 0 0 0 7 7l1.7-1.7"/>',
  clock: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
  copy: '<rect x="9" y="9" width="12" height="12" rx="2"/><path d="M5 15V5a2 2 0 0 1 2-2h10"/>',
  yt: '<rect x="2.5" y="5" width="19" height="14" rx="4"/><path d="m10 9 5 3-5 3z"/>',
  chart: '<path d="M3 3v18h18"/><path d="m7 15 4-4 3 3 6-7"/>',
  sun: '<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/>',
  moon: '<path d="M20.5 14.2A8.5 8.5 0 0 1 9.8 3.5a8.5 8.5 0 1 0 10.7 10.7z"/>',
  search: '<circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/>',
  ig: '<rect x="3" y="3" width="18" height="18" rx="5"/><circle cx="12" cy="12" r="4"/><path d="M17.5 6.5h.01"/>',
};
const icon = (n, extra = "") => `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" ${extra}>${I[n] || ""}</svg>`;

const STATUS = {
  queued: ["In queue", "chip-muted", false], created: ["Starting", "chip-gold", true], writing: ["Writing script", "chip-gold", true],
  voice: ["Recording voice", "chip-gold", true], footage: ["Finding footage", "chip-gold", true], editing: ["Editing", "chip-gold", true],
  thumbnail: ["Thumbnail", "chip-gold", true], shorts: ["Making Shorts", "chip-gold", true], ready: ["Ready", "chip-ok", false],
  failed: ["Failed", "chip-bad", false], needs_voice: ["Needs your voice", "chip-solid", false],
};
const LOOKS = [["footage", "Stock footage + graphics"], ["motion", "Premium motion graphics"], ["whiteboard", "Whiteboard drawing"]];
const CHANNEL_LOOKS = [["auto", "Auto: the look that suits each topic"], ...LOOKS];
const ALL_LOOKS = [...CHANNEL_LOOKS, ["quiz", "Whiteboard quiz"], ["storybook", "Storybook"]];
const MARK = `<span class="brand-mark" aria-hidden="true"><svg viewBox="0 0 64 64"><rect class="bm-tile" x="0.75" y="0.75" width="62.5" height="62.5" rx="15"/><path class="bm-n" pathLength="1" d="M18 44.5V19.5L38 44.5V19.5"/><circle class="bm-halo" cx="45.1" cy="40.6" r="3.6"/><circle class="bm-dot" cx="45.1" cy="40.6" r="3.6"/></svg></span>`;
const BRAND = `${MARK}<span class="brand-name"><i>by</i><b>Nuria</b></span>`;
const lookName = (v) => (ALL_LOOKS.find((x) => x[0] === v) || LOOKS[0])[1];
const realLook = (p) => (p.look === "auto" ? p.auto_look || "auto" : p.look || "footage");  // what an Auto video turned out as
const lookLabel = (p) => (p.look === "auto" && p.auto_look ? `Auto: ${lookName(p.auto_look)}` : lookName(p.look));
// Channel languages. Hindi and Urdu are written the way people really talk (with everyday English words);
// captions are in Roman letters and the voice reads its own script (see tubepilot/languages.py).
const LANGS = () => state.languages || [["en", "English"], ["hi", "Hindi (everyday Hinglish)"], ["ur", "Urdu (everyday Urdu with English)"]];
const LANG_HINT = {
  en: "natural spoken English",
  hi: "Hindi as people really speak it, with everyday English words. Captions in Roman letters (Hinglish)",
  ur: "Urdu as people really speak it, with everyday English words. Captions in Roman Urdu",
};
const normLang = (v) => {
  v = String(v || "en").trim().toLowerCase();
  const alias = { english: "en", hindi: "hi", hinglish: "hi", urdu: "ur" }[v];
  return alias || (["en", "hi", "ur"].includes(v.slice(0, 2)) ? v.slice(0, 2) : "en");
};
const voiceLang = (v) => ({ hi: "hi", ur: "ur" })[String(v || "").split("-")[0].toLowerCase()] || "en";
const KIND_ICON = { general: "wand", quiz: "quiz", stories: "book" };
const KINDS = [["general", "Normal channel", "Any topic. Each video in the look that suits it: stock footage, motion graphics or whiteboard."],
  ["quiz", "Quiz channel", "Math and geography quizzes on the whiteboard: countdown, the answer turns green, viewers score themselves."],
  ["stories", "Kids stories", "Picture-book stories for children: a new painting for every scene, read by one storyteller, with read-along words."]];
const BUSY = new Set(["queued", "created", "writing", "voice", "footage", "editing", "thumbnail", "shorts"]);
const STEPS = [["writing", "Script", "spark"], ["voice", "Voice", "mic"], ["footage", "Footage", "film"], ["editing", "Editing", "play"], ["thumbnail", "Thumbnail", "review"], ["shorts", "Shorts", "film"]];
const stepIndex = (status) => STEPS.findIndex(([k]) => k === status);
const stepPct = (status) => { const i = stepIndex(status); return i < 0 ? 3 : Math.round(((i + 0.5) / STEPS.length) * 100); };
function progressCard(p) {
  return `<div class="card pad fade-up proc" id="prog">
    <div class="row" style="justify-content:space-between;align-items:baseline"><div><span class="kicker" id="prog-k"></span><div class="proc-title" id="prog-t"></div></div>
      <div class="proc-pct" id="prog-pct"></div></div>
    <div class="proc-bar"><span id="prog-bar"></span></div>
    <div class="steps">${STEPS.map(([k, l, ic]) => `<div class="step" data-step="${k}"><span class="step-dot">${icon(ic)}<span class="step-ok">${icon("check")}</span></span><span class="step-l">${l}</span></div>`).join("")}</div>
    <div class="small muted" id="prog-d" style="margin-top:12px"></div></div>`;
}
function updateProgress(p) {
  const card = $("#prog");
  if (!card) return;
  const i = stepIndex(p.status), pct = stepPct(p.status);
  $("#prog-k", card).textContent = p.status === "queued" ? "Waiting" : i < 0 ? "Starting" : `Step ${i + 1} of ${STEPS.length}`;
  const title = (STATUS[p.status] || [p.status])[0];
  if ($("#prog-t", card).textContent !== title) { const t = $("#prog-t", card); t.textContent = title; t.classList.remove("swap"); void t.offsetWidth; t.classList.add("swap"); }
  $("#prog-pct", card).textContent = p.status === "queued" ? "" : pct + "%";
  $("#prog-bar", card).style.width = pct + "%";
  $("#prog-d", card).textContent = p.detail || "";
  $$(".step", card).forEach((el, k) => { el.classList.toggle("done", i > k); el.classList.toggle("now", i === k); });
}
function statusChip(p, light = false) {
  if (p.status === "ready" && p.review === "approved") return `<span class="chip chip-ok">${icon("check", 'width="12" height="12"')}Approved</span>`;
  if (p.status === "ready" && p.review === "rejected") return `<span class="chip chip-muted">Rejected</span>`;
  const [label, cls, live] = STATUS[p.status] || [p.status, "chip-muted", false];
  return `<span class="chip ${light && cls === "chip-muted" ? "chip-light" : cls}">${live ? '<span class="dot pulse"></span>' : ""}${esc(label)}</span>`;
}

// ---------------------------------------------------------------- motion
// Elements with .fade-up animate in only while their container has .anim, one after another.
// Containers get .anim when a page or tab opens, never on the 4-second refreshes, so nothing flickers.
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const reduced = matchMedia("(prefers-reduced-motion: reduce)").matches;
// a <form> with a field named "style" hides form.style, so read it from the prototype
const STYLE_GET = Object.getOwnPropertyDescriptor(HTMLElement.prototype, "style").get;
const styleOf = (el) => STYLE_GET.call(el);
function enter(el) {
  if (!el) return () => {};
  let n = 0;
  const tag = (root) => [...(root.matches?.(".fade-up") ? [root] : []), ...(root.querySelectorAll?.(".fade-up") || [])]
    .forEach((x) => styleOf(x).setProperty("--i", Math.min(n++, 9)));
  clearTimeout(el._animT); el._animObs?.disconnect();
  el.classList.remove("anim"); void el.offsetWidth; el.classList.add("anim");
  tag(el);
  el._animObs = new MutationObserver((ms) => ms.forEach((m) => m.addedNodes.forEach((x) => x.nodeType === 1 && tag(x))));
  el._animObs.observe(el, { childList: true, subtree: true });
  const done = () => { clearTimeout(el._animT); el._animT = setTimeout(() => { el.classList.remove("anim"); el._animObs?.disconnect(); }, 1000); };
  done();  // safety: stops even if the caller never calls done()
  return done;
}
function countUp(el, to, ms = 700) {
  if (reduced || !Number.isFinite(to)) { el.textContent = to; return; }
  const from = +el.dataset.n || 0, t0 = performance.now();
  el.dataset.n = to;
  if (from === to) { el.textContent = to; return; }
  const step = (t) => { const k = Math.min(1, (t - t0) / ms), e = 1 - (1 - k) ** 3; el.textContent = Math.round(from + (to - from) * e); if (k < 1) requestAnimationFrame(step); };
  requestAnimationFrame(step);
}
// Key fields are plain text boxes shown as dots, so browsers don't treat them as a login form
// and autofill the Nuria password into them.
const NOFILL = 'autocomplete="off" autocapitalize="off" spellcheck="false" data-lpignore="true" data-1p-ignore data-form-type="other"';
const spin = '<span class="spinner" aria-hidden="true"></span>';
function busyBtn(b, text) { b._html = b.innerHTML; b.disabled = true; b.classList.add("busy"); b.innerHTML = spin + text; }
function idleBtn(b) { b.disabled = false; b.classList.remove("busy"); if (b._html != null) b.innerHTML = b._html; }

// ---------------------------------------------------------------- state + router
const state = { view: 0, authed: false, channels: [], styles: [], channel: localStorage.getItem("tp_channel") || "", timer: null, counts: {} };
const currentChannel = () => state.channels.find((c) => c.id === state.channel) || state.channels[0];

function poll(fn, ms = 4000) { clearInterval(state.timer); state.timer = setInterval(fn, ms); }
function stopPoll() { clearInterval(state.timer); state.timer = null; }

const NAV = [["#/", "home", "Studio"], ["#/ideas", "idea", "Ideas"], ["#/review", "review", "Videos"], ["#/analytics", "chart", "Analytics"], ["#/channels", "channels", "Channels"], ["#/settings", "settings", "Settings"]];
const MOD = /Mac|iPhone|iPad/.test(navigator.platform || navigator.userAgent) ? "⌘" : "Ctrl";
const routes = [
  [/^#?\/?$/, viewStudio, "home"],
  [/^#\/ideas$/, viewIdeas, "idea"],
  [/^#\/review$/, viewReview, "review"],
  [/^#\/analytics$/, viewAnalytics, "chart"],
  [/^#\/p\/([\w.-]+)\/([\w.-]+)$/, viewProject, "review"],
  [/^#\/channels$/, viewChannels, "channels"],
  [/^#\/channels\/(new|[\w.-]+)$/, viewChannelEdit, "channels"],
  [/^#\/settings$/, viewSettings, "settings"],
];

async function route() {
  if (!state.authed) return;
  stopPoll();
  state.closeMonitor?.(); state.closeMonitor = null;
  state.view++;
  const [hash, query] = (location.hash || "#/").split("?");
  state.query = new URLSearchParams(query || "");
  if (query) history.replaceState(null, "", hash);  // show the message once, keep the address clean
  for (const [re, view, tab] of routes) {
    const m = hash.match(re);
    if (m) {
      const me = state.view, old = $("#main");
      [...glideMem.keys()].forEach((k) => k !== "dock" && glideMem.delete(k));
      if (old && old.childElementCount && !reduced) { old.classList.add("leaving"); await sleep(130); if (me !== state.view) return; }
      frame(tab);
      window.scrollTo({ top: 0 });
    const done = enter($("#main"));
      try { await view(...m.slice(1)); } catch (e) { if (e.message !== "Please log in") $("#main").innerHTML = emptyState("info", "Something went wrong", esc(e.message)); }
      done();
      return;
    }
  }
  location.hash = "#/";
}
window.addEventListener("hashchange", route);

function frame(tab) {
  if (!$("#main")) {
    const owner = state.account?.name || state.account?.id || "Owner";
    const initials = owner.trim().split(/\s+/).slice(0, 2).map(s => s[0]).join("").toUpperCase();
    app.innerHTML = `
      <header class="topbar">
        <div class="relay-header">
          <a href="#/" class="brand" aria-label="by Nuria, Studio">${BRAND}</a>
          <nav class="dock" aria-label="Main">
            ${NAV.map(([h, ic, t]) => `<a href="${h}" data-tab="${ic}">${t}</a>`).join("")}
          </nav>
          <div class="topbar-right">
            <button class="icon-btn" type="button" data-new title="New video (N)" aria-label="New video">${icon("plus")}</button>
            <button class="icon-btn" id="cmdk-open" type="button" title="Search (${MOD} K)" aria-label="Search">${icon("search")}</button>
            <button class="icon-btn" id="asst-fab" type="button" title="Ask Nuria" aria-label="Ask Nuria" aria-controls="asst" aria-expanded="false">${icon("bot")}</button>
            <button class="icon-btn theme-btn" id="theme" type="button" aria-label="Switch between night and day">${icon("moon", 'class="i-moon"')}${icon("sun", 'class="i-sun"')}</button>
            <a class="relay-avatar" href="#/settings" title="${esc(owner)}" aria-label="Account settings">${esc(initials)}</a>
          </div>
        </div>
      </header>
      <div class="main">
        <div class="relay-tools">
          <label class="chan-pick" title="Switch channel"><span class="chan-av"></span><span class="chan-name" id="chan-name"></span><select id="chan" class="select" aria-label="Channel"></select></label>
          <div class="crumb" id="crumb"></div>
          <div id="relay-actions"></div>
        </div>
        <main id="main" class="shell"></main>
      </div>`;
    $("#chan").addEventListener("change", (e) => { state.channel = e.target.value; localStorage.setItem("tp_channel", state.channel); route(); });
    $("#theme").addEventListener("click", (e) => setTheme(theme() === "day" ? "night" : "day", e));
    $("#cmdk-open").addEventListener("click", () => palette(true));
    mountAssistant();
    $("#asst-fab").addEventListener("click", () => toggleAssistant(!chat.open));
  }
  const cc = currentChannel();
  $("#chan").disabled = !cc;
  $("#chan").innerHTML = state.channels.map((c) => `<option value="${esc(c.id)}" ${c.id === cc?.id ? "selected" : ""}>${esc(c.name)}</option>`).join("");
  $("#chan-name").textContent = cc ? cc.name : "No channel";
  const page = NAV.find((x) => x[1] === tab);
  $("#crumb").innerHTML = page && tab !== "home" ? `<span class="sep">/</span><b>${page[2]}</b>` : "";
  $("#relay-actions").innerHTML = "";
  $$(".dock a").forEach(a => {
    const active = a.dataset.tab === tab;
    a.classList.toggle("on", active);
    if (active) a.setAttribute("aria-current", "page"); else a.removeAttribute("aria-current");
  });
  placeGlide($(".dock"));
  $("#main").classList.remove("leaving");
  $("#main").innerHTML = `<div class="page-skel"><div class="skeleton" style="height:14px;width:160px"></div><div class="skeleton" style="height:30px;width:min(420px,80%);margin-top:12px"></div>
    <div class="grid grid-3" style="margin-top:28px"><div class="skeleton" style="height:150px"></div><div class="skeleton" style="height:150px"></div><div class="skeleton" style="height:150px"></div></div></div>`;
}

function connectMessage() {
  const ok = state.query?.get("connected"), bad = state.query?.get("connect_error");
  if (ok) toast(`${ok === "youtube" ? "YouTube" : "Instagram"} connected.`);
  if (bad) toast(bad, true);
}

// Time helpers for publishing: times are entered and shown in the account's timezone.
const localNow = (tz, addMin = 0) => new Intl.DateTimeFormat("sv-SE", { timeZone: tz, year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", hourCycle: "h23" })
  .format(new Date(Date.now() + addMin * 60000)).replace(" ", "T");
const addDays = (local, n) => { const d = new Date(local + ":00Z"); d.setUTCDate(d.getUTCDate() + n); return d.toISOString().slice(0, 16); };
const showTime = (iso, tz) => new Date(iso).toLocaleString(undefined, { timeZone: tz, weekday: "short", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });

function setBadge(n) {
  const a = $('.dock a[data-tab="review"]');
  if (!a) return;
  a.querySelector(".badge")?.remove();
  if (n > 0) a.insertAdjacentHTML("beforeend", `<span class="badge" aria-label="${n} waiting">${n}</span>`);
}

const emptyState = (ic, title, text, action = "") => `<div class="card empty fade-up">${icon(ic)}<h3>${title}</h3><p>${text}</p>${action ? `<div style="margin-top:16px">${action}</div>` : ""}</div>`;

// ---------------------------------------------------------------- feel: themes, gliding indicators, lit edges,
// tips, search (Ctrl K), motes of light, typed suggestions. Everything here is decoration on top of the views:
// it reads the page and never changes what a view does.
const theme = () => (document.documentElement.dataset.theme === "day" ? "day" : "night");
function setTheme(t, ev) {
  const apply = () => {
    document.documentElement.dataset.theme = t;
    localStorage.setItem("nuria_theme", t);
    $('meta[name="theme-color"]')?.setAttribute("content", t === "day" ? "#edf5f3" : "#090e10");
  };
  if (!document.startViewTransition || reduced) return apply();
  const x = ev?.clientX ?? innerWidth - 40, y = ev?.clientY ?? 28;
  const r = Math.hypot(Math.max(x, innerWidth - x), Math.max(y, innerHeight - y));
  const vt = document.startViewTransition(apply);
  vt.ready.then(() => document.documentElement.animate(
    { clipPath: [`circle(0px at ${x}px ${y}px)`, `circle(${r}px at ${x}px ${y}px)`] },
    { duration: 700, easing: "cubic-bezier(.22,1,.36,1)", pseudoElement: "::view-transition-new(root)" })).catch(() => {});
}

// One pill glides to the chosen item of the nav, of tabs and of segmented buttons.
const glideMem = new Map();
function glideKey(box) {
  if (box.classList.contains("dock")) return "dock";
  if (box.id) return "#" + box.id;
  const kind = box.classList.contains("tabs") ? "tabs" : "seg";
  return kind + ":" + $$(kind === "tabs" ? ".tabs" : ".segmented").indexOf(box);
}
function placeGlide(box) {
  const on = [...box.children].find((x) => x.classList.contains("on") && !x.classList.contains("glide"));
  let g = [...box.children].find((x) => x.classList.contains("glide"));
  if (!on || !on.offsetWidth) { if (g) g.style.opacity = "0"; return; }
  const key = glideKey(box), pos = [on.offsetLeft, on.offsetTop, on.offsetWidth, on.offsetHeight];
  const put = (el, [x, y, w, h]) => { el.style.setProperty("--gx", x + "px"); el.style.setProperty("--gy", y + "px"); el.style.setProperty("--gw", w + "px"); el.style.setProperty("--gh", h + "px"); };
  if (!g) {
    g = document.createElement("i");
    g.className = "glide still";
    g.setAttribute("aria-hidden", "true");
    box.prepend(g);
    box.classList.add("has-glide");
    put(g, glideMem.get(key) || pos);
    void g.offsetWidth;
    g.classList.remove("still");
  }
  g.style.opacity = "";
  const tone = [...on.classList].find((c) => c.startsWith("ap-"));
  g.classList.toggle("tone-review", tone === "ap-review");
  g.classList.toggle("tone-auto", tone === "ap-auto");
  const last = glideMem.get(key);
  if (!last || last.join() !== pos.join() || g.style.getPropertyValue("--gw") !== pos[2] + "px") put(g, pos);
  glideMem.set(key, pos);
}
const glideAll = () => $$(".dock, .tabs, .segmented").forEach(placeGlide);

// Short hints turn into an (i) next to the field's name; the text shows on hover, focus or tap.
function tidyHints(root) {
  if (!root) return;
  root.querySelectorAll(".field > .hint:not([id]), .check .hint:not([id])").forEach((h) => {
    const text = h.textContent.trim().replace(/\s+/g, " ");
    if (text.length <= 34) return;
    const tip = document.createElement("button");
    tip.type = "button"; tip.className = "tip"; tip.dataset.tip = text[0].toUpperCase() + text.slice(1); tip.setAttribute("aria-label", text);
    const host = h.parentElement, label = h.closest(".field, .check");
    const b = host.querySelector(":scope > b");
    const span = [...label.children].find((x) => x.tagName === "SPAN" && !x.className);
    const textNode = [...label.childNodes].find((n) => n.nodeType === 3 && n.textContent.trim());
    if (b) b.after(tip);
    else if (textNode) {
      const t = document.createElement("span");
      t.className = "field-title";
      textNode.replaceWith(t);
      t.append(textNode.textContent.trim(), tip);
    } else if (span) span.append(tip);
    else h.before(tip);
    h.remove();
  });
}
function tipBox() { let b = $("#tipbox"); if (!b) { document.body.insertAdjacentHTML("beforeend", '<div id="tipbox" role="tooltip"></div>'); b = $("#tipbox"); } return b; }
function showTip(el) {
  const b = tipBox();
  b.textContent = el.dataset.tip;
  b.style.left = "0px"; b.style.top = "0px";
  const r = el.getBoundingClientRect(), bw = b.offsetWidth, bh = b.offsetHeight;
  const x = Math.max(8, Math.min(innerWidth - bw - 8, r.left + r.width / 2 - bw / 2));
  const y = r.top - bh - 8 > 8 ? r.top - bh - 8 : r.bottom + 8;
  b.style.left = x + "px"; b.style.top = y + "px";
  b.classList.add("on"); el.classList.add("on");
}
function hideTip() { $("#tipbox")?.classList.remove("on"); $$(".tip.on").forEach((t) => t.classList.remove("on")); }

// The lit edge follows the pointer over cards.
document.addEventListener("pointermove", (e) => {
  const c = e.target.closest?.(".card-link, .stat, .kind-card, .studio-form");
  if (!c) return;
  const r = c.getBoundingClientRect(), st = styleOf(c);
  st.setProperty("--mx", `${e.clientX - r.left}px`);
  st.setProperty("--my", `${e.clientY - r.top}px`);
}, { passive: true });
document.addEventListener("pointerover", (e) => {
  const t = e.target.closest?.(".tip");
  if (t && e.pointerType === "mouse") showTip(t);
});
document.addEventListener("pointerout", (e) => { if (e.target.closest?.(".tip") && e.pointerType === "mouse") hideTip(); });
document.addEventListener("click", (e) => {
  const t = e.target.closest(".tip");
  if (t) { e.preventDefault(); t.classList.contains("on") ? hideTip() : (hideTip(), showTip(t)); return; }
  hideTip();
});
document.addEventListener("focusin", (e) => { if (e.target.classList?.contains("tip")) showTip(e.target); });
document.addEventListener("focusout", (e) => { if (e.target.classList?.contains("tip")) hideTip(); });
addEventListener("scroll", hideTip, { passive: true, capture: true });

// Watch the page: new content gets its tips and its gliding indicators.
let tidyQueued = false;
new MutationObserver((ms) => {
  if (ms.every((m) => m.target.classList?.contains("glide") || m.target.id === "tipbox")) return;
  if (tidyQueued) return;
  tidyQueued = true;
  requestAnimationFrame(() => { tidyQueued = false; tidyHints($("#main")); glideAll(); });
}).observe(document.body, { childList: true, subtree: true, attributes: true, attributeFilter: ["class"] });
addEventListener("resize", () => requestAnimationFrame(glideAll));
document.fonts?.ready.then(glideAll);

// Motes of light drift up slowly and step aside for the pointer.
function motes(canvas, n = 42) {
  if (!canvas || !canvas.getContext) return;
  const ctx = canvas.getContext("2d"), host = canvas.parentElement, pointer = { x: -1e4, y: -1e4 };
  let w = 0, h = 0;
  const size = () => {
    const r = canvas.getBoundingClientRect(), dpr = Math.min(2, devicePixelRatio || 1);
    w = r.width; h = r.height; canvas.width = Math.max(1, w * dpr); canvas.height = Math.max(1, h * dpr); ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  };
  size();
  const ps = Array.from({ length: n }, () => ({ x: Math.random() * w, y: Math.random() * h, bx: (Math.random() - 0.5) * 0.12, by: -(0.04 + Math.random() * 0.16),
    px: 0, py: 0, r: 0.5 + Math.random() * 1.5, a: 0.18 + Math.random() * 0.5, t: Math.random() * 6.3 }));
  host.addEventListener("pointermove", (e) => { const r = canvas.getBoundingClientRect(); pointer.x = e.clientX - r.left; pointer.y = e.clientY - r.top; }, { passive: true });
  host.addEventListener("pointerleave", () => { pointer.x = pointer.y = -1e4; });
  const ro = new ResizeObserver(size); ro.observe(canvas);
  let last = performance.now();
  const draw = (dt) => {
    ctx.clearRect(0, 0, w, h);
    const rgb = theme() === "day" ? "6,103,89" : "115,240,206";
    for (const p of ps) {
      p.t += 0.018 * dt;
      const dx = p.x - pointer.x, dy = p.y - pointer.y, d2 = dx * dx + dy * dy;
      if (d2 < 14400 && d2 > 1) { const d = Math.sqrt(d2), f = (1 - d / 120) * 0.35; p.px += (dx / d) * f; p.py += (dy / d) * f; }
      p.px *= 0.93; p.py *= 0.93;
      p.x += (p.bx + p.px) * dt; p.y += (p.by + p.py) * dt;
      if (p.y < -6) { p.y = h + 6; p.x = Math.random() * w; }
      if (p.y > h + 6) p.y = -6;
      if (p.x < -6) p.x = w + 6; else if (p.x > w + 6) p.x = -6;
      ctx.beginPath();
      ctx.fillStyle = `rgba(${rgb},${(p.a * (0.55 + 0.45 * Math.sin(p.t))).toFixed(3)})`;
      ctx.arc(p.x, p.y, p.r, 0, 6.2832);
      ctx.fill();
    }
  };
  if (reduced) return draw(0);
  const tick = (now) => {
    if (!canvas.isConnected) { ro.disconnect(); return; }
    requestAnimationFrame(tick);
    const dt = Math.min(3, (now - last) / 16.7); last = now;
    if (!document.hidden) draw(dt);
  };
  requestAnimationFrame(tick);
}

// The topic box types out suggestions (your own ideas when there are some); Tab takes the one shown.
function typewriter(el, phrases) {
  if (!el || !phrases.length) return;
  const me = state.view, hint = $("#tabhint");
  let i = 0, j = 0, dir = 1, wait = 0;
  el.addEventListener("keydown", (e) => {
    if (e.key === "Tab" && !e.shiftKey && !el.value && el._tw) { e.preventDefault(); el.value = el._tw; hint?.classList.remove("on"); el.dispatchEvent(new Event("input")); }
  });
  const showHint = () => hint?.classList.toggle("on", document.activeElement === el && !el.value && j > 6);
  el.addEventListener("focus", showHint); el.addEventListener("blur", showHint); el.addEventListener("input", showHint);
  if (reduced) { el.placeholder = phrases[0]; el._tw = phrases[0]; j = phrases[0].length; return; }
  const step = () => {
    if (!el.isConnected || me !== state.view) return;
    const p = phrases[i];
    if (wait > 0) wait--;
    else if (dir > 0) { j++; if (j >= p.length) { dir = -1; wait = 60; } }
    else { j = Math.max(0, j - 3); if (j === 0) { dir = 1; i = (i + 1) % phrases.length; wait = 8; } }
    el.placeholder = p.slice(0, j);
    el._tw = p;
    showHint();
    setTimeout(step, wait ? 40 : dir > 0 ? 38 + Math.random() * 46 : 16);
  };
  step();
}

// Search and shortcuts: Ctrl K (Cmd K on a Mac) opens it; "N" starts a new video; "/" searches.
const pal = { sel: 0, items: [] };
function paletteItems(q) {
  const ch = currentChannel(), out = [];
  const add = (group, ic, label, run, sub = "") => out.push({ group, ic, label, run, sub });
  NAV.forEach(([h, ic, t]) => add("Go to", ic, t, () => (location.hash = h)));
  add("Actions", "plus", "New video", () => newVideo());
  add("Actions", "channels", "New channel", () => (location.hash = "#/channels/new"));
  add("Actions", "bot", "Ask Nuria", () => toggleAssistant(true));
  add("Actions", theme() === "day" ? "moon" : "sun", theme() === "day" ? "Switch to Night" : "Switch to Day", () => setTheme(theme() === "day" ? "night" : "day"));
  if (ch) add("Actions", "settings", `Edit channel “${ch.name}”`, () => (location.hash = `#/channels/${ch.id}`));
  state.channels.filter((c) => c.id !== ch?.id).forEach((c) => add("Channels", "channels", `Switch to ${c.name}`, () => {
    state.channel = c.id; localStorage.setItem("tp_channel", c.id); location.hash === "#/" || !location.hash ? route() : (location.hash = "#/");
  }));
  (state.recent || []).slice(0, 30).forEach((p) => add("Videos", BUSY.has(p.status) ? "film" : "review", p.title || p.topic, () => (location.hash = `#/p/${p.channel}/${p.id}`), (STATUS[p.status] || [p.status])[0]));
  const words = q.toLowerCase().split(/\s+/).filter(Boolean);
  return words.length ? out.filter((x) => words.every((w) => (x.label + " " + x.group).toLowerCase().includes(w))) : out.filter((x) => x.group !== "Videos" || out.indexOf(x) < 40);
}
function palette(on) {
  let box = $("#cmdk");
  if (!box) {
    document.body.insertAdjacentHTML("beforeend", `<div class="cmdk" id="cmdk" hidden><div class="cmdk-back"></div>
      <div class="cmdk-box" role="dialog" aria-label="Search"><div class="cmdk-in">${icon("search")}<input id="cmdk-q" placeholder="Search pages, videos, channels, actions…" autocomplete="off" spellcheck="false"><kbd>Esc</kbd></div>
      <div class="cmdk-list" id="cmdk-list" role="listbox"></div>
      <div class="cmdk-foot"><span><kbd>↑</kbd><kbd>↓</kbd>move</span><span><kbd>↵</kbd>open</span><span><kbd>N</kbd>new video</span></div></div></div>`);
    box = $("#cmdk");
    $(".cmdk-back", box).addEventListener("click", () => palette(false));
    $("#cmdk-q").addEventListener("input", () => { pal.sel = 0; drawPalette(); });
    $("#cmdk-q").addEventListener("keydown", (e) => {
      if (e.key === "ArrowDown" || e.key === "ArrowUp") { e.preventDefault(); pal.sel = (pal.sel + (e.key === "ArrowDown" ? 1 : -1) + pal.items.length) % Math.max(1, pal.items.length); drawPalette(true); }
      else if (e.key === "Enter") { e.preventDefault(); runPalette(pal.sel); }
      else if (e.key === "Escape") { e.preventDefault(); palette(false); }
    });
  }
  if (on) {
    box.hidden = false; box.classList.remove("closing");
    $("#cmdk-q").value = ""; pal.sel = 0; drawPalette();
    setTimeout(() => $("#cmdk-q").focus(), 10);
    const ch = currentChannel();
    if (!state.recent && ch) api(`/api/overview?channel=${encodeURIComponent(ch.id)}`).then((d) => { state.recent = d.projects; if (!box.hidden) drawPalette(); }).catch(() => {});
  } else if (!box.hidden) {
    box.classList.add("closing");
    setTimeout(() => { box.hidden = true; box.classList.remove("closing"); }, reduced ? 0 : 170);
  }
}
function drawPalette(keepScroll) {
  pal.items = paletteItems($("#cmdk-q").value);
  let g = "", html = "";
  pal.items.forEach((x, i) => {
    if (x.group !== g) { g = x.group; html += `<div class="cmdk-group">${g}</div>`; }
    html += `<button type="button" class="cmdk-item ${i === pal.sel ? "on" : ""}" data-i="${i}" role="option">${icon(x.ic)}<span>${esc(x.label)}</span>${x.sub ? `<small>${esc(x.sub)}</small>` : ""}</button>`;
  });
  const list = $("#cmdk-list");
  list.innerHTML = html || `<div class="cmdk-empty">Nothing found</div>`;
  $$(".cmdk-item", list).forEach((b) => {
    b.addEventListener("click", () => runPalette(+b.dataset.i));
    b.addEventListener("pointermove", () => { if (pal.sel !== +b.dataset.i) { pal.sel = +b.dataset.i; $$(".cmdk-item", list).forEach((x) => x.classList.toggle("on", x === b)); } });
  });
  if (keepScroll) $(".cmdk-item.on", list)?.scrollIntoView({ block: "nearest" });
}
function runPalette(i) { const x = pal.items[i]; if (!x) return; palette(false); setTimeout(x.run, 60); }
function newVideo() {
  const focus = () => { const f = $("#newf"), t = f && (f.quiz || f.topic); if (t) { t.focus(); t.scrollIntoView({ block: "center", behavior: reduced ? "auto" : "smooth" }); } };
  if ((location.hash || "#/") === "#/" && $("#newf")) focus();
  else { location.hash = "#/"; setTimeout(focus, 700); }
}
document.addEventListener("click", (e) => { if (e.target.closest("[data-new]")) { e.preventDefault(); newVideo(); } });
document.addEventListener("keydown", (e) => {
  if (!state.authed) return;
  const typing = e.target.closest?.("input, textarea, select, [contenteditable]");
  if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") { e.preventDefault(); palette($("#cmdk")?.hidden !== false); return; }
  if (e.key === "Escape") { if ($("#cmdk") && !$("#cmdk").hidden) palette(false); else if (chat.open) toggleAssistant(false); return; }
  if (typing || e.metaKey || e.ctrlKey || e.altKey) return;
  if (e.key === "/") { e.preventDefault(); palette(true); }
  else if (e.key === "n" || e.key === "N") { e.preventDefault(); newVideo(); }
});

// ---------------------------------------------------------------- auth
function renderAuth(setup) {
  stopPoll();
  if ($("#asst")) toggleAssistant(false);
  state.closeMonitor?.(); state.closeMonitor = null;
  app.innerHTML = `
    <div class="auth">
      <canvas class="motes" aria-hidden="true"></canvas>
      <div class="card fade-up">
        <span class="brand">${BRAND}</span>
        <h1>${setup ? "Create your password" : "Welcome back"}</h1>
        <p class="muted">${setup ? "This protects your studio. Use at least 8 characters and keep it safe." : "Log in to your studio."}</p>
        <form id="authf">
          ${setup ? "" : `<label class="field hidden" id="accfield">Account<input class="input" name="acc" autocomplete="username" placeholder="owner"></label>`}
          <label class="field">Password<input class="input" type="password" name="pw" autocomplete="${setup ? "new-password" : "current-password"}" required minlength="${setup ? 8 : 1}" autofocus></label>
          ${setup ? '<label class="field">Repeat password<input class="input" type="password" name="pw2" autocomplete="new-password" required></label>' : ""}
          <div class="error" id="autherr"></div>
          <button class="btn btn-primary" type="submit">${setup ? "Create and enter" : "Log in"} ${icon("arrow")}</button>
          ${setup ? "" : '<button type="button" class="btn btn-ghost btn-sm" id="otheracc">Sign in to a different account</button>'}
        </form>
      </div>
    </div>`;
  motes($(".auth .motes"), 70);
  $("#otheracc")?.addEventListener("click", (e) => { $("#accfield").classList.remove("hidden"); e.target.remove(); $("#authf").acc.focus(); });
  $("#authf").addEventListener("submit", async (e) => {
    e.preventDefault();
    const f = e.target, err = $("#autherr");
    if (setup && f.pw.value !== f.pw2.value) { err.textContent = "The passwords don't match."; return; }
    try {
      const body = { password: f.pw.value };
      if (!setup && f.acc?.value.trim()) body.account = f.acc.value.trim().toLowerCase();
      await api(setup ? "/api/setup" : "/api/login", { method: "POST", body });
      await boot();
    } catch (x) { err.textContent = x.message; }
  });
}

async function loadChannels() {
  const d = await api("/api/channels");
  state.channels = d.channels; state.styles = d.styles; state.publishKeys = d.publish_keys; state.voices = d.voices || []; state.languages = d.languages || null; state.quizThemes = d.quiz_themes || {};
  if (!state.channels.find((c) => c.id === state.channel)) state.channel = state.channels[0]?.id || "";
}

async function boot() {
  const a = await api("/api/auth");
  if (!a.logged_in) { state.authed = false; return renderAuth(a.setup_needed); }
  state.account = a.account;
  state.authed = true;
  app.innerHTML = "";
  await loadChannels();
  route();
}

// ---------------------------------------------------------------- autopilot quick switch
const AP_MODES = [["off", "Off", "Nothing happens by itself."], ["review", "Review first", "Makes videos by itself; you approve each one before it goes out."], ["auto", "Full auto", "Makes and posts by itself when the quality checks pass."]];
const apMode = (c) => (!c.autopilot ? "off" : c.auto_publish ? "auto" : "review");
function autopilotSwitch(c) {
  const m = apMode(c);
  return `<div class="ap-switch fade-up" data-ap="${esc(c.id)}">
    <div class="row" style="justify-content:space-between;gap:12px">
      <div><div class="kicker" style="margin:0">Autopilot</div><div class="small muted" id="ap-desc">${esc(AP_MODES.find((x) => x[0] === m)[2])}</div></div>
      <div class="segmented ap-seg" role="radiogroup" aria-label="Autopilot">${AP_MODES.map(([k, l]) => `<button type="button" role="radio" aria-checked="${k === m}" data-mode="${k}" class="${k === m ? "on" : ""} ap-${k}">${k === "auto" ? '<span class="dot"></span>' : ""}${l}</button>`).join("")}</div>
    </div></div>`;
}
function bindAutopilotSwitch(c, after) {
  $$(".ap-seg button").forEach((b) => b.addEventListener("click", async () => {
    const mode = b.dataset.mode, cur = apMode(c);
    if (mode === cur) return;
    let cancel = false;
    if (mode === "auto" && !confirm("Full auto: Nuria will post videos to YouTube by itself, without you watching them first. Turn it on?")) return;
    if (cur === "auto") cancel = confirm("Also cancel the posts Autopilot already scheduled?\n\nOK = cancel them   ·   Cancel = keep them");
    $$(".ap-seg button").forEach((x) => { x.classList.toggle("on", x === b); x.setAttribute("aria-checked", x === b); });
    try {
      const r = await api(`/api/channels/${encodeURIComponent(c.id)}/autopilot?mode=${mode}&cancel_scheduled=${cancel}`, { method: "POST" });
      Object.assign(c, r.channel);
      const i = state.channels.findIndex((x) => x.id === c.id); if (i >= 0) state.channels[i] = r.channel;
      $("#ap-desc").textContent = AP_MODES.find((x) => x[0] === mode)[2];
      toast(mode === "off" ? `Autopilot off${r.cancelled ? `, ${r.cancelled} scheduled posts cancelled` : ""}.` : mode === "review" ? "Autopilot on: videos wait for your approval." : "Full auto on.");
      after?.();
    } catch (x) { toast(x.message, true); $$(".ap-seg button").forEach((y) => y.classList.toggle("on", y.dataset.mode === cur)); }
  }));
}

// ---------------------------------------------------------------- Studio (overview)
function projectCard(p) {
  return `
    <a class="card card-link pcard fade-up${BUSY.has(p.status) ? " is-busy" : ""}" href="#/p/${esc(p.channel)}/${esc(p.id)}">
      <div class="pthumb">
        ${p.thumbnail ? `<img src="${esc(p.thumbnail)}" alt="" loading="lazy">` : `<div class="placeholder">${icon(BUSY.has(p.status) ? "film" : "mic", 'width="34" height="34"')}</div>`}
        ${statusChip(p, true)}
        ${p.duration ? `<span class="dur">${mmss(p.duration)}</span>` : ""}
      </div>
      <div class="pbody">
        <div class="ptitle">${esc(p.title)}</div>
        <div class="pmeta">${BUSY.has(p.status) && p.detail ? esc(p.detail) + " · " : ""}${p.shorts ? `${p.shorts} Shorts · ` : ""}${p.voice_mode === "human" ? "Your voice · " : ""}${p.look && p.look !== "footage" ? esc(lookLabel(p)) + " · " : ""}${ago(p.created_at)}</div>
        ${BUSY.has(p.status) && p.status !== "queued" ? `<div class="mini-prog"><span style="width:${stepPct(p.status)}%"></span></div>` : ""}
      </div>
    </a>`;
}

// Relay's title card is drawn locally. Repaint only when its size changes.
function drawRelay(canvas) {
  const ctx = canvas.getContext("2d");
  if (!ctx) return;
  function paint() {
    const w = canvas.clientWidth, h = canvas.clientHeight;
    if (!w || !h) return;
    const scale = Math.min(devicePixelRatio || 1, 2);
    canvas.width = Math.round(w * scale);
    canvas.height = Math.round(h * scale);
    ctx.scale(scale, scale);
    const cx = w * .755, cy = h * .5, radius = Math.min(w * .18, h * .50);
    const halo = ctx.createRadialGradient(cx, cy, 0, cx, cy, radius * 1.6);
    halo.addColorStop(0, "#0ee1b333");
    halo.addColorStop(1, "#00000000");
    ctx.fillStyle = halo;
    ctx.fillRect(0, 0, w, h);
    for (let j = 0; j < 64; j++) {
      const v = j / 63 * Math.PI;
      ctx.beginPath();
      for (let i = 0; i <= 270; i++) {
        const t = i / 270 * 2 * Math.PI;
        const amp = radius * (.75 + .11 * Math.sin(t * 3 + v * 2));
        const x = amp * (Math.cos(t) * Math.cos(v) - Math.sin(t) * Math.sin(v) * .53);
        const y = amp * (Math.cos(t) * Math.sin(v) + Math.sin(t) * Math.cos(v) * .53);
        ctx.lineTo(cx + x * 1.42 + Math.cos(t * 2 + v) * radius * .18, cy + y * .93);
      }
      ctx.lineWidth = .85;
      ctx.strokeStyle = `rgba(100,255,212,${.15 + .48 * j / 64})`;
      ctx.stroke();
    }
    ctx.fillStyle = "#82fff588";
    for (let i = 0; i < 75; i++) ctx.fillRect(cx + Math.sin(i * 6.2) * radius * 2.1, cy + Math.cos(i * 2.6) * radius, 1.4, 1.4);
  }
  paint();
  if (window.ResizeObserver) {
    const observer = new ResizeObserver(paint);
    observer.observe(canvas);
    return () => observer.disconnect();
  }
}

function relayTitle(text) {
  const words = text.trim().split(/\s+/);
  let visible = words.shift() || "Nuria";
  while (words.length && visible.length + words[0].length < 36) visible += " " + words.shift();
  if (words.length) visible = visible.replace(/[.,:;!?-]+$/, "") + "…";
  const split = visible.split(" ");
  let cut = Math.ceil(split.length / 2);
  if (cut > 1 && /^(and|vs\.?|or|with|for|in|on|of|a|the)$/i.test(split[cut - 1])) cut--;
  return `${esc(split.slice(0, cut).join(" "))}<em>${esc(split.slice(cut).join(" "))}</em>`;
}

function relayMonitor(channel) {
  const root = $("#monitor"), poster = $("#relay-poster"), play = $("#relay-play");
  const video = $("#relay-video"), clock = $("#relay-time"), slider = $("#relay-seek");
  const dispose = drawRelay($("canvas", root));
  const title = $("h1", root), style = $("#relay-style");
  let featured = null, duration = 0;
  function stop() {
    if (!video.hasAttribute("src")) return;
    video.pause();
    video.removeAttribute("src");
    video.load();
  }
  state.closeMonitor = () => { dispose?.(); stop(); };
  function sync() {
    const t = video.currentTime || 0;
    if (Number.isFinite(video.duration) && video.duration > 0) duration = video.duration;
    clock.textContent = `${mmss(t) || "0:00"} / ${mmss(duration) || "–:––"}`;
    const ratio = duration ? Math.min(1, t / duration) : 0;
    slider.max = duration || 1;
    slider.value = t;
    slider.setAttribute("aria-valuetext", clock.textContent);
    root.style.setProperty("--position", (ratio * 100) + "%");
  }
  function activate() {
    if (!featured) return;
    poster.hidden = true;
    video.hidden = false;
    if (!video.hasAttribute("src")) { video.preload = "metadata"; video.src = featured.preview_url; }
  }
  play.addEventListener("click", () => {
    activate();
    video.play().catch(() => { if (!video.error && video.isConnected) video.focus(); });
  });
  slider.addEventListener("input", () => {
    const next = Number(slider.value);
    activate();
    video.currentTime = next;
    sync();
  });
  video.addEventListener("timeupdate", sync);
  video.addEventListener("loadedmetadata", () => { slider.disabled = !Number.isFinite(video.duration); sync(); });
  video.addEventListener("error", () => {
    if (!video.hasAttribute("src")) return;
    video.hidden = true;
    poster.hidden = false;
    play.hidden = true;
    slider.disabled = true;
    clock.textContent = "Preview unavailable";
  });
  return (projects) => {
    const next = projects.find(p => p.preview_url);
    // Polling should never restart a video the owner is watching.
    if (featured && ((!video.paused && projects.some(p => p.id === featured.id)) || next?.preview_url === featured.preview_url)) return;
    featured = next;
    stop();
    video.hidden = true;
    poster.hidden = false;
    play.hidden = !next;
    const subject = next || projects.find(p => BUSY.has(p.status));
    const label = subject?.title || channel.name;
    title.innerHTML = relayTitle(label);
    title.title = label;
    title.setAttribute("aria-label", label);
    title.classList.toggle("long", label.length > 20);
    duration = next?.duration || 0;
    slider.disabled = !duration;
    root.classList.toggle("has-video", !!next);
    style.textContent = subject ? lookName(realLook(subject)) : lookName(channel.video_look || "auto");
    sync();
    if (!next) clock.textContent = subject ? (STATUS[subject.status] || [subject.status])[0] : "No preview yet";
  };
}

function productionRow(p) {
  const busy = BUSY.has(p.status);
  const duration = mmss(p.duration);
  return `<a class="queue-row fade-up" href="#/p/${esc(p.channel)}/${esc(p.id)}">
    <span class="queue-thumb">${p.thumbnail ? `<img src="${esc(p.thumbnail)}" alt="" loading="lazy">` : icon(p.format === "short" ? "film" : KIND_ICON[p.kind] || "play")}</span>
    <span class="queue-info"><b dir="auto">${esc(p.title)}</b>
      <small>${busy && p.detail ? esc(p.detail) : esc([lookName(realLook(p)), p.voice_mode === "human" ? "My voice" : "", ago(p.created_at)].filter(Boolean).join(" · "))}</small>
      ${busy && stepIndex(p.status) >= 0 ? `<span class="mini-prog"><span style="width:${stepPct(p.status)}%"></span></span>` : ""}
    </span>
    <span class="queue-status">${statusChip(p)}${duration ? `<time>${duration}</time>` : ""}</span>
  </a>`;
}

function studioAutopilot(ch) {
  const target = $("#relay-actions");
  const label = () => AP_MODES.find(([k]) => k === apMode(ch))[1];
  target.innerHTML = `<details class="relay-ap">
    <summary>Autopilot · <span>${label()}</span></summary>${autopilotSwitch(ch)}
  </details>`;
  const panel = $("details", target);
  bindAutopilotSwitch(ch, () => { $("summary span", panel).textContent = label(); panel.open = false; });
  panel.addEventListener("keydown", e => {
    if (e.key === "Escape") { panel.open = false; $("summary", panel).focus(); }
  });
  panel.addEventListener("toggle", () => { if (panel.open) glideAll(); });
}

document.addEventListener("click", e => {
  const panel = $(".relay-ap[open]");
  if (panel && !panel.contains(e.target)) panel.open = false;
});


async function viewStudio() {
  const ch = currentChannel();
  if (!ch) return ($("#main").innerHTML = emptyState("channels", "No channel yet", "Create your first channel to start.", `<a class="btn btn-primary" href="#/channels/new">${icon("plus")}New channel</a>`));
  const kind = ch.kind || "general", shortsOnly = ch.format === "shorts";
  const themes = state.quizThemes || {};
  const quizOptions = `<option value="auto">Surprise me: the quiz made least lately</option>` + (ch.quiz_topics || ["math", "geography"]).filter((t) => themes[t])
    .map((t) => `<optgroup label="${t === "math" ? "Math" : "Geography"}">${themes[t].map(([v, l]) => `<option value="${t}:${v}">${esc(l)}</option>`).join("")}</optgroup>`).join("");
  studioAutopilot(ch);
  const action = kind === "quiz" ? "Make quiz" : kind === "stories" ? "Make story" : "Make video";
  const placeholder = kind === "stories" ? "Describe a story or leave blank for a surprise." : "What should we investigate? Include the names, angle and time period.";
  $("#main").innerHTML = `
    <section class="relay-pair" aria-label="Studio">
      <div class="card relay-monitor fade-up" id="monitor">
        <div class="relay-screen">
          <div id="relay-poster">
            <canvas aria-hidden="true"></canvas>
            <h1 dir="auto">${relayTitle(ch.name)}</h1>
            <button type="button" id="relay-play" aria-label="Play latest video" hidden>${icon("play")}</button>
          </div>
          <video id="relay-video" aria-label="Latest video" playsinline controls preload="none" hidden></video>
        </div>
        <div class="relay-tick"><span id="relay-time">Loading…</span><span id="relay-style"></span></div>
        <div class="relay-rail">
          <div class="relay-clips" aria-hidden="true">${"<i></i>".repeat(11)}</div>
          <input type="range" id="relay-seek" step="0.1" min="0" max="1" value="0" aria-label="Seek in preview" disabled>
        </div>
      </div>
      <form class="card studio-form fade-up" id="newf">
        <div class="studio-kind">
          <label class="kicker" for="relay-topic">${kind === "quiz" ? "Quiz theme" : kind === "stories" ? "Story brief" : "Production brief"}</label>
          ${ch.for_kids ? '<span class="chip chip-ok">Made for kids</span>' : ""}
          ${ch.language === "hi" || ch.language === "ur" ? `<span class="chip chip-muted">${ch.language === "hi" ? "Hinglish" : "Urdu"}</span>` : ""}
          <span class="tab-hint" id="tabhint"><kbd>Tab</kbd>use this idea</span>
        </div>
        ${kind === "quiz"
          ? `<select class="select topic-input" id="relay-topic" name="quiz">${quizOptions}</select><input type="hidden" name="topic" value="">`
          : `<textarea class="textarea topic-input" id="relay-topic" name="topic" rows="3" maxlength="${kind === "general" ? 2400 : 200}" placeholder="${placeholder}" ${kind === "stories" ? "" : "required"}></textarea>`}
        <div class="composer-foot">
          <select class="select" name="format" aria-label="Length">
            ${shortsOnly ? "" : `<option value="long">${kind === "quiz" ? "Long quiz" : kind === "stories" ? "Long story" : "Long video"}</option>`}
            <option value="short">${kind === "quiz" ? "Quick-fire Short" : kind === "stories" ? "Story Short" : "One Short"}</option>
          </select>
          ${kind === "general" ? `
          <select class="select" name="voice_mode" aria-label="Voice">
            <option value="ai">AI voice</option><option value="human" ${ch.voice_mode === "human" ? "selected" : ""}>My voice</option>
          </select>
          <select class="select" name="look" aria-label="Video look">
            ${CHANNEL_LOOKS.map(([v, l]) => `<option value="${v}" title="${l}" ${v === (ch.video_look || "auto") ? "selected" : ""}>${{auto:"Auto look", footage:"Stock footage", motion:"Motion graphics", whiteboard:"Whiteboard"}[v] || l}</option>`).join("")}
          </select>` : `<input type="hidden" name="voice_mode" value="ai"><input type="hidden" name="look" value="">`}
        </div>
        <label class="check" id="mkshorts" ${shortsOnly ? 'style="display:none"' : ""}><input type="checkbox" name="shorts" ${ch.shorts_per_video ? "checked" : ""}> ${kind === "quiz" ? `Include ${ch.shorts_per_video} quick-fire Shorts` : `Include ${ch.shorts_per_video} Shorts`}</label>
        <details class="thumb-ask" ${kind === "general" ? "" : 'style="display:none"'}><summary>${icon("film")}Thumbnail</summary>
        <div class="form-grid" style="margin-top:12px">
          <label class="field full">What should the picture show? <textarea class="textarea" name="thumb_idea" rows="2" maxlength="400" placeholder="e.g. a giant melting dollar bill over a city at night"></textarea></label>
          <label class="field">Words on it <span class="hint">*stars* highlight a word</span><textarea class="textarea" name="thumb_text" rows="2" maxlength="200" placeholder="e.g. Your money is *melting*"></textarea></label>
          <label class="field">How the words should look <textarea class="textarea" name="thumb_look_words" rows="2" maxlength="500" placeholder="e.g. huge white letters at the bottom, key word in red"></textarea></label>
        </div>
        <p class="hint small muted" style="margin-top:6px">Leave any of these empty and Nuria decides, following your channel's thumbnail style.</p>
      </details>
        <button class="btn btn-primary" type="submit">${action}${icon("arrow")}</button>
      </form>
    </section>
    <section class="production">
      <div class="section-title"><h2>Production queue</h2><a class="link" href="#/review">All videos ↗</a></div>
      <div id="workerline" class="muted small"></div>
      <div id="plist"></div>
    </section>
    <div class="grid grid-4 section" id="stats"></div>`;

  const updateMonitor = relayMonitor(ch);
  const form = $("#newf"), topicBox = form.topic;
  if (topicBox.tagName === "TEXTAREA") {
    api(`/api/ideas/${ch.id}`).then((r) => {
      if (!topicBox.isConnected) return;
      const suggestions = (r.ideas || []).filter(i => i.status !== "used" && i.topic && i.topic.length <= topicBox.maxLength).map(i => i.topic).slice(0, 6);
      if (suggestions.length) typewriter(topicBox, suggestions);
    }).catch(() => {}); // the brief still works without suggestions
  }
  form.format.addEventListener("change", () => { $("#mkshorts").style.display = form.format.value === "long" ? "" : "none"; });
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    const voice = form.voice_mode.value, fmt = form.format.value;
    const btn = form.querySelector('button[type="submit"]');
    busyBtn(btn, "Starting…");
    try {
      await api("/api/projects", { method: "POST", body: { channel: ch.id, topic: form.topic.value, voice_mode: voice, look: form.look.value, format: fmt,
        make_shorts: fmt === "long" && form.shorts.checked, quiz: form.quiz ? form.quiz.value : null,
        thumb_idea: form.thumb_idea.value, thumb_text: form.thumb_text.value, thumb_look_words: form.thumb_look_words.value } });
      if (me !== state.view) return;
      toast(voice === "human" ? "Writing the script. You'll record it next." : "Started. You can leave this page.");
      for (const input of form.querySelectorAll("textarea")) input.value = "";
      form.querySelector("details").open = false;
      if (form.quiz) form.quiz.value = "auto";
      enter($("#plist"));
      await load();
    } catch (x) { toast(x.message, true); } finally { idleBtn(btn); }
  });

  const me = state.view;
  async function load() {
    const d = await api(`/api/overview?channel=${encodeURIComponent(ch.id)}`);
    if (me !== state.view) return;
    const c = d.counts;
    setBadge(c.ready + c.needs_voice);
    const nums = [["Ready to review", c.ready, "review"], ["In progress", c.working, "film"], ["Need your voice", c.needs_voice, "mic"], ["Approved", c.approved, "check"]];
    if (!$("#stats .stat")) $("#stats").innerHTML = nums.map(([l, , ic]) => `<a class="card stat fade-up" href="#/review"><div class="num" data-n="0">0</div><div class="label">${l}</div><span class="stat-ic">${icon(ic)}</span></a>`).join("");
    $$("#stats .num").forEach((el, i) => countUp(el, nums[i][1]));
    $$("#stats .stat").forEach((el, i) => el.classList.toggle("lit", (i === 0 || i === 2) && nums[i][1] > 0));
    state.recent = d.projects;
    updateMonitor(d.projects);
    const w = d.worker;
    $("#workerline").textContent = w.rendering_mine ? `Rendering one of your videos now${w.queued ? ` · ${w.queued} more waiting` : ""}` : w.queued ? `${w.queued} waiting in queue` : "";
    const html = d.projects.length ? d.projects.slice(0, 9).map(productionRow).join("") : `<div style="grid-column:1/-1">${emptyState("film", "No videos yet", "Type a topic above, or pick one from Ideas.")}</div>`;
    if ($("#plist")._html !== html) { $("#plist").innerHTML = html; $("#plist")._html = html; }
    if (!d.projects.some((p) => BUSY.has(p.status))) stopPoll();
    else if (!state.timer) poll(load);
  }
  await load();
}

// ---------------------------------------------------------------- Ideas
async function viewIdeas() {
  const ch = currentChannel();
  if (!ch) return (location.hash = "#/channels/new");
  $("#main").innerHTML = `
    <div class="page-head fade-up">
      <div><span class="kicker">Ideas · ${esc(ch.name)}</span><h1>Video ideas</h1><p>Generate ideas with AI or add your own. One tap turns an idea into a video.</p></div>
      <button class="btn btn-primary" id="gen">${icon("spark")}Generate 10 ideas</button>
    </div>
    <form class="card pad fade-up row" id="addf" style="flex-wrap:nowrap">
      <input class="input" name="topic" placeholder="Add your own idea…" maxlength="${ch.kind === "general" ? 2000 : 160}" required>
      <button class="btn btn-outline" type="submit">${icon("plus")}Add</button>
    </form>
    <div class="card section list" id="ilist"></div>`;

  const draw = (ideas) => {
    $("#ilist").innerHTML = ideas.length
      ? ideas.map((i) => `
        <div class="list-item fade-up ${i.status === "used" ? "used" : ""}">
          <div class="score ${i.score >= 8 ? "hi" : ""}" title="AI score">${i.score ?? "–"}</div>
          <div class="grow"><div class="idea-topic">${esc(i.topic)}</div>${i.angle ? `<div class="idea-angle">${esc(i.angle)}</div>` : ""}
            ${i.why ? `<div class="small">${esc(i.why)}</div>` : ""}
            ${i.news_date ? `<div class="small muted">${reportLink(i, i.publisher)} · ${esc(i.news_date)}</div>` : ""}</div>
          ${i.status === "used" ? `<a class="btn btn-ghost btn-sm" href="#/p/${esc(ch.id)}/${esc(i.project)}">Open</a>` : `<button class="btn btn-outline btn-sm" data-make="${esc(i.id)}">${icon("play")}<span class="hide-sm">Make video</span></button>`}
          <button class="btn btn-ghost btn-sm" data-del="${esc(i.id)}" aria-label="Delete idea">${icon("trash")}</button>
        </div>`).join("")
      : emptyState("idea", "No ideas yet", "Press “Generate 10 ideas” and the AI will suggest topics with a strong hook.");
    $$("[data-make]").forEach((b) => b.addEventListener("click", async () => {
      const idea = ideas.find((i) => i.id === b.dataset.make);
      b.disabled = true;
      try {
        const p = await api("/api/projects", { method: "POST", body: { channel: ch.id, topic: idea.topic + (idea.angle ? `. Angle: ${idea.angle}` : ""), idea_id: idea.id } });
        toast("Started making this video.");
        location.hash = `#/p/${p.channel}/${p.id}`;
      } catch (x) { toast(x.message, true); b.disabled = false; }
    }));
    $$("[data-del]").forEach((b) => b.addEventListener("click", async () => draw((await api(`/api/ideas/${ch.id}/${b.dataset.del}`, { method: "DELETE" })).ideas)));
  };
  draw((await api(`/api/ideas/${ch.id}`)).ideas);

  $("#gen").addEventListener("click", async (e) => {
    const b = e.currentTarget;
    busyBtn(b, "Thinking…");
    try { const d = await api(`/api/ideas/${ch.id}/generate`, { method: "POST" }); enter($("#ilist")); draw(d.ideas); toast(`${d.added} new ideas added.`); }
    catch (x) { toast(x.message, true); }
    finally { idleBtn(b); }
  });
  $("#addf").addEventListener("submit", async (e) => {
    e.preventDefault();
    draw((await api(`/api/ideas/${ch.id}`, { method: "POST", body: { topic: e.target.topic.value } })).ideas);
    e.target.reset();
  });
}

// ---------------------------------------------------------------- Review list
async function viewReview() {
  const ch = currentChannel();
  let filter = sessionStorage.getItem("tp_filter") || "todo";
  $("#main").innerHTML = `
    <div class="page-head fade-up"><div><span class="kicker">Review · ${esc(ch?.name || "")}</span><h1>Your videos</h1><p>Nothing goes public until you approve it.</p></div></div>
    <div class="card section list" id="pq" style="display:none;margin-bottom:18px"></div><div class="tabs" id="ftabs"></div><div class="grid grid-3" id="rlist"></div>`;
  if (ch) drawQueue(ch.id);
  const d = await api(`/api/overview?channel=${encodeURIComponent(ch?.id || "")}`);
  state.recent = d.projects;
  const groups = {
    todo: ["To review", (p) => (p.status === "ready" && p.review === "pending") || p.status === "needs_voice"],
    working: ["In progress", (p) => BUSY.has(p.status)],
    approved: ["Approved", (p) => p.review === "approved"],
    rejected: ["Rejected", (p) => p.review === "rejected"],
    failed: ["Failed", (p) => p.status === "failed"],
    all: ["All", () => true],
  };
  const draw = () => {
    $("#ftabs").innerHTML = Object.entries(groups).map(([k, [l, f]]) => `<button class="${k === filter ? "on" : ""}" data-f="${k}">${l}<span class="count">${d.projects.filter(f).length}</span></button>`).join("");
    $$("#ftabs button").forEach((b) => b.addEventListener("click", () => { filter = b.dataset.f; sessionStorage.setItem("tp_filter", filter); draw(); enter($("#rlist")); }));
    const items = d.projects.filter(groups[filter][1]);
    $("#rlist").innerHTML = items.length ? items.map(projectCard).join("") : `<div style="grid-column:1/-1">${emptyState("review", "Nothing here", "Videos show up here as they are made.")}</div>`;
  };
  draw();
}

// ---------------------------------------------------------------- publishing order
async function drawQueue(cid, data) {
  const { queue } = data || (await api(`/api/queue/${encodeURIComponent(cid)}`));
  const box = $("#pq");
  if (!box) return;
  box.style.display = queue.length ? "" : "none";
  const part = (label, rows) => (rows.length ? `<div class="list-item"><strong>${label}</strong></div>` + rows.map((r, n) => `
    <div class="list-item"><div class="score">${n + 1}</div>
      <div class="grow"><div class="idea-topic">${esc(r.title)}</div><div class="small muted">${esc(r.local)}</div></div>
      <button class="btn btn-ghost btn-sm" data-mv="${esc(r.id)}" data-step="-1" ${n === 0 ? "disabled" : ""} aria-label="Publish earlier">▲</button>
      <button class="btn btn-ghost btn-sm" data-mv="${esc(r.id)}" data-step="1" ${n === rows.length - 1 ? "disabled" : ""} aria-label="Publish later">▼</button>
    </div>`).join("") : "");
  box.innerHTML = part("Publishing order: videos", queue.filter((r) => !r.short)) + part("Publishing order: Shorts", queue.filter((r) => r.short));
  $$("[data-mv]", box).forEach((b) => b.addEventListener("click", async () => {
    b.disabled = true;
    try { await drawQueue(cid, await api(`/api/queue/${encodeURIComponent(cid)}/${b.dataset.mv}?step=${b.dataset.step}`, { method: "POST" })); }
    catch (x) { toast(x.message, true); b.disabled = false; }
  }));
}

// ---------------------------------------------------------------- thumbnail text look (shared editor)
const LOOK_DEFAULT = { position: "left", font: "anton", effect: "outline", size: "auto", case: "upper", text_color: "#FFFFFF", accent_color: "#FFD400", box_color: "#111111", tilt: 0, bar: true };
const POS_GRID = ["top-left", "top", "top-right", "left", "center", "right", "bottom-left", "bottom", "bottom-right"];
function lookEditor(look, words = "") {
  const L = { ...LOOK_DEFAULT, ...(look || {}) };
  const sel = (name, opts) => `<select class="select" name="lk_${name}">${opts.map(([v, l]) => `<option value="${v}" ${String(L[name]) === v ? "selected" : ""}>${l}</option>`).join("")}</select>`;
  const col = (name, label) => `<label class="field">${label}<input class="input" type="color" name="lk_${name}" value="${esc(L[name])}" style="height:40px;padding:4px"></label>`;
  return `<div class="look-ed">
    <label class="field full">How should the words look? <span class="hint">describe it, then press Apply · e.g. “huge yellow words top right on a black box, slightly tilted”</span>
      <div class="row" style="flex-wrap:nowrap;align-items:stretch"><textarea class="textarea grow" name="lk_words" rows="2" maxlength="500" placeholder="e.g. clean white modern font at the bottom, the key word in red, with a soft shadow">${esc(words || "")}</textarea>
      <button type="button" class="btn btn-outline btn-sm lk-apply">${icon("spark")}Apply</button></div></label>
    <div class="look-grid">
      <div class="field"><span>Position</span><div class="pos-grid">${POS_GRID.map((p) => `<button type="button" data-pos="${p}" class="${L.position === p ? "on" : ""}" title="${p.replace("-", " ")}"><i></i></button>`).join("")}</div>
        <label class="check small" style="margin-top:6px"><input type="checkbox" name="lk_none" ${L.position === "none" ? "checked" : ""}> No text</label><input type="hidden" name="lk_position" value="${esc(L.position)}"></div>
      <div class="look-sub">
        <label class="field">Font${sel("font", [["anton", "Tall bold (classic YouTube)"], ["poppins", "Modern rounded"], ["serif", "Elegant serif"]])}</label>
        <label class="field">Effect${sel("effect", [["outline", "Black outline"], ["box", "Text on boxes"], ["glow", "Neon glow"], ["shadow", "Soft shadow"], ["plain", "Plain"]])}</label>
        <label class="field">Size${sel("size", [["auto", "As big as fits"], ["large", "Large"], ["medium", "Medium"], ["small", "Small"]])}</label>
        <label class="field">Tilt${sel("tilt", [["0", "Straight"], ["-4", "Rising"], ["4", "Falling"], ["-8", "Strong rise"]])}</label>
        ${col("text_color", "Text")}${col("accent_color", "Highlight")}${col("box_color", "Box")}
        <div class="field"><span>Options</span><label class="check small"><input type="checkbox" name="lk_upper" ${L.case === "upper" ? "checked" : ""}> CAPITALS</label><label class="check small"><input type="checkbox" name="lk_bar" ${L.bar ? "checked" : ""}> Accent bar</label></div>
      </div>
    </div></div>`;
}
function readLook(root) {
  const q = (n) => root.querySelector(`[name="lk_${n}"]`);
  return { position: q("none").checked ? "none" : q("position").value, font: q("font").value, effect: q("effect").value, size: q("size").value,
    tilt: +q("tilt").value, text_color: q("text_color").value, accent_color: q("accent_color").value, box_color: q("box_color").value,
    case: q("upper").checked ? "upper" : "normal", bar: q("bar").checked };
}
function bindLookEditor(root) {
  const ed = root.querySelector(".look-ed");
  if (!ed) return;
  const setPos = (p) => { ed.querySelector('[name="lk_position"]').value = p; ed.querySelectorAll("[data-pos]").forEach((b) => b.classList.toggle("on", b.dataset.pos === p)); ed.querySelector('[name="lk_none"]').checked = false; };
  ed.querySelectorAll("[data-pos]").forEach((b) => b.addEventListener("click", () => setPos(b.dataset.pos)));
  ed.querySelector(".lk-apply").addEventListener("click", async (e) => {
    const words = ed.querySelector('[name="lk_words"]').value.trim();
    if (!words) return toast("Describe how the words should look first.", true);
    const btn = e.currentTarget; busyBtn(btn, "Reading…");
    try {
      const L = await api("/api/thumbnail-look", { method: "POST", body: { words, base: readLook(ed) } });
      const wrap = document.createElement("div"); wrap.innerHTML = lookEditor(L, words);
      ed.replaceWith(wrap.firstElementChild); bindLookEditor(root);
      toast("Look applied below. Adjust anything, then make the thumbnail.");
    } catch (x) { toast(x.message, true); idleBtn(btn); }
  });
}

// ---------------------------------------------------------------- Project
function reportLink(source, label) {
  return /^https?:\/\//i.test(source.url || "")
    ? `<a class="link" href="${esc(source.url)}" target="_blank" rel="noopener noreferrer">${esc(label)}</a>`
    : esc(label);
}

function researchTab(b) {
  return `<div class="stack" style="overflow-wrap:anywhere">
    <section class="card pad stack">
      <span class="kicker">Original brief · ${esc(b.date)} UTC</span><h3>${esc(b.topic)}</h3>
      ${b.names.length ? `<div class="row">${b.names.map(n => `<span class="chip chip-gold">${esc(n)}</span>`).join("")}</div>` : ""}
      ${b.test ? `<p class="small">Planned experiment · ${esc(b.test)}</p>` : ""}
      <details><summary>Searches and open questions</summary>
        <div class="small muted">${[...b.queries, ...b.uncertainties].map(x => `<p>${esc(x)}</p>`).join("")}</div>
      </details>
      ${(b.warnings || []).map(w => `<p class="small">${esc(w)}</p>`).join("")}
    </section>
    ${b.evidence?.length ? `<section class="card pad stack"><h3>Claims to check</h3>
      ${b.evidence.map(x => `<div><span class="small muted">Scene ${esc(x.scene)} · ${x.ids.map(esc).join(", ")}</span><p>${esc(x.claim)}</p></div>`).join("")}
    </section>` : ""}
    <section class="card pad stack"><h3>Sources · ${b.sources.length}</h3>
      ${b.sources.length ? b.sources.map(s => `<div><div class="muted small">${esc(s.id)} · ${esc(s.publisher)} · ${esc(s.date)}</div>
        ${reportLink(s, s.title)}
        ${s.excerpt ? `<details class="small muted"><summary>Read excerpt</summary>${esc(s.excerpt)}</details>` : '<p class="small muted">Headline only</p>'}
      </div>`).join("") : '<p class="small muted">No dated matches for this search.</p>'}
    </section>
  </div>`;
}

async function viewProject(cid, pid) {
  const me = state.view;
  const live = () => me === state.view;
  let tab = "video";
  let d = await api(`/api/projects/${cid}/${pid}`);
  if (d.project.format === "short" && !d.media.video) tab = "shorts";  // a standalone Short has no long video
  let pub = null;  // publish state, loaded when the Publish tab opens
  const recorder = { rec: null, chunks: [], scene: null, t0: 0, tick: null, stream: null };

  const draw = () => {
    if (!live()) return;
    const p = d.project, s = d.summary;
    const busy = BUSY.has(p.status);
    const tabs = [["video", "Video"], ["shorts", `Shorts${d.media.shorts.length ? ` <span class="count">${d.media.shorts.length}</span>` : ""}`], ["thumb", "Thumbnail"], ["script", "Script"], ["voice", "Voice"], ["publish", "Publish"]];
    if (p.research) tabs.splice(2, 0, ["research", "Research"]);
    if (p.status === "needs_voice" && tab === "video") tab = "voice";
    $("#main").innerHTML = `
      <a class="btn btn-ghost btn-sm" href="#/review" style="margin-bottom:14px">${icon("back")}All videos</a>
      <div class="page-head fade-up">
        <div style="max-width:780px"><div class="row" style="margin-bottom:10px"><span id="pchip">${statusChip(s)}</span><span class="muted small" ${p.look_reason ? `title="${esc(p.look_reason)}"` : ""}>${esc(lookLabel(p))} · ${p.format === "short" ? "Short · " : ""}${p.style ? esc(p.style) + " style · " : ""}${p.voice_mode === "human" ? "your voice" : "AI voice"} · ${ago(p.created_at)}</span></div>
        <h1 style="font-size:clamp(24px,3.2vw,34px)">${esc(p.title || p.topic)}</h1></div>
      </div>
      ${busy ? `<div style="margin-bottom:20px">${progressCard(p)}</div>` : ""}
      ${p.cleaned ? `<div class="banner gold fade-up" style="margin-bottom:20px">${icon("info")}<div class="grow"><strong>Video files deleted to save space</strong><span class="small">${p.cleaned.reason === "rejected" ? "This video was rejected" : "Everything was posted"}, so its big files were removed on ${esc(new Date(p.cleaned.at).toLocaleDateString())} (${p.cleaned.freed_mb} MB). The title, script, thumbnail, links and stats stay. Use “Edit again from scratch” to make the files again.</span></div></div>` : ""}
      ${p.status === "failed" ? `<div class="banner bad fade-up" style="margin-bottom:20px">${icon("info")}<div class="grow"><strong>This render failed</strong><span class="small">${esc(p.detail || "")}</span></div><button class="btn btn-primary btn-sm" id="retry">${icon("refresh")}Try again</button></div>` : ""}
      ${p.status === "queued" ? `<div class="banner gold fade-up" style="margin-bottom:20px">${icon("info")}<div class="grow"><strong>Waiting in the queue</strong><span class="small">${esc(p.detail || "")}</span></div><button class="btn btn-primary btn-sm" id="trynow">${icon("refresh")}Try now</button><button class="btn btn-outline btn-sm" id="scratch">Start from scratch</button></div>` : ""}
      ${p.status === "needs_voice" ? `<div class="banner gold fade-up" style="margin-bottom:20px">${icon("mic")}<div><strong>Your turn: record the voice-over</strong><span class="small">Record each scene below (or upload files). When every scene has a tick, press “Continue”.</span></div></div>` : ""}
      <div class="split">
        <div>
          <div class="tabs">${tabs.map(([k, l]) => `<button data-t="${k}" class="${k === tab ? "on" : ""}">${l}</button>`).join("")}</div>
          <div id="tabbody"></div>
        </div>
        <aside class="stack">${sidePanel()}</aside>
      </div>`;
    $$(".tabs button[data-t]").forEach((b) => b.addEventListener("click", () => { if (tab === b.dataset.t) return; tab = b.dataset.t; if (tab === "publish") loadPub(); draw(); enter($("#tabbody")); }));
    $("#tabbody").innerHTML = tabBody();
    bind();
    if (tab === "publish") bindPub();
    if (tab === "thumb") bindThumb();
    if (busy) updateProgress(p);
  };

  const sidePanel = () => {
    const p = d.project;
    const title = p.title || "", desc = p.description || "", tags = (p.tags || []).join(", ");
    const ready = p.status === "ready";
    return `
      <div class="card pad fade-up">
        <h3 style="margin-bottom:14px">Publishing details</h3>
        <form id="metaf" class="stack">
          <label class="field">Title<input class="input" name="title" value="${esc(title)}" maxlength="100"><span class="counter" id="tcount"></span></label>
          <label class="field">Description<textarea class="textarea" name="description" rows="7">${esc(desc)}</textarea></label>
          <label class="field">Tags <span class="hint">separated by commas</span><input class="input" name="tags" value="${esc(tags)}"></label>
          <button class="btn btn-outline btn-sm" type="submit">Save details</button>
        </form>
      </div>
      ${(p.checks || []).length ? `<div class="card pad fade-up">
        <h3 style="margin-bottom:10px">Quality checks</h3>
        <div class="checks">${p.checks.map((c) => `<div class="qc qc-${esc(c.level)}"><span class="qc-dot"></span><span>${esc(c.text)}</span></div>`).join("")}</div>
        ${p.checks.some((c) => c.level !== "ok") ? `<button class="btn btn-outline btn-sm" id="askfix" style="margin-top:12px;width:100%">${icon("bot")}Ask Nuria to fix these</button>` : ""}
      </div>` : ""}
      <div class="card pad fade-up">
        <h3 style="margin-bottom:6px">Your decision</h3>
        <p class="muted small" style="margin-bottom:14px">${ready ? (p.review === "approved" ? (p.approved_by === "autopilot" ? "Approved by Autopilot (quality checks passed) and scheduled. See the Publish tab." : "Approved. The Publish tab shows when it goes up.") : "Watch it first. Approving puts it on your posting plan.") : "Available once the video is ready."}</p>
        ${p.auto_hold && p.review !== "approved" ? `<p class="small" style="margin:-6px 0 14px;color:var(--gold)">${esc(p.auto_hold)}</p>` : ""}
        <div class="row">
          <button class="btn ${p.review === "approved" ? "btn-ok" : "btn-primary"} btn-sm" data-review="approved" ${ready ? "" : "disabled"}>${icon("check")}${p.review === "approved" ? "Approved" : "Approve"}</button>
          <button class="btn btn-outline btn-sm" data-review="rejected" ${ready ? "" : "disabled"}>${icon("x")}${p.review === "rejected" ? "Rejected" : "Reject"}</button>
        </div>
        ${ready && p.review === "approved" ? `<button class="btn btn-primary btn-sm" id="gopub" style="margin-top:12px;width:100%">${icon("send")}Publish</button>` : ""}
      </div>
      <div class="card pad fade-up stack">
        <h3>More</h3>
        ${d.media.video ? `<a class="btn btn-outline btn-sm" href="${esc(dl(d.media.video))}">${icon("download")}Download video (full HD)</a>` : ""}
        ${d.media.thumbnail ? `<a class="btn btn-outline btn-sm" href="${esc(dl(d.media.thumbnail))}">${icon("download")}Download thumbnail</a>` : ""}
        <button class="btn btn-outline btn-sm" id="fresh" ${BUSY.has(p.status) ? "disabled" : ""}>${icon("refresh")}Edit again from scratch</button>
        ${(p.kind || "general") === "general" ? `<div class="row" style="gap:8px"><select class="select" id="relook" style="flex:1" aria-label="Make it again as">${LOOKS.filter(([v]) => v !== realLook(p)).map(([v, l]) => `<option value="${v}">${l}</option>`).join("")}</select>
        <button class="btn btn-outline btn-sm" id="remake" ${BUSY.has(p.status) ? "disabled" : ""}>Remake</button></div>` : ""}
        <button class="btn btn-danger btn-sm" id="del" ${BUSY.has(p.status) && p.status !== "queued" ? "disabled" : ""}>${icon("trash")}Delete video</button>
      </div>`;
  };

  const tabBody = () => {
    const m = d.media, sc = d.script, p = d.project;
    if (tab === "video") return m.video ? `<div class="player fade-up"><video src="${esc(m.preview || m.video)}" poster="${esc(m.thumbnail || "")}" controls preload="metadata" playsinline></video></div>
      <div class="row dl-row"><a class="btn btn-primary btn-sm" href="${esc(dl(m.video))}">${icon("download")}Download video</a>
      <span class="small muted">${m.preview ? "You are watching a lighter copy so it plays smoothly. The download is full HD, the same file that gets published." : "Full HD file."}</span></div>` + chaptersBlock() : emptyState("film", "Not ready yet", "The video appears here as soon as it is edited.");
    if (tab === "shorts") return m.shorts.length ? `<div class="shorts-row">${m.shorts.map((x) => `<div class="short fade-up"><video src="${esc(x.url)}" controls preload="metadata" playsinline></video><div class="t">${esc(x.title)}</div><a class="btn btn-outline btn-sm" href="${esc(dl(x.url))}">${icon("download")}Download</a></div>`).join("")}</div>` : emptyState("film", "No Shorts yet", "Each Short tells one part of the story on its own and ends with “Watch the full video”.");
    if (tab === "research" && p.research) return researchTab(p.research);
    if (tab === "thumb") return thumbTab();
    if (tab === "script") {
      if (!sc) return emptyState("idea", "Script not written yet", "");
      const o = sc.outline || {};
      return `
        ${o.best_hook ? `<div class="card hook-card fade-up" style="margin-bottom:16px"><span class="kicker">The hook</span><div class="q">${esc(o.best_hook)}</div>${o.core_question ? `<p class="muted small" style="margin-top:8px">Core question: ${esc(o.core_question)}</p>` : ""}</div>` : ""}
        <div class="card fade-up">${sc.scenes.map((x, i) => `
          <div class="scene"><div class="scene-n">${i + 1}</div><div>
            ${x.chapter ? `<div class="kicker" style="margin-bottom:4px">${esc(x.chapter)}</div>` : ""}
            <div class="scene-text">${esc(x.narration)}</div>${x.say ? `<div class="scene-say" dir="auto" title="What the voice reads">${esc(x.say)}</div>` : ""}
            <div class="scene-meta">${x.beat ? `<span class="chip">${esc(x.beat)}</span>` : ""}${x.graphic?.type ? `<span class="chip chip-gold">${esc(x.graphic.type)}${x.graphic.value ? ": " + esc(x.graphic.value) : ""}</span>` : ""}${(x.visuals || []).map((v) => `<span class="chip chip-muted">${esc(v)}</span>`).join("")}</div>
          </div></div>`).join("")}</div>`;
    }
    if (tab === "voice") return voiceTab();
    if (tab === "publish") return publishTab();
    return "";
  };

  const SRC_NAMES = { ai: "AI picture", footage: "Video frame", upload: "Your upload" };
  const thumbTab = () => {
    const m = d.media, p = d.project, ch = state.channels.find((c) => c.id === cid) || {};
    const versions = (m.thumbs || []).slice().reverse();
    const cur = versions.find((v) => v.n === p.thumb_current);
    const curText = cur ? cur.text : (d.script?.thumbnail_text || "");
    const ai = (m.thumb_ai || []).length > 0;
    const canEdit = !!m.video && !BUSY.has(p.status);
    return `
      ${m.thumbnail ? `<div class="player fade-up thumb-main" id="thmain"><img src="${esc(m.thumbnail)}" alt="Thumbnail"></div>
      <div class="row dl-row"><a class="btn btn-primary btn-sm" href="${esc(dl(m.thumbnail))}">${icon("download")}Download thumbnail</a>
        ${cur ? `<span class="small muted">${esc(SRC_NAMES[cur.source] || "Picture")}${cur.provider ? ` · ${esc(cur.provider)}` : ""}${cur.idea ? ` · “${esc(cur.idea.slice(0, 80))}”` : ""}</span>` : ""}</div>
      ${cur?.note ? `<p class="small" style="color:var(--gold);margin:-4px 0 12px">${esc(cur.note)}</p>` : ""}` : emptyState("film", "No thumbnail yet", "It is made right after the video is edited.")}
<form class="card pad fade-up" id="thf" style="margin-top:16px">
        <h3>Design the thumbnail</h3>
        <p class="muted small" style="margin:4px 0 16px">Say what the picture should show, write your words, and style them. Every version is kept below, so you can always go back.</p>
        <div class="form-grid">
          <label class="field full">Picture idea <span class="hint">optional · e.g. “a cracked piggy bank on a dark table, gold coins spilling out, red light”</span>
            <textarea class="textarea" name="idea" rows="3" maxlength="400" placeholder="Leave empty and Nuria invents one from the topic and your channel's thumbnail style">${esc(cur?.idea || "")}</textarea></label>
          <label class="field">Picture from<select class="select" name="source">
            <option value="ai" ${ai ? "" : "disabled"}>AI picture (made from the idea)${ai ? "" : " · set up in Settings"}</option>
            <option value="footage">A frame from the video</option></select></label>
          ${(m.thumb_ai || []).some((x) => x === "gemini" || x === "cloudflare") ? `<label class="check" style="align-self:end;padding-bottom:12px"><input type="checkbox" name="ai_words" ${(cur && cur.source === "ai" ? !!cur.words_in_picture : ch.thumb_ai_words !== false) ? "checked" : ""}> AI draws the words into the picture (best looking, checked for spelling)</label>` : `<p class="small muted" style="align-self:end">Tip: add a free Cloudflare account in Settings → AI pictures, and the AI draws the whole thumbnail, words included.</p>`}
          <label class="field full">Words on the thumbnail <span class="hint">any length, new lines allowed · put *stars* around words to highlight them, e.g. “Why *gold* never dies”</span>
            <textarea class="textarea" name="text" rows="2" maxlength="200">${esc(curText)}</textarea></label>
        </div>
        <h3 style="margin:20px 0 12px">Text style</h3>
        ${lookEditor(cur?.look || ch.thumb_look, cur?.look_words || "")}
        <div class="row" style="margin-top:18px">
          <button class="btn btn-primary" type="submit" id="thnew" ${canEdit ? "" : "disabled"}>${icon("spark")}Make a new picture</button>
          <button class="btn btn-outline" type="button" id="thwords" ${canEdit && cur && cur.source !== "upload" ? "" : "disabled"} title="Keep this picture, change only the words and their style">${icon("check")}Keep picture, update text</button>
          <span class="small muted" id="thmsg">${canEdit ? (ai ? "An AI picture takes about 10–60 seconds." : "") : "Available once the video is edited."}</span>
        </div>
      </form>
      <details class="pub-more fade-up" style="margin-top:16px"><summary><h3 style="display:inline">Or make it yourself in Gemini or ChatGPT</h3> <span class="muted small">Nuria writes the prompt, you upload the picture</span></summary>
      <div class="card pad chat-thumb" id="thchat" style="margin-top:12px">
        <h3>Make it yourself in Gemini or ChatGPT</h3>
        <p class="muted small" style="margin:4px 0 16px">Nuria writes the prompt: your channel's fixed thumbnail style + this video's topic + your words + the YouTube size (1280×720). You paste it into Gemini or ChatGPT, download the picture, and upload it here.</p>
        <div class="chat-steps">
          <div class="chat-step"><span class="chat-n">1</span><div class="grow">
            <label class="field">Words on the thumbnail <span class="hint">put *stars* around a word to highlight it</span>
              <textarea class="textarea" name="ctext" rows="2" maxlength="200">${esc(curText)}</textarea></label>
            <label class="field" style="margin-top:10px">Picture idea <span class="hint">optional · leave empty and Nuria suggests one</span>
              <textarea class="textarea" name="cidea" rows="2" maxlength="400" placeholder="e.g. a cracked piggy bank on a dark table, gold coins spilling out"></textarea></label>
            <div class="row" style="margin-top:12px"><button class="btn btn-primary" type="button" id="cgo">${icon("spark")}Write my prompt</button>
              <button class="btn btn-ghost btn-sm" type="button" id="cnew" title="Suggest a different picture">${icon("refresh")}Another picture idea</button></div>
            <div id="cout" style="display:none;margin-top:12px">
              <textarea class="textarea code" id="cprompt" rows="12" readonly></textarea>
              <div class="row" style="margin-top:10px"><button class="btn btn-primary" type="button" id="ccopy">${icon("copy")}Copy prompt</button></div>
            </div>
          </div></div>
          <div class="chat-step"><span class="chat-n">2</span><div class="grow">
            <p class="small" style="margin:0 0 10px">Open one, paste the prompt, send it, then download the picture it makes.</p>
            <div class="row"><a class="btn btn-outline" href="https://gemini.google.com/app" target="_blank" rel="noopener">Open Gemini</a>
              <a class="btn btn-outline" href="https://chatgpt.com/" target="_blank" rel="noopener">Open ChatGPT</a></div>
            <p class="hint small muted" style="margin-top:8px">Not happy? Tell it there, e.g. “make the words bigger” or “use a darker background”.</p>
          </div></div>
          <div class="chat-step"><span class="chat-n">3</span><div class="grow">
            <p class="small" style="margin:0 0 10px">Upload the picture. It is fitted to 1280×720 and used as this video's thumbnail.</p>
            <div class="row"><input type="file" id="cfile" accept="image/png,image/jpeg,image/webp" class="input" style="max-width:320px">
              <button class="btn btn-primary" type="button" id="cup" disabled>${icon("check")}Use this thumbnail</button></div>
          </div></div>
        </div>
      </div>
      </details>
      ${versions.length > 1 ? `<div class="fade-up" style="margin-top:20px"><h3 style="margin-bottom:10px">Versions <span class="count">${versions.length}</span></h3>
        <div class="thumb-grid">${versions.map((v) => `<button type="button" class="thumb-v ${v.n === p.thumb_current ? "on" : ""}" data-tv="${v.n}" title="${esc((SRC_NAMES[v.source] || "") + (v.idea ? ": " + v.idea : ""))}">
          <img src="${esc(v.url)}" alt="Version ${v.n}" loading="lazy"><span class="thumb-v-tag">${v.n === p.thumb_current ? "In use" : esc(SRC_NAMES[v.source] || "")}</span></button>`).join("")}</div>
        <p class="hint small muted" style="margin-top:8px">Click a version to use it. The one “In use” is what gets published.</p></div>` : ""}`;
  };

  function bindChatThumb() {
    const box = $("#thchat");
    if (!box) return;
    const ask = async (btn, newIdea) => {
      busyBtn(btn, "Writing…");
      try {
        const r = await api(`/api/projects/${cid}/${pid}/thumbnail/prompt`, { method: "POST",
          body: { text: box.querySelector("[name=ctext]").value, idea: box.querySelector("[name=cidea]").value.trim(), new_idea: newIdea } });
        $("#cprompt").value = r.prompt; $("#cout").style.display = "block";
        if (!box.querySelector("[name=cidea]").value.trim() || newIdea) box.querySelector("[name=cidea]").placeholder = "Suggested: " + r.idea;
      } catch (x) { toast(x.message, true); }
      idleBtn(btn);
    };
    $("#cgo").addEventListener("click", (e) => ask(e.currentTarget, false));
    $("#cnew").addEventListener("click", (e) => { box.querySelector("[name=cidea]").value = ""; ask(e.currentTarget, true); });
    $("#ccopy").addEventListener("click", async () => {
      const t = $("#cprompt");
      try { await navigator.clipboard.writeText(t.value); } catch { t.select(); document.execCommand("copy"); }
      toast("Prompt copied. Paste it into Gemini or ChatGPT.");
    });
    $("#cfile").addEventListener("change", () => { $("#cup").disabled = !$("#cfile").files.length; });
    $("#cup").addEventListener("click", async (e) => {
      const btn = e.currentTarget, fd = new FormData();
      fd.append("file", $("#cfile").files[0]);
      busyBtn(btn, "Uploading…");
      try {
        const r = await api(`/api/projects/${cid}/${pid}/thumbnail/upload`, { method: "POST", body: fd });
        d = await api(`/api/projects/${cid}/${pid}`);
        if (!live()) return;
        draw(); enter($("#tabbody"));
        toast(r.note || "Thumbnail added and in use.", !!r.note);
      } catch (x) { toast(x.message, true); idleBtn(btn); }
    });
  }

  function bindThumb() {
    bindChatThumb();
    const f = $("#thf");
    if (!f) return;
    const go = async (btn, newPicture) => {
      const body = { text: f.text.value, look: readLook(f), look_words: f.lk_words.value.trim(), new_picture: newPicture };
      if (f.ai_words) body.ai_words = f.ai_words.checked;
      if (newPicture) { body.idea = f.idea.value.trim(); body.source = f.source.value; }
      busyBtn(btn, newPicture ? (body.source === "ai" ? "Painting the picture…" : "Picking a frame…") : "Updating…");
      $("#thmain")?.classList.add("working");
      try {
        const r = await api(`/api/projects/${cid}/${pid}/thumbnail`, { method: "POST", body });
        d = await api(`/api/projects/${cid}/${pid}`);
        if (!live()) return;
        draw(); enter($("#tabbody"));
        toast(r.note ? r.note : "New thumbnail ready. Older versions are below.", !!r.note);
      } catch (x) { toast(x.message, true); idleBtn(btn); $("#thmain")?.classList.remove("working"); }
    };
    const curSrc = (d.media.thumbs || []).find((v) => v.n === d.project.thumb_current)?.source;
    f.source.value = !(d.media.thumb_ai || []).length || curSrc === "footage" ? "footage" : "ai";
    bindLookEditor(f);
    f.addEventListener("submit", (e) => { e.preventDefault(); go($("#thnew"), true); });
    $("#thwords").addEventListener("click", (e) => go(e.currentTarget, false));
    $$("[data-tv]").forEach((b) => b.addEventListener("click", async () => {
      if (b.classList.contains("on")) return;
      try {
        await api(`/api/projects/${cid}/${pid}/thumbnail/${b.dataset.tv}`, { method: "POST" });
        d = await api(`/api/projects/${cid}/${pid}`);
        if (live()) { draw(); toast("Thumbnail switched."); }
      } catch (x) { toast(x.message, true); }
    }));
  }

  async function loadPub() {
    try { pub = await api(`/api/projects/${cid}/${pid}/publish`); } catch (x) { toast(x.message, true); return; }
    if (tab === "publish") { $("#tabbody").innerHTML = publishTab(); bindPub(); }
    const active = pub.jobs.some((j) => j.status === "running" || (j.status === "scheduled" && new Date(j.at) <= new Date()));
    if (active && live()) { clearTimeout(state.pubTimer); state.pubTimer = setTimeout(() => live() && tab === "publish" && loadPub(), 4000); }
  }

  const TNAME = { youtube: "YouTube", instagram: "Instagram" };
  const JOBCHIP = { scheduled: ["Scheduled", "chip-gold"], running: ["Uploading", "chip-gold"], done: ["Published", "chip-ok"], failed: ["Failed", "chip-bad"], cancelled: ["Cancelled", "chip-muted"] };

  const publishTab = () => {
    if (!pub) return `<div class="skeleton" style="height:220px"></div>`;
    const ch = state.channels.find((c) => c.id === cid) || {};
    const items = Object.entries(pub.items);
    if (pub.status !== "ready" || !items.length) return emptyState("send", "Nothing to publish yet", "Publishing opens once the video is finished.");
    const taken = new Set(pub.jobs.filter((j) => ["scheduled", "running", "done"].includes(j.status)).map((j) => `${j.target}:${j.item}`));
    const yt = pub.connections.youtube, ig = pub.connections.instagram;
    const box = (target, key, on) => {
      const connected = pub.connections[target].connected, used = taken.has(`${target}:${key}`);
      if (used) return `<span class="pub-done" title="Already published or scheduled">${icon("check", 'width="13" height="13"')}${icon(target === "youtube" ? "yt" : "ig", 'width="16" height="16"')}</span>`;
      return `<label class="check" title="${connected ? TNAME[target] : "Not connected"}"><input type="checkbox" data-pt="${target}" data-pi="${esc(key)}" ${on && connected ? "checked" : ""} ${connected ? "" : "disabled"}>${icon(target === "youtube" ? "yt" : "ig", 'width="16" height="16"')}</label>`;
    };
    const conn = (t, c) => c.connected
      ? `<span class="chip chip-ok">${icon(t === "youtube" ? "yt" : "ig", 'width="13" height="13"')}${esc(c.name || TNAME[t])}</span>`
      : `<a class="chip chip-muted" href="#/channels/${esc(cid)}">${icon(t === "youtube" ? "yt" : "ig", 'width="13" height="13"')}Connect ${TNAME[t]}</a>`;
    const defAt = localNow(pub.timezone, 60);
    const hasYt = pub.jobs.some((j) => j.target === "youtube" && j.status !== "cancelled" && j.status !== "failed");
    const DN = { mon: "Mon", tue: "Tue", wed: "Wed", thu: "Thu", fri: "Fri", sat: "Sat", sun: "Sun" };
    const pl = pub.plan || {};
    const daysTxt = (pl.days || []).length === 7 ? "every day" : (pl.days || []).map((x) => DN[x]).join(", ");
    const planCard = () => `<div class="card pad fade-up plan-card">
        <div class="row" style="justify-content:space-between;align-items:flex-start;gap:16px">
          <div class="grow"><span class="kicker">Posting plan</span>
            <h3 style="margin-top:4px">Long video ${esc(daysTxt)} at ${esc(pl.time || "")} · ${pl.shorts_per_day ?? 0} Short${pl.shorts_per_day === 1 ? "" : "s"} a day</h3>
            <p class="muted small" style="margin-top:4px">${hasYt ? "This video is on the plan. Its posts are listed below." : "Puts this video in the next free long-video day, and its Shorts in the next free Short times after it."} <a class="link" href="#/channels/${esc(cid)}">Change the plan</a></p></div>
          ${hasYt ? `<span class="chip chip-ok">${icon("check", 'width="13" height="13"')}Scheduled</span>` : `<button class="btn btn-primary" id="onplan" ${pub.review === "approved" && yt.connected ? "" : "disabled"}>${icon("send")}Put on my plan</button>`}
        </div>
        ${!yt.connected ? `<p class="small" style="margin-top:10px;color:var(--gold)">Connect YouTube on the channel page first.</p>` : pub.review !== "approved" ? `<p class="small muted" style="margin-top:10px">Approve the video first (right side). Approving puts it on the plan by itself.</p>` : ""}
      </div>`;
    return `
      ${pub.review !== "approved" ? `<div class="banner gold fade-up" style="margin-bottom:16px">${icon("info")}<div><strong>Approve it first</strong><span class="small">Watch the video, then press Approve on the right. Only approved videos can be published.</span></div></div>` : ""}
      ${planCard()}
      <details class="card pad fade-up pub-more" ${hasYt ? "" : ""}><summary><h3 style="display:inline">Post at another time, or to Instagram</h3> <span class="muted small">instead of the plan</span></summary>
      <form id="pubf" style="margin-top:14px">
        <div class="row" style="justify-content:space-between;margin-bottom:14px"><span class="muted small">Pick what to post and when.</span><div class="row">${conn("youtube", yt)}${conn("instagram", ig)}</div></div>
        <div class="pub-list">${items.map(([key, it]) => `
          <div class="pub-row"><span class="chip ${it.short ? "chip-gold" : ""}" style="height:22px">${it.short ? "Short" : "Video"}</span><span class="grow small">${esc(it.title)}</span>
          ${box("youtube", key, true)}${it.short ? box("instagram", key, true) : '<span style="width:42px"></span>'}</div>`).join("")}</div>
        <div class="form-grid" style="margin-top:16px">
          <label class="field">When<select class="select" name="when"><option value="now">Now</option><option value="later">At a time I choose</option></select></label>
          <label class="field hidden" id="atwrap">Date and time <span class="hint">${esc(pub.timezone)}</span><input class="input" type="datetime-local" name="at" value="${defAt}"></label>
          <label class="field">YouTube visibility<select class="select" name="privacy">${["public", "unlisted", "private"].map((v) => `<option ${v === (ch.yt_privacy || "public") ? "selected" : ""}>${v}</option>`).join("")}</select></label>
          <label class="check full"><input type="checkbox" name="spread" checked> Release the Shorts one per day after the video (keeps the channel active)</label>
        </div>
        <div class="row" style="margin-top:16px"><button class="btn btn-primary" type="submit" ${pub.review === "approved" ? "" : "disabled"}>${icon("send")}Publish</button><span class="small muted" id="pubnote"></span></div>
      </form></details>
      ${pub.jobs.length ? `<div class="card pad fade-up" style="margin-top:16px">
        <div class="row" style="justify-content:space-between;margin-bottom:6px"><h3>Posts</h3>${pub.jobs.some((j) => j.status === "done") ? `<button class="btn btn-ghost btn-sm" id="stats">${icon("refresh")}Refresh numbers</button>` : ""}</div>
        ${pub.jobs.slice().sort((a, b) => a.at.localeCompare(b.at)).map((j) => {
          const [l, c] = JOBCHIP[j.status] || [j.status, "chip-muted"];
          const it = pub.items[j.item] || { title: j.item };
          const st = j.stats ? ` · ${j.stats.views ?? "?"} views · ${j.stats.likes ?? 0} likes` : "";
          return `<div class="job-row">
            ${icon(j.target === "youtube" ? "yt" : "ig", 'width="18" height="18"')}
            <div class="grow"><div class="small"><strong>${esc(it.title)}</strong></div>
              <div class="small muted">${j.status === "scheduled" ? `${icon("clock", 'width="12" height="12" style="display:inline;vertical-align:-1px"')} ${showTime(j.at, pub.timezone)}` : j.done_at ? showTime(j.done_at, pub.timezone) : ""}${j.privacy_used ? ` · ${esc(j.privacy_used)}` : ""}${st}</div>
              ${j.status === "running" ? `<div class="bar"><span style="width:${Math.max(4, Math.round((j.progress || 0) * 100))}%"></span></div>` : ""}
              ${j.warning ? `<div class="small" style="color:var(--gold)">${esc(j.warning)}</div>` : ""}
              ${j.error && j.status !== "done" ? `<div class="small" style="color:var(--accent)">${esc(j.error)}</div>` : ""}</div>
            <span class="chip ${c}">${j.status === "running" ? '<span class="dot pulse"></span>' : ""}${l}</span>
            ${j.url ? `<a class="btn btn-ghost btn-sm" href="${esc(j.url)}" target="_blank" rel="noopener">${icon("link")}Open</a>` : ""}
            ${j.status === "scheduled" ? `<button class="btn btn-ghost btn-sm" data-job="cancel" data-id="${j.id}">Cancel</button>` : ""}
            ${j.status === "failed" || j.status === "cancelled" ? `<button class="btn btn-ghost btn-sm" data-job="retry" data-id="${j.id}">Try again</button>` : ""}
          </div>`;
        }).join("")}</div>` : ""}`;
  };

  function bindPub() {
    $("#onplan")?.addEventListener("click", async (e) => {
      const btn = e.currentTarget; busyBtn(btn, "Scheduling…");
      try {
        const r = await api(`/api/projects/${cid}/${pid}/publish/plan`, { method: "POST" });
        toast(r.scheduled.length ? `Scheduled ${r.scheduled.length} posts. First: ${r.scheduled[0].local}.` : "Everything is already scheduled.");
        loadPub();
      } catch (x) { toast(x.message, true); idleBtn(btn); }
    });
    const f = $("#pubf");
    if (!f) return;
    f.when.addEventListener("change", () => $("#atwrap").classList.toggle("hidden", f.when.value !== "later"));
    f.addEventListener("submit", async (e) => {
      e.preventDefault();
      const picks = $$("input[data-pt]:checked", f).map((x) => ({ target: x.dataset.pt, item: x.dataset.pi }));
      if (!picks.length) return toast("Tick at least one place to publish.", true);
      const base = f.when.value === "later" ? f.at.value : localNow(pub.timezone);
      if (!base) return toast("Choose a date and time.", true);
      const shorts = Object.keys(pub.items).filter((k) => pub.items[k].short);
      const jobs = picks.map((p) => {
        const n = pub.items[p.item].short && f.spread.checked ? shorts.indexOf(p.item) + 1 : 0;
        return { ...p, privacy: f.privacy.value, at: n ? addDays(base, n) : f.when.value === "later" ? base : null };
      });
      e.submitter.disabled = true;
      try {
        pub = await api(`/api/projects/${cid}/${pid}/publish`, { method: "POST", body: { jobs } });
        toast(jobs.some((j) => !j.at) ? "Publishing now." : "Scheduled.");
        loadPub();
      } catch (x) { toast(x.message, true); e.submitter.disabled = false; }
    });
    $$("[data-job]").forEach((b) => b.addEventListener("click", async () => {
      try { pub = await api(`/api/projects/${cid}/${pid}/publish/${b.dataset.id}/${b.dataset.job}`, { method: "POST" }); loadPub(); } catch (x) { toast(x.message, true); }
    }));
    $("#stats")?.addEventListener("click", async (e) => {
      e.currentTarget.disabled = true;
      try { pub = await api(`/api/projects/${cid}/${pid}/stats`, { method: "POST" }); $("#tabbody").innerHTML = publishTab(); bindPub(); } catch (x) { toast(x.message, true); e.currentTarget.disabled = false; }
    });
  }

  const chaptersBlock = () => {
    const ch = d.project.chapters || [];
    if (ch.length < 2) return "";
    return `<div class="card pad fade-up" style="margin-top:16px"><h3 style="margin-bottom:10px">Chapters</h3>${ch.map((c) => `<button class="btn btn-ghost btn-sm" data-seek="${c.t}"><strong style="font-variant-numeric:tabular-nums">${mmss(c.t) || "0:00"}</strong>&nbsp; ${esc(c.title)}</button>`).join("")}</div>`;
  };

  const voiceTab = () => {
    const p = d.project, sc = d.script;
    if (p.voice_mode !== "human") {
      return `<div class="card pad fade-up"><h3>This video uses the AI voice</h3><p class="muted" style="margin:6px 0 16px">Want to use your own voice instead? You'll get the script to read, scene by scene. Your recordings are cleaned up automatically.</p>
        <button class="btn btn-primary" id="tohuman" ${BUSY.has(p.status) && p.status !== "queued" ? "disabled" : ""}>${icon("mic")}Use my voice</button></div>`;
    }
    if (!sc) return emptyState("mic", "The script is being written", "Your scenes to record will appear here in a moment.");
    const done = d.voice.filter((v) => v.file).length, total = d.voice.length;
    const secure = window.isSecureContext;
    return `
      <div class="card pad fade-up" style="margin-bottom:16px">
        <div class="row"><div class="grow"><h3>${done} of ${total} scenes recorded</h3><p class="muted small">Quiet room, phone or headset mic close to your mouth, calm and confident. A slip is fine: pause and repeat the line.</p></div>
        <button class="btn btn-primary" id="cont" ${done === total && !BUSY.has(p.status) ? "" : "disabled"}>${icon("arrow")}Continue</button></div>
        ${secure ? "" : `<div class="banner gold" style="margin-top:14px">${icon("info")}<div class="small">Recording in the browser needs a secure (https) address. Until that is set up, use “Upload” to send recordings from your phone's voice recorder.</div></div>`}
        ${p.status !== "needs_voice" ? `<div class="row" style="margin-top:14px"><button class="btn btn-ghost btn-sm" id="toai">${icon("bot")}Switch back to AI voice</button></div>` : ""}
      </div>
      <div class="card fade-up">${sc.scenes.map((x, i) => {
        const v = d.voice[i];
        return `<div class="voice-row" data-scene="${i + 1}">
          <div class="scene-n">${i + 1}</div>
          <div><div class="scene-text">${esc(x.narration)}</div>${v.file ? `<audio src="${esc(v.file)}" controls preload="none"></audio>` : ""}</div>
          <div class="voice-actions">
            ${v.file ? `<span class="done-tick">${icon("check")}Done</span>` : ""}
            <span class="timer hidden"></span>
            ${secure ? `<button class="btn btn-rec btn-sm" data-rec="${i + 1}">${icon("mic")}${v.file ? "Redo" : "Record"}</button>` : ""}
            <label class="btn btn-outline btn-sm" title="Upload a recording">${icon("upload")}<span class="hide-sm">Upload</span><input type="file" accept="audio/*" data-up="${i + 1}" hidden></label>
          </div></div>`;
      }).join("")}</div>`;
  };

  async function refresh() {
    const before = d.project;
    d = await api(`/api/projects/${cid}/${pid}`);
    if (!live()) return;
    const p = d.project;
    // Still working on the same video: only move the progress, so the page stays calm.
    if (BUSY.has(before.status) && BUSY.has(p.status) && $("#prog")) { updateProgress(p); $("#pchip").innerHTML = statusChip(d.summary); }
    else {
      draw();
      if (before.status !== p.status) {
        enter($("#main"));
        if (BUSY.has(p.status)) window.scrollTo({ top: 0, behavior: reduced ? "auto" : "smooth" });
        if (p.status === "ready") toast("Your video is ready.");
      }
    }
    if (tab === "publish") loadPub();
    if (!BUSY.has(p.status)) stopPoll();
  }

  async function upload(scene, blob, name) {
    const fd = new FormData();
    fd.append("file", blob, name);
    await api(`/api/projects/${cid}/${pid}/voice/${scene}`, { method: "POST", body: fd });
    toast(`Scene ${scene} saved.`);
    d = await api(`/api/projects/${cid}/${pid}`);
    draw();
  }

  async function startRec(scene, btn) {
    if (recorder.rec) { recorder.rec.stop(); return; }
    try {
      recorder.stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true } });
    } catch { toast("Microphone permission was blocked.", true); return; }
    const type = ["audio/webm;codecs=opus", "audio/webm", "audio/mp4"].find((t) => window.MediaRecorder?.isTypeSupported?.(t)) || "";
    const rec = new MediaRecorder(recorder.stream, type ? { mimeType: type } : {});
    recorder.rec = rec; recorder.chunks = []; recorder.scene = scene; recorder.t0 = Date.now();
    const timer = btn.parentElement.querySelector(".timer");
    timer.classList.remove("hidden");
    recorder.tick = setInterval(() => { const s = Math.floor((Date.now() - recorder.t0) / 1000); timer.textContent = `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`; }, 250);
    btn.classList.add("recording"); btn.innerHTML = `${icon("stop")}Stop`;
    $$("[data-rec]").forEach((b) => { if (b !== btn) b.disabled = true; });
    rec.ondataavailable = (e) => e.data.size && recorder.chunks.push(e.data);
    rec.onstop = async () => {
      clearInterval(recorder.tick);
      recorder.stream.getTracks().forEach((t) => t.stop());
      const blob = new Blob(recorder.chunks, { type: rec.mimeType || "audio/webm" });
      recorder.rec = null;
      const ext = (rec.mimeType || "").includes("mp4") ? "m4a" : "webm";
      if (blob.size < 2000) { toast("That recording was empty. Try again.", true); draw(); return; }
      try { await upload(scene, blob, `scene.${ext}`); } catch (x) { toast(x.message, true); draw(); }
    };
    rec.start(500);
  }

  function bind() {
    const tf = $("#metaf");
    const count = () => { const n = tf.title.value.length; const c = $("#tcount"); c.textContent = `${n}/100`; c.classList.toggle("over", n > 70); };
    tf.title.addEventListener("input", count); count();
    tf.addEventListener("submit", async (e) => {
      e.preventDefault();
      try {
        await api(`/api/projects/${cid}/${pid}`, { method: "PATCH", body: { title: tf.title.value, description: tf.description.value, tags: tf.tags.value.split(",") } });
        toast("Details saved.");
      } catch (x) { toast(x.message, true); }
    });
    $$("[data-review]").forEach((b) => b.addEventListener("click", async () => {
      const val = d.project.review === b.dataset.review ? "pending" : b.dataset.review;
      const r = await api(`/api/projects/${cid}/${pid}`, { method: "PATCH", body: { review: val } });
      if (val === "approved" && r.scheduled?.length) {
        const v = r.scheduled.find((x) => x.item === "video"), n = r.scheduled.filter((x) => x.item !== "video").length;
        toast(`Approved and put on your plan${v ? `: video ${v.local}` : ""}${n ? `, ${n} Short${n === 1 ? "" : "s"} after it` : ""}.`);
      } else if (val === "approved" && r.schedule_note) toast(`Approved. Not scheduled yet: ${r.schedule_note}`);
      else toast(val === "approved" ? "Approved." : val === "rejected" ? "Rejected." : "Back to review.");
      refresh();
    }));
    $("#gopub")?.addEventListener("click", () => { tab = "publish"; loadPub(); draw(); $(".tabs").scrollIntoView({ behavior: "smooth" }); });
    $("#retry")?.addEventListener("click", async () => { await api(`/api/projects/${cid}/${pid}/render`, { method: "POST" }); toast("Trying again."); refresh(); poll(refresh); });
    $("#trynow")?.addEventListener("click", async () => {
      try { await api(`/api/projects/${cid}/${pid}/render`, { method: "POST" }); toast("Trying now. Pictures already made are kept."); refresh(); poll(refresh); } catch (x) { toast(x.message, true); }
    });
    $("#scratch")?.addEventListener("click", async () => {
      if (!confirm("Start this video from scratch? The script, voice and pictures are made again, which uses more of today's free allowance.")) return;
      try { await api(`/api/projects/${cid}/${pid}/render?scratch=true`, { method: "POST" }); toast("Starting from scratch."); refresh(); poll(refresh); } catch (x) { toast(x.message, true); }
    });
    $("#fresh")?.addEventListener("click", async () => {
      if (!confirm("Edit this video again from scratch? The script, voice and footage are kept.")) return;
      try { await api(`/api/projects/${cid}/${pid}/render?fresh=true`, { method: "POST" }); toast("Queued for a fresh edit."); refresh(); poll(refresh); } catch (x) { toast(x.message, true); }
    });
    $("#remake")?.addEventListener("click", async () => {
      const look = $("#relook").value;
      if (!confirm(`Make this video again as "${lookName(look)}"? The script and voice are kept; the picture is made new.`)) return;
      try { await api(`/api/projects/${cid}/${pid}/render?look=${encodeURIComponent(look)}`, { method: "POST" }); toast(`Queued: ${lookName(look)}.`); refresh(); poll(refresh); } catch (x) { toast(x.message, true); }
    });
    $("#del")?.addEventListener("click", async () => {
      if (!confirm("Delete this video and all its files? This can't be undone.")) return;
      try { await api(`/api/projects/${cid}/${pid}`, { method: "DELETE" }); toast("Deleted."); location.hash = "#/review"; } catch (x) { toast(x.message, true); }
    });
    $$("[data-seek]").forEach((b) => b.addEventListener("click", () => { const v = $(".player video"); v.currentTime = +b.dataset.seek; v.play(); }));
    $("#tohuman")?.addEventListener("click", async () => {
      if (!confirm("Switch to your own voice? The current edit is replaced once you've recorded every scene.")) return;
      try { await api(`/api/projects/${cid}/${pid}/voice-mode?mode=human`, { method: "POST" }); tab = "voice"; toast("Getting your script ready…"); refresh(); poll(refresh); } catch (x) { toast(x.message, true); }
    });
    $("#toai")?.addEventListener("click", async () => {
      if (!confirm("Go back to the AI voice? Your recordings stay saved.")) return;
      try { await api(`/api/projects/${cid}/${pid}/voice-mode?mode=ai`, { method: "POST" }); toast("Switching to the AI voice."); refresh(); poll(refresh); } catch (x) { toast(x.message, true); }
    });
    $("#cont")?.addEventListener("click", async () => {
      try { await api(`/api/projects/${cid}/${pid}/render`, { method: "POST" }); tab = "video"; toast("Editing your video now."); refresh(); poll(refresh); } catch (x) { toast(x.message, true); }
    });
    $$("[data-rec]").forEach((b) => b.addEventListener("click", () => startRec(+b.dataset.rec, b)));
    $$("[data-up]").forEach((inp) => inp.addEventListener("change", async () => {
      const f = inp.files[0];
      if (f) { try { await upload(+inp.dataset.up, f, f.name); } catch (x) { toast(x.message, true); } }
    }));
  }

  draw();
  if (BUSY.has(d.project.status)) poll(async () => { if (!recorder.rec) await refresh(); });
}

// ---------------------------------------------------------------- analytics
const num = (n) => (n == null ? "–" : n >= 1e6 ? (n / 1e6).toFixed(1) + "M" : n >= 1e4 ? Math.round(n / 1e3) + "K" : n >= 1e3 ? (n / 1e3).toFixed(1) + "K" : String(Math.round(n)));
const DAYN = { mon: "Mon", tue: "Tue", wed: "Wed", thu: "Thu", fri: "Fri", sat: "Sat", sun: "Sun" };

async function viewAnalytics() {
  const ch = currentChannel();
  if (!ch) return (location.hash = "#/channels/new");
  const v0 = state.view;
  const draw = (a) => {
    if (v0 !== state.view) return;
    const ap = a.autopilot, last = ap.last || {};
    const subsNow = a.channel?.subscribers, first = a.history?.[0];
    const growth = first && subsNow != null ? subsNow - first.subscribers : null;
    const longs = a.videos.filter((r) => !r.short), shorts = a.videos.filter((r) => r.short);
    const avg = (rs, k) => { const xs = rs.map((r) => r[k]).filter((x) => x != null); return xs.length ? Math.round(xs.reduce((p, c) => p + c, 0) / xs.length) : null; };
    const table = (rs) => rs.length ? `<div style="overflow-x:auto"><table class="tbl"><thead><tr><th>Video</th><th>Age</th><th>Views</th><th>Per day</th><th title="Average % of the video people watched">Watched</th><th>Subs</th><th title="Views per day compared with this channel's typical video of the same kind">Score</th></tr></thead><tbody>
      ${rs.map((r) => `<tr><td class="t"><a href="${esc(r.url)}" target="_blank" rel="noopener">${esc(r.title)}</a>${r.autopilot ? ' <span class="chip chip-muted" style="height:18px">auto</span>' : ""}</td>
        <td>${r.age_days < 1 ? Math.round(r.age_days * 24) + " h" : Math.round(r.age_days) + " d"}</td><td>${num(r.views)}</td><td>${num(r.per_day)}</td>
        <td>${r.avg_view_pct != null ? Math.round(r.avg_view_pct) + "%" : "–"}</td><td>${r.subs_gained != null ? "+" + r.subs_gained : "–"}</td>
        <td>${r.score == null ? "–" : `<span class="chip ${r.score >= 1.5 ? "chip-ok" : r.score < 0.6 ? "chip-bad" : "chip-muted"}">${r.score}×</span>`}</td></tr>`).join("")}
      </tbody></table></div>` : `<p class="muted small">Nothing published yet.</p>`;
    $("#main").innerHTML = `
      <div class="page-head fade-up">
        <div><span class="kicker">Analytics · ${esc(ch.name)}</span><h1>How the channel is doing</h1><p>Numbers update every 6 hours. Every few days the AI studies them and writes lessons that the next ideas and scripts follow.</p></div>
        <button class="btn btn-outline" id="arefresh" ${a.connected ? "" : "disabled"}>${icon("refresh")}Update numbers</button>
      </div>
      ${!a.connected ? `<div class="banner gold fade-up" style="margin-bottom:16px">${icon("info")}<div><strong>Connect YouTube to see numbers</strong><span class="small">Channels → ${esc(ch.name)} → YouTube → Connect. Until then the AI learns from niche research only.</span></div></div>` : ""}
      ${a.permission_missing ? `<div class="banner gold fade-up" style="margin-bottom:16px">${icon("info")}<div><strong>Watch-time numbers are missing</strong><span class="small">Turn on the "YouTube Analytics API" in Google Cloud, then disconnect and connect YouTube again so Nuria can read how much of each video people watch.</span></div></div>` : ""}
      ${a.error ? `<div class="banner bad fade-up" style="margin-bottom:16px">${icon("info")}<div class="small">${esc(a.error)}</div></div>` : ""}
      <div class="grid grid-4 fade-up">
        ${[["Subscribers", num(subsNow), growth ? `${growth > 0 ? "+" : ""}${growth} since ${first.date}` : ""], ["Channel views", num(a.channel?.views), ""],
           ["Avg. video watched", avg(longs, "avg_view_pct") != null ? avg(longs, "avg_view_pct") + "%" : "–", "long videos"], ["Published by Nuria", `${longs.length} + ${shorts.length}`, "videos + Shorts"]]
          .map(([l, n, sub]) => `<div class="card stat"><div class="mini-bar"></div><div class="num">${n}</div><div class="label">${l}${sub ? ` · ${esc(sub)}` : ""}</div></div>`).join("")}
      </div>
      <div class="split section">
        <div class="stack">
          <div class="card pad fade-up"><div class="section-title" style="margin-bottom:8px">Long videos</div>${table(longs)}</div>
          <div class="card pad fade-up"><div class="section-title" style="margin-bottom:8px">Shorts</div>${table(shorts)}</div>
          <div class="card pad fade-up">
            <div class="section-title" style="margin-bottom:6px">Getting views in your niche <button class="btn btn-ghost btn-sm" id="aresearch">${icon("refresh")}Research now</button></div>
            <p class="muted small" style="margin-bottom:10px">${a.research ? `Recent YouTube videos for: ${a.research.queries.map(esc).join(", ")} · ${ago(a.research.at)}. The AI uses these to spot demand, never to copy.` : a.has_research_key || a.connected ? "No research yet. It runs by itself every 3 days, or press Research now." : "Add a YouTube API key in Settings (or connect YouTube) so Nuria can see what is trending in your niche."}</p>
            ${a.research?.videos?.length ? `<div class="list">${a.research.videos.slice(0, 12).map((x) => `<div class="list-item" style="padding:9px 0"><div class="grow"><a class="small" href="https://youtu.be/${esc(x.id)}" target="_blank" rel="noopener"><strong>${esc(x.title)}</strong></a><div class="small muted">${esc(x.channel)}</div></div><div class="small" style="text-align:right;white-space:nowrap"><strong>${num(x.per_day)}</strong>/day<div class="muted">${num(x.views)} views</div></div></div>`).join("")}</div>` : ""}
          </div>
        </div>
        <div class="stack">
          <div class="card pad fade-up">
            ${autopilotSwitch(ch)}
            ${ap.on ? `<p class="small" style="margin-top:8px;color:var(--text-2)">Makes a video on ${ap.days.length === 7 ? "every day" : ap.days.map((d) => DAYN[d]).join(", ")} at ${esc(ap.make_time)}.${ap.auto_publish ? ` Posts the video at ${esc(ap.post_time)} and Shorts at ${ap.short_times.map(esc).join(", ")}.` : " Videos wait for your approval."}</p>` : `<p class="muted small" style="margin-top:8px">Turn it on in the channel settings.</p>`}
            ${last.at ? `<p class="small muted" style="margin-top:6px">Last run ${esc(last.at.replace("T", " "))}${last.note ? ` · ${esc(last.note)}` : last.project ? " · started a video" : ""}</p>` : ""}
            <a class="btn btn-outline btn-sm" href="#/channels/${esc(ch.id)}" style="margin-top:12px">Autopilot settings</a>
          </div>
          <div class="card pad fade-up">
            <h3>Coming up</h3>
            ${a.upcoming.length ? `<div class="list" style="margin-top:6px">${a.upcoming.slice(0, 10).map((u) => `<div class="list-item" style="padding:8px 0"><span class="chip ${u.short ? "chip-muted" : "chip-gold"}">${u.short ? "Short" : "Video"}</span><div class="grow small"><a href="#/p/${esc(ch.id)}/${esc(u.project)}"><strong>${esc(u.title)}</strong></a><div class="muted">${esc(u.local)}${u.status === "running" ? " · uploading" : ""}</div></div></div>`).join("")}</div>` : `<p class="muted small" style="margin-top:6px">Nothing scheduled.</p>`}
          </div>
          <div class="card pad fade-up">
            <div class="row" style="justify-content:space-between"><h3>What the AI learned</h3><button class="btn btn-ghost btn-sm" id="alearn">${icon("spark")}Learn now</button></div>
            <p class="muted small" style="margin:6px 0 10px">${a.learned ? `Updated ${ago(new Date(a.learned * 1000).toISOString())}. ` : ""}Used for every new idea and script. Delete any you disagree with; your own rules always come first.${a.learn_note ? `<br><span style="color:var(--gold)">${esc(a.learn_note)}</span>` : ""}</p>
            ${a.lessons.length ? a.lessons.map((l, i) => `<div class="qc" style="margin-bottom:8px"><span class="qc-dot" style="background:${l.confidence === "high" ? "var(--ok)" : l.confidence === "low" ? "var(--muted)" : "var(--gold)"}"></span><div class="grow">${esc(l.text)}</div><button class="btn btn-ghost btn-sm" data-forget="${i}" aria-label="Delete lesson">${icon("x")}</button></div>`).join("")
              : `<p class="small muted">No lessons yet. They appear after 3 videos or Shorts have been online for 2 days.</p>`}
            ${a.directions.length ? `<div class="kicker" style="margin-top:12px">Try next</div>${a.directions.map((d) => `<div class="small" style="margin-bottom:4px">• ${esc(d)}</div>`).join("")}` : ""}
          </div>
        </div>
      </div>`;
    const act = (id, path, busy, done) => $(id)?.addEventListener("click", async (e) => {
      const b = e.currentTarget;
      busyBtn(b, busy);
      try { draw(await api(path, { method: "POST" })); toast(done); }
      catch (x) { toast(x.message, true); idleBtn(b); }
    });
    act("#arefresh", `/api/analytics/${ch.id}/refresh`, "Updating…", "Numbers updated.");
    act("#aresearch", `/api/analytics/${ch.id}/research`, "Searching YouTube…", "Research updated.");
    act("#alearn", `/api/analytics/${ch.id}/learn`, "Studying the numbers…", "Lessons updated.");
    bindAutopilotSwitch(ch, async () => draw(await api(`/api/analytics/${ch.id}`)));
    $$("[data-forget]").forEach((b) => b.addEventListener("click", async () => draw(await api(`/api/analytics/${ch.id}/lessons/${b.dataset.forget}`, { method: "DELETE" }))));
  };
  draw(await api(`/api/analytics/${ch.id}`));
}

// ---------------------------------------------------------------- Channels
async function viewChannels() {
  await loadChannels();
  frame("channels");
  connectMessage();
  $("#main").innerHTML = `
    <div class="page-head fade-up"><div><span class="kicker">Channels</span><h1>Your channels</h1><p>Each channel has its own topic, audience, tone, voice and editing style. Add one for any niche.</p></div>
    <a class="btn btn-primary" href="#/channels/new">${icon("plus")}New channel</a></div>
    <div class="grid grid-3">${state.channels.map((c) => `
      <a class="card card-link pad fade-up" href="#/channels/${esc(c.id)}">
        <div class="row" style="margin-bottom:12px"><span class="swatch" style="background:${esc(c.accent_color)}"></span><span class="kind-badge kind-${c.kind || "general"}">${icon(KIND_ICON[c.kind || "general"])}${esc(c.kind === "quiz" ? "Quiz" : c.kind === "stories" ? "Stories" : lookName(c.video_look || "auto").split(":")[0])}</span>${c.format === "shorts" ? `<span class="chip chip-light">Shorts only</span>` : ""}${c.for_kids ? `<span class="chip chip-ok">Kids</span>` : ""}<span class="chip chip-muted">${c.voice_mode === "human" ? "your voice" : "AI voice"}</span>${c.autopilot ? `<span class="chip chip-ok"><span class="dot pulse"></span>Autopilot</span>` : ""}${c.connections?.youtube.connected ? `<span class="chip" title="YouTube connected">${icon("yt", 'width="13" height="13"')}</span>` : ""}${c.connections?.instagram.connected ? `<span class="chip" title="Instagram connected">${icon("ig", 'width="13" height="13"')}</span>` : ""}</div>
        <h3>${esc(c.name)}</h3><p class="muted small" style="margin-top:4px">${esc(c.niche)}</p>
        <p class="small" style="margin-top:12px;color:var(--text-2)">${{ general: "Normal", quiz: "Quiz", stories: "Kids stories" }[c.kind || "general"]}${c.for_kids ? " · made for kids" : ""}${c.language === "hi" ? " · Hinglish" : c.language === "ur" ? " · Urdu" : ""} · ${c.format === "shorts" ? `Shorts only, ${c.daily_shorts}/day` : `${c.target_minutes} min videos · ${c.shorts_per_video} Shorts each${c.daily_shorts ? ` + ${c.daily_shorts} separate/day` : ""}`}${c.autopilot ? ` · autopilot at ${esc(c.auto_time)}` : ""}</p>
      </a>`).join("")}</div>`;
}

async function viewChannelEdit(cid) {
  const isNew = cid === "new";
  const c = isNew
    ? { name: "", niche: "", audience: "", tone: "Clear, confident, curious. Short sentences.", language: "en", rules: [], guidelines: [], target_minutes: 8, voice_mode: "ai", voice: "en-US-AndrewMultilingualNeural", voice_rate: "+5%", voice_pitch: "+0Hz", accent_color: "#FFD400", style: "documentary", video_look: "auto", kind: "general", format: "long", for_kids: false, daily_shorts: 0, quiz_topics: ["math", "geography"], story_age: "4-8", story_style: "", music_dir: "music", music_volume: 0.08, sfx_amount: "normal", shorts_per_video: 3, description_footer: "", subscribe_prompt: true, seed_keywords: [], thumb_source: "auto", thumb_ai_words: true, thumb_style: "", thumb_layout: "left", thumb_text_color: "#FFFFFF", thumb_text_look: "", thumb_look: {}, autopilot: false, auto_days: ["mon", "wed", "fri"], auto_time: "02:00", auto_publish: false, post_days: ["mon", "tue", "wed", "thu", "fri", "sat", "sun"], post_time: "18:00", shorts_per_day: 3, short_times: ["09:00", "15:00", "21:00"], yt_privacy: "public", hashtags: [] }
    : state.channels.find((x) => x.id === cid);
  if (!c) return (location.hash = "#/channels");
  connectMessage();
  const opt = (vals, cur) => vals.map(([v, l]) => `<option value="${v}" ${v === cur ? "selected" : ""}>${l}</option>`).join("");
  $("#main").innerHTML = `
    <a class="btn btn-ghost btn-sm" href="#/channels" style="margin-bottom:14px">${icon("back")}Channels</a>
    <div class="page-head fade-up"><div><span class="kicker">${isNew ? "New channel" : "Edit channel"}</span><h1>${isNew ? "Create a channel" : esc(c.name)}</h1></div></div>
    ${isNew ? "" : connectCards(c)}
    <form class="card pad fade-up" id="chf">
      <div class="field" style="margin-bottom:18px"><span>Channel type</span>
        <div class="grid grid-3" style="margin-top:8px">${KINDS.map(([v, l, d]) => `<label class="card pad kind-card"><input type="radio" name="kind" value="${v}" ${(c.kind || "general") === v ? "checked" : ""} style="display:none"><span class="kind-ic kind-${v}">${icon(KIND_ICON[v])}</span><strong>${l}</strong><span class="muted small" style="display:block;margin-top:4px">${d}</span></label>`).join("")}</div></div>
      <div class="form-grid" style="margin-bottom:18px">
        <label class="field">What the channel posts<select class="select" name="format">${opt([["long", "Long videos + Shorts"], ["shorts", "Shorts only"]], c.format || "long")}</select></label>
        <label class="check kids-check"><input type="checkbox" name="for_kids" ${c.for_kids ? "checked" : ""}><span><b>Made for kids</b><span class="hint">every upload is marked "made for kids" on YouTube (comments, the bell and personalised ads are then off)</span></span></label>
      </div>
      <div class="form-grid">
        <label class="field">Channel name<input class="input" name="name" value="${esc(c.name)}" required maxlength="60"></label>
        <label class="field">Language<select class="select" name="language">${opt(LANGS(), normLang(c.language))}</select><span class="hint" id="langhint"></span></label>
        <label class="field full">Niche<input class="input" name="niche" value="${esc(c.niche)}" required placeholder="e.g. Money, economics and financial history explained simply"></label>
        <label class="field full">Audience<input class="input" name="audience" value="${esc(c.audience)}" placeholder="Who watches, and what they want"></label>
        <label class="field full">Tone<textarea class="textarea" name="tone" rows="3">${esc(c.tone)}</textarea></label>
        <label class="field full">Rules for the writer <span class="hint">one per line, e.g. "Never give investment advice"</span><textarea class="textarea" name="rules" rows="4">${esc((c.rules || []).join("\n"))}</textarea></label>
        <label class="field full">Lessons learned <span class="hint">one per line. Every new video follows these. "Ask Nuria" adds to them when you give feedback</span><textarea class="textarea" name="guidelines" rows="4" placeholder="e.g. Thumbnails: maximum 3 words">${esc((c.guidelines || []).join("\n"))}</textarea></label>
        <label class="field" data-kinds="general">Video look<select class="select" name="video_look">${opt(CHANNEL_LOOKS, c.video_look || "auto")}</select><span class="hint">Auto picks stock footage, motion graphics or whiteboard for each video from its topic; you can still pick per video</span></label>
        <label class="field" data-kinds="general">Editing style<select class="select" name="style">${opt([["documentary", "Documentary: story explainers"], ["punchy", "Punchy: fast business style"]], c.style === "storybook" ? "documentary" : c.style)}</select></label>
        <div class="field full" data-kinds="quiz"><span>Quiz subjects</span><div class="row" style="margin-top:6px">${[["math", "Math"], ["geography", "Geography"]].map(([v, l]) => `<label class="check"><input type="checkbox" name="quiz_topic" value="${v}" ${(c.quiz_topics || ["math", "geography"]).includes(v) ? "checked" : ""}> ${l}</label>`).join("")}</div><span class="hint">every answer is worked out or taken from map data, never guessed by the AI; questions go from easy to hard</span></div>
        <label class="field" data-kinds="stories">Children's age<select class="select" name="story_age">${opt([["2-4", "2-4 (toddlers)"], ["4-8", "4-8"], ["6-10", "6-10"], ["8-12", "8-12"]], c.story_age || "4-8")}</select></label>
        <label class="field" data-kinds="stories">Picture style <span class="hint">optional; the same in every episode</span><input class="input" name="story_style" value="${esc(c.story_style || "")}" maxlength="400" placeholder="soft watercolour picture-book paintings, warm pastel colours"></label>
        <label class="field">Voice<select class="select" name="voice_mode">${opt([["ai", "AI voice (automatic)"], ["human", "My voice (I record)"]], c.voice_mode)}</select></label>
        <label class="field" data-ai-voice>Narrator voice<div class="row" style="gap:8px;flex-wrap:nowrap"><select class="select" name="voice_pick" style="flex:1"></select><button type="button" class="btn btn-ghost btn-sm" id="vplay">${icon("play")}Listen</button></div><span class="hint" id="vhint">stories are read slowly and warmly, quizzes are hosted brightly, explainers are clear</span></label>
        <label class="field" data-ai-voice data-custom-voice>AI voice name<input class="input" name="voice" value="${esc(c.voice)}"><span class="hint">any free Microsoft voice, e.g. en-GB-RyanNeural</span></label>
        <label class="field" data-ai-voice>Voice speed<input class="input" name="voice_rate" value="${esc(c.voice_rate)}"><span class="hint">e.g. +5% (quicker) or -8% (slower)</span></label>
        <label class="field" data-ai-voice>Voice pitch<input class="input" name="voice_pitch" value="${esc(c.voice_pitch || "+0Hz")}"><span class="hint">e.g. -3Hz (deeper, calmer) or +2Hz (brighter)</span></label>
        <label class="field" data-formats="long">Long video length (minutes)<input class="input" type="number" name="target_minutes" value="${c.target_minutes}" min="1" max="30" step="0.5"></label>
        <label class="field">Accent colour<input class="input" type="color" name="accent_color" value="${esc(c.accent_color)}" style="height:44px;padding:4px"></label>
        <label class="field">Music volume<input class="input" type="number" name="music_volume" value="${c.music_volume}" min="0" max="0.5" step="0.01"></label>
        <label class="field">Sound effects<select class="select" name="sfx_amount">${opt([["normal", "Normal: only on key moments"], ["light", "Light: just the big moments"], ["off", "Off: no sound effects"]], c.sfx_amount || "normal")}</select><span class="hint">plain cuts never get a sound, and the same sound is never used twice in a row</span></label>
        <div class="full card pad" style="background:var(--tile);box-shadow:none">
          <h3>Thumbnail style</h3><p class="muted small" style="margin:4px 0 14px">How every thumbnail of this channel should look. You can still change any single thumbnail on its video page, with your own idea.</p>
          <div class="form-grid">
            <label class="field full">Look and feel <span class="hint">your fixed style, written into every thumbnail prompt for Gemini / ChatGPT, so all thumbnails match</span><textarea class="textarea" name="thumb_style" rows="3" maxlength="600" placeholder="e.g. Dark moody background, one big glowing object in the middle (a coin, a chart, a banknote), red and gold colours, dramatic light, very simple">${esc(c.thumb_style || "")}</textarea></label>
            <label class="field">Picture from<select class="select" name="thumb_source">${opt([["auto", "AI picture when possible, else a video frame"], ["ai", "Always an AI picture"], ["footage", "Always a frame from the video"]], c.thumb_source || "auto")}</select></label>
            <label class="check" style="align-self:end;padding-bottom:12px"><input type="checkbox" name="thumb_ai_words" ${c.thumb_ai_words !== false ? "checked" : ""}> AI draws the words into the picture (best looking; spelling is checked, else Nuria places them)</label>
            <div class="full"><h3 style="margin:8px 0 12px;font-size:15px">Text style for every thumbnail</h3>${lookEditor(c.thumb_look, c.thumb_text_look)}</div>
          </div>
        </div>
        <label class="field full check-row" data-kinds="general"><input type="checkbox" name="subscribe_prompt" ${c.subscribe_prompt !== false ? "checked" : ""}> Show an animated subscribe button in videos <span class="hint">the voice never asks viewers to subscribe</span></label>
        <label class="field full">Description footer <span class="hint">added to every description</span><textarea class="textarea" name="description_footer" rows="2">${esc(c.description_footer)}</textarea></label>
        <div class="full card pad" style="background:var(--tile);box-shadow:none" id="planbox">
          <h3>Posting plan</h3><p class="muted small" style="margin:4px 0 14px">When things go up on YouTube. Approving a video puts it on this plan; Full autopilot follows it by itself. Times are in your timezone (Settings).</p>
          <div class="field" data-formats="long"><span>Long video goes up on</span>
            <div class="row" style="margin-top:6px">${["mon", "tue", "wed", "thu", "fri", "sat", "sun"].map((dname) => `<label class="check chip ${(c.post_days || []).includes(dname) ? "chip-solid" : "chip-muted"}" style="height:34px;padding:0 13px"><input type="checkbox" name="day" value="${dname}" ${(c.post_days || []).includes(dname) ? "checked" : ""} style="display:none">${dname[0].toUpperCase() + dname.slice(1)}</label>`).join("")}
            <button type="button" class="btn btn-ghost btn-sm" id="everyday">Whole week</button></div></div>
          <div class="form-grid" style="margin-top:14px">
            <label class="field" data-formats="long">at <input class="input" type="time" name="post_time" value="${esc(c.post_time || "18:00")}"></label>
            <label class="field" data-formats="long">Shorts from each long video <span class="hint" data-kinds="quiz">quick rounds of new questions</span><span class="hint" data-kinds="general stories">clips, each ending on "watch the full video"</span><input class="input" type="number" name="shorts_per_video" min="0" max="6" value="${c.shorts_per_video ?? 3}"></label>
            <label class="field">Separate Shorts every day <span class="hint">each made on its own, about something new</span><input class="input" type="number" name="daily_shorts" min="0" max="8" value="${c.daily_shorts ?? 0}"></label>
            <label class="field full">Shorts go up at <span class="hint">filled in for you; change them if you like</span><input class="input" name="short_times" value="${esc((c.short_times || []).join(", "))}" placeholder="09:00, 15:00, 21:00"></label>
          </div>
          <div class="plan-sum" id="plansum"></div>
        </div>
        <div class="full card pad" style="background:var(--tile);box-shadow:none">
          <div class="row"><div class="grow"><h3>Autopilot</h3><p class="muted small">Makes a new video by itself for every posting day above: it picks the best idea (from your analytics and what is trending), writes, voices and edits it, with its Shorts.</p></div>
          <label class="check"><input type="checkbox" name="autopilot" ${c.autopilot ? "checked" : ""}> On</label></div>
          <div class="form-grid" style="margin-top:14px">
            <label class="field">Start making the video at <span class="hint">takes up to an hour or two; night is good</span><input class="input" type="time" name="auto_time" value="${esc(c.auto_time)}"></label>
            <div></div>
          </div>
          <div class="check-row" style="margin-top:16px;border-top:1px solid var(--border-2);padding-top:16px;align-items:flex-start">
            <input type="checkbox" name="auto_publish" id="auto_publish" ${c.auto_publish ? "checked" : ""} style="margin-top:3px">
            <label for="auto_publish" class="grow" style="cursor:pointer"><strong style="color:var(--text)">Post automatically, no review needed</strong>
              <span class="muted small" style="display:block">When a video passes the quality checks, Nuria approves it and puts it on the posting plan. If a check fails, it waits in Videos for you instead.</span></label>
          </div>
        </div>
        <label class="field">YouTube visibility <span class="hint">default when publishing</span><select class="select" name="yt_privacy">${opt([["public", "Public"], ["unlisted", "Unlisted"], ["private", "Private"]], c.yt_privacy || "public")}</select></label>
        <label class="field">Instagram hashtags <span class="hint">separated by commas, without #</span><input class="input" name="hashtags" value="${esc((c.hashtags || []).join(", "))}" placeholder="economics, money, finance"></label>
        <label class="field full">Research keywords <span class="hint">one per line for YouTube demand and current reporting on normal channels</span><textarea class="textarea" name="seed_keywords" rows="3">${esc((c.seed_keywords || []).join("\n"))}</textarea></label>
      </div>
      <div class="row" style="margin-top:20px"><button class="btn btn-primary" type="submit">${icon("check")}${isNew ? "Create channel" : "Save changes"}</button>${isNew ? "" : `<button class="btn btn-ghost" type="button" id="delch">${icon("trash")}Delete channel</button>`}</div>
    </form>`;
  bindConnect(c);
  $("#delch")?.addEventListener("click", async () => {
    if (!confirm(`Delete "${c.name}"? Its videos, ideas, analytics and scheduled posts on this server are removed for good. Videos already on YouTube stay.`)) return;
    try {
      await api(`/api/channels/${encodeURIComponent(cid)}`, { method: "DELETE" });
      localStorage.removeItem("tp_channel"); state.channel = "";
      await loadChannels(); toast("Channel deleted."); location.hash = "#/channels";
    } catch (x) { toast(x.message, true); }
  });
  bindLookEditor($("#chf"));
  const spread = (n) => (n <= 0 ? [] : n === 1 ? ["13:00"] : [...new Set(Array.from({ length: n }, (_, i) => String(Math.round(9 + (12 * i) / (n - 1))).padStart(2, "0") + ":00"))]);
  const slots = () => {
    const f = $("#chf"), long = f.format.value === "long";
    const days = long ? $$('input[name="day"]:checked', f).length : 0;
    const perVideo = long ? Math.max(0, Math.min(6, +f.shorts_per_video.value || 0)) : 0, daily = Math.max(0, Math.min(8, +f.daily_shorts.value || 0));
    return { days, perVideo, daily, perDay: Math.min(8, daily + Math.ceil((days * perVideo) / 7)) };
  };
  const planSum = () => {
    const x = slots();
    $("#plansum").innerHTML = `${$("#chf").format.value === "long" ? `<div class="ps"><b>${x.days}</b><span>long video${x.days === 1 ? "" : "s"} a week</span></div><div class="ps"><b>${x.days * x.perVideo}</b><span>Shorts from them a week</span></div>` : ""}
      <div class="ps"><b>${x.daily * 7}</b><span>separate Shorts a week</span></div><div class="ps"><b>${x.perDay}</b><span>Shorts go up each day</span></div>
      ${$("#chf").format.value === "shorts" && !x.daily ? `<p class="small" style="color:var(--gold);grid-column:1/-1">A Shorts-only channel needs at least 1 separate Short a day.</p>` : ""}`;
  };
  const respread = () => { $("#chf").short_times.value = spread(slots().perDay).join(", "); planSum(); };
  const showKind = () => {
    const f = $("#chf"), kind = (f.querySelector('input[name="kind"]:checked') || {}).value || "general", fmt = f.format.value;
    $$("[data-kinds]", f).forEach((el) => { el.style.display = el.dataset.kinds.split(" ").includes(kind) ? "" : "none"; });
    $$("[data-formats]", f).forEach((el) => { el.style.display = el.dataset.formats === fmt ? "" : "none"; });
  };
  // ---- narrator voice: presets made for each channel type, or any voice by name
  const VGROUPS = [["stories", "Storytellers (kids stories)"], ["quiz", "Quiz hosts"], ["general", "Explainers"]];
  const kindNow = () => ($("#chf").querySelector('input[name="kind"]:checked') || {}).value || "general";
  const langNow = () => (kindNow() === "quiz" ? "en" : $("#chf").language.value);
  const presets = () => state.voices || [];
  const pLang = (x) => x.lang || "en";
  const matchPreset = (kind) => {
    const f = $("#chf"), v = f.voice.value.trim(), r = f.voice_rate.value.trim(), p = f.voice_pitch.value.trim() || "+0Hz";
    const same = presets().filter((x) => x.voice === v);
    return same.find((x) => x.rate === r && x.pitch === p && x.kinds.includes(kind)) || same.find((x) => x.rate === r && x.pitch === p) || same.find((x) => x.kinds.includes(kind)) || same[0];
  };
  const fillVoices = () => {
    const f = $("#chf"), kind = kindNow(), cur = matchPreset(kind);
    const order = [...VGROUPS].sort((a, b) => (b[0] === kind) - (a[0] === kind)), lang = langNow();
    const sel = cur && pLang(cur) === lang ? cur : null;
    f.voice_pick.innerHTML = order.map(([k, l]) => [k, l, presets().filter((x) => pLang(x) === lang && x.kinds.includes(k))]).filter(([, , xs]) => xs.length)
      .map(([k, l, xs]) => `<optgroup label="${l}${k === kind ? ": made for this channel" : ""}">${xs.map((x) => `<option value="${x.id}" ${sel && sel.id === x.id ? "selected" : ""}>${esc(x.label)}</option>`).join("")}</optgroup>`).join("")
      + `<option value="custom" ${sel ? "" : "selected"}>Another voice (type its name)</option>`;
    showVoice();
  };
  const showVoice = () => {
    const f = $("#chf"), ai = f.voice_mode.value === "ai";
    $$("[data-ai-voice]", f).forEach((el) => { el.style.display = ai ? "" : "none"; });
    $("[data-custom-voice]", f).style.display = ai && f.voice_pick.value === "custom" ? "" : "none";
  };
  const usePreset = (x) => { const f = $("#chf"); f.voice.value = x.voice; f.voice_rate.value = x.rate; f.voice_pitch.value = x.pitch; };
  // the voice always speaks the channel's language (and suits its type); a typed voice in that language is kept
  const ensureVoice = (announce) => {
    const f = $("#chf"), kind = kindNow(), lang = langNow(), cur = matchPreset(kind);
    if (cur ? (cur.kinds.includes(kind) && pLang(cur) === lang) : voiceLang(f.voice.value) === lang) return;
    const best = presets().find((p) => pLang(p) === lang && p.kinds.includes(kind)) || presets().find((p) => pLang(p) === lang);
    if (!best) return;
    usePreset(best);
    if (announce) toast(`Voice set to ${best.label.split(":")[0]}. Press Listen to hear it.`);
  };
  const langHint = () => {
    const f = $("#chf"), quiz = kindNow() === "quiz";
    if (quiz) f.language.value = "en";
    f.language.disabled = quiz;
    $("#langhint").textContent = quiz ? "quizzes are made in English for now" : LANG_HINT[f.language.value] || "";
  };
  $("#chf").language.addEventListener("change", () => { ensureVoice(true); fillVoices(); langHint(); });
  $("#chf").voice_pick.addEventListener("change", (e) => { const x = presets().find((p) => p.id === e.target.value); if (x) usePreset(x); showVoice(); });
  $("#chf").voice_mode.addEventListener("change", showVoice);
  $("#vplay").addEventListener("click", async (e) => {
    const f = $("#chf"), btn = e.currentTarget;
    const q = new URLSearchParams({ voice: f.voice.value.trim(), rate: f.voice_rate.value.trim(), pitch: f.voice_pitch.value.trim() || "+0Hz", kind: kindNow(), lang: langNow() });
    busyBtn(btn, "Loading…");
    try {
      const r = await fetch(`/api/voice-sample?${q}`, { credentials: "same-origin" });
      if (!r.ok) throw new Error(((await r.json().catch(() => ({}))).detail) || "The voice sample did not load");
      const a = new Audio(URL.createObjectURL(await r.blob()));
      await a.play();
    } catch (x) { toast(x.message, true); } finally { idleBtn(btn); }
  });
  $$('#chf input[name="kind"]').forEach((x) => x.addEventListener("change", () => {
    if (x.value === "stories" && isNew) $("#chf").for_kids.checked = true;
    langHint(); ensureVoice(true);  // a voice made for another type of channel (or language) switches
    showKind(); fillVoices();
  }));
  $("#chf").format.addEventListener("change", () => { showKind(); respread(); });
  langHint(); showKind(); fillVoices();
  $$('#chf input[name="day"]').forEach((x) => x.addEventListener("change", () => { x.parentElement.classList.toggle("chip-muted", !x.checked); x.parentElement.classList.toggle("chip-solid", x.checked); respread(); }));
  ["shorts_per_video", "daily_shorts"].forEach((n) => $("#chf")[n].addEventListener("input", respread));
  $("#everyday").addEventListener("click", () => $$('#chf input[name="day"]').forEach((x) => { x.checked = true; x.dispatchEvent(new Event("change")); }));
  planSum();
  $("#chf").addEventListener("submit", async (e) => {
    e.preventDefault();
    const f = e.target, lines = (v) => v.split("\n").map((x) => x.trim()).filter(Boolean);
    const body = {
      ...c, name: f.name.value, language: langNow(), niche: f.niche.value, audience: f.audience.value, tone: f.tone.value,
      kind: (f.querySelector('input[name="kind"]:checked') || {}).value || "general", format: f.format.value, for_kids: f.for_kids.checked,
      daily_shorts: Math.max(0, Math.min(8, +f.daily_shorts.value || 0)), quiz_topics: $$('input[name="quiz_topic"]:checked', f).map((x) => x.value),
      story_age: f.story_age.value, story_style: f.story_style.value.trim(),
      rules: lines(f.rules.value), guidelines: lines(f.guidelines.value), style: f.style.value, video_look: f.video_look.value, voice_mode: f.voice_mode.value, voice: f.voice.value.trim(), voice_rate: f.voice_rate.value.trim(), voice_pitch: f.voice_pitch.value.trim() || "+0Hz",
      target_minutes: +f.target_minutes.value, shorts_per_video: +f.shorts_per_video.value, accent_color: f.accent_color.value,
      music_volume: +f.music_volume.value, sfx_amount: f.sfx_amount.value, subscribe_prompt: f.subscribe_prompt.checked,
      thumb_style: f.thumb_style.value.trim(), thumb_source: f.thumb_source.value, thumb_ai_words: f.thumb_ai_words.checked, thumb_look: readLook(f), thumb_layout: readLook(f).position, thumb_text_color: readLook(f).text_color, thumb_text_look: f.lk_words.value.trim(), description_footer: f.description_footer.value, seed_keywords: lines(f.seed_keywords.value),
      yt_privacy: f.yt_privacy.value, hashtags: f.hashtags.value.split(",").map((x) => x.trim().replace(/^#/, "")).filter(Boolean),
      autopilot: f.autopilot.checked, post_days: $$('input[name="day"]:checked', f).map((x) => x.value), auto_time: f.auto_time.value || "02:00",
      shorts_per_day: slots().perDay,
      auto_publish: f.auto_publish.checked, post_time: f.post_time.value || "18:00",
      short_times: f.short_times.value.split(",").map((x) => x.trim()).filter(Boolean).map((x) => (x.length === 4 ? "0" + x : x)),
    };
    if (isNew) delete body.id;
    try {
      const saved = await api(isNew ? "/api/channels" : `/api/channels/${cid}`, { method: isNew ? "POST" : "PUT", body });
      toast(isNew ? "Channel created." : "Saved.");
      state.channel = saved.id; localStorage.setItem("tp_channel", saved.id);
      await loadChannels();
      location.hash = "#/channels";
    } catch (x) { toast(x.message, true); }
  });
}

function connectCards(c) {
  const keys = state.publishKeys || {};
  const card = (t, name, ic, what) => {
    const x = c.connections?.[t] || {};
    return `<div class="card pad fade-up connect-card">
      <div class="row"><span class="connect-ic">${icon(ic)}</span><div class="grow"><h3>${name}</h3>
      <p class="small muted">${x.connected ? `Connected: <strong>${esc(x.name)}</strong>` : what}</p></div>
      ${x.connected ? `<button class="btn btn-ghost btn-sm" data-disc="${t}">Disconnect</button>`
        : keys[t] ? `<button class="btn btn-primary btn-sm" data-conn="${t}">${icon("link")}Connect</button>`
        : `<a class="btn btn-outline btn-sm" href="#/settings">Add app keys first</a>`}</div></div>`;
  };
  return `<div class="grid grid-2" style="margin-bottom:20px">
    ${card("youtube", "YouTube", "yt", "Posts the video and Shorts to your YouTube channel.")}
    ${card("instagram", "Instagram", "ig", "Posts the Shorts as Reels. Needs a Professional (Creator or Business) account.")}</div>`;
}

function bindConnect(c) {
  $$("[data-conn]").forEach((b) => b.addEventListener("click", async () => {
    try { const r = await api(`/api/connect/${b.dataset.conn}/start?channel=${encodeURIComponent(c.id)}`); location.href = r.url; } catch (x) { toast(x.message, true); }
  }));
  $$("[data-disc]").forEach((b) => b.addEventListener("click", async () => {
    if (!confirm("Disconnect? Scheduled posts for this channel will fail until you connect again.")) return;
    try { await api(`/api/connect/${b.dataset.disc}?channel=${encodeURIComponent(c.id)}`, { method: "DELETE" }); await loadChannels(); toast("Disconnected."); viewChannelEdit(c.id); } catch (x) { toast(x.message, true); }
  }));
}

// ---------------------------------------------------------------- Settings
async function viewSettings() {
  const [s, sys, st] = await Promise.all([api("/api/settings"), api("/api/system"), api("/api/storage").catch(() => null)]);
  const K = [
    ["GEMINI_API_KEY", "Gemini (AI writer)", "https://aistudio.google.com/apikey", true],
    ["PIXABAY_API_KEY", "Pixabay (stock footage)", "https://pixabay.com/api/docs/", true],
    ["PEXELS_API_KEY", "Pexels (more footage)", "https://www.pexels.com/api/", false],
    ["GROQ_API_KEY", "Groq (backup AI writer)", "https://console.groq.com/keys", false],
    ["TAVILY_API_KEY", "Tavily news excerpts (uses search credits)", "https://app.tavily.com/", false],
    ["YOUTUBE_API_KEY", "YouTube Data API (research)", "https://console.cloud.google.com/apis/library/youtube.googleapis.com", false],
  ];
  $("#main").innerHTML = `
    <div class="page-head fade-up"><div><span class="kicker">Settings</span><h1>Settings</h1><p>Free keys, system health and your password.</p></div></div>
    <div class="split">
      <div class="stack">
        <form class="card pad fade-up" id="keyf">
          <h3>Free API keys</h3><p class="muted small" style="margin:4px 0 18px">Keys are stored only on your server. Saved keys show their last 4 characters.</p>
          <div class="stack">${K.map(([k, l, url, req]) => `
            <label class="field"><span class="row" style="gap:8px">${l} ${req ? '<span class="chip" style="height:20px">needed</span>' : '<span class="hint">optional</span>'}</span>
              <div class="row" style="flex-wrap:nowrap"><input class="input secret-input" type="text" name="${k}" placeholder="${esc(s.keys[k].value || "Paste key here")}" ${NOFILL}>
              ${s.keys[k].set ? `<button type="button" class="btn btn-ghost btn-sm" data-clear="${k}" title="Remove">${icon("trash")}</button>` : ""}</div>
              <a class="hint link" href="${url}" target="_blank" rel="noopener">Get a free key →</a></label>`).join("")}
            <label class="field">AI provider<select class="select" name="LLM_PROVIDER">${["auto", "gemini", "groq", "ollama"].map((v) => `<option ${s.keys.LLM_PROVIDER.value === v ? "selected" : ""}>${v}</option>`).join("")}</select><span class="hint">auto = Gemini first, Groq as backup</span></label>
          </div>
          <div class="row" style="margin-top:18px"><button class="btn btn-primary" type="submit">Save keys</button><button class="btn btn-outline" type="button" id="testai">${icon("spark")}Test AI</button><span class="small muted" id="testres"></span></div>
        </form>
        <form class="card pad fade-up" id="imgf">
          <h3>AI pictures for thumbnails</h3><p class="muted small" style="margin:4px 0 16px">For fully automatic thumbnails, add a <strong>free Cloudflare account</strong> (about 3 thumbnails a day free): <strong>dash.cloudflare.com</strong> → sign up → copy your <em>Account ID</em> (right side of the Account home) → My Profile → API Tokens → Create token → “Workers AI” template → Create. The AI draws the whole thumbnail with your words; your free Gemini key then checks the spelling, and Nuria tries again or places the words itself. Gemini pictures are used too if Google allows them on your key.</p>
          <div class="stack">
            <label class="field">Picture service<select class="select" name="IMAGE_PROVIDER">${[["auto", "auto: Gemini (if allowed), then Cloudflare"], ["gemini", "Gemini only"], ["cloudflare", "Cloudflare only"], ["pollinations", "Pollinations only"], ["off", "off: always use a video frame"]].map(([v, l]) => `<option value="${v}" ${(s.keys.IMAGE_PROVIDER?.value || "auto") === v ? "selected" : ""}>${l}</option>`).join("")}</select></label>
            ${[["CLOUDFLARE_ACCOUNT_ID", "Cloudflare account ID", false], ["CLOUDFLARE_API_TOKEN", "Cloudflare API token (Workers AI)", true], ["POLLINATIONS_API_KEY", "Pollinations key (optional, from enter.pollinations.ai)", true]].map(([k, l, sec]) => `
              <label class="field">${l}<div class="row" style="flex-wrap:nowrap"><input class="input ${sec ? "secret-input" : ""}" type="text" name="${k}" placeholder="${esc(s.keys[k]?.value || "Paste here")}" ${NOFILL}>
              ${s.keys[k]?.set ? `<button type="button" class="btn btn-ghost btn-sm" data-clear="${k}" title="Remove">${icon("trash")}</button>` : ""}</div></label>`).join("")}
          </div>
          <div class="row" style="margin-top:18px"><button class="btn btn-primary" type="submit">Save picture settings</button><button class="btn btn-outline" type="button" id="testpic">${icon("spark")}Test pictures</button><span class="small muted" id="testpicres"></span></div>
          <img id="testpicimg" alt="Test picture" style="display:none;margin-top:14px;width:100%;max-width:420px;border-radius:12px">
        </form>
        <form class="card pad fade-up" id="pubkf">
          <h3>Publishing</h3><p class="muted small" style="margin:4px 0 16px">Your own free Google and Instagram “apps” let Nuria post for you. Follow <strong>docs/CONNECT-ACCOUNTS.md</strong> in your GitHub repository, step by step. Then connect each channel on its Channels page.</p>
          ${s.publishing.public_problem ? `<div class="banner gold" style="margin-bottom:14px">${icon("info")}<div class="small">${esc(s.publishing.public_problem)} Connecting works only from your https:// address.</div></div>` : ""}
          <div class="stack">
            <div class="field"><span>Redirect URIs <span class="hint">paste these into Google and Meta exactly</span></span>
              ${Object.entries(s.publishing.redirect).map(([t, u]) => `<div class="row" style="flex-wrap:nowrap"><span class="chip" style="min-width:86px">${t === "youtube" ? "Google" : "Instagram"}</span><code class="code grow">${esc(u)}</code><button type="button" class="btn btn-ghost btn-sm" data-copy="${esc(u)}" title="Copy">${icon("copy")}</button></div>`).join("")}</div>
            ${[["GOOGLE_CLIENT_ID", "Google client ID", false], ["GOOGLE_CLIENT_SECRET", "Google client secret", true], ["INSTAGRAM_APP_ID", "Instagram app ID", false], ["INSTAGRAM_APP_SECRET", "Instagram app secret", true]].map(([k, l, sec]) => `
              <label class="field">${l}<div class="row" style="flex-wrap:nowrap"><input class="input ${sec ? "secret-input" : ""}" type="text" name="${k}" placeholder="${esc(s.keys[k].value || "Paste here")}" ${NOFILL}>
              ${s.keys[k].set ? `<button type="button" class="btn btn-ghost btn-sm" data-clear="${k}" title="Remove">${icon("trash")}</button>` : ""}</div></label>`).join("")}
            <div class="hint small">Videos go up with the privacy you pick when publishing. If YouTube keeps one private anyway, the publish job says so.</div>
          </div>
          <div class="row" style="margin-top:18px"><button class="btn btn-primary" type="submit">Save publishing settings</button></div>
        </form>
        ${st ? `<form class="card pad fade-up" id="stf">
          <h3>Storage</h3><p class="muted small" style="margin:4px 0 14px">Videos live on your server until they are posted. After that YouTube keeps them, so Nuria deletes the big video files by itself (title, script, thumbnail, links and stats stay). Edit pieces are deleted right after each edit, and old stock clips are trimmed.</p>
          ${st.low ? `<div class="banner gold" style="margin-bottom:14px">${icon("info")}<div class="small">The server is low on space (${st.free_gb} GB free).${st.stopped ? " Autopilot is paused until space is freed." : " Nuria is deleting posted videos right away."}</div></div>` : ""}
          <div class="store-bar"><span style="width:${Math.min(100, Math.round(100 * (1 - st.free_gb / Math.max(1, st.total_gb))))}%"></span></div>
          <p class="small" style="margin:8px 0 14px"><strong>${st.free_gb} GB free</strong> of ${st.total_gb} GB · your videos ${st.videos_gb} GB · stock clips ${st.stock_gb} GB</p>
          ${st.plan && st.plan.channels.length ? `<div class="plan-sum" style="margin:0 0 14px">${st.plan.channels.map((c) => `<div class="ps"><b>${c.gb} GB</b><span>${esc(c.channel)}: ${c.long_week} long + ${c.shorts_week} Shorts a week</span></div>`).join("")}</div>
          <p class="small ${st.plan.total_gb > st.total_gb * 0.8 ? "" : "muted"}" style="margin:-4px 0 14px;${st.plan.total_gb > st.total_gb * 0.8 ? "color:var(--gold)" : ""}">Your channel plans keep about <strong>${st.plan.videos_gb} GB</strong> of videos at a time; with the stock clips and the system that is about ${st.plan.total_gb} GB of the server's ${st.total_gb} GB${st.plan.total_gb > st.total_gb * 0.8 ? ". That is tight: delete files sooner after posting, or post fewer videos." : ". Plenty of room."}</p>` : ""}
          <div class="row" style="flex-wrap:nowrap"><label class="field grow">Delete video files after posting<select class="select" name="keep_days">${st.choices.map((n) => `<option value="${n}" ${n === st.keep_days ? "selected" : ""}>${n === 0 ? "Never (keep everything)" : n === 1 ? "1 day after all posts are up" : `${n} days after all posts are up`}</option>`).join("")}</select></label></div>
          <div class="row" style="margin-top:14px"><button class="btn btn-outline" type="submit">Save</button><button class="btn btn-ghost" type="button" id="cleannow">${icon("trash")}Clean up now</button><span class="small muted" id="cleanres"></span></div>
        </form>` : ""}
        <form class="card pad fade-up" id="tzf">
          <h3>Timezone</h3><p class="muted small" style="margin:4px 0 14px">Autopilot times use this timezone.</p>
          <div class="row" style="flex-wrap:nowrap"><input class="input" name="tz" list="tzlist" value="${esc(s.timezone)}">
          <datalist id="tzlist">${(Intl.supportedValuesOf ? Intl.supportedValuesOf("timeZone") : []).map((z) => `<option value="${z}">`).join("")}</datalist>
          <button class="btn btn-outline" type="submit">Save</button></div>
          ${s.timezone === "UTC" && Intl.DateTimeFormat().resolvedOptions().timeZone !== "UTC" ? `<p class="small" style="margin-top:10px">Your device is on <strong>${esc(Intl.DateTimeFormat().resolvedOptions().timeZone)}</strong>. <button type="button" class="link" id="usetz">Use it</button></p>` : ""}
        </form>
        <form class="card pad fade-up" id="pwf">
          <h3>Change password</h3>
          <div class="form-grid" style="margin-top:14px">
            <label class="field">Current password<input class="input" type="password" name="current" required autocomplete="current-password"></label>
            <label class="field">New password<input class="input" type="password" name="new" minlength="8" required autocomplete="new-password"></label>
          </div>
          <div class="row" style="margin-top:16px"><button class="btn btn-outline" type="submit">Change password</button></div>
        </form>
      </div>
      <aside class="stack">
        <div class="card pad fade-up"><h3 style="margin-bottom:8px">System check</h3>${sys.checks.map((c) => `
          <div class="check-row"><span class="tick ${c.ok ? "ok" : c.required ? "no" : "opt"}">${icon(c.ok ? "check" : "x")}</span><span class="grow small">${esc(c.name)}${c.note ? `<br><span class="muted">${esc(c.note)}</span>` : ""}</span>${!c.ok && !c.required ? '<span class="hint small muted">optional</span>' : ""}</div>`).join("")}
          <p class="small muted" style="margin-top:12px">Disk: ${sys.disk.free_gb} GB free of ${sys.disk.total_gb} GB · v${esc(sys.version)}</p></div>
        <div class="card pad fade-up"><h3>Account</h3><p class="muted small" style="margin:4px 0 14px">Signed in as <strong>${esc(s.account.name)}</strong> (${esc(s.account.id)}). Everything you see belongs to this account only.</p><button class="btn btn-outline btn-sm" id="logout">${icon("logout")}Log out</button></div>
      </aside>
    </div>`;
  $("#keyf").addEventListener("submit", async (e) => {
    e.preventDefault();
    const keys = {};
    K.forEach(([k]) => { const v = e.target[k].value.trim(); if (v) keys[k] = v; });
    keys.LLM_PROVIDER = e.target.LLM_PROVIDER.value;
    try { await api("/api/settings", { method: "PUT", body: { keys } }); toast("Keys saved."); viewSettings(); } catch (x) { toast(x.message, true); }
  });
  $$("[data-clear]").forEach((b) => b.addEventListener("click", async () => {
    if (!confirm("Remove this key?")) return;
    await api("/api/settings", { method: "PUT", body: { keys: { [b.dataset.clear]: null } } });
    toast("Key removed."); viewSettings();
  }));
  $("#testai").addEventListener("click", async (e) => {
    e.currentTarget.disabled = true; $("#testres").textContent = "Testing…";
    const r = await api("/api/system/test-ai", { method: "POST" });
    $("#testres").textContent = r.message; $("#testres").style.color = r.ok ? "var(--ok)" : "var(--accent)";
    e.currentTarget.disabled = false;
  });
  $("#testpic").addEventListener("click", async (e) => {
    const b = e.currentTarget; b.disabled = true; $("#testpicres").textContent = "Making a test picture… (up to a minute)";
    try {
      const r = await api("/api/system/test-picture", { method: "POST" });
      $("#testpicres").textContent = r.message; $("#testpicres").style.color = r.ok ? "var(--ok)" : "var(--accent)";
      const im = $("#testpicimg"); if (r.image) { im.src = r.image; im.style.display = "block"; } else im.style.display = "none";
    } catch (x) { $("#testpicres").textContent = x.message; }
    b.disabled = false;
  });
  $("#stf")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    try { await api("/api/settings", { method: "PUT", body: { keep_days: Number(e.target.keep_days.value) } }); toast("Storage setting saved."); } catch (x) { toast(x.message, true); }
  });
  $("#cleannow")?.addEventListener("click", async (e) => {
    const b = e.currentTarget; busyBtn(b, "Cleaning…");
    try { const r = await api("/api/storage/clean", { method: "POST" }); $("#cleanres").textContent = `Freed ${r.freed_mb} MB. ${r.free_gb} GB free now.`; }
    catch (x) { toast(x.message, true); }
    idleBtn(b);
  });
  $("#imgf").addEventListener("submit", async (e) => {
    e.preventDefault();
    const keys = { IMAGE_PROVIDER: e.target.IMAGE_PROVIDER.value };
    ["CLOUDFLARE_ACCOUNT_ID", "CLOUDFLARE_API_TOKEN", "POLLINATIONS_API_KEY"].forEach((k) => { const v = e.target[k].value.trim(); if (v) keys[k] = v; });
    try { await api("/api/settings", { method: "PUT", body: { keys } }); toast("Picture settings saved."); viewSettings(); } catch (x) { toast(x.message, true); }
  });
  $("#pubkf").addEventListener("submit", async (e) => {
    e.preventDefault();
    const keys = {};
    ["GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET", "INSTAGRAM_APP_ID", "INSTAGRAM_APP_SECRET"].forEach((k) => { const v = e.target[k].value.trim(); if (v) keys[k] = v; });
    try { await api("/api/settings", { method: "PUT", body: { keys } }); await loadChannels(); toast("Publishing settings saved."); viewSettings(); } catch (x) { toast(x.message, true); }
  });
  $$("[data-copy]").forEach((b) => b.addEventListener("click", async () => {
    try { await navigator.clipboard.writeText(b.dataset.copy); toast("Copied."); } catch { toast("Select the text and copy it.", true); }
  }));
  const saveTz = async (tz) => { try { await api("/api/settings", { method: "PUT", body: { timezone: tz } }); toast(`Timezone set to ${tz}.`); viewSettings(); } catch (x) { toast(x.message, true); } };
  $("#tzf").addEventListener("submit", (e) => { e.preventDefault(); saveTz(e.target.tz.value.trim()); });
  $("#usetz")?.addEventListener("click", () => saveTz(Intl.DateTimeFormat().resolvedOptions().timeZone));
  $("#pwf").addEventListener("submit", async (e) => {
    e.preventDefault();
    try { await api("/api/password", { method: "POST", body: { current: e.target.current.value, new: e.target.new.value } }); toast("Password changed. Other devices were logged out."); e.target.reset(); }
    catch (x) { toast(x.message, true); }
  });
  $("#logout").addEventListener("click", async () => { await api("/api/logout", { method: "POST" }); location.hash = "#/"; boot(); });
}

boot().catch((e) => { app.innerHTML = `<div class="auth"><div class="card pad">Can't reach the server: ${esc(e.message)}</div></div>`; });


// ---------------------------------------------------------------- Ask Nuria (assistant)
// A chat that can change the channel and the open video. It only *proposes* changes from a fixed
// list; nothing happens until you press Apply.
const chat = { open: false, busy: false, log: JSON.parse(sessionStorage.getItem("tp_chat") || "[]") };
const saveChat = () => sessionStorage.setItem("tp_chat", JSON.stringify(chat.log.slice(-40)));

function chatTarget() {
  const h = (location.hash || "").split("?")[0];
  let m = h.match(/^#\/p\/([\w.-]+)\/([\w.-]+)$/);
  if (m) return { channel: m[1], project: m[2], label: "this video and its channel" };
  m = h.match(/^#\/channels\/([\w.-]+)$/);
  if (m && m[1] !== "new") return { channel: m[1], project: null, label: "this channel" };
  const c = currentChannel();
  return { channel: c?.id || null, project: null, label: c ? `channel “${c.name}”` : "by Nuria" };
}

function mountAssistant() {
  if ($("#asst")) return;
  document.body.insertAdjacentHTML("beforeend", `
    <aside class="asst" id="asst" aria-label="Ask Nuria" hidden>
      <header class="asst-head"><div><b>Ask Nuria</b><div class="small muted" id="asst-ctx"></div></div>
        <div class="row" style="gap:6px"><button class="btn btn-outline btn-sm" id="asst-wish" title="Things Nuria cannot do yet">Wish list</button>
        <button class="btn btn-outline btn-sm" id="asst-clear" title="Start a new conversation">New</button>
        <button class="btn btn-outline btn-sm" id="asst-close" aria-label="Close">${icon("x")}</button></div></header>
      <div class="asst-log" id="asst-log"></div>
      <form class="asst-form" id="asst-form"><textarea class="textarea" id="asst-in" rows="2" placeholder="e.g. Scene 4 sounds robotic. Or: make thumbnails bolder with fewer words"></textarea>
        <button class="btn btn-primary btn-sm" type="submit">${icon("send")}Send</button></form>
    </aside>`);
  $("#asst-close").addEventListener("click", () => toggleAssistant(false));
  $("#asst-clear").addEventListener("click", () => { chat.log = []; saveChat(); drawChat(); });
  $("#asst-wish").addEventListener("click", showWishlist);
  $("#asst-form").addEventListener("submit", (e) => { e.preventDefault(); sendChat($("#asst-in").value); });
  $("#asst-in").addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); sendChat($("#asst-in").value); } });
  document.addEventListener("click", (e) => {
    if (e.target.closest("#askfix")) {
      toggleAssistant(true);
      sendChat("Look at the quality checks of this video and fix what you can.");
    }
  });
  window.addEventListener("hashchange", () => chat.open && drawChat());
}

function toggleAssistant(on) {
  chat.open = on;
  const panel = $("#asst");
  $("#asst-fab")?.setAttribute("aria-expanded", String(on));
  clearTimeout(panel._t);
  document.body.classList.toggle("asst-on", on);
  if (on) {
    panel.hidden = false;
    requestAnimationFrame(() => requestAnimationFrame(() => panel.classList.add("open")));
    drawChat(); setTimeout(() => $("#asst-in").focus(), 250);
  } else {
    panel.classList.remove("open");
    panel._t = setTimeout(() => { if (!chat.open) panel.hidden = true; }, reduced ? 0 : 280);
  }
}

function drawChat() {
  const t = chatTarget();
  $("#asst-ctx").textContent = `Talking about ${t.label}`;
  const box = $("#asst-log");
  if (!chat.log.length) {
    box.innerHTML = `<div class="asst-hello"><p>Tell me what to change, like you would tell an editor. I can:</p>
      <ul><li>fix this video: re-record scenes, rewrite lines, new footage, thumbnail, title</li>
      <li>change the channel: style, voice, colours, length</li>
      <li>remember your feedback so every future video follows it</li></ul>
      <p class="small muted">I always show what I will change first. Nothing happens until you press Apply.</p></div>`;
  } else {
    box.innerHTML = chat.log.map((m, i) => m.role === "user"
      ? `<div class="msg me">${esc(m.text)}</div>`
      : `<div class="msg ai">${esc(m.text).replace(/\n/g, "<br>")}
          ${(m.actions || []).length ? `<div class="acts">${m.actions.map((a, j) => `<label class="act"><input type="checkbox" data-m="${i}" data-a="${j}" ${m.applied ? "disabled" : "checked"}><span>${esc(a.label)}</span></label>`).join("")}
          ${m.applied ? `<div class="small ${m.applied.errors?.length ? "" : "muted"}">${m.applied.errors?.length ? "Some changes failed: " + esc(m.applied.errors.join("; ")) : "Applied."}${m.applied.rerender ? " The video is being edited again; watch the progress on the video page." : ""}</div>`
            : `<button class="btn btn-primary btn-sm" data-apply="${i}">${icon("check")}Apply</button>`}</div>` : ""}</div>`).join("")
      + (chat.busy ? `<div class="msg ai"><span class="dots"><i></i><i></i><i></i></span></div>` : "");
  }
  $$("[data-apply]", box).forEach((b) => b.addEventListener("click", () => applyChat(+b.dataset.apply, b)));
  box.scrollTop = box.scrollHeight;
}

async function sendChat(text) {
  text = (text || "").trim();
  if (!text || chat.busy) return;
  const t = chatTarget();
  const history = chat.log.map((m) => ({ role: m.role, text: m.text }));
  chat.log.push({ role: "user", text });
  chat.busy = true; $("#asst-in").value = ""; saveChat(); drawChat();
  try {
    const r = await api("/api/assistant/ask", { method: "POST", body: { message: text, history, channel: t.channel, project: t.project } });
    chat.log.push({ role: "ai", text: r.reply, actions: r.actions, target: t });
  } catch (x) {
    chat.log.push({ role: "ai", text: "Sorry, that did not work: " + x.message, actions: [] });
  } finally { chat.busy = false; saveChat(); drawChat(); }
}

async function applyChat(i, btn) {
  const m = chat.log[i];
  const picked = m.actions.filter((_, j) => $(`[data-m="${i}"][data-a="${j}"]`)?.checked);
  if (!picked.length) return toast("Tick at least one change.", true);
  btn.disabled = true;
  try {
    const r = await api("/api/assistant/apply", { method: "POST", body: { actions: picked, channel: m.target?.channel, project: m.target?.project } });
    m.applied = r; saveChat(); drawChat();
    toast(r.errors.length ? "Applied, with some problems." : "Applied.", !!r.errors.length);
    await loadChannels();
    route();
  } catch (x) { toast(x.message, true); btn.disabled = false; }
}

async function showWishlist() {
  try {
    const r = await api("/api/assistant/wishlist");
    chat.log.push({ role: "ai", text: r.items.length
      ? "Things you asked for that Nuria cannot do yet (show this list to whoever improves Nuria):\n" + r.items.map((x) => "• " + x.text).join("\n")
      : "The wish list is empty. When you ask for something Nuria cannot do yet, I note it there.", actions: [] });
    saveChat(); drawChat();
  } catch (x) { toast(x.message, true); }
}

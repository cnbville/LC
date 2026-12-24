// Interactive Polyglot client. Plain JS, no build step. Showtime design system.
const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const token = new URLSearchParams(location.search).get("token") || localStorage.getItem("pg_token") || "";
if (token) localStorage.setItem("pg_token", token);

const state = {
  learner: JSON.parse(localStorage.getItem("pg_learner") || "null"),
  session: null, startedAt: null, mode: "lesson",
  busy: false, view: "learn", stats: { done: 0, right: 0, hints: 0 }, kind: "", step: "", rung: 0,
  profile: null, itemFilter: "all",
};

async function api(path, opts = {}) {
  const res = await fetch(path, {
    method: opts.method || "GET",
    headers: { "Content-Type": "application/json", ...(token ? { "X-Access-Token": token } : {}) },
    body: opts.body ? JSON.stringify(opts.body) : undefined,
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.detail || res.statusText);
  return data;
}
const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; };
const pct = (x) => (x == null ? "–" : Math.round(x * 100) + "%");
const nice = (s) => s.replaceAll("_", " ");

// ------------------------------------------------------------------ navigation
function show(view) {
  state.view = view;
  $$(".view").forEach((v) => (v.hidden = true));
  const hasLearner = !!state.learner;
  $("#tabs").hidden = !hasLearner;
  $("#who").hidden = !hasLearner;
  $$("#tabs button").forEach((b) => b.setAttribute("aria-selected", String(b.dataset.view === view)));
  if (!hasLearner) { $("#view-pick").hidden = false; loadLearners(); return; }
  if (view === "learn") {
    if (state.session) $("#view-session").hidden = false;
    else { $("#view-home").hidden = false; loadHome(); }
  }
  if (view === "progress") { $("#view-progress").hidden = false; loadProgress(); }
  if (view === "material") { $("#view-material").hidden = false; loadContent(); }
}
$$("#tabs button").forEach((b) => (b.onclick = () => show(b.dataset.view)));
$$("[data-go]").forEach((b) => (b.onclick = () => show(b.dataset.go)));
$("#who").onclick = () => {
  if (state.session && !confirm("Switch learner? This session stays open and picks up next time.")) return;
  state.learner = null; state.session = null; localStorage.removeItem("pg_learner"); show("learn");
};

function setLearner(l) {
  state.learner = l;
  localStorage.setItem("pg_learner", JSON.stringify(l));
  $("#who-name").textContent = l.name;
  $("#who-level").textContent = l.placed ? `Level ${l.level}` : "New";
}

// ------------------------------------------------------------------ who is learning
async function loadLearners() {
  const list = await api("/api/learners");
  const box = $("#learners");
  box.innerHTML = "";
  list.forEach((l, i) => {
    const b = el("button", "st-row");
    b.append(el("span", "st-row-num", String(i + 1)), el("span", "st-row-thumb"));
    const who = el("span"); who.append(el("b", "", l.name), el("small", "", l.placed ? `Level ${l.level} of 10` : "Not placed yet"));
    const col = el("span", "st-row-col"); col.append("Continue ", el("b", "", "→"));
    b.append(who, col);
    b.onclick = () => { setLearner(l); resumeOrHome(); };
    box.appendChild(b);
  });
}
$("#new-learner").onsubmit = async (e) => {
  e.preventDefault();
  const f = e.target;
  try {
    const l = await api("/api/learners", { method: "POST", body: {
      name: f.name.value.trim(), support_language: f.support_language.value,
      interests: f.interests.value.split(",").map((s) => s.trim()).filter(Boolean) } });
    f.reset();
    setLearner({ ...l, placed: false, level: 0 });
    startSession();
  } catch (err) { alert(err.message); }
};

// ------------------------------------------------------------------ home
async function loadHome() {
  const p = await api(`/api/learners/${state.learner.id}/profile`);
  state.profile = p;
  setLearner({ ...state.learner, placed: p.placed, level: p.level });
  $("#home-name").textContent = p.name;
  $("#home-num").textContent = p.placed ? Math.round(p.level) : "0";
  $("#home-pill").textContent = p.placed ? `Level ${p.level} of 10` : "First session";
  $("#home-pill").className = "st-pill" + (p.due_count ? " live" : "");
  const lang = { en: "English", nl: "Dutch", es: "Spanish" }[p.support_language] || p.support_language;
  $("#home-meta").textContent = `Papiamentu · Curaçao · explanations in ${lang}`;
  $("#home-line").textContent = !p.placed
    ? "No test. The first session starts easy and climbs fast until it finds where you are."
    : p.due_count
      ? `${p.due_count} ${p.due_count === 1 ? "word is" : "words are"} due to come back, hidden in new scenes. ${p.in_progress_count} more in progress.`
      : `${p.in_progress_count} words and patterns in progress, ${p.mastered_count} mastered. New scenes are ready.`;
  $("#start-label").textContent = p.placed ? "Start session" : "Find my level";

  const tiles = $("#home-tiles"); tiles.innerHTML = "";
  [[p.mastered_count, "Mastered"], [p.in_progress_count, "In progress"], [pct(p.success_rate), "Got right, last 20"],
   [p.hint_dependence, "Hints per word"], [p.minutes_total + "m", "Time spent"]]
    .forEach(([v, k]) => { const d = el("div"); d.append(el("b", "", String(v)), el("small", "", k)); tiles.appendChild(d); });

  const recent = $("#home-recent"); recent.innerHTML = "";
  const items = [...p.items].filter((i) => !i.from_placement).slice(0, 6);
  $("#recent-note").textContent = items.length ? "" : "nothing yet";
  items.forEach((it, i) => {
    const li = el("li", i === 0 ? "now" : "");
    li.append(el("span", "n", String(i + 1)), el("span", "st-mark", it.form.slice(0, 2).toUpperCase()));
    const t = el("span"); t.append(el("b", "", it.form), el("small", "", it.gloss)); li.append(t);
    li.append(el("span", "st-pill" + (it.mastered ? " good" : ""), it.mastered ? "Mastered" : pct(it.mastery)));
    recent.appendChild(li);
  });
  $("#home-recent-empty").hidden = items.length > 0;
  renderStrategy($("#home-strategy"), p.strategy, 4);
  $("#home-strategy-note").textContent = p.sessions < 10
    ? "These start at research defaults. After two weeks the tutor starts testing small variations and keeps what works for you."
    : "Each bar is how well that way of teaching has worked when words came back days later.";
}

function renderStrategy(box, strategy, limit) {
  box.innerHTML = "";
  Object.entries(strategy).slice(0, limit ?? 99).forEach(([dial, arms]) => {
    const best = Object.entries(arms).sort((a, b) => b[1].mean - a[1].mean)[0];
    const m = el("div", "st-meter thin");
    m.append(el("span", "", nice(dial)));
    const t = el("span", "t"); const i = el("i"); i.style.width = Math.round(best[1].mean * 100) + "%"; t.append(i);
    m.append(t, el("b", "", nice(best[0])));
    box.appendChild(m);
  });
}

// ------------------------------------------------------------------ live session
const STEPS = {
  new: [["gist", "Get the gist", "What is going on?"], ["puzzle", "Work it out", "What does the new bit do?"],
        ["transfer", "Try it on something new", "Does your rule hold?"], ["use", "Use it", "Say it yourself"], ["later", "Comes back later", "In a new scene, days from now"]],
  check: [["check", "Quick check", "Something from before, in a new place"], ["later", "Next check", "Further out if you get it"]],
  probe: [["probe", "Finding your level", "Answer what you can. 'No idea' is fine"]],
};

function renderLoop() {
  const kind = state.kind || "new";
  const steps = STEPS[kind] || STEPS.new;
  $("#ep-title").textContent = kind === "check" ? "From earlier" : kind === "probe" ? "Placement" : "New word";
  $("#ep-kind").textContent = kind === "probe" ? "no test, just a start" : "";
  const idx = steps.findIndex(([k]) => k === state.step);
  const box = $("#steps"); box.innerHTML = "";
  steps.forEach(([k, name, sub], i) => {
    const li = el("li", i < idx ? "done" : i === idx ? "now" : "future");
    li.append(el("span", "n", i < idx ? "✓" : String(i + 1)));
    const t = el("span"); t.append(el("b", "", name), el("small", "", sub)); li.append(t);
    li.append(i === idx ? el("span", "st-pill live", "Now") : el("span"));
    box.appendChild(li);
  });
  const r = $("#rungs"); r.innerHTML = "";
  for (let i = 0; i < 6; i++) r.append(el("i", i < state.rung ? "on" : ""));
  $("#s-done").textContent = state.stats.done;
  $("#s-right").textContent = state.stats.done ? Math.round((100 * state.stats.right) / state.stats.done) + "%" : "–";
  $("#s-hints").textContent = state.stats.hints;
  $("#sess-mode").textContent = state.mode === "placement" ? "placement" : "";
}

function tick() {
  if (!state.startedAt) return;
  const s = Math.max(0, Math.floor((Date.now() - state.startedAt) / 1000));
  $("#clock").textContent = `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
  $("#clock-bar").style.width = Math.min(100, (s / 720) * 100) + "%"; // a natural break comes around 12 minutes
}
setInterval(tick, 1000);

function addMsg(text, who = "tutor") {
  const d = el("div", "msg " + who);
  // Quoted Papiamentu lines show a little brighter. Text is never parsed as HTML.
  text.split(/(“[^”]+”|"[^"]+")/g).forEach((part) => {
    if (/^(“[^”]+”|"[^"]+")$/.test(part)) d.append(el("q", "", part)); else d.append(part);
  });
  $("#log").appendChild(d);
  d.scrollIntoView({ behavior: "smooth", block: "end" });
  return d;
}

function toast(parts) {
  const t = el("span", "st-toast");
  t.append(...parts);
  $("#toasts").appendChild(t);
  setTimeout(() => t.remove(), 4200);
}

function moment(item) {
  $("#m-num").textContent = (state.profile?.mastered_count ?? 0) + 1;
  $("#m-form").textContent = item.form;
  $("#m-gloss").textContent = item.gloss;
  $("#moment").hidden = false;
}
$("#m-close").onclick = () => ($("#moment").hidden = true);

function applyReply(r) {
  state.session = r.session_id;
  r.messages.forEach((m) => addMsg(m));
  if (r.kind) state.kind = r.kind;
  state.step = r.step; state.rung = r.hint_rung || 0;
  const f = r.finished_item;
  if (f) {
    state.stats.done += 1; if (f.success) state.stats.right += 1; state.stats.hints += f.hints;
    if (f.mastered) moment(f);
    else toast([el("b", "", f.form), ` means ${f.gloss}`, f.hints ? ` · ${f.hints} hint${f.hints > 1 ? "s" : ""}` : " · no hints"]);
  }
  $("#break").hidden = !r.break_offered;
  $("#say").hidden = !!r.break_offered;
  renderLoop();
  if (r.session_over) setTimeout(openRating, 900);
  else if (!r.break_offered) $("#say textarea").focus();
}

async function call(fn) {
  if (state.busy) return;
  state.busy = true;
  const typing = addMsg("", "tutor typing");
  $$("#view-session button").forEach((b) => (b.disabled = true));
  try { applyReply(await fn()); }
  catch (e) { addMsg("Something went wrong: " + e.message, "note"); }
  finally {
    typing.remove(); state.busy = false;
    $$("#view-session button").forEach((b) => (b.disabled = false));
  }
}

function enterSession(mode) {
  state.mode = mode; state.stats = { done: 0, right: 0, hints: 0 };
  state.kind = mode === "placement" ? "probe" : "new"; state.step = mode === "placement" ? "probe" : "gist"; state.rung = 0;
  $("#log").innerHTML = ""; $("#break").hidden = true; $("#say").hidden = false;
  renderLoop();
  show("learn");
}

async function startSession() {
  state.session = -1; state.startedAt = Date.now();
  enterSession(state.learner.placed ? "lesson" : "placement");
  await call(() => api(`/api/learners/${state.learner.id}/sessions`, { method: "POST" }));
  if (state.session === -1) { state.session = null; state.startedAt = null; show("learn"); }
}
$("#start").onclick = startSession;

async function resumeOrHome() {
  const { session } = await api(`/api/learners/${state.learner.id}/open-session`);
  if (!session || !session.turns.length) { state.session = null; return show("learn"); }
  state.session = session.id; state.startedAt = Date.parse(session.started_at + "Z");
  enterSession(session.mode);
  session.turns.forEach((t) => addMsg(t.text === "[hint]" ? "(hint)" : t.text, t.role === "learner" ? "me" : "tutor"));
  addMsg("Picked up where you left off.", "note");
  state.kind = session.kind; state.step = session.step; state.rung = session.hint_rung;
  renderLoop(); tick();
}

$("#say").onsubmit = (e) => {
  e.preventDefault();
  const t = e.target.text.value.trim();
  if (!t) return;
  addMsg(t, "me"); e.target.text.value = "";
  call(() => api(`/api/sessions/${state.session}/messages`, { method: "POST", body: { text: t } }));
};
$("#say textarea").addEventListener("keydown", (e) => {
  if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); $("#say").requestSubmit(); }
});
$("#hint").onclick = () => { addMsg("(hint)", "me"); call(() => api(`/api/sessions/${state.session}/hint`, { method: "POST" })); };
document.addEventListener("keydown", (e) => {
  if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "h" && state.session > 0) { e.preventDefault(); $("#hint").click(); }
});
$("#continue").onclick = () => { $("#break").hidden = true; $("#say").hidden = false; call(() => api(`/api/sessions/${state.session}/continue`, { method: "POST" })); };
$("#stop").onclick = openRating;
$("#end").onclick = openRating;

// ------------------------------------------------------------------ rating sheet
function chips(box, attr) {
  $$("button", box).forEach((b) => (b.onclick = () => $$("button", box).forEach((x) => x.setAttribute("aria-pressed", String(x === b)))));
  return () => $(`button[aria-pressed="true"]`, box)?.dataset[attr];
}
const getDiff = chips($("#diff-chips"), "d");
const getFun = chips($("#fun-chips"), "fun");
function openRating() { if (!state.session || state.session < 0) return; $("#scrim").hidden = false; $("#rate").hidden = false; }
$("#scrim").onclick = () => { $("#scrim").hidden = true; $("#rate").hidden = true; };
$("#rate").onsubmit = async (e) => {
  e.preventDefault();
  $("#scrim").hidden = true; $("#rate").hidden = true;
  try {
    const r = await api(`/api/sessions/${state.session}/end`, { method: "POST", body: { difficulty: getDiff() || null, fun: getFun() === "1" } });
    toast(["Session saved · model cost ", el("b", "", `$${r.cost_usd.toFixed(2)}`)]);
  } catch (err) { alert("Could not save the session: " + err.message); }
  state.session = null; state.startedAt = null;
  show("learn");
};

// ------------------------------------------------------------------ progress
async function loadProgress() {
  const p = await api(`/api/learners/${state.learner.id}/profile`);
  state.profile = p;
  $("#p-title").textContent = p.name;
  const tiles = $("#p-tiles"); tiles.innerHTML = "";
  [[p.placed ? p.level : "–", "Level of 10"], [p.mastered_count, "Mastered"], [p.in_progress_count, "In progress"], [p.due_count, "Checks due"],
   [pct(p.success_rate), "Got right, last 20"], [p.hint_dependence, "Hints per word"], [p.sessions, "Sessions"], ["$" + p.model_cost_usd.toFixed(2), "Model cost"]]
    .forEach(([v, k]) => { const d = el("div"); d.append(el("b", "", String(v)), el("small", "", k)); tiles.appendChild(d); });
  renderItems();
  const sk = $("#p-skills"); sk.innerHTML = "";
  Object.entries(p.skills || {}).forEach(([k, v]) => {
    const m = el("div", "st-meter"); m.append(el("span", "", nice(k)));
    const t = el("span", "t"); const i = el("i"); i.style.width = Math.round(v * 100) + "%"; t.append(i);
    m.append(t, el("b", "", pct(v))); sk.appendChild(m);
  });
  const box = $("#p-strategy"); box.innerHTML = "";
  Object.entries(p.strategy).forEach(([dial, arms]) => {
    const sorted = Object.entries(arms).sort((a, b) => b[1].mean - a[1].mean || b[1].pulls - a[1].pulls);
    const [bestArm, best] = sorted[0];
    const d = el("div", "dial");
    const head = el("div", "dial-head"); head.append(el("span", "st-label", nice(dial)), el("b", "", nice(bestArm)));
    const bar = el("span", "mbar wide"); const i = el("i"); i.style.width = Math.round(best.mean * 100) + "%"; bar.append(i);
    const rest = sorted.slice(1).map(([a, v]) => (v.pulls ? `${nice(a)} ${Math.round(v.mean * 100)}%` : nice(a))).join(" · ");
    d.append(head, bar, el("small", "st-muted", `${best.pulls}× so far · also: ${rest}`));
    box.appendChild(d);
  });
  $("#p-strat-note").textContent = p.sessions < 10 ? "tests start after two weeks" : "";
  $("#notes").value = p.teaching_notes || "";
  $("#pinned").value = p.pinned_notes || "";
}
function renderItems() {
  const p = state.profile; if (!p) return;
  const now = Date.now();
  const rows = p.items.filter((it) =>
    state.itemFilter === "all" ? true :
    state.itemFilter === "mastered" ? it.mastered :
    state.itemFilter === "due" ? it.next_due && Date.parse(it.next_due + "Z") <= now :
    !it.mastered);
  $("#p-count").textContent = `${rows.length} of ${p.items.length}`;
  const tb = $("#p-items"); tb.innerHTML = "";
  rows.forEach((it) => {
    const tr = el("tr", it.mastered ? "hi" : "");
    tr.append(el("td", "", it.form), el("td", "st-muted", it.gloss));
    const m = el("td"); const bar = el("span", "mbar"); const i = el("i"); i.style.width = Math.round(it.mastery * 100) + "%"; bar.append(i); m.append(bar); tr.append(m);
    tr.append(el("td", "r", it.hints_recent.length ? String(it.hints_recent[0]) : "–"));
    tr.append(el("td", "r st-muted", it.next_due ? new Date(it.next_due + "Z").toLocaleDateString(undefined, { month: "short", day: "numeric" }) : ""));
    tb.appendChild(tr);
  });
  if (!rows.length) { const tr = el("tr"); const td = el("td", "st-muted", "Nothing here yet."); td.colSpan = 5; tr.append(td); tb.append(tr); }
}
$$("#p-filter button").forEach((b) => (b.onclick = () => {
  $$("#p-filter button").forEach((x) => x.setAttribute("aria-pressed", String(x === b)));
  state.itemFilter = b.dataset.f; renderItems();
}));
$("#save-notes").onclick = async () => {
  await api(`/api/learners/${state.learner.id}`, { method: "PATCH", body: { teaching_notes: $("#notes").value, pinned_notes: $("#pinned").value } });
  const b = $("#save-notes"); b.textContent = "Saved"; setTimeout(() => (b.textContent = "Save notes"), 1500);
};

// ------------------------------------------------------------------ material
async function loadContent() {
  const list = await api("/api/content");
  const box = $("#content-list"); box.innerHTML = "";
  $("#m-count").textContent = list.length ? String(list.length) : "";
  $("#m-empty").hidden = list.length > 0;
  list.forEach((c, i) => {
    const r = el(c.url ? "a" : "div", "st-row"); if (c.url) { r.href = c.url; r.target = "_blank"; r.rel = "noopener"; }
    r.append(el("span", "st-row-num", String(i + 1)), el("span", "st-row-thumb"));
    const t = el("span"); t.append(el("b", "", c.title), el("small", "", c.kind + (c.url ? " · opens the link" : ""))); r.append(t);
    r.append(el("span", "st-row-col", ""));
    box.appendChild(r);
  });
}
const getKind = chips($("#kind-chips"), "k");
$("#new-content").onsubmit = async (e) => {
  e.preventDefault();
  const f = e.target;
  await api("/api/content", { method: "POST", body: { title: f.title.value, kind: getKind() || "song", url: f.url.value, text: f.text.value } });
  f.reset(); loadContent(); toast(["Added to the library"]);
};

// ------------------------------------------------------------------ boot
if ("serviceWorker" in navigator && location.protocol === "https:") navigator.serviceWorker.register("/sw.js");
api("/api/health").then((h) => ($("#lang").textContent = h.provider === "scripted" ? "Papiamentu · demo" : "Papiamentu")).catch(() => {});
if (state.learner) { setLearner(state.learner); resumeOrHome(); } else show("learn");

// Interactive Polyglot client. Plain JS, no build step. Showtime design system.
const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const inWindow = new URLSearchParams(location.search).has("window");  // the Mac app, see desktop.py
const token = new URLSearchParams(location.search).get("token") || localStorage.getItem("pg_token") || "";
if (token) localStorage.setItem("pg_token", token);

const state = {
  learner: JSON.parse(localStorage.getItem("pg_learner") || "null"),
  session: null, startedAt: null, mode: "lesson",
  busy: false, view: "path", stats: { done: 0, right: 0, hints: 0 }, kind: "", step: "", rung: 0,
  profile: null, itemFilter: "all",
};

async function api(path, opts = {}) {
  const res = await fetch(path, {
    method: opts.method || "GET",
    headers: { "Content-Type": "application/json", ...(token ? { "X-Access-Token": token } : {}) },
    body: opts.body ? JSON.stringify(opts.body) : undefined,
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    const d = data.detail;
    const err = new Error(d?.title || (Array.isArray(d) ? d[0]?.msg : d) || res.statusText);
    if (d?.title) err.trouble = d;  // the live tutor says what went wrong and what helps (trouble.py)
    throw err;
  }
  return data;
}
const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; };
const pct = (x) => (x == null ? "–" : Math.round(x * 100) + "%");
const nice = (s) => s.replaceAll("_", " ");
const stopped = (s) => (/[.!?…]$/.test(s) ? s : s + ".");  // "where are you from?" needs no full stop

// ------------------------------------------------------------------ navigation
function show(view) {
  state.view = view;
  closeSheet();
  $$(".view").forEach((v) => (v.hidden = true));
  const hasLearner = !!state.learner;
  $("#tabs").hidden = !hasLearner;
  $("#who").hidden = !hasLearner;
  const tab = view === "lesson" ? homeOf(lesson.run?.kind) : view === "reader" ? "material" : view;
  $$("#tabs button").forEach((b) => b.setAttribute("aria-selected", String(b.dataset.view === tab)));
  const top = $(".app-top"), on = $('#tabs button[aria-selected="true"]');  // on a phone the bar is wider than the screen
  if (on && top.scrollWidth > top.clientWidth) top.scrollLeft += on.getBoundingClientRect().left + on.offsetWidth / 2 - top.clientWidth / 2;
  if (!hasLearner) { $("#view-pick").hidden = false; loadLearners(); return; }
  if (view === "path") { $("#view-path").hidden = false; loadPath(); }
  if (view === "lesson") $("#view-lesson").hidden = false;
  if (view === "learn") {
    if (state.session) $("#view-session").hidden = false;
    else { $("#view-home").hidden = false; loadHome(); }
  }
  if (view === "grammar") { $("#view-grammar").hidden = false; loadGrammar(); }
  if (view === "writing") { $("#view-writing").hidden = false; loadWriting(); }
  if (view === "progress") { $("#view-progress").hidden = false; loadProgress(); }
  if (view === "material") { $("#view-material").hidden = false; loadLibrary(); }
  if (view === "practice") { $("#view-practice").hidden = false; if (!practice.task || practice.task.learner !== state.learner.id) nextTask(); }
  if (view === "dictionary") { $("#view-dictionary").hidden = false; loadDictionary(); }
  if (view === "reader") $("#view-reader").hidden = false;
}
$$("#tabs button").forEach((b) => (b.onclick = () => {
  if (lesson.run && !lesson.finished && b.dataset.view === homeOf(lesson.run.kind) && state.view !== "lesson") return show("lesson");
  if (b.dataset.view === "learn" && !state.session) return resumeOrHome();
  show(b.dataset.view);
}));
$$("[data-go]").forEach((b) => (b.onclick = () => show(b.dataset.go)));
$("#who").onclick = () => {
  if (state.session && !confirm("Switch learner? This session stays open and picks up next time.")) return;
  state.learner = null; state.session = null; lesson.run = null; localStorage.removeItem("pg_learner"); show("path");
};

function setLearner(l) {
  state.learner = l;
  localStorage.setItem("pg_learner", JSON.stringify(l));
  $("#who-name").textContent = l.name;
  $("#who-level").textContent = whereabouts(l)[0];
}
// Where somebody is: in the course, or else what the tutor found. Short for the top bar, and in full.
function whereabouts(l) {
  const p = l.place;
  if (p) return p.section ? [`Section ${p.section}`, `Section ${p.section}, unit ${p.unit}: ${p.title}`] : ["Done", "Finished the course"];
  return l.placed ? [`Level ${l.level}`, `Level ${l.level} of 10`] : ["New", "Hasn't started yet"];
}

// ------------------------------------------------------------------ who is learning
async function loadLearners() {
  const list = await api("/api/learners");
  const box = $("#learners");
  box.innerHTML = "";
  list.forEach((l, i) => {
    const b = el("button", "st-row");
    b.append(el("span", "st-row-num", String(i + 1)), el("span", "st-row-thumb"));
    const who = el("span"); who.append(el("b", "", l.name), el("small", "", whereabouts(l)[1]));
    const col = el("span", "st-row-col"); col.append("Continue ", el("b", "", "→"));
    b.append(who, col);
    b.onclick = () => { setLearner(l); show("path"); };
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
    show("path");
  } catch (err) { alert(err.message); }
};

// ------------------------------------------------------------------ home
async function loadHome() {
  const who = state.learner.id, p = await api(`/api/learners/${who}/profile`);
  if (state.learner?.id !== who) return;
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
  const items = p.recent.map((id) => p.items.find((i) => i.item === id)).filter(Boolean);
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
  loadTutor();
}

// The teaching choices in plain words: what is chosen, and between what (strategy.py has the settings).
const DIALS = {
  presentation: ["New words arrive in", { song: "a song", clip: "a clip", character_chat: "a chat", story: "a short story", picture_scene: "a scene you picture" }],
  support: ["Help around them", { rich: "a lot", medium: "some", none: "none" }],
  first_nudge: ["The first hint", { question_back: "a question back", point_to_clue: "shows the clue", compare_known: "a word you know", quick_gloss: "a quick translation" }],
  error_handling: ["When you slip", { character_misunderstands: "they misunderstand you", prompt_self_correct: "you fix it yourself", recast: "you hear it said right", short_explanation: "a short explanation" }],
  items_per_session: ["New things a session", {}],
  spacing: ["They come back", { short: "sooner", long: "later" }],
  support_language: ["English along the way", { a_lot: "a lot", a_little: "a little", none: "none" }],
};
const dialName = (d) => DIALS[d]?.[0] || nice(d);
const armName = (d, a) => DIALS[d]?.[1][a] || nice(a);

function renderStrategy(box, strategy, limit) {
  box.innerHTML = "";
  Object.entries(strategy).slice(0, limit ?? 99).forEach(([dial, arms]) => {
    const best = Object.entries(arms).sort((a, b) => b[1].mean - a[1].mean)[0];
    const m = el("div", "st-meter thin");
    m.append(el("span", "", dialName(dial)));
    const t = el("span", "t"); const i = el("i"); i.style.width = Math.round(best[1].mean * 100) + "%"; t.append(i);
    m.append(t, el("b", "", armName(dial, best[0])));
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

// One request to the tutor. `mine` is the learner's own line in the conversation, if there is one. When it fails, a card
// says why and offers to send the same request again, so nothing has to be typed twice.
async function call(path, body, mine) {
  if (state.busy) return;
  state.busy = true;
  clearTrouble();
  const typing = addMsg("", "tutor typing");
  $$("#view-session button").forEach((b) => (b.disabled = true));
  let r = null, failed = null;
  try { r = await api(path, { method: "POST", body }); } catch (e) { failed = e; }
  typing.remove(); state.busy = false;
  $$("#view-session button").forEach((b) => (b.disabled = false));
  if (failed) return showTrouble(failed, { path, body, mine });
  applyReply(r);
  if (r.more) return call(`/api/sessions/${r.session_id}/continue`);  // the next scene is written while you read the answer
}

function clearTrouble() { $("#log .trouble")?.remove(); state.failed = null; }

function showTrouble(e, req) {
  const t = e.trouble || { kind: "app", title: "The app didn't answer", text: "Your answer is still here. Try again, and restart the app if it keeps happening.", steps: [], retry: true, said: e.message };
  state.failed = req;
  const card = el("div", "trouble st-glass");
  card.append(el("b", "", t.title), el("p", "", t.text));
  if (t.steps.length) { const ol = el("ol"); t.steps.forEach((s) => ol.append(withCode(el("li"), s))); card.append(ol); }
  if (t.said) card.append(el("small", "st-muted", `The message was: “${t.said}”`));
  const actions = el("div", "st-actions");
  const button = (label, cls, fn) => { const b = el("button", `st-btn small ${cls}`, label); b.type = "button"; b.onclick = fn; actions.append(b); return b; };
  if (t.kind === "limit") actions.append(limitForm(() => call(req.path, req.body, req.mine), t.limit));
  else if (t.retry) button("Try again", "primary", () => call(req.path, req.body, req.mine));
  else if (req.mine) { $("#say textarea").value = req.body.text; req.mine.remove(); }  // say it another way
  button("Learn without the tutor", "glass", () => { if (state.session === -1) leaveSession(); show("path"); });
  card.append(actions);
  $("#log").append(card);
  $("#say").hidden = state.session === -1;  // nothing to answer yet
  card.scrollIntoView({ behavior: "smooth", block: "end" });
}

// The commands in a step can be selected and copied on their own.
function withCode(box, text) {
  text.split(/(curl .* \| sh|ant auth login)/).forEach((part, i) => box.append(i % 2 ? el("code", "", part) : part));
  return box;
}

function leaveSession() { state.session = null; state.startedAt = null; }

function enterSession(mode) {
  state.mode = mode; state.stats = { done: 0, right: 0, hints: 0 };
  state.kind = mode === "placement" ? "probe" : "new"; state.step = mode === "placement" ? "probe" : "gist"; state.rung = 0;
  $("#log").innerHTML = ""; $("#break").hidden = true; $("#say").hidden = false;
  renderLoop();
  show("learn");
}

function startSession() {
  state.session = -1; state.startedAt = Date.now();
  enterSession(state.learner.placed ? "lesson" : "placement");
  $("#say").hidden = true;  // until there is something to answer
  return call(`/api/learners/${state.learner.id}/sessions`);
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
  if (session.more) call(`/api/sessions/${session.id}/continue`);  // it stopped before this scene was there
}

$("#say").onsubmit = (e) => {
  e.preventDefault();
  const t = e.target.text.value.trim();
  if (!t) return;
  if (state.busy) return;
  state.failed?.mine?.remove();  // said it another way instead of trying again
  const mine = addMsg(t, "me"); e.target.text.value = "";
  call(`/api/sessions/${state.session}/messages`, { text: t }, mine);
};
$("#say textarea").addEventListener("keydown", (e) => {
  if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); $("#say").requestSubmit(); }
});
$("#hint").onclick = () => { if (!state.busy) call(`/api/sessions/${state.session}/hint`, undefined, addMsg("(hint)", "me")); };
document.addEventListener("keydown", (e) => {
  if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "h" && state.session > 0) { e.preventDefault(); $("#hint").click(); }
});
$("#continue").onclick = () => { $("#break").hidden = true; $("#say").hidden = false; call(`/api/sessions/${state.session}/continue`); };
$("#stop").onclick = openRating;
$("#end").onclick = openRating;

// ------------------------------------------------------------------ rating sheet
function chips(box, attr) {
  $$("button", box).forEach((b) => (b.onclick = () => $$("button", box).forEach((x) => x.setAttribute("aria-pressed", String(x === b)))));
  return () => $(`button[aria-pressed="true"]`, box)?.dataset[attr];
}
const getDiff = chips($("#diff-chips"), "d");
const getFun = chips($("#fun-chips"), "fun");
function openRating() {
  if (state.session === -1 && !state.busy) { leaveSession(); return show("learn"); }  // it never started
  if (!state.session || state.session < 0) return;
  $("#scrim").hidden = false; $("#rate").hidden = false; }
$("#scrim").onclick = () => { $("#scrim").hidden = true; $("#rate").hidden = true; };
$("#rate").onsubmit = async (e) => {
  e.preventDefault();
  $("#scrim").hidden = true; $("#rate").hidden = true;
  try {
    const r = await api(`/api/sessions/${state.session}/end`, { method: "POST", body: { difficulty: getDiff() || null, fun: getFun() === "1" } });
    toast(["Session saved · model cost ", el("b", "", `$${r.cost_usd.toFixed(2)}`)]);
  } catch (err) { alert("Could not save the session: " + err.message); }
  leaveSession();
  show("learn");
};

// ------------------------------------------------------------------ is the tutor connected, and what does it cost
const MODELS = { "claude-opus-5-6": "Claude Opus 5.6", "claude-sonnet-5-6": "Claude Sonnet 5.6" };
async function loadTutor() {
  const t = await api("/api/tutor"), box = $("#tutor-status");
  box.innerHTML = "";
  const head = el("h2", "", "The live tutor ");
  head.append(el("small", "", t.connected ? (t.provider === "scripted" ? "demo, no Claude" : MODELS[t.model] || t.model) : "not connected"));
  box.append(head);
  if (!t.connected) {
    box.append(el("p", "", t.trouble.text));
    const ol = el("ol", "howto"); t.trouble.steps.slice(0, -1).forEach((s) => ol.append(withCode(el("li"), s))); box.append(ol);
    const again = el("button", "st-btn glass small", "Check again"); again.onclick = loadTutor; box.append(again);
  }
  if (!t.connected) $("#home-line").textContent = "The tutor has to be connected to Claude first. The steps are below.";
  $("#start").classList.toggle("primary", t.connected);
  $("#start").classList.toggle("glass", !t.connected);
  const { spent, limit } = t.month, share = limit ? Math.min(1, spent / limit) : 0;
  if (t.connected || spent) {
    const m = el("div", "st-meter thin month"), bar = el("span", "t"), i = el("i");
    i.style.width = Math.round(share * 100) + "%"; bar.append(i); bar.classList.toggle("near", share >= 0.8);
    m.append(el("span", "", "This month"), bar, el("b", "", limit ? `$${spent.toFixed(2)} of $${limit}` : `$${spent.toFixed(2)}`));
    box.append(m, el("p", "st-muted small", limit ? "At the limit the tutor stops until the 1st. The rest of the app costs nothing." : "No limit is set. The rest of the app costs nothing."));
    const change = el("button", "st-btn glass small", "Change the limit");
    change.onclick = () => { change.replaceWith(limitForm(loadTutor, limit)); $("#tutor-status input").focus(); };
    box.append(change);
  }
}

function limitForm(done, limit) {
  const f = el("form", "limit-form"), inp = el("input"), b = el("button", "st-btn primary small", "Save");
  Object.assign(inp, { type: "number", min: 0, max: 1000, step: 1, required: true, value: limit ?? "" });
  inp.setAttribute("aria-label", "US dollars a month; 0 means no limit");
  f.append(el("span", "", "$"), inp, el("span", "st-muted", "a month"), b);
  f.onsubmit = async (e) => { e.preventDefault(); await api("/api/tutor", { method: "PATCH", body: { monthly_limit_usd: Number(inp.value) } }); done(); };
  return f;
}

// ------------------------------------------------------------------ progress
async function loadProgress() {
  loadWeek(0);
  const p = await api(`/api/learners/${state.learner.id}/profile`);
  state.profile = p;
  $("#p-title").textContent = p.name;
  renderItems();
  // The tutor's side of it: closed until the tutor has something to say.
  $("#wk-tutor").open = p.tutor_sessions > 0 || !!(p.teaching_notes || p.pinned_notes);
  const box = $("#p-strategy"); box.innerHTML = "";
  Object.entries(p.strategy).forEach(([dial, arms]) => {
    const sorted = Object.entries(arms).sort((a, b) => b[1].mean - a[1].mean || b[1].pulls - a[1].pulls);
    const [bestArm, best] = sorted[0];
    const d = el("div", "dial");
    const head = el("div", "dial-head"); head.append(el("span", "st-label", dialName(dial)), el("b", "", armName(dial, bestArm)));
    const bar = el("span", "mbar wide"); const i = el("i"); i.style.width = Math.round(best.mean * 100) + "%"; bar.append(i);
    const rest = sorted.slice(1).map(([a, v]) => (v.pulls ? `${armName(dial, a)} ${Math.round(v.mean * 100)}%` : armName(dial, a))).join(" · ");
    d.append(head, bar, el("small", "st-muted", `${best.pulls}× so far · also: ${rest}`));
    box.appendChild(d);
  });
  $("#p-strat-note").textContent = p.tutor_sessions < 10 ? "tests start after two weeks" : "";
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
    const w = el("td"), b = el("button", "met-w", it.form); b.type = "button"; if (!it.pattern) b.lang = "pap";
    b.onclick = () => openItem({ id: it.item, form: it.form, gloss: it.gloss, pattern: it.pattern });
    w.append(b); tr.append(w, el("td", "st-muted", it.gloss));
    const m = el("td"); const bar = el("span", "mbar"); const i = el("i"); i.style.width = Math.round(it.mastery * 100) + "%"; bar.append(i); bar.title = pct(it.mastery); m.append(bar); tr.append(m);
    tr.append(el("td", "r st-muted", !it.next_due ? "" : Date.parse(it.next_due + "Z") <= now ? "due" : new Date(it.next_due + "Z").toLocaleDateString(undefined, { month: "short", day: "numeric" })));
    tb.appendChild(tr);
  });
  if (!rows.length) { const tr = el("tr"); const td = el("td", "st-muted", "Nothing here yet."); td.colSpan = 4; tr.append(td); tb.append(tr); }
}
$$("#p-filter button").forEach((b) => (b.onclick = () => {
  $$("#p-filter button").forEach((x) => x.setAttribute("aria-pressed", String(x === b)));
  state.itemFilter = b.dataset.f; renderItems();
}));
$("#new-notes").onclick = async () => {
  const b = $("#new-notes"), said = $("#notes-said");
  b.disabled = true; said.textContent = "Reading this week's sessions. This can take a minute.";
  try {
    $("#notes").value = (await api(`/api/learners/${state.learner.id}/notes`, { method: "POST" })).teaching_notes;
    said.textContent = "Done. The tutor follows these from the next session on.";
  } catch (e) { said.textContent = e.trouble ? `${e.trouble.title}. ${e.trouble.text}` : e.message; }
  b.disabled = false;
};
$("#save-notes").onclick = async () => {
  await api(`/api/learners/${state.learner.id}`, { method: "PATCH", body: { teaching_notes: $("#notes").value, pinned_notes: $("#pinned").value } });
  const b = $("#save-notes"); b.textContent = "Saved"; setTimeout(() => (b.textContent = "Save notes"), 1500);
};

// ------------------------------------------------------------------ dictionary entries (shared)
const lookupCache = new Map();
async function lookup(word) {
  const k = word.toLowerCase();
  if (!lookupCache.has(k)) lookupCache.set(k, api(`/api/dictionary/word/${encodeURIComponent(word)}`).catch(() => null));
  return lookupCache.get(k);
}

async function saveWord(word) {
  if (!state.learner) return;
  await api(`/api/learners/${state.learner.id}/words`, { method: "POST", body: { word } });
  toast(["Saved ", el("b", "", word), " to My words"]);
}

function renderEntry(box, e, opts = {}) {
  box.innerHTML = "";
  if (e?.name) { const h = el("h2", "entry-word", e.word); h.lang = "pap"; box.append(h, el("p", "st-muted", "A name.")); return; }
  if (!e) { box.append(el("p", "st-muted", opts.missing ? `“${opts.missing}” isn't in the dictionary. It may be a name, a typo, or a word the lists don't have yet.` : "Not found.")); return; }
  const head = el("div", "entry-head");
  head.append(el("h2", "entry-word", e.word));
  const pills = el("div", "entry-pills");
  if (e.pos) pills.append(el("span", "st-pill", e.pos));
  if (e.level) pills.append(el("span", "st-pill gold", `Course level ${e.level}`));
  // Counted in written text, mostly news, where an everyday word like dushi is rare: no word on that for the course's own.
  if (e.frequency && !(e.level && /less|rare/.test(e.frequency))) pills.append(el("span", "st-pill", e.frequency));
  head.append(pills);
  box.append(head);
  if (e.note) {
    const p = el("p", "st-flag", e.note);
    if (e.form_of) { const b = el("button", "flag-go", `Open ${e.form_of}`); b.type = "button"; b.onclick = () => lookup(e.form_of).then((x) => renderEntry(box, x, opts)); p.append(" ", b); }
    box.append(p);
  }
  const lang = state.profile?.support_language || "en";
  const main = (lang === "nl" && e.nl.length ? e.nl : lang === "es" && e.es.length ? e.es : e.en);
  if (main.length) {
    const ol = el("ol", "senses"); main.slice(0, 6).forEach((g) => ol.append(el("li", "", g))); box.append(ol);
  } else box.append(el("p", "st-muted", "No translation yet. The examples below show how it's used."));
  if (e.rule && state.learner) {
    const b = el("button", "st-btn primary small", "How it works"); b.type = "button"; b.onclick = () => openPattern(e.rule);
    const row = el("div", "st-actions"); row.append(b); box.append(row);
  }
  const other = [];
  if (lang !== "en" && e.en.length && main !== e.en) other.push(["English", e.en]);
  if (lang !== "nl" && e.nl.length) other.push(["Dutch", e.nl]);
  if (lang !== "es" && e.es.length) other.push(["Spanish", e.es]);
  if (other.length && !opts.short) {
    const d = el("div", "entry-other");
    other.forEach(([k, v]) => { const p = el("p", "small"); p.append(el("span", "st-label", k + " "), v.slice(0, 3).join("; ")); d.append(p); });
    box.append(d);
  }
  const facts = el("div", "entry-facts");
  if (e.aruba) { const f = el("span", "st-fact", "Aruban spelling: "); f.append(el("b", "", e.aruba)); facts.append(f); }
  if (e.official) facts.append(el("span", "st-fact", "Official spelling"));
  if (e.sources?.length) facts.append(el("span", "st-fact" + (e.unchecked ? " warn" : ""), "From: " + e.sources.join(", ")));
  if (!opts.short) box.append(facts);
  if (e.family?.length && !opts.short) {
    box.append(el("div", "st-label", e.form_of ? `Also from ${e.form_of}` : "Made from it"));
    const ul = el("ul", "family");
    e.family.forEach((r) => {
      const li = el("li"), b = el("button", "", r.word); b.type = "button"; b.lang = "pap";
      b.onclick = () => lookup(r.word).then((x) => renderEntry(box, x, opts));
      li.append(b, el("span", "", r.en)); ul.append(li);
    });
    box.append(ul);
  }
  if (e.examples?.length && !opts.noExamples) {
    box.append(el("div", "st-label", "In sentences"));
    const ul = el("ul", "examples");
    e.examples.slice(0, opts.short ? 2 : 99).forEach((x) => {
      const li = el("li");
      li.append(highlight(x.pap, e.word, e.form_of));
      if (x.en) li.append(el("small", "", x.en));
      if (x.authored) li.append(el("small", "src-note", "written for the course"));
      if (x.source && x.source.startsWith("http")) { const a = el("a", "src", "source"); a.href = x.source; a.target = "_blank"; a.rel = "noopener"; li.append(a); }
      ul.append(li);
    });
    box.append(ul);
  }
  if (e.related?.length && !opts.short) {
    box.append(el("div", "st-label", "Phrases with it"));
    const t = el("div", "st-tags");
    e.related.forEach((r) => { const b = el("button", "", r.word); b.title = r.en; b.onclick = () => (r.rule && state.learner ? openPattern(r.rule) : lookup(r.word).then((x) => renderEntry(box, x, opts))); t.append(b); });
    box.append(t);
  }
  if (state.learner && !opts.noSave) {
    const b = el("button", "st-btn glass small", "Save to My words"); b.onclick = () => saveWord(e.word);
    box.append(el("div", "st-actions")); box.lastChild.append(b);
    if (opts.short) { const all = el("button", "st-btn glass small quiet", "Everything about it"); all.onclick = () => renderEntry(box, e, { ...opts, short: false }); box.lastChild.append(all); }
  }
}

// The word marked in a sentence; if it isn't there, the verb it comes from.
function highlight(text, word, verb) {
  const p = el("span", "ex");
  const re = new RegExp(`(^|[^\\p{L}])(${word.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}(?:nan)?)(?=$|[^\\p{L}])`, "iu");
  const m = text.match(re);
  if (!m) { if (verb) return highlight(text, verb); p.textContent = text; return p; }
  const at = m.index + m[1].length;
  p.append(text.slice(0, at), el("mark", "", m[2]), text.slice(at + m[2].length));
  return p;
}

// ------------------------------------------------------------------ practice (offline)
const practice = { task: null, kind: "", stats: { done: 0, right: 0, hints: 0 }, result: null };
const KIND_NAMES = { spot: "Find the word", meaning: "What does it mean", gap: "Fill the gap" };
$$("#t-kinds button").forEach((b) => (b.onclick = () => {
  $$("#t-kinds button").forEach((x) => x.setAttribute("aria-pressed", String(x === b)));
  practice.kind = b.dataset.k; nextTask();
}));

async function nextTask() {
  practice.result = null;
  $("#t-reveal").hidden = true; $("#t-hints").innerHTML = ""; $("#t-options").innerHTML = "";
  $("#t-form").hidden = false; $("#t-form").answer.value = ""; $("#t-actions").hidden = false;
  $("#t-entry").innerHTML = '<p class="st-muted small">Tap any word in the sentence to look it up. The marked one is yours to work out.</p>';
  let r;
  try { r = await api(`/api/learners/${state.learner.id}/practice${practice.kind ? "?kind=" + practice.kind : ""}`, { method: "POST" }); }
  catch (e) { $("#t-prompt").textContent = "Could not get a task: " + e.message; return; }
  if (!r.task) { practice.task = null; $("#t-prompt").textContent = r.message; $("#t-sentence").innerHTML = ""; $("#t-english").textContent = ""; $("#t-form").hidden = true; $("#t-actions").hidden = true; return; }
  practice.task = { ...r.task, learner: state.learner.id };
  renderTask();
}

function renderTask() {
  const t = practice.task;
  $("#t-kind").textContent = KIND_NAMES[t.type];
  $("#t-meta").textContent = `level ${t.level}`;
  $("#t-new").textContent = t.new ? "new to you" : "seen before";
  $("#t-prompt").textContent = t.prompt;
  const box = $("#t-sentence"); box.innerHTML = "";
  t.tokens.forEach((tok) => box.append(tokenNode(tok, t.type)));
  $("#t-english").textContent = t.english ? t.english : "";
  $("#t-english").hidden = !t.english;
  $("#t-clue").textContent = t.clue || "";
  $("#t-source").textContent = t.source === "sib200" ? "Sentence from SIB-200 / FLORES (CC BY-SA 4.0)" : t.source?.startsWith("http") ? "Sentence from gobiernu.cw" : "";
  $("#t-form").hidden = t.type === "spot";
  $("#t-form").answer.placeholder = t.type === "gap" ? "The missing word…" : "What it means, and how you worked it out…";
  renderRungs();
  if (t.type !== "spot") $("#t-form").answer.focus();
}

function tokenNode(tok, type) {
  if (tok.gap) return el("span", "gap", "_____");
  if (!/\p{L}/u.test(tok.t)) return document.createTextNode(tok.t);
  const b = el("button", "w" + (tok.target ? " target" : ""), tok.t);
  b.type = "button";
  b.onclick = async () => {
    if (practice.result) { renderEntry($("#t-entry"), await lookup(tok.t), { missing: tok.t }); return; }
    if (type === "spot") return answerTask({ token: tok.t }, b);
    if (tok.target) { toast(["That one's yours to work out. A hint can help."]); return; }
    renderEntry($("#t-entry"), await lookup(tok.t), { missing: tok.t, noSave: false });
  };
  return b;
}

function renderRungs() {
  const t = practice.task; const r = $("#t-rungs"); r.innerHTML = "";
  r.style.gridTemplateColumns = `repeat(${t.max_rungs}, 1fr)`;
  for (let i = 0; i < t.max_rungs; i++) r.append(el("i", i < t.rung ? "on" : ""));
}

async function answerTask(body, btn) {
  if (!practice.task || practice.result || state.busy) return;
  state.busy = true;
  try {
    const r = await api(`/api/practice/${practice.task.id}/answer`, { method: "POST", body });
    if (!r.done) {
      if (btn) { btn.classList.add("miss"); setTimeout(() => btn.classList.remove("miss"), 900); }
      $("#t-hints").append(el("p", "hint miss", r.text));
    } else showResult(r);
  } catch (e) { toast(["Could not check: " + e.message]); }
  finally { state.busy = false; }
}
$("#t-form").onsubmit = (e) => {
  e.preventDefault();
  const a = e.target.answer.value.trim(); if (!a) return;
  answerTask({ answer: a });
};

async function hintTask() {
  if (!practice.task || practice.result) return;
  const { hint: h } = await api(`/api/practice/${practice.task.id}/hint`, { method: "POST" });
  if (!h) return;
  practice.task.rung = h.rung; practice.stats.hints += 1; renderRungs();
  if (h.step === "reveal") return showResult(h);
  const box = el("div", "hint");
  if (h.text) box.append(el("p", "", h.text));
  if (h.sentence) { const p = el("p", "sentence small-s"); h.sentence.tokens.forEach((t) => p.append(tokenNode(t, "meaning"))); box.append(p); }
  if (h.narrow) $$("#t-sentence .w").forEach((b) => b.classList.toggle("dim", !h.narrow.includes(b.textContent.toLowerCase())));
  if (h.options) {
    const o = $("#t-options"); o.innerHTML = "";
    h.options.forEach((opt) => { const b = el("button", "st-btn glass", opt); b.onclick = () => answerTask({ option: opt }, b); o.append(b); });
  }
  $("#t-hints").append(box);
}
$("#t-hint").onclick = hintTask;
$("#t-skip").onclick = nextTask;

function showResult(r) {
  practice.result = r;
  if (r.success || r.verdict === "right_with_options" || r.mistake) $$("#t-hints .hint.miss").forEach((old) => old.remove());  // an earlier "not quite" is no longer true
  practice.stats.done += 1; if (r.success) practice.stats.right += 1;
  $("#o-done").textContent = practice.stats.done;
  $("#o-right").textContent = Math.round((100 * practice.stats.right) / practice.stats.done) + "%";
  $("#o-hints").textContent = practice.stats.hints;
  $("#t-form").hidden = true; $("#t-actions").hidden = true; $("#t-options").innerHTML = "";
  const v = { right: "✓", right_with_options: "≈", wrong: "✕", shown: "→" }[r.verdict] || "→";
  $("#t-verdict").firstChild.textContent = v;
  $("#t-verdict").className = "st-verdict " + (r.success ? "ok" : "no");
  const msg = r.verdict === "right" ? `Worked out. ${r.answer.form} means ${stopped(r.answer.gloss)}`
    : r.verdict === "right_with_options" ? `Right pick. ${r.answer.form} means ${stopped(r.answer.gloss)} It comes back soon so you can get it without the list.`
    : `${r.answer.form} means ${stopped(r.answer.gloss)} It comes back soon in another sentence.`;
  $("#t-verdict-text").textContent = (!r.success && r.mistake ? r.mistake + " " : "") + msg + (r.note ? " " + r.note : "");
  const top = $("#t-sentence"); top.innerHTML = "";
  r.full.tokens.forEach((t) => top.append(tokenNode(t, "meaning")));
  $("#t-english").textContent = r.full.en || ""; $("#t-english").hidden = !r.full.en;
  $("#t-claim").hidden = !r.can_claim;
  $("#t-reveal").hidden = false;
  renderEntry($("#t-entry"), r.entry, { noExamples: false });
  if (r.mastered) moment(r.item);
  $("#t-next").focus();
}
$("#t-next").onclick = nextTask;
$("#t-claim").onclick = async () => {
  await api(`/api/practice/${practice.task.id}/claim`, { method: "POST" });
  practice.stats.right += 1;
  $("#o-right").textContent = Math.round((100 * practice.stats.right) / practice.stats.done) + "%";
  $("#t-claim").hidden = true; toast(["Counted. It still comes back to check."]);
};
$("#t-save").onclick = () => practice.result && saveWord(practice.result.answer.word);
document.addEventListener("keydown", (e) => {
  if (state.view !== "practice") return;
  if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "h") { e.preventDefault(); hintTask(); }
  if (e.key === "Enter" && practice.result && document.activeElement?.tagName !== "INPUT") { e.preventDefault(); nextTask(); }
});

// ------------------------------------------------------------------ dictionary view
const dict = { mode: "az", letter: "a", offset: 0, q: "", stats: null };
async function loadDictionary() {
  if (!dict.stats) {
    dict.stats = await api("/api/dictionary");
    const s = dict.stats;
    $("#d-stats").textContent = `${s.headwords.toLocaleString()} words in the official Curaçao list and in common use, ${s.translated.toLocaleString()} of them translated, and ${s.sentences.toLocaleString()} example sentences. Type the Aruban spelling and it finds the Curaçao one.`;
    const box = $("#d-letters");
    "abcdefghijklmnopqrstuvwyz".split("").forEach((l) => {
      const b = el("button", "", l.toUpperCase()); b.setAttribute("aria-pressed", String(l === dict.letter));
      b.onclick = () => { dict.letter = l; dict.q = ""; $("#d-q").value = ""; if (dict.mode === "saved" || dict.mode === "met") setMode("az"); $$("#d-letters button").forEach((x) => x.setAttribute("aria-pressed", String(x === b))); browse(true); };
      box.append(b);
    });
    browse(true);
  }
  if (state.learner && dict.who !== state.learner.id) openShaky();
  $("#d-q").focus();
}
const metWords = () => (state.learner ? api(`/api/learners/${state.learner.id}/met`) : Promise.resolve([]));
// The page opens with a word of the learner's own that is still shaky, another one each day.
async function openShaky() {
  dict.who = state.learner.id;
  const met = (await metWords()).filter((w) => w.word.length > 2).slice(0, 20);
  if ($("#d-q").value || $("#d-results .d-row.on")) return;
  const word = met.length ? met[Math.floor(Date.now() / 864e5) % met.length].word : "dushi", box = $("#d-entry");
  renderEntry(box, await lookup(word)); box.prepend(el("div", "st-label", met.length ? "One of yours that is still shaky" : "A word you'll hear all day long"));
}
function setMode(m) { dict.mode = m; $$("#d-modes button").forEach((x) => x.setAttribute("aria-pressed", String(x.dataset.m === m))); }
$$("#d-modes button").forEach((b) => (b.onclick = () => { setMode(b.dataset.m); dict.q = ""; $("#d-q").value = ""; browse(true); }));

function resultRow(r, onclick) {
  const li = el("li");
  const b = el("button", "d-row");
  const w = el("span", "d-word"); w.append(el("b", "", r.word)); if (r.pos) w.append(el("small", "", r.pos));
  b.append(w, el("span", "d-brief" + (r.brief ? "" : " st-muted"), r.brief || "no translation yet"));
  const tags = el("span", "d-tags");
  if (r.level) tags.append(el("span", "st-pill gold", "L" + r.level));
  if (r.unchecked) tags.append(el("span", "st-pill", "unchecked"));
  if (r.mastery != null) { const m = el("span", "mbar"), i = el("i"); i.style.width = pct(r.mastery); m.title = `${pct(r.mastery)} sure`; m.append(i); tags.append(m); }
  b.append(tags);
  b.onclick = onclick || (async () => { $$("#d-results .d-row").forEach((x) => x.classList.toggle("on", x === b)); renderEntry($("#d-entry"), await lookup(r.word)); });
  li.append(b); return li;
}

// A whole sentence for what was typed. Each of its words opens on a tap.
function sayRow(x) {
  const li = el("li", "d-say"), p = el("p", "sentence small-s"); p.lang = "pap";
  x.pap.split(/([\p{L}'’]+)/u).forEach((w, i) => {
    if (i % 2 === 0) return p.append(w);
    const b = el("button", "", w); b.type = "button"; b.onclick = async () => renderEntry($("#d-entry"), await lookup(w)); p.append(b);
  });
  li.append(p, el("p", "st-muted", x.en)); return li;
}

async function browse(reset) {
  if (reset) { dict.offset = 0; $("#d-results").innerHTML = ""; }
  const mode = dict.mode, own = mode === "saved" || mode === "met";
  $("#d-letters").hidden = own;
  if (own) {
    const words = mode === "met" ? await metWords() : state.learner ? await api(`/api/learners/${state.learner.id}/words`) : [];
    if (mode !== dict.mode) return;
    $("#d-results").innerHTML = "";
    if (!words.length) $("#d-results").append(el("li", "st-muted", mode === "met" ? "Nothing yet. The words of your lessons show up here." : "Nothing saved yet. Save words from the dictionary, the reader or practice."));
    words.forEach((w) => $("#d-results").append(resultRow({ word: w.word, brief: w.brief, mastery: w.mastery })));
    $("#d-more").hidden = true; return;
  }
  const r = await api(`/api/dictionary/browse?letter=${dict.mode === "common" ? "" : dict.letter}&sort=${dict.mode}&offset=${dict.offset}`);
  r.rows.forEach((x) => $("#d-results").append(resultRow(x)));
  dict.offset += r.rows.length;
  $("#d-more").hidden = dict.offset >= r.total;
}
$("#d-more").onclick = () => browse(false);
let searchTimer;
$("#d-q").addEventListener("input", (e) => {
  clearTimeout(searchTimer);
  const q = e.target.value.trim();
  searchTimer = setTimeout(async () => {
    if (!q) return browse(true);
    const [rows, said] = await Promise.all(["search", "say"].map((x) => (x === "search" || /\S[\s'’]\S/.test(q) ? api(`/api/dictionary/${x}?q=${encodeURIComponent(q)}`) : [])));
    if (q !== $("#d-q").value.trim()) return;  // a later keystroke got there first
    $("#d-results").innerHTML = ""; $("#d-more").hidden = true; $("#d-letters").hidden = true;
    if (said.length) $("#d-results").append(el("li", "st-label", said[0].near ? "Something like it" : "In whole sentences"), ...said.map(sayRow), el("li", "st-label", "Words"));
    if (!rows.length) $("#d-results").append(el("li", "st-muted", "Nothing found. Try another word for it, or only how it begins."));
    rows.forEach((x) => $("#d-results").append(resultRow(x)));
    const best = rows.findIndex((x) => x.brief);
    if (best >= 0) $$("#d-results .d-row")[best].click();  // the best match opens at once
  }, 180);
});
$("#d-form").onsubmit = async (e) => {
  e.preventDefault();
  const first = $("#d-results .d-row"); if (first) first.click();
};

// ------------------------------------------------------------------ boot
if ("serviceWorker" in navigator && location.protocol === "https:") navigator.serviceWorker.register("/sw.js");
api("/api/health").then((h) => ($("#lang").textContent = h.provider === "scripted" ? "Papiamentu · demo" : "Papiamentu")).catch(() => {});
// The app starts in write.js, the last file to load.

// ------------------------------------------------------------------ app updates (Mac app only, see updater.py)
async function checkAppUpdate() {
  const u = await api("/api/app-update").catch(() => null);
  if (!u || u.state === "off") return;
  const box = $("#app-update");
  if (u.state === "ready" || u.state === "manual") {
    box.hidden = false;
    $("#app-update-text").textContent = u.state === "ready" ? "A new version is ready. It goes in when you close the app." : "A new version is out.";
    $("#app-update-go").textContent = u.state === "ready" ? "Restart now" : "Download";
    $("#app-update-go").onclick = async () => {
      if (u.state === "manual") return window.open(u.page, "_blank");
      $("#app-update-go").disabled = true;
      $("#app-update-text").textContent = "Restarting…";
      await api("/api/app-update/restart", { method: "POST" }).catch(() => {});
    };
    return;
  }
  setTimeout(checkAppUpdate, u.state === "downloading" ? 15000 : 5 * 60000);
}
$("#app-update-later").onclick = () => ($("#app-update").hidden = true);
if (inWindow) setTimeout(checkAppUpdate, 12000);

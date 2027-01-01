// A scene of the story: people talk, the learner follows, works words out and joins in.
// Loads after path.js and uses its helpers (lesson, wordTip, accentKeys, startNode) and app.js's ($, el, api, toast).

const scene = { data: null, at: 0, done: new Map(), act: null, busy: false, order: [], tones: {} };
const ACT_KINDS = new Set(["ask", "guess", "reply", "build", "own", "say"]);

function enterScene(r) {
  lesson.run = r.run; lesson.ex = null; lesson.result = null; lesson.finished = false;
  scene.data = r.scene; scene.at = 0; scene.act = null; scene.tones = r.scene.tones || {};
  scene.done = new Map(r.scene.results.map((x) => [x.step, x]));
  $("#ls-ex").hidden = true; $("#ls-foot").hidden = true; $("#ls-sum").hidden = true;
  $("#ls-scene").hidden = false; $("#ls-tally").hidden = true; $("#sc-people-panel").hidden = false;
  const s = r.scene;
  $("#sc-num").textContent = s.chapter;
  $("#sc-story").textContent = s.chat ? `On your phone · chat ${s.chapter} of ${s.chapters}` : `${s.story} · scene ${s.chapter} of ${s.chapters}`;
  $("#ls-scene").classList.toggle("chat", s.chat);
  $("#sc-title").textContent = s.title; $("#sc-title-en").textContent = s.title_en;
  $("#sc-people-panel h2").textContent = s.chat ? "In this chat" : "In this scene";
  const ul = $("#sc-people"); ul.innerHTML = "";
  s.people.forEach((p) => {
    const li = el("li"); li.append(face(p.name));
    const t = el("span"); t.append(el("b", "", p.name), el("small", "", p.about)); li.append(t); ul.append(li);
  });
  $("#ls-entry").innerHTML = s.memory ? '<p class="st-muted small">You know this one. Now you say the lines: your own, and a few of the others\'. Another way of putting it is fine.</p>'
    : '<p class="st-muted small">Tap any word to see what it means. A dotted line marks words the course hasn\'t taught yet.</p>';
  $("#sc-log").innerHTML = ""; $("#sc-act").innerHTML = "";
  sceneBar();
  window.scrollTo(0, 0);
  playScene();
}

function leaveScene() {
  $("#ls-scene").hidden = true; $("#ls-tally").hidden = false; $("#sc-people-panel").hidden = true;
  scene.data = null; scene.act = null;
  finder(null);
}

function sceneBar() {
  const n = scene.data.steps.length;
  $("#ls-bar").style.width = `${Math.round((100 * scene.at) / n)}%`;
  $("#ls-count").textContent = `${lesson.run.pos} / ${lesson.run.total}`;
}

const TONES = ["#e8c21b", "#ff9f6b", "#6cc7ff", "#86dd8f", "#c9a2ff", "#ff8fbd", "#79d6c4", "#f3b65a"];
function face(name) {
  const f = el("span", "sc-face", name.replace(/^(Tante|Shon|Mener|E) /, "").slice(0, 1).toUpperCase());
  f.style.setProperty("--who", TONES[(scene.tones[name] ?? 0) % TONES.length]);
  f.setAttribute("aria-hidden", "true");
  return f;
}

// Everything up to the next thing the learner has to do, then that.
function playScene() {
  const steps = scene.data.steps, log = $("#sc-log"), fresh = [];
  let first = null;
  while (scene.at < steps.length) {
    const i = scene.at, s = steps[i];
    let node;
    if (ACT_KINDS.has(s.kind)) {
      const d = scene.done.get(i);
      if (!d) break;
      node = saidNode(s, d);
    } else node = stepNode(s);
    if (node) { log.append(node); fresh.push(node); first ||= node; }
    scene.at += 1;
  }
  const slow = !matchMedia("(prefers-reduced-motion: reduce)").matches && scene.played;
  fresh.forEach((n, k) => { n.style.animationDelay = slow ? `${k * 0.28}s` : "0s"; });
  scene.played = true;
  const act = $("#sc-act");
  act.style.animation = "none"; void act.offsetWidth; act.style.animation = "";
  act.style.animationDelay = slow ? `${fresh.length * 0.28}s` : "0s";
  if (scene.at < steps.length) showAct(steps[scene.at], scene.at);
  else showSceneEnd();
  sceneBar();
  keepInView(first);
}

// New lines and the question under them, both on the screen if they fit; else from the first new line down.
function keepInView(first) {
  const act = $("#sc-act");
  const top = (first || act).getBoundingClientRect().top + scrollY - 150;
  const bottom = act.getBoundingClientRect().bottom + scrollY - innerHeight + 48;
  const to = Math.max(0, Math.min(top, bottom));
  if (Math.abs(to - scrollY) > 4) window.scrollTo({ top: to, behavior: "smooth" });
}

function sceneTokens(tokens, cls = "sentence") {
  const p = el("p", cls); p.lang = "pap";
  tokens.forEach((t) => p.append(sceneToken(t)));
  return p;
}
function sceneToken(tok) {
  if (!/\p{L}/u.test(tok.t)) return el("span", "", tok.t);
  const b = el("button", "w" + (tok.new ? " help" : ""), tok.t); b.type = "button";
  b.onclick = async () => {
    if (tok.hold != null && scene.data && !scene.done.has(tok.hold)) { toast(["That one's yours to work out."]); return; }
    if (tok.help) wordTip(b, tok.help);
    renderEntry($("#ls-entry"), await lookup(tok.t), { missing: tok.t });
  };
  return b;
}

function bubble(who, tokens, en, mine) {
  const li = el("div", "sc-line" + (mine ? " mine" : ""));
  if (!mine) li.append(face(who));
  const b = el("div", "sc-bubble");
  if (!mine) b.append(el("b", "sc-who", who));
  b.append(sceneTokens(tokens));
  if (en) {
    const t = el("button", "sc-en-btn", "English"); t.type = "button";
    const e = el("p", "sc-en", en); e.hidden = true;
    t.onclick = () => { e.hidden = !e.hidden; t.textContent = e.hidden ? "English" : "Hide"; };
    b.append(e, t);
  }
  li.append(b);
  return li;
}

function stepNode(s) {
  if (s.kind === "skip") return null;
  if (s.kind === "note") return el("p", "sc-note", s.en);
  if (s.kind === "tell") { const d = bubble("", s.tokens, s.en, false); d.classList.add("told"); d.querySelector(".sc-face")?.remove(); d.querySelector(".sc-who")?.remove(); return d; }
  return bubble(s.who, s.tokens, s.en, false);
}

// What is left in the story of something the learner did: their line, or the answer they worked out.
function saidNode(s, d) {
  if (s.kind === "ask" || s.kind === "guess") {
    const p = el("p", "sc-got" + (d.success ? " ok" : ""));
    p.append(el("span", "sc-q", s.prompt), el("b", "", d.said.text));
    return p;
  }
  const n = bubble(s.who || "", d.said.tokens, d.said.en, !s.who || s.who === "You");
  if (d.example) {
    const x = el("div", "sc-example"); x.append(el("span", "st-label", s.kind === "say" ? (scene.data.chat ? "In the chat" : "In the story") : "One way to say it"), sceneTokens(d.example.tokens, "sentence small-s"), el("small", "", d.example.en));
    n.append(x);
  }
  if (d.text) n.append(el("p", "sc-mark", d.text));
  return n;
}

// ------------------------------------------------------------------ the learner's turn
function showAct(s, i) {
  scene.act = { s, i, misses: 0 }; scene.order = [];
  const box = $("#sc-act"); box.innerHTML = ""; box.className = "scene-act " + s.kind;
  finder(null);
  box.append(el("p", "sc-prompt", s.prompt));
  const why = el("p", "sc-why"); why.setAttribute("role", "status"); why.hidden = true;
  if (s.options) {
    const list = el("div", "choices" + (s.options.some((o) => o.length > 34) ? " long" : ""));
    s.options.forEach((o, k) => {
      const b = el("button", "choice"); b.type = "button"; b.dataset.v = o;
      const t = el("span", s.kind === "reply" ? "pap" : "", o); if (s.kind === "reply") t.lang = "pap";
      b.append(el("span", "key", String(k + 1)), t);
      b.onclick = () => act({ option: o }, b);
      list.append(b);
    });
    box.append(list);
    if (s.fresh?.length) {
      const f = el("p", "sc-fresh"); f.append(el("span", "st-label", "New words"));
      s.fresh.forEach((x) => { const w = el("span"); const b = el("b", "", x.w); b.lang = "pap"; w.append(b, ` ${x.help}`); f.append(w); });
      box.append(f);
    }
    box.append(why);
  } else if (s.tiles) {
    box.append(el("div", "answer-line"), el("div", "bank"), why, actButtons("Say it", () => scene.order.length && act({ order: scene.order }), "Show me"));
    drawTiles();
  } else {
    if (s.words?.length) {
      const f = el("p", "sc-use"); f.append(el("span", "st-label", s.words.length > 1 ? "Use one of these" : "Use"));
      s.words.forEach((w) => { const b = el("button", "tile", w); b.type = "button"; b.lang = "pap"; b.onclick = () => putWord(w); f.append(b); });
      box.append(f);
    }
    const form = el("form", "sc-type");
    const inp = el("input"); inp.name = "own"; inp.lang = "pap"; inp.placeholder = "Say it in Papiamentu…"; inp.maxLength = 300;
    inp.autocomplete = "off"; inp.spellcheck = false; inp.setAttribute("autocapitalize", "off"); inp.setAttribute("autocorrect", "off"); inp.setAttribute("aria-label", "Your line");
    const acc = el("div", "accents"); accentKeys(acc, inp);
    form.append(inp, acc);
    form.onsubmit = (e) => { e.preventDefault(); if (inp.value.trim()) act({ answer: inp.value.trim() }); };
    box.append(form, why, actButtons("Say it", () => form.requestSubmit(), s.kind === "say" ? "Show me" : "Show me one"));
    finder(inp);
    setTimeout(() => inp.focus({ preventScroll: true }), 60);
  }
}

function actButtons(label, go, show) {
  const row = el("div", "st-actions sc-buttons");
  const a = el("button", "st-btn primary", label + " "); a.type = "button"; a.append(el("kbd", "", "↵")); a.onclick = go; a.id = "sc-go";
  const b = el("button", "st-btn glass", show); b.type = "button"; b.onclick = giveUp;
  row.append(a, b);
  return row;
}

function putWord(w) { const inp = $("#sc-act input"); if (inp) insertWord(inp, w); }

function drawTiles() {
  const line = $("#sc-act .answer-line"), bank = $("#sc-act .bank");
  line.innerHTML = ""; bank.innerHTML = "";
  const used = new Map();
  scene.order.forEach((w, i) => {
    used.set(w, (used.get(w) || 0) + 1);
    const b = el("button", "tile", w); b.type = "button"; b.onclick = () => { scene.order.splice(i, 1); drawTiles(); };
    line.append(b);
  });
  if (!scene.order.length) line.append(el("span", "line-hint", "Tap the words below in order"));
  const seen = new Map();
  scene.act.s.tiles.forEach((w) => {
    seen.set(w, (seen.get(w) || 0) + 1);
    const b = el("button", "tile" + (seen.get(w) <= (used.get(w) || 0) ? " used" : ""), w); b.type = "button";
    b.onclick = () => { if (b.classList.contains("used")) return; scene.order.push(w); drawTiles(); };
    bank.append(b);
  });
  $("#sc-go").disabled = !scene.order.length;
}

async function act(body, btn) {
  if (scene.busy || !scene.act) return;
  scene.busy = true;
  try {
    const r = await api(`/api/lessons/${lesson.run.id}/answer`, { method: "POST", body });
    lesson.run = r.run;
    if (!r.done) return missed(r, btn);
    finishAct(r);
  } catch (e) { toast(["Could not check that: " + e.message]); }
  finally { scene.busy = false; }
}
async function giveUp() {
  if (scene.busy || !scene.act) return;
  scene.busy = true;
  try { const r = await api(`/api/lessons/${lesson.run.id}/hint`, { method: "POST" }); lesson.run = r.run; finishAct(r); }
  catch (e) { toast(["Could not show it: " + e.message]); }
  finally { scene.busy = false; }
}

// Good Papiamentu that isn't word for word the story's line.
async function claimLine() {
  if (scene.busy || !scene.act) return;
  scene.busy = true;
  try { const r = await api(`/api/lessons/${lesson.run.id}/claim`, { method: "POST" }); lesson.run = r.run; if (r.done) finishAct(r); }
  catch (e) { toast(["Could not take that: " + e.message]); }
  finally { scene.busy = false; }
}

function missed(r, btn) {
  scene.act.misses += 1;
  if (btn) { btn.disabled = true; btn.classList.add("gone", "miss"); }
  const why = $("#sc-act .sc-why"); why.hidden = false; why.textContent = "";
  if (r.wrong && r.en) why.append(el("b", "", `“${r.wrong}” is “${r.en}”. `));
  if (r.tokens) { const p = el("p", "sc-yours"); p.lang = "pap"; r.tokens.forEach((t) => p.append(el("span", t.slip ? "slip" : "", t.t))); why.append(p); }
  why.append(r.text);
  if (r.can_claim) { const b = el("button", "flag-go", "Mine is right too"); b.type = "button"; b.onclick = claimLine; why.append(" ", b); }
  if (r.names?.length) why.append(nameButtons(r.names, () => act({ answer: $("#sc-act input").value.trim() })));
  if (scene.act.s.tiles) {
    if (r.keep != null) { scene.order = scene.order.slice(0, r.keep); drawTiles(); }
    const line = $("#sc-act .answer-line"); line.classList.add("shake"); setTimeout(() => line.classList.remove("shake"), 450);
  }
  keepInView();
}

function finishAct(r) {
  const i = scene.act.i;
  scene.done.set(i, { success: r.ok, said: r.said, example: r.example, text: r.text });
  scene.act = null;
  $("#sc-act").innerHTML = "";
  playScene();
}

function showSceneEnd() {
  const box = $("#sc-act"); box.className = "scene-act end"; box.innerHTML = "";
  const b = el("button", "st-btn primary", scene.data.chat ? "Close the chat " : "Close the scene "); b.append(el("kbd", "", "↵")); b.id = "sc-go"; b.onclick = closeScene;
  box.append(b);
  b.focus({ preventScroll: true });
}
async function closeScene() {
  if (scene.busy) return;
  scene.busy = true;
  try { applyStep(await api(`/api/lessons/${lesson.run.id}/next`, { method: "POST" })); }
  catch (e) { toast(["Could not finish: " + e.message]); }
  finally { scene.busy = false; }
}

// Number keys pick, Enter goes on. Typing in the field keeps its own keys.
function sceneKey(e) {
  const typing = document.activeElement?.tagName === "INPUT";
  if (typing) return;
  if (/^[1-9]$/.test(e.key)) { const c = $$("#sc-act .choice")[Number(e.key) - 1]; if (c && !c.disabled) { e.preventDefault(); c.click(); } return; }
  if (e.key === "Backspace" && scene.act?.s.tiles && scene.order.length) { e.preventDefault(); scene.order.pop(); drawTiles(); return; }
  if (e.key === "Enter" && !document.activeElement?.closest("#sc-act, #sc-log, .lesson-side")) { e.preventDefault(); $("#sc-go")?.click(); }
}

// ------------------------------------------------------------------ afterwards: the scene as it reads
function sceneSummary(box, s) {
  $("#ls-entry").innerHTML = '<p class="st-muted small">Tap any word to see what it means.</p>';
  const hero = el("div", "sum-hero");
  hero.append(el("span", "st-outline sum-xp", `+${s.xp}`), el("div", "st-kicker", "XP"), el("h1", "", s.title));
  hero.append(el("p", "st-hero-line", `${s.chat ? s.label : `${s.story}, ${s.label.toLowerCase()}`}. ` + (s.memory ? `${s.right} of ${s.total} lines from memory, first time.` : `${s.right} of ${s.total} right first time.`)));
  box.append(hero);
  if (s.words.length) {
    box.append(el("h2", "sum-h", "Words you met on the way"));
    const ul = el("ul", "sum-items");
    s.words.forEach((w) => { const li = el("li"); const t = el("span"); const b = el("b", "", w.form); b.lang = "pap"; t.append(b, el("small", "", w.gloss)); li.append(t); ul.append(li); });
    box.append(ul);
  }
  box.append(el("h2", "sum-h", s.chat ? "The chat, start to finish" : "The scene, start to finish"), transcript(s.transcript));
}

function transcript(rows) {
  const t = el("div", "sc-script");
  rows.forEach((x) => {
    if (x.note) { t.append(el("p", "sc-note", x.en)); return; }
    const row = el("div", "sc-row" + (x.who === "You" ? " mine" : ""));
    const pap = el("div"); if (x.who) pap.append(el("b", "sc-who", x.who)); pap.append(sceneTokens(x.tokens));
    row.append(pap, el("p", "sc-row-en", x.en || ""));
    t.append(row);
  });
  return t;
}

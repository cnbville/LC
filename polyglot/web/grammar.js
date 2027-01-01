// The Grammar page: the sentence lab, the map of all patterns, and "change one thing", a chain of quick steps.
// Loads after app.js and story.js and before path.js, whose helpers (lesson, startNode, raiseSheet, dropSheet, lessonToken) it uses when called.

const gram = { options: null, now: null, before: null, guess: false, seq: 0, map: null };
const LAB_START = { who: "mi", when: "now", neg: false, verb: "kome", what: "0", time: "", ask: "" };
const ROLE = { who: "who", neg: "not", when: "when", verb: "does", what: "what", time: "time", ask: "asks" };

async function loadGrammar() {
  const [map, options] = await Promise.all([api(`/api/learners/${state.learner.id}/grammar`), gram.options || api("/api/lab")]);
  gram.map = map; gram.options = options;
  gramMap(); gramSide(); gramWays();
  if (!gram.now) { gram.now = { ...LAB_START }; gram.before = null; }
  drawPicks(); await sayLab();
}

// ------------------------------------------------------------------ a sentence in its parts
// Every word with the part it plays under it. blank: show only the place of the words that are new.
function partsLine(parts, { labels = true, blank = false, onShow = null } = {}) {
  const line = el("div", "parts" + (labels ? "" : " plain"));
  parts.forEach((p) => {
    const box = el("span", `part ${p.role}` + (p.new ? " new" : ""));
    const hide = blank && p.new || p.t === "";
    const w = el(hide && onShow ? "button" : "span", "part-w" + (hide ? " hidden-w" : ""), hide ? "?" : p.t); w.lang = "pap";
    if (hide && onShow) { w.type = "button"; w.setAttribute("aria-label", "Show the word"); w.onclick = onShow; }
    box.append(w);
    if (labels) box.append(el("span", "part-l", ROLE[p.role]));
    line.append(box);
  });
  return line;
}

// ------------------------------------------------------------------ the lab
function labRow(role, label, buttons) {
  const row = el("div", `lab-row ${role}`); row.dataset.part = role;
  const chips = el("div", "lab-chips"); chips.append(...buttons);
  row.append(el("span", "lab-label", label), chips);
  return row;
}

function drawPicks() {
  const o = gram.options, now = gram.now, box = $("#lab-picks"); box.innerHTML = "";
  const chip = (dim, id, label, on) => {
    const b = el("button", "", label); b.type = "button"; b.setAttribute("aria-pressed", String(on)); b.dataset.dim = dim; b.dataset.id = id;
    b.onclick = () => pickLab(dim, id);
    return b;
  };
  const verb = o.verbs.find((v) => v.id === now.verb);
  box.append(
    labRow("who", "Who", o.who.map((x) => chip("who", x.id, x.label, now.who === x.id))),
    labRow("when", "When", o.when.map((x) => chip("when", x.id, x.label, now.when === x.id))),
    labRow("neg", "Not", [chip("neg", "no", "not", now.neg)]),
    labRow("ask", "Ask", o.ask.map((x) => chip("ask", x.id, x.label, now.ask === x.id))),
    labRow("verb", "Does", o.verbs.map((x) => chip("verb", x.id, x.label, now.verb === x.id))),
    labRow("what", "What", verb.what.map((x) => chip("what", x.id, x.label, now.what === x.id))),
    labRow("time", "Time", o.time.map((x) => chip("time", x.id, x.label, now.time === x.id))),
  );
}

function pickLab(dim, id) {
  const next = { ...gram.now };
  if (dim === "neg") next.neg = !next.neg;
  else if (dim === "time" || dim === "ask") next[dim] = next[dim] === id ? "" : id;  // a second tap takes it out again
  else next[dim] = id;
  if (dim === "verb") next.what = "0";
  if (JSON.stringify(next) === JSON.stringify(gram.now)) return;
  if (!gram.trouble) gram.before = gram.now;
  gram.now = next;
  $$("#lab-picks button").forEach((b) => {
    const d = b.dataset.dim;
    b.setAttribute("aria-pressed", String(d === "neg" ? next.neg : next[d] === b.dataset.id));
  });
  if (dim === "verb") {
    drawPicks();
    $(`#lab-picks button[data-dim="verb"][data-id="${id}"]`)?.focus({ preventScroll: true });
  }
  sayLab();
}

async function sayLab() {
  const n = ++gram.seq;
  let r;
  try { r = await api("/api/lab", { method: "POST", body: { now: gram.now, before: gram.before } }); }
  catch (e) { toast(["The lab didn't answer: " + e.message]); return; }
  if (n !== gram.seq) return;  // a later tap has overtaken this one
  const line = $("#lab-line"), note = $("#lab-note"), en = $("#lab-en");
  gram.trouble = r.trouble || null;
  $$("#lab-picks .lab-row").forEach((x) => x.classList.toggle("clash", !!r.trouble?.parts.includes(x.dataset.part)));
  line.classList.toggle("off", !!r.trouble);
  if (r.trouble) { note.className = "lab-note clash"; note.textContent = r.trouble.text; en.textContent = ""; return; }
  gram.last = r;
  const guess = gram.guess && gram.before && r.parts.some((p) => p.new);
  const draw = (blank) => { line.innerHTML = ""; line.append(partsLine(r.parts, { blank, onShow: () => draw(false) })); note.textContent = blank ? "What goes there? Say it to yourself, then tap the gap." : r.note; };
  note.className = "lab-note";
  en.textContent = r.en;
  draw(guess);
}

$("#lab-guess").onclick = () => {
  gram.guess = !gram.guess; $("#lab-guess").setAttribute("aria-pressed", String(gram.guess));
  if (!gram.guess && gram.last && !gram.trouble) sayLab();
};
$("#lab-reset").onclick = () => { gram.now = { ...LAB_START }; gram.before = null; drawPicks(); sayLab(); };

// ------------------------------------------------------------------ beside it: what to practise
function gramSide() {
  const m = gram.map;
  $("#gm-met").textContent = m.met; $("#gm-solid").textContent = m.solid; $("#gm-due").textContent = m.due;
  $("#gm-total").textContent = `of ${m.total} patterns`;
  const mix = $("#gm-mix");
  mix.disabled = m.met < 3;
  $("#gm-mix-text").textContent = m.met < 3 ? "Opens once you've met three patterns in the course." : m.due ? `${m.due} ${m.due === 1 ? "pattern is" : "patterns are"} due for a check. Ten quick tasks.` : "Nothing is due. Ten quick tasks on the ones that are least sure.";
}
$("#gm-mix").onclick = () => startNode("patterns");
$("#gm-chain").onclick = () => startNode("chain");

// ------------------------------------------------------------------ how people really say it
// Each way of shortening: what happens, two sentences both ways, and how common it is. The first row is open, the rest a tap away.
const SOURCES = { songs: "Songs", blogs: "Blogs", news: "News" };
function gramWays() {
  const box = $("#gm-ways"), all = $("#gm-ways-all"), rows = gram.map.everyday; box.innerHTML = "";
  const row = getComputedStyle(box).gridTemplateColumns.split(" ").length, first = row === 2 ? 4 : Math.max(3, row); // full rows only
  const fold = (shut) => {
    $$(".way", box).forEach((c, i) => { c.hidden = shut && i >= first; });
    all.setAttribute("aria-expanded", String(!shut)); all.textContent = shut ? `Show all ${rows.length}` : "Show fewer";
  };
  rows.forEach((w) => box.append(wayCard(w)));
  all.hidden = rows.length <= first;
  all.onclick = () => { const shut = all.getAttribute("aria-expanded") === "true"; fold(shut); if (shut) box.scrollIntoView({ block: "nearest" }); };
  fold(true);
}

function wayCard(w) {
  const card = el("section", "way card st-panel"), h = el("h3", "", w.title.replaceAll(" → ", "\u00a0→\u00a0")), ul = el("ul", "way-pairs"), dl = el("dl", "way-share");
  if (w.pairs[0].short) h.lang = "pap";
  w.pairs.forEach((p) => {
    const li = el("li"), a = el("span", "way-full", p.full); a.lang = "pap"; li.append(a);
    if (p.short) { const b = el("b", "", p.short); b.lang = "pap"; li.append(b); }
    li.append(el("small", "", p.en)); ul.append(li);
  });
  Object.entries(SOURCES).forEach(([k, name]) => {
    const s = w.share[k], bar = el("span", "way-bar"), fill = el("i"), d = el("dd");
    fill.style.width = `${s.pct}%`; bar.append(fill); bar.setAttribute("aria-hidden", "true");
    d.append(bar, el("span", "way-pct", `${s.pct}%`)); d.title = `${s.short.toLocaleString()} of ${s.all.toLocaleString()} times`;
    dl.append(el("dt", "", name), d);
  });
  card.append(h, el("p", "", w.text), ul, dl);
  if (w.unit) {
    const go = el("button", "flag-go", `Unit ${w.unit.no}: ${w.unit.title}`); go.type = "button"; go.onclick = () => (w.pattern ? openPattern(w.pattern) : openGuide(w.unit.id));
    const p = el("p", "way-go", "You practise it in "); p.append(go); card.append(p);
  }
  return card;
}

// ------------------------------------------------------------------ the map
function gramMap() {
  const box = $("#gram-map"); box.innerHTML = "";
  gram.map.groups.forEach((g, i) => {
    const card = el("section", "gm-group st-panel card");
    const h = el("header"); h.append(el("span", "st-outline gm-n", String(i + 1)), el("h2", "", g.title), el("small", "", `${g.solid} / ${g.patterns.length}`));
    const ul = el("ul");
    g.patterns.forEach((p) => {
      const li = el("li"), b = el("button", "gm-row " + p.state); b.type = "button";
      const dot = el("span", "gm-dot"); dot.style.setProperty("--m", `${Math.round(p.mastery * 100)}%`);
      dot.title = { new: "Not met yet", learning: "Learning", solid: "Solid" }[p.state];
      const t = el("span", "gm-t"); t.append(el("b", "", p.title));
      const ex = el("small"); ex.lang = "pap"; p.example.split("*").forEach((x, k) => ex.append(k % 2 ? el("i", "", x) : x)); t.append(ex);
      b.append(dot, t); li.dataset.find = " " + bare([p.title, p.example.replace(/\*/g, ""), p.en, p.find].join(" ")); li.dataset.group = " " + bare(g.title);
      if (p.due) b.append(el("span", "st-pill gold", "due"));
      b.onclick = () => openPattern(p.id);
      li.append(b); ul.append(li);
    });
    card.append(h, ul); box.append(card);
  });
  findRule();
}

const bare = (s) => s.toLowerCase().normalize("NFD").replace(/\p{M}/gu, "").replace(/[^\p{L}\d'-]+/gu, " ").trim();
// Every word typed has to start a word of the rule: "was do" finds tabata, "plural" the two about -nan.
// If no rule has them all, "tenses" counts as "tense", and after that the name of the group counts too.
function findRule() {
  const typed = bare($("#gm-find").value).split(" ").filter(Boolean), single = typed.map((w) => (w.length > 3 ? w.replace(/s$/, "") : w));
  const rules = $$("#gram-map li"), own = (li) => li.dataset.find, group = (li) => li.dataset.find + li.dataset.group;
  const having = ([words, of]) => rules.filter((li) => words.every((w) => of(li).includes(" " + w) || of(li).includes("-" + w)));
  const found = [[typed, own], [single, own], [single, group]].map(having).find((x) => x.length) || [];
  rules.forEach((li) => { li.hidden = !found.includes(li); });
  $$("#gram-map .gm-group").forEach((card) => { card.hidden = !$$("li", card).some((li) => !li.hidden); });
  $("#gm-none").hidden = found.length > 0;
  if (!found.length) $("#gm-none").textContent = "No rule has that in it. Try one word, or look the word up in the Dictionary.";
}
$("#gm-find").addEventListener("input", findRule);

async function openPattern(id) {
  let c;
  try { c = await api(`/api/learners/${state.learner.id}/grammar/${id}`); }
  catch (e) { toast(["Could not open it: " + e.message]); return; }
  closeSheet();
  const sheet = $("#gc-sheet"); sheet.innerHTML = "";
  const head = el("header", "gc-head");
  const t = el("div"); t.append(el("div", "st-label", c.group), el("h2", "", c.title));
  const x = el("button", "st-icon-btn", "✕"); x.type = "button"; x.setAttribute("aria-label", "Close"); x.onclick = closePattern;
  head.append(t, x); sheet.append(head);

  const look = el("div", "look");
  c.look.forEach((row) => { const r = el("div", "look-row"); const p = el("p", "sentence"); p.lang = "pap"; row.tokens.forEach((k) => p.append(plainToken(k))); r.append(p, el("p", "st-muted", row.en)); look.append(r); });
  sheet.append(look);

  const rest = el("div", "gc-rest");
  const showRest = () => { rest.hidden = false; };
  if (c.state === "new") {
    // Not met yet: have a go at the question before the rule is told.
    const ask = el("div", "gc-ask"); ask.append(el("p", "ex-prompt small-p", c.ask));
    const list = el("div", "choices long");
    c.options.forEach((o) => {
      const b = el("button", "choice", o); b.type = "button";
      b.onclick = () => {
        const ok = o === c.right; b.classList.add(ok ? "right" : "miss");
        if (!ok) { b.disabled = true; return; }
        $$("button", list).forEach((k) => (k.disabled = true)); showRest(); rest.scrollIntoView({ block: "nearest", behavior: "smooth" });
      };
      list.append(b);
    });
    ask.append(list); sheet.append(ask); rest.hidden = true;
  }
  rest.append(el("p", "rule-text", c.rule));
  if (c.table.length) {
    const tb = el("div", "rule-table");
    c.table.forEach(([a, b]) => { const r = el("div", "rule-row"); const p = el("span", "pap", a); p.lang = "pap"; r.append(p, el("span", "", b)); tb.append(r); });
    rest.append(tb);
  }
  if (c.mistake) { const m = el("p", "rule-mistake"); m.append(el("b", "", "Watch out: "), c.mistake); rest.append(m); }
  const list = (title, rows, line) => {
    if (!rows.length) return;
    rest.append(el("h3", "gc-h", title));
    const ul = el("ul", "gc-ex");
    rows.forEach((r) => { const li = el("li"); const p = el("p", "sentence small-s"); p.lang = "pap"; r.tokens.forEach((k) => p.append(plainToken(k))); li.append(p, el("p", "st-muted", line(r))); ul.append(li); });
    rest.append(ul);
  };
  list("In use", c.examples, (r) => r.en);
  list("In the story", c.story, (r) => `${r.en} (${r.who ? r.who + ", " : ""}${r.label.toLowerCase()})`);
  sheet.append(rest);

  const row = el("div", "st-actions gc-go");
  const go = el("button", "st-btn primary", c.state === "new" ? "Learn it now" : "Practise this"); go.type = "button"; go.onclick = () => { closePattern(); startNode(`drill:${c.id}`); };
  row.append(go);
  sheet.append(row);
  raiseSheet(sheet); $("#g-scrim").onclick = closePattern;
  x.focus({ preventScroll: true });
}
document.addEventListener("keydown", (e) => { if (e.key === "Escape" && !$("#gc-sheet").hidden) { e.stopPropagation(); closePattern(); } });
function closePattern() { dropSheet($("#gc-sheet")); $("#g-scrim").onclick = closeSheet; }

// A word in the sheet: marked where it's the point, no lookup.
function plainToken(k) { return el("span", (k.mark || k.target ? "w mark" : ""), k.t); }

// ------------------------------------------------------------------ change one thing: a chain of sentences
const link = { data: null, done: null, busy: false };

function enterChain(r) {
  lesson.run = r.run; lesson.ex = null; lesson.result = null; lesson.finished = false;
  link.data = r.chain; link.done = null;
  $("#ls-ex").hidden = true; $("#ls-foot").hidden = true; $("#ls-sum").hidden = true; $("#ls-chain").hidden = false; $("#ls-tally").hidden = true;
  $("#ls-entry").innerHTML = '<p class="st-muted small">Every word you need is on the screen. Look up any other word here.</p>';
  drawChain();
  window.scrollTo(0, 0);
}
function leaveChain() { if (link.data) $("#ls-tally").hidden = false; $("#ls-chain").hidden = true; link.data = null; link.done = null; finder(null); }

function drawChain() {
  const c = link.data, box = $("#ls-chain"); box.innerHTML = "";
  const head = el("div", "exer-head"); head.append(el("span", "st-pill", "Change one thing"), el("span", "st-muted small", "Each sentence is the one before, with one thing different."));
  const past = el("ol", "ch-past"); past.setAttribute("aria-label", "The sentences so far");
  c.made.slice(-3, -1).forEach((m) => { const li = el("li", m.success ? "" : "miss"); li.append(partsLine(m.parts.map(({ role, t }) => ({ role, t })), { labels: false }), el("small", "", m.en)); past.append(li); });
  const from = el("div", "ch-from"); from.append(partsLine(c.parts), el("p", "ch-en", c.en));
  const to = el("div", "ch-to"); to.append(el("span", "st-label", "Now say"));
  const en = el("p", "ch-target"); c.to.forEach((w, i) => { if (i && !/^[.?]$/.test(w.t)) en.append(" "); en.append(w.new ? el("mark", "", w.t) : w.t); }); to.append(en);
  if (c.given.length) { const g = el("p", "sc-fresh"); c.given.forEach((x) => { const s = el("span"); const b = el("b", "", x.pap); b.lang = "pap"; s.append(b, ` ${x.en}`); g.append(s); }); to.append(g); }
  const form = el("form", "sc-type");
  const inp = el("input"); inp.name = "answer"; inp.lang = "pap"; inp.placeholder = "Type the new sentence…"; inp.maxLength = 200; inp.setAttribute("aria-label", "The new sentence");
  inp.autocomplete = "off"; inp.spellcheck = false; inp.setAttribute("autocapitalize", "off"); inp.setAttribute("autocorrect", "off");
  const acc = el("div", "accents"); accentKeys(acc, inp);
  form.append(inp, acc);
  form.onsubmit = (e) => { e.preventDefault(); if (link.done) return nextLink(); if (inp.value.trim()) answerLink(inp.value.trim()); };
  const why = el("div", "ch-why"); why.setAttribute("role", "status"); why.hidden = true;
  const row = el("div", "st-actions sc-buttons");
  const go = el("button", "st-btn primary", "Check "); go.type = "button"; go.append(el("kbd", "", "↵")); go.id = "ch-go"; go.onclick = () => form.requestSubmit();
  const hint = el("button", "st-btn glass", "Hint "); hint.type = "button"; hint.append(el("kbd", "", "⌘H")); hint.id = "ch-hint"; hint.onclick = hintLink;
  row.append(go, hint);
  box.append(head, past, from, to, form, why, row);
  finder(inp);
  setTimeout(() => inp.focus({ preventScroll: true }), 40);
}

async function answerLink(answer) {
  if (link.busy) return;
  link.busy = true;
  try { const r = await api(`/api/lessons/${lesson.run.id}/answer`, { method: "POST", body: { answer } }); lesson.run = r.run; r.done ? linkDone(r) : linkNote(r); }
  catch (e) { toast(["Could not check that: " + e.message]); }
  finally { link.busy = false; }
}
async function hintLink() {
  if (link.busy || link.done) return;
  link.busy = true;
  try { const r = await api(`/api/lessons/${lesson.run.id}/hint`, { method: "POST" }); lesson.run = r.run; r.done ? linkDone(r) : linkNote(r); }
  catch (e) { toast(["No hint came back: " + e.message]); }
  finally { link.busy = false; }
}

function linkNote(r) {
  const why = $("#ls-chain .ch-why"); why.hidden = false; why.innerHTML = ""; why.className = "ch-why" + (r.hint ? " tip" : "");
  if (r.hint) $("#ch-hint").firstChild.textContent = "Show me ";
  if (r.parts) why.append(partsLine(r.parts));
  if (r.tokens) { const p = el("p", "sentence small-s"); r.tokens.forEach((t) => p.append(el("span", t.slip ? "w slip" : "", t.t))); why.append(p); }
  if (r.text) why.append(el("p", "", r.text));
  if (!r.hint) { const f = $("#ls-chain .sc-type"); f.classList.add("shake"); setTimeout(() => f.classList.remove("shake"), 450); }
  $("#ls-chain input").focus({ preventScroll: true });
}

function linkDone(r) {
  if (r.already) return nextLink();
  link.done = r;
  updateBar(r.run);
  const box = $("#ls-chain");
  $(".sc-type", box).hidden = true; $("#ch-hint").hidden = true;
  const why = $(".ch-why", box); why.hidden = false; why.innerHTML = ""; why.className = "ch-why " + (r.ok ? "good" : "shown");
  why.append(el("span", "st-label", r.ok ? (r.first ? "Right" : "Got it") : "It's"), partsLine(r.said.parts));
  if (r.note) why.append(el("p", "", r.note));
  if (r.said.note) why.append(el("p", "ch-rule", r.said.note));
  const go = $("#ch-go"); go.firstChild.textContent = lesson.run.pos + 1 >= lesson.run.total ? "Finish " : "Next "; go.onclick = nextLink; go.focus({ preventScroll: true });
  $(".sc-buttons", box).scrollIntoView({ block: "nearest", behavior: "smooth" });
}
async function nextLink() {
  if (link.busy) return;
  link.busy = true;
  try { applyStep(await api(`/api/lessons/${lesson.run.id}/next`, { method: "POST" })); }
  catch (e) { toast(["Could not go on: " + e.message]); }
  finally { link.busy = false; }
}
function chainKey(e) {
  if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "h") { e.preventDefault(); return hintLink(); }
  if (e.key === "Enter" && document.activeElement?.tagName !== "INPUT" && document.activeElement?.tagName !== "BUTTON") { e.preventDefault(); $("#ch-go")?.click(); }
}

// The whole chain, read from top to bottom, at the end.
function chainSummary(box, s) {
  const hero = el("div", "sum-hero");
  hero.append(el("span", "st-outline sum-xp", `+${s.xp}`), el("div", "st-kicker", "XP"), el("h1", "", s.right === s.total ? "Every step right" : "Chain done"));
  hero.append(el("p", "st-hero-line", `${s.right} of ${s.total} right first time. Read it from top to bottom: what moved each time?`));
  box.append(hero);
  const ol = el("ol", "ch-all");
  s.chain.forEach((m) => { const li = el("li", m.success ? "" : "miss"); li.append(partsLine(m.parts, { labels: false }), el("small", "", m.en)); if (!m.success) li.lastChild.append(el("span", "st-pill", "not first time")); ol.append(li); });
  box.append(ol);
}

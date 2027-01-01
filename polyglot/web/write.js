// The Write page: a short text about the learner's own life, read over while they type, saved, and turned around.
// Loads last: it uses helpers from app.js, story.js, grammar.js and path.js (typeOver, accentKeys, bindFinder, face, openPattern).

const OWN_CHOICE = {
  id: "", ask: "Skirbi loke bo ke", en: "Write what you like", help: "No question this time. Three sentences are a text already.",
  starts: [{ pap: "Awe mi …", en: "Today I …" }, { pap: "Mi ta pensa ku …", en: "I think that …" }, { pap: "Bo sa ku … ?", en: "Do you know that …?" }], goals: [], example: null,
};
const desk = { who: null, home: null, prompt: OWN_CHOICE, id: null, saved: "", read: null, seq: 0, timer: 0, last: "", shown: new Set() };
const paper = $("#wr-text");
const deskPath = (rest = "") => `/api/learners/${state.learner.id}/texts${rest}`;
const plural = (n, one) => `${n} ${n === 1 ? one : one + "s"}`;

accentKeys($("#wr-accents"), paper);
bindFinder($("#wr-find"), $("#wr-found"), () => paper, $("#wr-entry"), { short: true });
const showWord = async (w) => renderEntry($("#wr-entry"), await lookup(w), { missing: w, short: true });

// What is being written is kept until it is saved: one draft for every question and every saved text. It is kept on this
// device and in the learner's data, because the window of the Mac app forgets what a page keeps once it is closed.
const drafts = {
  timer: 0,
  key: () => `pg_drafts_${state.learner.id}`,
  all() { try { return JSON.parse(localStorage.getItem(drafts.key())) || { ...desk.home?.drafts }; } catch { return {}; } },
  put(name, text) {
    const d = drafts.all(), to = deskPath("/drafts"); if (text?.trim()) d[name] = text; else delete d[name]; d.last = name;
    localStorage.setItem(drafts.key(), JSON.stringify(d));
    clearTimeout(drafts.timer); drafts.timer = setTimeout(() => api(to, { method: "PUT", body: d }).catch(() => {}), 600);
  },
  here: () => (desk.id ? `t${desk.id}` : `q${desk.prompt.id}`),
};

async function loadWriting() {
  try { desk.home = await api(deskPath()); } catch (e) { toast(["The page didn't load: " + e.message]); return; }
  if (desk.who !== state.learner.id) {
    desk.who = state.learner.id; $("#wr-entry").innerHTML = "";
    const kept = drafts.all(), last = kept[kept.last] ? kept.last : ""; // go on with what wasn't finished, if anything
    const text = last[0] === "t" && desk.home.texts.find((t) => `t${t.id}` === last);
    if (text) openText(text); else openQuestion(question(last[0] === "q" ? last.slice(1) : desk.home.today));
  } else fitPaper();
  drawQuestions(); drawTexts();
}
const question = (id) => desk.home.prompts.find((p) => p.id === id) || OWN_CHOICE;

// ------------------------------------------------------------------ the question and the paper
function openQuestion(p) { open_(p, null, drafts.all()[`q${p.id}`] || ""); }
function openText(t) {
  open_(question(t.prompt), t.id, drafts.all()[`t${t.id}`] || t.text, t.text);
  api(`/api/texts/${t.id}`).then((r) => { if (desk.id === t.id) drawTurns(r.turns); }).catch(() => {});
}
function open_(p, id, text, saved = "") {
  Object.assign(desk, { prompt: p, id, saved, read: null, last: text }); desk.shown.clear();
  $("#wr-label").textContent = id ? "Your text" : p.id && p.id === desk.home.today ? "Today's question" : "Your turn";
  $("#wr-ask").textContent = p.ask; $("#wr-en").textContent = p.en; $("#wr-help").textContent = p.help;
  const box = $("#wr-starts"); box.innerHTML = "";
  p.starts.forEach((s) => {
    const b = el("button", "start"), pap = el("b", "", s.pap); b.type = "button"; pap.lang = "pap";
    b.append(pap, el("small", "", s.en)); b.onclick = () => putStart(s.pap); box.append(b);
  });
  const who = p.example && (p.example.who === "E bisiña" ? "the neighbour" : p.example.who), see = $("#wr-show");
  see.hidden = !who; see.textContent = who ? `How ${who} answered it` : ""; see.setAttribute("aria-expanded", "false"); $("#wr-example").hidden = true;
  paper.value = text; drawTurns([]); drawRead(null); fitPaper(); readOver(!!saved && text === saved);
}

// The start of a sentence goes in where the cursor is, and the first gap in it is ready to be typed over.
function putStart(pap) {
  const a = paper.selectionStart, before = paper.value.slice(0, a), last = pap.indexOf("…") === pap.length - 1;
  const put = (before && !/\s$/.test(before) ? " " : "") + (last ? pap.slice(0, -1) : pap), gap = put.indexOf("…");
  typeOver(paper, a, paper.selectionEnd, put);
  if (gap >= 0) paper.setSelectionRange(a + gap, a + gap + 1);
}

function fitPaper() { paper.style.height = "auto"; paper.style.height = `${paper.scrollHeight}px`; }
addEventListener("resize", () => { if (state.view === "writing") fitPaper(); });

paper.addEventListener("input", () => {
  const text = paper.value, was = desk.last;
  if (desk.read && text !== was) { // the marks move along with the text until the next reading is back
    let a = 0, z = 0;
    while (a < was.length && a < text.length && was[a] === text[a]) a++;
    while (z < was.length - a && z < text.length - a && was[was.length - 1 - z] === text[text.length - 1 - z]) z++;
    const by = text.length - was.length;
    desk.read.notes.forEach((n) => { n.at = n.at.flatMap(([s, e]) => (e <= a ? [[s, e]] : s >= was.length - z ? [[s + by, e + by]] : [])); });
  }
  desk.last = text;
  fitPaper(); drawMarks(); drawSave();
  drafts.put(drafts.here(), text === desk.saved ? "" : text);
  clearTimeout(desk.timer); desk.timer = setTimeout(() => readOver(false), 550);
});
paper.addEventListener("keydown", (e) => { if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) { e.preventDefault(); saveText(); } });
["click", "keyup"].forEach((k) => paper.addEventListener(k, () => {
  const at = paper.selectionStart;
  $$("#wr-notes .note").forEach((li) => li.classList.toggle("on", !!desk.read?.notes[li.dataset.n]?.at.some(([a, z]) => at >= a && at <= z)));
}));
paper.addEventListener("dblclick", () => {
  const w = paper.value.slice(paper.selectionStart, paper.selectionEnd).trim();
  if (w && !/\s/.test(w)) showWord(w);
});

// ------------------------------------------------------------------ reading over
async function readOver(done) {
  clearTimeout(desk.timer);
  if (!state.learner) return;
  const n = ++desk.seq, text = paper.value;
  if (!text.trim()) { drawRead(null); return; }
  let r;
  try { r = await api(deskPath("/read"), { method: "POST", body: { text, prompt: desk.prompt.id, done } }); }
  catch (e) { $("#wr-state").textContent = "Your text couldn't be read over: " + e.message; return; }
  if (n === desk.seq && text === paper.value) drawRead(r);
}

function drawMarks() {
  const under = $("#wr-under"), text = paper.value; let at = 0; under.innerHTML = "";
  (desk.read?.notes || []).flatMap((n) => n.at.map(([a, z]) => [a, z, n.kind])).sort((x, y) => x[0] - y[0]).forEach(([a, z, kind]) => {
    if (a < at) return;
    under.append(text.slice(at, a), el("i", kind, text.slice(a, z))); at = z;
  });
  under.append(text.slice(at) + "\n");
}

const NOTE_KINDS = { accent: "accent", word: "spelling", slip: "grammar" };
function drawRead(r) {
  desk.read = r; drawMarks(); drawSave(); drawUsed(r);
  const notes = r?.notes || [], list = $("#wr-notes"), says = $("#wr-state"), accents = notes.filter((n) => n.kind === "accent");
  $("#wr-count").textContent = r ? `${plural(r.sentences, "sentence")} · ${plural(r.words, "word")}` : "";
  $("#wr-n").textContent = notes.length ? `${notes.length} to look at` : "";
  says.hidden = !!notes.length; says.classList.toggle("fine", !!r?.clean);
  says.textContent = !r ? "Spelling, accents and the usual grammar slips are checked while you type. It works without internet."
    : r.clean ? `Nothing found in ${r.clean === 1 ? "this sentence" : `these ${r.clean} sentences`}. The check knows spelling and common slips, not what you meant to say.` : "Finish the sentence and it gets read over.";
  $("#wr-allaccents").hidden = accents.length < 2; $("#wr-allaccents").textContent = `Put in all ${accents.length} accents`;
  list.innerHTML = ""; notes.forEach((n, i) => list.append(noteRow(n, i)));
  drawShort(r?.short || []);
}

// Short forms, m'a for mi a: no mistakes, so they stand apart from what there is to look at.
function drawShort(rows) {
  const box = $("#wr-short"); box.innerHTML = ""; box.hidden = !rows.length;
  if (!rows.length) return;
  const p = el("p"); p.append(el("b", "", "The way people say it: "));
  rows.forEach((x, i) => { const s = el("span", "", `${i ? ", " : ""}${x.said} (${x.full})`); s.lang = "pap"; p.append(s); });
  p.append(". Fine in a message. In a letter you'd write it in full.");
  const b = el("button", "st-btn glass small", "Write it in full"); b.type = "button"; b.onclick = () => swap(rows.flatMap((x) => x.at.map(([a, z]) => [a, z, x.full])));
  box.append(p, b);
}

function noteRow(n, i) {
  const li = el("li", `note ${n.kind}`), head = el("div", "note-head"), acts = el("div", "note-acts"), key = `${n.said}>${n.better}`; li.dataset.n = i;
  const button = (label, onclick, cls = "") => { const b = el("button", `st-btn glass small ${cls}`, label); b.type = "button"; b.onclick = onclick; acts.append(b); return b; };
  const said = el("button", "note-said", n.said); said.type = "button"; said.lang = "pap"; said.title = "Show me where";
  said.onclick = () => { if (n.at[0]) { paper.focus(); paper.setSelectionRange(...n.at[0]); } };
  head.append(said, el("small", "", NOTE_KINDS[n.kind] + (n.at.length > 1 ? ` ×${n.at.length}` : "")));
  li.append(head, el("p", "", n.text));
  if (n.kind === "accent") button(`Change to ${n.better}`, () => change(n, n.better));
  if (n.kind === "word") {
    n.suggest.forEach((w) => { button(w, () => change(n, w)).lang = "pap"; });
    button("Leave it", async () => { await api(`/api/learners/${state.learner.id}/own-words`, { method: "POST", body: { word: n.said } }); readOver(false); }, "quiet").title = "A name, or a word you know is right";
  }
  if (n.kind === "slip") {
    const why = el("p", "note-why", n.why), seen = desk.shown.has(key); why.hidden = !seen;
    const fix = button(n.better ? `Change to ${n.better}` : "Take it out", () => change(n, n.better)); fix.hidden = !seen;
    const tell = button("Tell me", () => { desk.shown.add(key); why.hidden = fix.hidden = false; tell.hidden = true; }); tell.hidden = seen;
    if (n.pattern) button("How it works", () => openPattern(n.pattern), "quiet");
    li.append(why);
  }
  li.append(acts);
  return li;
}

// Put a better word in the place of the one a note is about, everywhere it stands.
function change(n, word) { swap(n.at.map(([a, z]) => [a, z, word])); }
function swap(spots) {
  spots.sort((x, y) => y[0] - x[0]).forEach(([a, z, word]) => {
    let was = paper.value.slice(a, z), end = z;
    if (!word && paper.value[z] === " ") end++; // a word that goes takes its space along
    if (word && was[0] !== was[0].toLowerCase()) word = word[0].toUpperCase() + word.slice(1);
    typeOver(paper, a, end, word);
  });
  readOver(false);
}
$("#wr-allaccents").onclick = () => swap(desk.read.notes.filter((n) => n.kind === "accent").flatMap((n) => n.at.map(([a, z]) => [a, z, n.better])));

// ------------------------------------------------------------------ what is in it
function drawUsed(r) {
  const box = $("#wr-used"), more = $("#wr-try"), used = r?.used || [], goals = r ? r.try : desk.prompt.goals; box.innerHTML = more.innerHTML = "";
  $("#wr-usedn").textContent = used.length ? plural(used.length, "pattern") : ""; $("#wr-used-none").hidden = !!used.length;
  used.forEach((p) => {
    const b = el("button", "used", p.title); b.type = "button"; b.title = "How it works"; b.onclick = () => openPattern(p.id);
    if (p.times > 1) b.append(el("small", "", ` ×${p.times}`));
    box.append(b);
  });
  $("#wr-try-label").hidden = !goals.length;
  goals.forEach((p) => {
    const li = el("li"), b = el("button"), ex = el("span", "", p.example); b.type = "button"; ex.lang = "pap"; b.onclick = () => openPattern(p.id);
    b.append(el("b", "", p.title), ex); li.append(b); more.append(li);
  });
}

// ------------------------------------------------------------------ somebody else's answer
$("#wr-show").onclick = () => {
  const box = $("#wr-example"), x = desk.prompt.example, on = box.hidden; box.hidden = !on; $("#wr-show").setAttribute("aria-expanded", String(on));
  if (!on) return;
  const head = el("header"), who = el("div"), lines = el("div", "ex-lines"), en = el("button", "st-btn glass small", "Show the English"), name = x.who === "E bisiña" ? "Bisiña" : x.who;
  who.append(el("h2", "", name), el("small", "", x.about)); en.type = "button";
  en.onclick = () => { en.textContent = lines.classList.toggle("with-en") ? "Hide the English" : "Show the English"; };
  head.append(face(name), who, en); box.innerHTML = ""; box.append(head, lines);
  x.lines.forEach((l) => {
    const row = el("div"), p = el("p", "sentence small-s"); p.lang = "pap";
    l.tokens.forEach((t) => {
      if (!/\p{L}/u.test(t.t)) { p.append(t.t); return; }
      const b = el("button", "w", t.t); b.type = "button"; b.onclick = () => showWord(t.t); p.append(b);
    });
    row.append(p, el("p", "st-muted", l.en)); lines.append(row);
  });
  box.scrollIntoView({ block: "nearest", behavior: "smooth" });
};

// ------------------------------------------------------------------ saving
function drawSave() {
  const b = $("#wr-keep"), text = paper.value.trim();
  b.disabled = !text || (desk.id && text === desk.saved.trim());
  $("span", b).textContent = !desk.id ? "Save" : b.disabled ? "Saved" : "Save the changes";
  $("#wr-new").hidden = !desk.id;
}
async function saveText() {
  const text = paper.value, was = desk.id; if ($("#wr-keep").disabled) return;
  $("#wr-keep").disabled = true;
  let r;
  try { r = await api(deskPath(), { method: "POST", body: { text, prompt: desk.prompt.id, id: was } }); }
  catch (e) { drawSave(); toast(["Your text wasn't saved: " + e.message]); return; }
  drafts.put(drafts.here(), "");
  desk.id = r.text.id; desk.saved = text; drafts.put(drafts.here(), "");
  $("#wr-label").textContent = "Your text"; readOver(true); drawTurns(r.turns);
  if (!was) toast(["Saved", ...(r.text.xp ? [" · ", el("b", "", `+${r.text.xp} XP`)] : [])]);
  if (r.first.length) toast(r.first.length === 1 ? ["For the first time in a text of yours: ", el("b", "", r.first[0].title)] : [el("b", "", `${r.first.length} patterns`), " for the first time in a text of yours"]);
  desk.home = await api(deskPath()); drawQuestions(); drawTexts();
  if (r.turns.length && !was) $("#wr-turns").scrollIntoView({ block: "nearest", behavior: "smooth" });
}
$("#wr-keep").onclick = saveText;
const toTop = () => scrollTo({ top: 0, behavior: "smooth" });
$("#wr-new").onclick = () => { openQuestion(question(desk.home.today)); toTop(); };

// ------------------------------------------------------------------ turn it around: the learner's own sentences with one thing changed
function drawTurns(rows) {
  const list = $("#wr-turnlist"); $("#wr-turns").hidden = !rows.length; list.innerHTML = "";
  rows.forEach((t) => {
    const li = el("li"), from = el("p", "sentence small-s", t.tokens.map((k) => k.t).join("")), form = el("form"), inp = el("input"), go = el("button", "st-btn glass small", "Check"), says = el("p", "turn-says");
    from.lang = inp.lang = "pap"; inp.autocomplete = "off"; inp.spellcheck = false; inp.setAttribute("autocapitalize", "off"); inp.setAttribute("aria-label", t.todo); inp.placeholder = "Now it goes…";
    says.setAttribute("aria-live", "polite"); form.append(inp, go); li.append(from, el("p", "turn-todo", t.todo), form, says); list.append(li);
    const close = (state_, target, text) => {
      li.className = state_; inp.value = target; inp.disabled = true; says.textContent = text;
      go.type = "button"; go.textContent = "How it works"; go.onclick = () => openPattern(t.pattern);
    };
    if (t.state) close(t.state, t.target, t.state === "right" ? "Right." : "This is how it goes.");
    form.onsubmit = async (e) => {
      e.preventDefault(); if (inp.disabled || !inp.value.trim()) return;
      go.disabled = true;
      try {
        const r = await api(`/api/texts/${desk.id}/turns`, { method: "POST", body: { n: t.n, answer: inp.value } });
        if (r.state) { close(r.state, r.target, r.text); $("input:not(:disabled)", list)?.focus(); } else says.textContent = r.text;
      } catch (err) { says.textContent = "That didn't work: " + err.message; }
      go.disabled = false;
    };
  });
}

// ------------------------------------------------------------------ the questions, and what was written before
function drawQuestions() {
  const h = desk.home, started = drafts.all(), open = h.prompts.filter((p) => p.open), rest = h.prompts.filter((p) => !p.open);
  const card = (p) => {
    const b = el("button", "q-card"), ask = el("b", "", p.ask), foot = el("span", "q-foot"); b.type = "button"; ask.lang = "pap";
    if (p.id && p.id === h.today) foot.append(el("small", "st-pill gold", "Today"));
    if (started[`q${p.id}`]) foot.append(el("small", "st-pill", "Started"));
    if (p.written) { b.classList.add("done"); foot.append(el("small", "st-pill", p.written > 1 ? `Written ${p.written} times` : "Written")); }
    b.append(ask, el("span", "", p.en)); if (foot.childNodes.length) b.append(foot);
    b.onclick = () => { openQuestion(p); drawQuestions(); toTop(); paper.focus({ preventScroll: true }); };
    return b;
  };
  $("#wr-questions").replaceChildren(...open.reverse().map(card), card(OWN_CHOICE));
  $("#wr-laterbox").hidden = !rest.length; $("#wr-latern").textContent = `${rest.length} more from later in the course`;
  $("#wr-later").replaceChildren(...rest.map(card));
}

function drawTexts() {
  const h = desk.home, s = h.stats; $("#wr-keptbox").hidden = !h.texts.length; $("#wr-share").checked = h.share;
  $("#wr-stats").textContent = `${plural(s.texts, "text")}, ${plural(s.sentences, "sentence")}. You've used ${s.patterns} of the ${s.all_patterns} patterns in a text of your own.`;
  $("#wr-kept").replaceChildren(...h.texts.map((t) => {
    const li = el("article", "kept"), text = el("p", "", t.text), foot = el("footer"), day = new Date(t.day + "T12:00").toLocaleDateString(undefined, { weekday: "long", day: "numeric", month: "long" });
    const open = el("button", "st-btn glass small", "Open"), gone = el("button", "st-btn glass small quiet", "Delete"); text.lang = "pap"; open.type = gone.type = "button";
    open.onclick = () => { openText(t); toTop(); };
    gone.onclick = async () => {
      if (!gone.dataset.sure) { gone.dataset.sure = "1"; gone.textContent = "Delete for good?"; setTimeout(() => { delete gone.dataset.sure; gone.textContent = "Delete"; }, 3500); return; }
      await api(`/api/texts/${t.id}`, { method: "DELETE" });
      const here = desk.id === t.id; if (here) desk.id = null; // what is on the paper stays, as a new text
      drafts.put(`t${t.id}`, ""); if (here) { desk.saved = ""; drafts.put(drafts.here(), paper.value); drawTurns([]); drawSave(); }
      desk.home = await api(deskPath()); drawQuestions(); drawTexts();
    };
    foot.append(el("small", "", `${plural(t.sentences, "sentence")} · ${plural(t.patterns, "pattern")}`), gone, open);
    li.append(el("div", "st-label", day), ...(t.ask ? [el("b", "kept-ask", t.ask)] : []), text, foot);
    return li;
  }));
}
$("#wr-share").onchange = async (e) => {
  const on = e.target.checked;
  try { await api(`/api/learners/${state.learner.id}`, { method: "PATCH", body: { tutor_reads_texts: on } }); desk.home.share = on; }
  catch (err) { e.target.checked = !on; toast(["That didn't work: " + err.message]); }
};

// ------------------------------------------------------------------ boot
(async () => {
  if (state.learner) setLearner(state.learner);
  else if (inWindow) { const l = (await api("/api/learners").catch(() => [])).find((x) => x.last); if (l) setLearner(l); }
  show("path");
})();

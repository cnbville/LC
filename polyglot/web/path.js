// A lesson, step by step, and the guidebook of a unit. Loads after app.js and uses its helpers ($, el, api, toast, lookup,
// renderEntry). The course page is in course.js, what a finished step shows in finish.js.

const KIND_LABEL = {
  spot: "Find the word", meaning: "What does it mean", gap: "Write the word", pick: "What does it mean",
  translate: "Read it", fill: "Fill the gap", build: "Say it", notice: "Look closely", pfill: "Fill the gap",
  rule: "How it works", judge: "Which is right", transform: "Change it", write: "Your own sentence", say: "Say it yourself",
};
// "E kas *ta* grandi." with the part it is about picked out.
function marked(pap) {
  const p = el("span", "marked"); p.lang = "pap";
  pap.split("*").forEach((x, k) => p.append(k % 2 ? el("i", "", x) : x));
  return p;
}

// The unit on one page: how its sentences work first, then sentences to read, then the words worked out so far.
async function openGuide(unitId) {
  const g = await api(`/api/learners/${state.learner.id}/units/${unitId}`);
  const sheet = $("#g-sheet"); sheet.innerHTML = ""; sheet.classList.add("wide");
  sheet.append(sheetHead(`Guidebook · unit ${g.no}`, g.title, g.goal));
  if (g.rules.length) {
    sheet.append(el("h3", "gc-h", "How the sentences work"));
    const box = el("div", "guide-rules");
    g.rules.forEach((r) => {
      const b = el("button", "guide-rule"); b.type = "button";
      b.append(el("b", "", r.title), marked(r.example), el("small", "", r.met ? r.en : "Not met yet. Open it and see if you can work it out."));
      if (r.rule) b.append(el("span", "guide-why", r.rule));
      b.onclick = () => { closeSheet(); openPattern(r.id); };
      box.append(b);
    });
    sheet.append(box);
  }
  if (g.phrases.length) {
    sheet.append(el("h3", "gc-h", "Sentences to read"));
    if (g.phrases.some((p) => !p.met)) sheet.append(el("p", "st-muted small guide-tip", "Work out what they say. Tap one for the English."));
    const ul = el("ul", "phrases two");
    g.phrases.forEach((p) => {
      const li = el("li"), b = el("button"), en = el("small", "", p.en), pap = el("b", "", p.pap); b.type = "button"; pap.lang = "pap";
      const tell = (on) => { en.classList.toggle("shut", !on); b.setAttribute("aria-expanded", String(on)); en.setAttribute("aria-hidden", String(!on)); };
      tell(p.met); b.onclick = () => tell(en.classList.contains("shut"));
      b.append(pap, en); li.append(b); ul.append(li);
    });
    sheet.append(ul);
  }
  if (g.met.length) {
    sheet.append(el("h3", "gc-h", "Words you've worked out here"));
    const ul = el("ul", "met");
    g.met.forEach((m) => {
      const li = el("li"), w = el("b", "", m.form); w.lang = "pap";
      const bar = el("span", "mbar"); const i = el("i"); i.style.width = `${Math.round(m.mastery * 100)}%`; bar.append(i);
      li.append(w, el("small", "", m.gloss), bar); ul.append(li);
    });
    sheet.append(ul);
  }
  if (g.coming) sheet.append(el("p", "st-muted small", `${g.coming} ${g.met.length ? "more " : ""}${g.coming === 1 ? "word" : "words"} to work out in the lessons. What ${g.coming === 1 ? "it means" : "they mean"} shows here once you've had a go.`));
  if (g.tutor_items.length) sheet.append(el("p", "st-muted small", "Only with the tutor (no sentence to work from yet): " + g.tutor_items.map((t) => t.form).join(", ")));
  sheet.append(el("p", "st-muted small", "Claude wrote these sentences for the course and checked them against the official Curaçao word list and real texts. No native speaker has read them."));
  openSheet();
}
function sheetHead(label, title, sub) {
  const head = el("header", "gc-head"), t = el("div"), x = el("button", "st-icon-btn", "✕");
  if (label) t.append(el("div", "st-label", label));
  t.append(el("h2", "", title)); if (sub) t.append(el("p", "st-muted", sub));
  x.type = "button"; x.setAttribute("aria-label", "Close"); x.onclick = closeSheet;
  head.append(t, x); return head;
}
// While a sheet is up, Tab and screen readers stay in it. Closing it puts the focus back where it was.
let sheetFrom = null;
function raiseSheet(sheet) {
  sheetFrom ??= document.activeElement;
  $$(".app-top, main > .view").forEach((n) => (n.inert = true));
  $("#g-scrim").hidden = false; sheet.hidden = false; sheet.scrollTop = 0;
  if (!sheet.contains(document.activeElement)) sheet.focus({ preventScroll: true });
}
function dropSheet(sheet) {
  if (sheet.hidden) return;
  sheet.hidden = true; sheet.classList.remove("wide"); $("#g-scrim").hidden = true;
  $$(".app-top, main > .view").forEach((n) => (n.inert = false));
  const from = sheetFrom; sheetFrom = null;
  if (from?.isConnected) from.focus({ preventScroll: true });
}
function openSheet() { raiseSheet($("#g-sheet")); }
function closeSheet() { dropSheet($("#g-sheet")); }
document.addEventListener("keydown", (e) => { if (e.key === "Escape" && state.view !== "lesson" && !$("#g-sheet").hidden) closeSheet(); });
$("#g-scrim").onclick = closeSheet;

// ------------------------------------------------------------------ a lesson
const lesson = { run: null, ex: null, result: null, finished: false, picked: null, order: [], hints: 0 };

// A step that was left halfway goes on where it stopped, unless fresh: then it starts at the first question.
async function startNode(nodeId, fresh = false) {
  if (!nodeId) return;
  let r;
  try { r = await api(`/api/learners/${state.learner.id}/lessons`, { method: "POST", body: { node: nodeId, fresh } }); }
  catch (e) { toast(["Could not start: " + e.message]); return; }
  enterLesson(r);
}
async function resumeRun(id) { enterLesson(await api(`/api/lessons/${id}`)); }

function enterLesson(r) {
  lesson.finished = false; lesson.hints = 0;
  leaveScene(); leaveChain(); $("#ls-tally").hidden = false;
  $("#ls-sum").hidden = true; $("#ls-ex").hidden = false; $("#ls-foot").hidden = false; $("#view-lesson").classList.remove("aced-view", "end-view");
  lesson.run = r.run;
  show("lesson");
  applyStep(r);
}

function applyStep(r) {
  lesson.run = r.run;
  lessonWhere(r.run);
  updateBar(r.run);
  if (r.summary) return showSummary(r.summary);
  if (r.scene) return enterScene(r);
  if (r.chain) return enterChain(r);
  lesson.ex = r.exercise; lesson.result = null; lesson.picked = null; lesson.order = [...(r.exercise.placed || [])];
  renderExercise();
}

// Which unit and step this is, for as long as the lesson lasts. Runs beside the course have a name of their own.
function lessonWhere(run) {
  const w = run.where;
  $("#ls-unit").textContent = w ? `Unit ${w.unit} · ${w.title}` : run.title;
  $("#ls-step").textContent = w ? `Step ${w.step} of ${w.steps}: ${w.name}` : "";
}

function updateBar(run) {
  const done = Math.min(run.pos + (lesson.result ? 1 : 0), run.total);
  $("#ls-bar").style.width = `${Math.round((100 * done) / Math.max(1, run.total))}%`;
  $("#ls-count").textContent = `${Math.min(run.pos + 1, run.total)} / ${run.total}`;
  $("#ls-right").textContent = run.right;
  $("#ls-miss").textContent = String(run.done - run.right);
}

function renderExercise() {
  const x = lesson.ex;
  $("#ls-kind").textContent = KIND_LABEL[x.type] || x.type;
  $("#ls-new").hidden = !x.new;
  $("#ls-prompt").textContent = x.prompt;
  const sent = $("#ls-sentence"); sent.innerHTML = "";
  x.tokens.forEach((t) => sent.append(lessonToken(t)));
  sent.hidden = !x.tokens.length;
  $("#ls-en").textContent = x.english || ""; $("#ls-en").hidden = !x.english;
  const fromEnglish = x.type === "say" || x.type === "build";  // the English is all there is to go by, so it leads
  $("#ls-ex").classList.toggle("from-english", fromEnglish); $("#ls-en").classList.toggle("lead", fromEnglish);
  renderSecond(x.second, "");
  renderLook(x.look);
  finder(x.type === "write" ? $("#ls-form").answer : null);
  const use = $("#ls-use"); use.textContent = ""; use.hidden = !x.write;
  if (x.write) use.append("Use ", el("b", "", x.write.form));
  $("#ls-hints").innerHTML = "";
  $("#ls-src").textContent = x.authored ? "Written for the course and checked against real Curaçao texts, not by a native speaker." : x.source?.startsWith("http") ? "Real sentence from gobiernu.cw." : x.source === "sib200" ? "Real sentence from SIB-200 / FLORES (CC BY-SA 4.0)." : "";
  // interaction
  $("#ls-choices").hidden = !x.options; $("#ls-bank").hidden = !x.tiles; $("#ls-line").hidden = !x.tiles;
  $("#ls-form").hidden = !["gap", "meaning", "write", "say"].includes(x.type);
  const from = $("#ls-from"); from.innerHTML = ""; from.hidden = true;
  if (x.type === "transform") {
    // the sentence to change is shown on its own line; the learner builds the changed one below it
    from.append(el("span", "st-label", "Change this"), document.createElement("br"));
    x.tokens.forEach((t) => from.append(lessonToken(t)));
    from.hidden = false; sent.hidden = true;
  }
  renderRule(x);
  const footLeft = x.type === "rule";
  $("#ls-hint").hidden = footLeft; $("#ls-skip").hidden = footLeft;
  if (x.options) renderChoices();
  if (x.tiles) renderTiles();
  if (!$("#ls-form").hidden) {
    const inp = $("#ls-form").answer; inp.value = "";
    inp.placeholder = { gap: "Type the missing word…", write: "Write a sentence of your own in Papiamentu…", say: "The whole sentence…" }[x.type] || "What it means here, and how you worked it out…";
    accentKeys($("#ls-accents"), inp); $("#ls-accents").hidden = x.type === "meaning";
    setTimeout(() => inp.focus(), 30);
  }
  // footer
  $("#ls-verdict").hidden = true; $("#ls-left").hidden = false; $("#ls-claim").hidden = true;
  $("#ls-foot").className = "check-bar";
  $("#ls-check").textContent = ""; $("#ls-check").append("Check ", el("kbd", "", "↵"));
  $("#ls-check").disabled = true;
  if (x.type === "spot") $("#ls-check").textContent = "Tap the word";
  if (x.type === "rule") { $("#ls-check").disabled = false; $("#ls-check").textContent = ""; $("#ls-check").append("Got it ", el("kbd", "", "↵")); setTimeout(() => $("#ls-check").focus(), 30); }
  $("#ls-entry").innerHTML = '<p class="st-muted small">Tap a word in the sentence to see it in the dictionary. The marked one is yours to work out.</p>';
  updateBar(lesson.run);
}

// The same word in a second sentence: two contexts say more than one.
function renderSecond(tokens, en) {
  const p = $("#ls-second"); p.innerHTML = ""; p.hidden = !tokens?.length;
  (tokens || []).forEach((t) => p.append(lessonToken(t)));
  $("#ls-en2").textContent = en; $("#ls-en2").hidden = !en;
}

// Type for the learner, in a way that ⌘Z can take back.
function typeOver(input, a, z, text) {
  input.focus({ preventScroll: true }); input.setSelectionRange(a, z);
  let done = false;
  try { done = document.execCommand(text ? "insertText" : "delete", false, text); } catch { /* not every browser has it */ }
  if (!done) { input.setRangeText(text, a, z, "end"); input.dispatchEvent(new Event("input", { bubbles: true })); }
}

// Put a word where the cursor is, with a space before it if it needs one.
function insertWord(input, w) {
  const a = input.selectionStart ?? input.value.length, before = input.value.slice(0, a);
  typeOver(input, a, input.selectionEnd ?? a, (before && !/\s$/.test(before) ? " " : "") + w + " ");
}

// While writing: find the word you need, in English or Papiamentu. A tap puts it in the sentence.
function finder(input) {
  const form = $("#ls-find"), list = $("#ls-found");
  form.hidden = !input; list.hidden = true; list.innerHTML = ""; form.q.value = ""; finder.input = input;
}
function bindFinder(form, list, target, entry, opts = {}) {
  let timer = 0;
  form.addEventListener("submit", (e) => e.preventDefault());
  form.addEventListener("input", () => {
    clearTimeout(timer);
    timer = setTimeout(async () => {
      const q = form.q.value.trim();
      if (!q) { list.hidden = true; return; }
      const rows = await api(`/api/dictionary/search?q=${encodeURIComponent(q)}`).catch(() => []);
      if (q !== form.q.value.trim()) return; // a later keystroke got there first
      list.innerHTML = ""; list.hidden = false;
      rows.filter((r) => r.brief).slice(0, 7).forEach((r) => {
        const li = el("li"), b = el("button"); b.type = "button";
        b.append(el("b", "", r.word), el("small", "", r.brief)); b.lang = "pap";
        b.onclick = async () => {
          if (target()?.offsetParent) insertWord(target(), r.word);
          renderEntry(entry, await lookup(r.word), { missing: r.word, ...opts });
        };
        li.append(b); list.append(li);
      });
      if (!list.children.length) list.append(el("li", "st-muted small", "Nothing found. Try another word for it."));
    }, 160);
  });
}
bindFinder($("#ls-find"), $("#ls-found"), () => finder.input, $("#ls-entry"));

// Two to four short sentences side by side: what changes between them is what the question is about.
function renderLook(rows) {
  const box = $("#ls-look"); box.innerHTML = ""; box.hidden = !rows?.length;
  (rows || []).forEach((r) => {
    const row = el("div", "look-row"), p = el("p", "sentence small-s"); p.lang = "pap";
    r.tokens.forEach((t) => p.append(lessonToken(t)));
    row.append(p, el("p", "st-muted", r.en)); box.append(row);
  });
}

// Letters an English keyboard hides. A tap puts one where the cursor is.
function accentKeys(box, input) {
  box.innerHTML = "";
  ["á", "é", "í", "ó", "ú", "è", "ò", "ù", "ü", "ñ"].forEach((c) => {
    const b = el("button", "", c); b.type = "button"; b.tabIndex = -1;
    b.onmousedown = (e) => e.preventDefault(); // keep the cursor in the field
    b.onclick = () => {
      const a = input.selectionStart ?? input.value.length;
      typeOver(input, a, input.selectionEnd ?? a, c);
    };
    box.append(b);
  });
}

function renderRule(x) {
  const box = $("#ls-rule"); box.innerHTML = "";
  box.hidden = x.type !== "rule";
  if (x.type !== "rule" || !x.rule) return;
  const r = x.rule;
  box.append(el("p", "rule-text", r.text));
  if (r.table?.length) {
    const t = el("div", "rule-table");
    r.table.forEach(([pap, en]) => { const row = el("div", "rule-row"); row.append(el("span", "pap", pap), el("span", "st-muted", en)); t.append(row); });
    box.append(t);
  }
  if (r.examples?.length) {
    box.append(el("div", "st-label", "In sentences"));
    r.examples.forEach((e) => {
      const ex = el("div", "rule-ex"); const p = el("p", "sentence small-s"); p.lang = "pap";
      e.tokens.forEach((t) => p.append(lessonToken(t)));
      ex.append(p, el("p", "st-muted small", e.en)); box.append(ex);
    });
  }
  if (r.mistake) { const m = el("p", "rule-mistake"); m.append(el("b", "", "Watch out: "), r.mistake); box.append(m); }
}

function lessonToken(tok) {
  if (tok.gap) return el("span", "gap", "_____");
  if (!/\p{L}/u.test(tok.t)) return el("span", tok.span ? "span" : "", tok.t);
  const b = el("button", "w" + (tok.target ? " target" : "") + (tok.span ? " span" : "") + (tok.mark ? " mark" : "") + (tok.slip ? " slip" : "") + (tok.help ? " help" : ""), tok.t);
  b.type = "button";
  b.onclick = async () => {
    const x = lesson.ex;
    if (!lesson.result && x?.type === "spot") return answerLesson({ token: tok.t }, b);
    if (!lesson.result && tok.target && x?.type !== "rule") { toast(["That one's yours to work out."]); return; }
    if (tok.help) wordTip(b, tok.help);
    renderEntry($("#ls-entry"), await lookup(tok.t), { missing: tok.t });
  };
  return b;
}

// A word the course has not taught yet: a tap floats its meaning above it for a moment.
function wordTip(b, text) {
  $$(".word-tip").forEach((x) => x.remove());
  const tip = el("span", "word-tip", text); tip.lang = "en";
  b.append(tip);
  const r = tip.getBoundingClientRect();
  const shift = r.left < 12 ? 12 - r.left : r.right > innerWidth - 12 ? innerWidth - 12 - r.right : 0;
  if (shift) tip.style.marginLeft = `${shift}px`;
  clearTimeout(wordTip.timer); wordTip.timer = setTimeout(() => tip.remove(), 4000);
}

function renderChoices() {
  const box = $("#ls-choices"); box.innerHTML = "";
  box.className = "choices" + (lesson.ex.options.some((o) => o.length > 28) ? " long" : "");
  lesson.ex.options.forEach((o, i) => {
    const b = el("button", "choice");
    b.append(el("span", "key", String(i + 1)), el("span", "", o));
    b.dataset.v = o;
    b.onclick = () => { if (lesson.result) return; lesson.picked = o; $$(".choice", box).forEach((c) => c.classList.toggle("on", c === b)); $("#ls-check").disabled = false; };
    box.append(b);
  });
}

function renderTiles() {
  const line = $("#ls-line"), bank = $("#ls-bank");
  line.innerHTML = ""; bank.innerHTML = "";
  const used = new Map();
  lesson.order.forEach((w) => used.set(w, (used.get(w) || 0) + 1));
  lesson.order.forEach((w, i) => {
    const b = el("button", "tile", w);
    b.onclick = () => { if (lesson.result) return; lesson.order.splice(i, 1); renderTiles(); };
    line.append(b);
  });
  if (!lesson.order.length) line.append(el("span", "line-hint", "Tap the words below in order"));
  const seen = new Map();
  lesson.ex.tiles.forEach((w) => {
    seen.set(w, (seen.get(w) || 0) + 1);
    const b = el("button", "tile", w);
    if (seen.get(w) <= (used.get(w) || 0)) b.classList.add("used");
    b.onclick = () => { if (lesson.result || b.classList.contains("used")) return; lesson.order.push(w); renderTiles(); };
    bank.append(b);
  });
  $("#ls-check").disabled = !lesson.order.length;
}

$("#ls-form").addEventListener("input", (e) => { $("#ls-check").disabled = !e.target.value.trim(); });
$("#ls-form").onsubmit = (e) => { e.preventDefault(); checkLesson(); };

function checkLesson() {
  if (lesson.result) return nextLesson();
  const x = lesson.ex; if (!x) return;
  if (x.type === "rule") return readRule();
  if (x.options) { if (lesson.picked != null) answerLesson({ option: lesson.picked }); return; }
  if (x.tiles) { if (lesson.order.length) answerLesson({ order: lesson.order }); return; }
  const a = $("#ls-form").answer.value.trim();
  if (a) answerLesson({ answer: a });
}
$("#ls-check").onclick = checkLesson;

async function readRule() {
  if (state.busy) return;
  state.busy = true;
  try {
    await api(`/api/lessons/${lesson.run.id}/answer`, { method: "POST", body: {} });
    applyStep(await api(`/api/lessons/${lesson.run.id}/next`, { method: "POST" }));
  } catch (e) { toast(["Could not go on: " + e.message]); }
  finally { state.busy = false; }
}

async function answerLesson(body, btn) {
  if (state.busy || lesson.result) return;
  state.busy = true;
  try {
    const r = await api(`/api/lessons/${lesson.run.id}/answer`, { method: "POST", body });
    lesson.run = r.run;
    if (!r.done) {
      if (btn) { btn.classList.add("miss"); setTimeout(() => btn.classList.remove("miss"), 900); }
      const h = el("div", "hint miss"); h.append(el("p", "", r.text));
      if (r.tokens) { const p = el("p", "sentence small-s"); r.tokens.forEach((t) => p.append(lessonToken(t))); h.append(p); }
      if (r.names?.length) h.append(nameButtons(r.names, () => answerLesson(body)));
      if (lesson.ex.type === "write" || lesson.ex.type === "say") $$("#ls-hints .hint.miss").forEach((old) => { old.hidden = true; });  // only the newest remark still counts
      $("#ls-hints").append(h);
      if (lesson.ex.tiles) { $("#ls-line").classList.add("shake"); setTimeout(() => $("#ls-line").classList.remove("shake"), 500); }
    } else showLessonResult(r, body);
  } catch (e) { toast(["Could not check: " + e.message]); }
  finally { state.busy = false; }
}

// A word with a capital letter that's on no list can be somebody's name. Once told, the app leaves it alone everywhere.
function nameButtons(words, again) {
  const row = el("div", "name-row");
  words.forEach((w) => {
    const b = el("button", "st-btn glass small", `${w} is a name`); b.type = "button";
    b.onclick = async () => {
      b.disabled = true;
      try { await api(`/api/learners/${state.learner.id}/own-words`, { method: "POST", body: { word: w } }); await again(); }
      catch (e) { b.disabled = false; toast(["Could not keep that name: " + e.message]); }
    };
    row.append(b);
  });
  return row;
}

async function hintLesson() {
  if (!lesson.ex || lesson.result) return;
  const r = await api(`/api/lessons/${lesson.run.id}/hint`, { method: "POST" });
  const h = r.hint; lesson.run = r.run;
  if (!h) return;
  lesson.hints += 1; $("#ls-hintn").textContent = lesson.hints;
  if (h.done) return showLessonResult(h, {});
  if (h.removed) $$("#ls-choices .choice").forEach((c) => { if (h.removed.includes(c.dataset.v)) { c.disabled = true; c.classList.add("gone"); if (lesson.picked === c.dataset.v) { lesson.picked = null; $("#ls-check").disabled = true; } } });
  if (h.placed) { lesson.order = [...h.placed]; renderTiles(); }
  if (h.narrow) $$("#ls-sentence .w").forEach((b) => b.classList.toggle("dim", !h.narrow.includes(b.textContent.toLowerCase())));
  if (h.options && !lesson.ex.options) {
    const box = $("#ls-choices"); box.hidden = false; lesson.ex.options = h.options; renderChoices();
    $("#ls-form").hidden = true;
  }
  const hint = el("div", "hint");
  if (h.text) hint.append(el("p", "", h.text));
  if (h.example && !h.text) hint.append(el("p", "", h.example));
  if (h.sentence) { const p = el("p", "sentence small-s"); h.sentence.tokens.forEach((t) => p.append(lessonToken(t))); hint.append(p); }
  $("#ls-hints").append(hint);
}
$("#ls-hint").onclick = hintLesson;
$("#ls-skip").onclick = async () => { if (lesson.result) return nextLesson(); applyStep(await api(`/api/lessons/${lesson.run.id}/next`, { method: "POST" })); };

function showLessonResult(r, body) {
  lesson.result = r;
  const ok = !!r.success;
  const listed = r.verdict === "right_with_options";  // right, but picked from a list after a hint: it still comes back
  $("#ls-foot").className = "check-bar " + (ok || listed ? "ok" : "no");
  $("#ls-verdict").hidden = false; $("#ls-left").hidden = true;
  $("#ls-mark").textContent = ok ? "✓" : listed ? "≈" : r.verdict === "skipped" ? "→" : "✕";
  const praise = ["Nice.", "Worked out.", "Exactly.", "That's it.", "Bon!", "Ayo, perfect."];
  $("#ls-vtitle").textContent = ok ? praise[Math.floor(Math.random() * praise.length)] + " " : listed ? "Right pick. " : r.verdict === "wrong" ? "Not this time. " : "Here it is. ";
  let txt = "";
  const x = lesson.ex;
  if (x.type === "write") txt = ok ? r.text : `${r.text} One that works: ${r.correct}`;
  else if (x.type === "transform") txt = ok ? r.correct : `It goes: ${r.correct}`;
  else if (x.type === "say") txt = (ok ? "" : "It goes: ") + stopped(r.correct) + (r.note ? " " + r.note : "");
  else if (x.type === "judge") txt = (ok ? "" : `It's “${stopped(r.correct)}” `) + (r.note || "");
  else if (x.type === "build" && !ok) txt = `It goes: ${r.full.pap}`;
  else if (x.pattern) txt = r.note || r.answer.gloss;
  else if (x.type === "translate") txt = `“${r.full.en}”`;
  else if (x.type === "build") txt = r.full.pap;
  else txt = `${r.answer.form} = ${stopped(r.answer.gloss)}`;
  if (listed) txt += " You had the list to pick from, so it comes back at the end for you to write it yourself.";
  else if (!ok && r.verdict !== "skipped" && x.type !== "write") txt += " It comes back at the end, in another sentence.";
  if (r.note && (!x.pattern || (x.type === "build" && !ok)) && x.type !== "say") txt += (/[.!?”]$/.test(txt) ? " " : ". ") + r.note;
  // What was wrong in the learner's own answer comes first, before the right one.
  if (!ok && r.mistake) txt = r.mistake + " " + txt;
  $("#ls-vtext").textContent = txt;
  // show the full sentence with the answer in place
  const sent = $("#ls-sentence"); sent.innerHTML = ""; sent.hidden = x.type === "notice";
  (x.type === "write" && r.yours_tokens ? r.yours_tokens : r.full?.tokens || []).forEach((t) => sent.append(lessonToken(t)));
  if (x.type === "say" || (x.type === "write" && ok)) $("#ls-hints").innerHTML = "";
  if (ok || listed || r.mistake) $$("#ls-hints .hint.miss").forEach((old) => old.remove());  // a remark on an earlier try no longer fits what's on screen
  if (x.type === "say" && r.yours_tokens && body.answer) {
    const h = el("div", "hint miss"), p = el("p", "sentence small-s"); p.lang = "pap";
    r.yours_tokens.forEach((t) => p.append(lessonToken(t))); h.append(el("p", "", "You wrote:"), p); $("#ls-hints").append(h);
  }
  if (x.type === "notice") { if (r.full?.en) renderLook([...x.look, { tokens: r.full.tokens, en: r.full.en }]); }
  else if (x.type === "write") { $("#ls-en").textContent = ""; $("#ls-en").hidden = true; }
  else if (r.full?.en) { $("#ls-en").textContent = r.full.en; $("#ls-en").hidden = false; }
  $("#ls-en").classList.remove("lead");
  renderSecond(r.second?.tokens, r.second?.en || "");
  if (x.options) $$("#ls-choices .choice").forEach((c) => { c.classList.toggle("right", c.dataset.v === r.correct); c.classList.toggle("wrong", c.dataset.v === lesson.picked && c.dataset.v !== r.correct); c.disabled = true; });
  if (x.tiles) { $("#ls-line").classList.add(ok ? "good" : "bad"); $("#ls-bank").hidden = true; }
  $("#ls-form").hidden = true;
  $("#ls-claim").hidden = !r.can_claim; $("#ls-claim").textContent = x.type === "say" ? "Mine is right too" : "That's what I meant";
  $("#ls-check").disabled = false; $("#ls-check").textContent = ""; $("#ls-check").append("Continue ", el("kbd", "", "↵"));
  if (r.entry) renderEntry($("#ls-entry"), r.entry, {});
  if (r.mastered) moment(r.item);
  updateBar(lesson.run);
  $("#ls-right").textContent = lesson.run.right; $("#ls-miss").textContent = lesson.run.done - lesson.run.right;
  $("#ls-check").focus();
}
$("#ls-claim").onclick = async () => {
  const r = await api(`/api/lessons/${lesson.run.id}/claim`, { method: "POST" });
  lesson.run = r.run; $("#ls-claim").hidden = true; toast(["Counted. It still comes back to check later."]);
};

async function nextLesson() {
  if (state.busy) return;
  state.busy = true;
  try { $("#ls-line").className = "answer-line"; applyStep(await api(`/api/lessons/${lesson.run.id}/next`, { method: "POST" })); }
  finally { state.busy = false; }
}

$("#ls-quit").onclick = () => { const to = homeOf(lesson.run?.kind); lesson.run = null; leaveScene(); leaveChain(); show(to); };

document.addEventListener("keydown", (e) => {
  if (state.view !== "lesson") return;
  if (e.key === "Escape") { if (!$("#g-sheet").hidden) return closeSheet(); return $("#ls-quit").click(); }
  if (lesson.finished) { if (e.key === "Enter") { e.preventDefault(); document.activeElement?.click(); } return; }
  if (scene.data) return sceneKey(e);
  if (link.data) return chainKey(e);
  if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "h") { e.preventDefault(); return hintLesson(); }
  const typing = document.activeElement?.tagName === "INPUT";
  if (!typing && lesson.ex?.options && !lesson.result && /^[1-4]$/.test(e.key)) {
    const c = $$("#ls-choices .choice")[Number(e.key) - 1]; if (c && !c.disabled) c.click(); return;
  }
  if (e.key === "Enter" && !typing) { e.preventDefault(); checkLesson(); }
});

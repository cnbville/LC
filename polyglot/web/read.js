// The Read page: a library of short real texts, the story so far and the learner's own texts, and the reader they open in.
// Loads after path.js and uses its helpers and those of app.js.

const library = { data: null, topic: "" };
const book = { doc: null, picks: [], looked: new Map(), began: 0 };  // the text that is open, the first answers, the words looked up
const TOPIC_COLOURS = { Places: "#0b3d91", Nature: "#0f6b4f", Music: "#7a1f5c", Celebrations: "#a8401a", Language: "#4a2c91", People: "#14607c", Sport: "#9b1c2e", Science: "#6a5410" };
const WHY_NOW = {
  easy: "You've met most of its words.",
  right: "You've met about two in three of its words. The rest you can work out, or tap.",
  stretch: "A stretch: about half of its words are new. Uncover the English where you get stuck.",
  later: "Real texts get easier from section 3 on. Every sentence has its English one tap away, so have a look whenever you like.",
};

// ------------------------------------------------------------------ the shelf
async function loadLibrary() {
  const id = state.learner.id;
  let d, own;
  $("#view-material").classList.toggle("waiting", !library.data);
  try { [d, own] = await Promise.all([api(`/api/learners/${id}/readings`), api("/api/content")]); }
  catch (e) { $("#lib-next").textContent = "Could not load the library: " + e.message; $("#view-material").classList.remove("waiting"); return; }
  library.data = d;
  const read = d.texts.filter((t) => t.done).length;
  $("#lib-count").textContent = `${read} of ${d.texts.length} read`;
  drawNext(d); drawTopics(d); drawShelf(); drawChapters(d.chapters); drawOwn(own);
  $("#view-material").classList.remove("waiting");
}

function drawNext(d) {
  const box = $("#lib-next"); box.innerHTML = "";
  const t = d.texts[0];
  box.hidden = !t; if (!t) return;
  box.style.setProperty("--accent", TOPIC_COLOURS[t.topic] || "");
  const copy = el("div", "lib-next-copy");
  if (t.done) {
    copy.append(el("span", "st-label", "The library"), el("h2", "st-wide", "All of them read"), el("p", "", "Read one again to see how much easier it has become, or add a text of your own below."));
    box.append(copy); return;
  }
  const title = el("h2", "st-wide", t.title); title.lang = "pap";
  const open = el("p", "lib-open", d.opening.pap); open.lang = "pap";
  const go = el("button", "st-btn primary", "Read it"); go.type = "button"; go.onclick = () => openReading(t.id);
  copy.append(el("span", "st-label", `Read next · ${t.topic}`), title, el("p", "lib-en", t.en), open, el("p", "lib-why", WHY_NOW[t.level]), go);
  box.append(copy);
  if (t.share) { const n = el("div", "lib-known"); n.append(el("span", "st-outline", String(Math.round(100 * t.share))), el("small", "", "% of its words met")); box.append(n); }
}

function drawTopics(d) {
  const box = $("#lib-topics"); box.innerHTML = "";
  if (library.topic && !d.topics.includes(library.topic)) library.topic = "";
  ["", ...d.topics].forEach((t) => {
    const b = el("button", "", t || "Everything"); b.type = "button"; b.setAttribute("aria-pressed", String(t === library.topic));
    b.onclick = () => { library.topic = t; $$("button", box).forEach((x) => x.setAttribute("aria-pressed", String(x === b))); drawShelf(); };
    box.append(b);
  });
}

function drawShelf() {
  const box = $("#lib-shelf"); box.innerHTML = "";
  library.data.texts.filter((t) => !library.topic || t.topic === library.topic).forEach((t) => {
    const b = el("button", "st-poster" + (t.done ? " done" : "")); b.type = "button"; b.style.setProperty("--accent", TOPIC_COLOURS[t.topic] || "");
    b.setAttribute("aria-label", `${t.title}: ${t.en}. ${t.sentences} sentences, ${pct(t.share)} of its words met${t.done ? ", read" : ""}.`);
    const cap = el("span", "st-poster-cap"), title = el("b", "", t.title); title.lang = "pap";
    cap.append(title, el("span", "lib-cap-en", t.en), el("small", "", t.done ? (t.done.of ? `${t.done.right} of ${t.done.of} at the first go` : "Read") : `${t.sentences} sentences`));
    if (t.share) { const n = el("span", "lib-num"); n.append(el("span", "st-outline", String(Math.round(100 * t.share))), el("small", "", "% met")); b.append(n); }
    b.append(el("span", "st-pill", t.done ? "✓ " + t.topic : t.topic), cap);
    b.onclick = () => openReading(t.id);
    box.append(b);
  });
}

function drawChapters(chapters) {
  const box = $("#lib-chapters"); box.innerHTML = "";
  $("#lib-story-n").textContent = chapters.length ? `${chapters.length} of ${library.data.story_total}` : "";
  if (!chapters.length) { box.append(el("p", "st-muted", "Each unit ends with a scene of one story, or a chat with the people in it. Once you've been through one, you can read it back here like a book, with your own lines in it.")); return; }
  const ol = el("ol", "lib-chapters");
  chapters.forEach((c) => {
    const li = el("li"), b = el("button"); b.type = "button"; const t = el("b", "", c.title); t.lang = "pap";
    b.append(el("span", "lib-n", c.chat ? "···" : String(c.n)), t, el("small", "", c.chat ? `${c.en} (chat)` : c.en)); b.onclick = () => openChapter(c.unit);
    li.append(b); ol.append(li);
  });
  box.append(ol);
  ol.scrollTop = ol.scrollHeight;  // the newest is at the end
}

function drawOwn(list) {
  const box = $("#content-list"); box.innerHTML = "";
  $("#m-count").textContent = list.length ? String(list.length) : "";
  $("#m-empty").hidden = list.length > 0;
  list.forEach((c, i) => {
    const r = el("button", "st-row"); r.type = "button";
    r.append(el("span", "st-row-num", String(i + 1)), el("span", "st-row-thumb"));
    const t = el("span"); t.append(el("b", "", c.title), el("small", "", c.kind)); r.append(t);
    const col = el("span", "st-row-col"); col.append("Read ", el("b", "", "→")); r.append(col);
    r.onclick = async () => { const full = await api(`/api/content/${c.id}`); openOwn(full.title, full.text, full.url); };
    box.append(r);
  });
}
const getKind = chips($("#kind-chips"), "k");
$("#new-content").onsubmit = async (e) => {
  e.preventDefault();
  const f = e.target;
  await api("/api/content", { method: "POST", body: { title: f.title.value, kind: getKind() || "song", url: f.url.value, text: f.text.value } });
  f.reset(); loadLibrary(); toast(["Added to your texts"]);
};
$("#read-now").onclick = () => {
  const f = $("#new-content");
  if (!f.text.value.trim()) { f.text.focus(); return; }
  openOwn(f.title.value || "Pasted text", f.text.value);
};

// ------------------------------------------------------------------ the reader
function bookHead(title, sub, label) {
  $("#r-title").textContent = title || ""; $("#r-sub").textContent = sub || ""; $("#r-sub").hidden = !sub; $("#r-label").textContent = label ? `· ${label}` : "";
}
function openBook(title, sub, label) {
  show("reader");
  scrollTo(0, 0);
  book.doc = null; book.picks = []; book.looked = new Map(); book.began = Date.now();
  bookHead(title, sub, label);
  $("#r-text").innerHTML = ""; $("#r-text").append(el("p", "st-muted", "Opening…"));
  ["#r-ask", "#r-end", "#r-source"].forEach((s) => { $(s).innerHTML = ""; $(s).hidden = true; });
  $("#r-all").hidden = true; $("#r-all").setAttribute("aria-pressed", "false"); $("#r-all").textContent = "Show all the English";
  $("#r-entry").innerHTML = ""; $("#r-entry").append(el("p", "st-muted", "Underlined words are ones you haven't met yet. See what the sentence around them tells you first, then tap one to look it up.")); $("#r-entry").classList.remove("open");
  drawLooked();
}

// One word of a text. A name isn't a button: there is nothing to look up.
function readWord(t) {
  if (t.name || !/\p{L}/u.test(t.t)) return document.createTextNode(t.t);
  const b = el("button", "w " + (!t.key ? "none" : t.known ? "known" : "new") + (t.aruban ? " aruban" : ""), t.t); b.type = "button";
  if (t.aruban) b.title = `Aruban spelling of ${t.key}`;
  b.onclick = async () => {
    $$("#r-text .w.on").forEach((x) => x.classList.remove("on")); b.classList.add("on");
    const e = await lookup(t.t), box = $("#r-entry");
    renderEntry(box, e, { missing: t.t, short: true });
    if (t.here) box.prepend(el("p", "st-flag", `Here: ${t.here}`));
    const x = el("button", "rd-close", "×"); x.type = "button"; x.setAttribute("aria-label", "Close"); x.onclick = () => { box.classList.remove("open"); b.classList.remove("on"); };
    box.prepend(x); box.scrollTop = 0; box.classList.add("open");  // on a phone it comes up from below
    if (t.key && !book.looked.has(t.key)) { book.looked.set(t.key, t.here || t.brief); drawLooked(); }
  };
  return b;
}

// A sentence with its English behind a button.
function readSentence(s) {
  const span = el("span", "rd-s"); s.tokens.forEach((t) => span.append(readWord(t)));
  if (s.en) {
    const b = el("button", "rd-en", "EN"); b.type = "button"; b.setAttribute("aria-expanded", "false"); b.setAttribute("aria-label", "The English of this sentence");
    const en = el("span", "rd-tr", s.en); en.lang = "en"; en.hidden = true;
    b.onclick = () => { en.hidden = !en.hidden; b.setAttribute("aria-expanded", String(!en.hidden)); };
    span.append(" ", b, en);
  }
  return span;
}
$("#r-all").onclick = () => {
  const b = $("#r-all"), on = b.getAttribute("aria-pressed") !== "true";
  b.setAttribute("aria-pressed", String(on)); b.textContent = on ? "Cover the English" : "Show all the English";
  $$("#r-text .rd-tr").forEach((x) => (x.hidden = !on)); $$("#r-text .rd-en").forEach((x) => x.setAttribute("aria-expanded", String(on)));
};

function drawLooked() {
  const box = $("#r-looked"); box.innerHTML = "";
  $("#r-count").textContent = book.looked.size ? String(book.looked.size) : "";
  if (!book.looked.size) { box.append(el("p", "st-muted small", "The words you tap are kept here while you read.")); return; }
  const ul = el("ul", "rd-looked");
  [...book.looked].reverse().forEach(([k, brief]) => { const li = el("li"), b = el("b", "", k); b.lang = "pap"; li.append(b, el("span", "", brief || "")); ul.append(li); });
  const keep = el("button", "st-btn glass small", "Keep them in My words"); keep.type = "button";
  keep.onclick = async () => {
    keep.disabled = true;
    for (const word of book.looked.keys()) await api(`/api/learners/${state.learner.id}/words`, { method: "POST", body: { word } });
    keep.textContent = "✓ In My words";
  };
  box.append(ul, keep);
}

async function openReading(id) {
  const t = library.data?.texts.find((x) => x.id === id);
  openBook(t?.title, t?.en, t?.topic);
  let d;
  try { d = await api(`/api/learners/${state.learner.id}/readings/${id}`); }
  catch (e) { $("#r-text").textContent = "Could not open this text: " + e.message; return; }
  book.doc = d; bookHead(d.title, d.en, d.topic);
  const box = $("#r-text"); box.innerHTML = "";
  d.paragraphs.forEach((p) => { const x = el("p"); p.forEach((s, i) => { if (i) x.append(" "); x.append(readSentence(s)); }); box.append(x); });
  $("#r-all").hidden = false;
  const src = $("#r-source"), link = (text, url) => { const a = el("a", "", text); a.href = url; a.target = "_blank"; a.rel = "noopener"; return a; };
  src.append("From ", link(d.source.title, d.source.url), ` on ${d.source.site}, shortened and lightly edited. `, link(d.source.licence, d.source.licence_url), "."); src.hidden = false;
  askAbout(d);
}

// ------------------------------------------------------------------ what did it say?
const sentenceAt = (n) => $$("#r-text .rd-s")[n];
function unmark() { $$("#r-text .rd-s.here").forEach((x) => x.classList.remove("here")); }

function askAbout(d) {
  const box = $("#r-ask");
  if (!d.questions.length) return finishText();
  book.picks = d.questions.map(() => null);
  const grid = el("div", "rd-qs");
  d.questions.forEach((q, n) => {
    const card = el("div", "rd-q"), why = el("p", "rd-why"); why.setAttribute("role", "status"); why.hidden = true;
    card.append(el("h3", "", q.ask));
    q.options.forEach((o) => { const b = el("button", "choice", o); b.type = "button"; b.onclick = () => answerText(n, o, b, card, why); card.append(b); });
    card.append(why); grid.append(card);
  });
  box.append(el("h2", "sum-h", "What did it say?"), grid); box.hidden = false;
}

async function answerText(n, option, b, card, why) {
  const doc = book.doc;
  const r = await api(`/api/learners/${state.learner.id}/readings/${doc.id}/check`, { method: "POST", body: { n, option } });
  if (book.doc !== doc || card.classList.contains("done")) return;
  book.picks[n] ??= option;
  unmark(); why.hidden = r.right; why.innerHTML = "";
  if (!r.right) {
    b.classList.add("miss"); b.disabled = true;
    const s = sentenceAt(r.at); s.classList.add("here");
    const go = el("button", "flag-go", "Show me"); go.type = "button"; go.onclick = () => s.scrollIntoView({ behavior: "smooth", block: "center" });
    why.append("Not that. One sentence in the text has the answer. ", go);
    return;
  }
  card.classList.add("done"); $$(".choice", card).forEach((x) => { x.disabled = true; x.classList.add(x === b ? "right" : "gone"); });
  if ($$("#r-ask .rd-q:not(.done)").length === 0) finishText();
}

async function finishText() {
  const doc = book.doc, box = $("#r-end"); box.innerHTML = ""; box.hidden = false;
  let r;
  try { r = await api(`/api/learners/${state.learner.id}/readings/${doc.id}/finish`, { method: "POST", body: { picks: book.picks, seconds: Math.round((Date.now() - book.began) / 1000) } }); }
  catch (e) {
    const b = el("button", "st-btn glass", "Try again"); b.type = "button"; b.onclick = finishText;
    box.append(el("p", "", "That didn't get saved: " + e.message), b); return;
  }
  if (book.doc !== doc) return;
  const copy = el("div"), acts = el("div", "st-actions");
  copy.append(el("h2", "", r.of && r.right === r.of ? "Every question right" : "Read to the end"), el("p", "", (r.of ? `${r.right} of ${r.of} at the first go.` : "") + (r.again ? " Better than the first time?" : "")));
  if (r.next) { const go = el("button", "st-btn primary", `Next: ${r.next.title}`); go.type = "button"; go.onclick = () => openReading(r.next.id); acts.append(go); }
  const back = el("button", "st-btn glass", "All texts"); back.type = "button"; back.onclick = () => show("material"); acts.append(back);
  copy.append(acts); box.append(el("span", "st-outline rd-xp", `+${r.xp}`), copy);
  box.scrollIntoView({ behavior: "smooth", block: "nearest" });
}

// ------------------------------------------------------------------ the story so far, and texts of the learner's own
async function openChapter(unit) {
  const c = library.data?.chapters.find((x) => x.unit === unit);
  openBook(c?.title, c?.en, c?.label || "");
  let d;
  try { d = await api(`/api/learners/${state.learner.id}/chapters/${unit}`); }
  catch (e) { $("#r-text").textContent = "Could not open this scene: " + e.message; return; }
  book.doc = d; bookHead(d.title, d.en, d.label);
  const box = $("#r-text"); box.innerHTML = "";
  d.lines.forEach((x) => {
    if (x.note) { const n = el("p", "rd-note", x.en); n.lang = "en"; box.append(n); return; }
    const p = el("p", "rd-line" + (x.who === "You" ? " mine" : "") + (x.who ? "" : " told")); if (x.who) p.append(el("b", "rd-who", x.who)); p.append(readSentence(x)); box.append(p);
  });
  $("#r-all").hidden = false;
  const end = $("#r-end"), copy = el("div"), acts = el("div", "st-actions"); end.hidden = false;
  if (d.next) { const go = el("button", "st-btn primary", `Next: ${d.next.title}`); go.type = "button"; go.onclick = () => openChapter(d.next.unit); acts.append(go); }
  const again = el("button", "st-btn glass", d.chat ? "Play this chat again" : "Play this scene again"); again.type = "button"; again.onclick = () => startNode(`${unit}.story`);
  const say = el("button", "st-btn glass", "Say the lines yourself"); say.type = "button"; say.onclick = () => startNode(`say:${unit}.story`); acts.append(say, again);
  copy.append(acts); end.append(copy);
}

async function openOwn(title, text) {
  openBook(title, "", "Your own");
  const { tokens } = await api("/api/read", { method: "POST", body: { text, learner_id: state.learner?.id } });
  const box = $("#r-text"), p = el("p", "rd-own"); box.innerHTML = "";
  tokens.forEach((t) => p.append(readWord(t))); box.append(p);
}
$("#r-back").onclick = () => show("material");

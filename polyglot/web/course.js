// The Learn page: which unit the learner is in, which step comes next, and the rest of the course around it.
// Loads after path.js and uses its helpers (startNode, resumeRun, openGuide, sheetHead).
//
// A unit is done when its check is passed, and nothing else counts as progress: a word that happens to be known
// from elsewhere doesn't make a unit look begun. Units are numbered through the whole course.

const pathState = { data: null, who: null, section: null, opened: new Set() };
const STEP_NAME = { lesson: (n) => `Lesson ${n.id.split(".l")[1]}`, grammar: (n) => n.title, story: (n) => n.title.replace(/^(Story|Chat): /, ""), check: () => "Unit check" };
const STEP_ICON = { lesson: (n) => n.id.split(".l")[1], grammar: () => "Aa", story: (n) => (isChat(n) ? "···" : "“”"), check: () => "★" };
const isChat = (n) => n.title.startsWith("Chat: ");  // messages on the phone, where the other units have a scene of the story
const many = (n, one, more = one + "s") => `${n} ${n === 1 ? one : more}`;
const ruleName = (n) => n.title.replace(/^How it works: /, "");

async function loadPath() {
  const who = state.learner.id;
  let d;
  try { d = await api(`/api/learners/${who}/path`); }
  catch (e) { $("#pa-main").textContent = "Could not load the course: " + e.message; return; }
  if (state.learner?.id !== who) return; // somebody else took over while it was loading
  if (pathState.who !== who) { pathState.who = who; pathState.opened.clear(); }
  pathState.data = d; pathState.section = null;  // always back to where they are
  setLearner({ ...state.learner, place: d.place });
  drawCourse(); renderToday(d); renderMore(d);
}

function nodeById(d, id) {
  for (const s of d.sections) for (const u of s.units) for (const n of u.nodes) if (n.id === id) return { s, u, n };
  return null;
}

function drawCourse() {
  const d = pathState.data, cur = d.current && nodeById(d, d.current);
  const last = d.sections[d.sections.length - 1];
  const s = d.sections.find((x) => x.n === pathState.section) || cur?.s || last;
  const main = $("#pa-main"); main.innerHTML = "";
  const begun = d.place || d.stats.xp_total || d.open_run;
  if (!begun) main.append(firstRun(d));
  else if (s === (cur?.s || last)) main.append(cur ? hereCard(d, cur) : courseDone(d));
  main.append(sectionBlock(d, s, cur, begun));
  renderRail(d, s, cur);
}

// ------------------------------------------------------------------ the whole course, one line for each section
function renderRail(d, shown, cur) {
  $("#pa-units").textContent = d.totals.units_done;
  $("#pa-units-of").textContent = `of ${many(d.totals.units, "unit")} done` + (d.totals.units_skipped ? `, ${d.totals.units_skipped} skipped` : "");
  const ol = $("#pa-sections"); ol.innerHTML = "";
  d.sections.forEach((s) => {
    const li = el("li", "sec " + (s === cur?.s ? "current" : s.state === "done" && s.units_skipped ? "open" : s.state)), b = el("button", "linkish sec-btn"), t = el("span", "sec-t");
    b.type = "button"; b.setAttribute("aria-pressed", String(s === shown));
    t.append(el("b", "", s.title), unitTicks(s), el("small", "", sectionLine(s, cur)));
    b.append(t);
    b.onclick = () => { pathState.section = s.n; drawCourse(); window.scrollTo({ top: 0 }); };
    li.append(b); ol.append(li);
  });
}
// One mark for each unit of a section: done, here, or still to come.
function unitTicks(s) {
  const t = el("span", "ticks"); t.setAttribute("aria-hidden", "true");
  s.units.forEach((u) => t.append(el("i", u.state)));
  return t;
}
const unitRange = (s) => `Units ${s.units[0].no} to ${s.units[s.units.length - 1].no}`;
function sectionLine(s, cur) {
  if (s === cur?.s) return `You're here: unit ${cur.u.no}`;
  const n = s.units.length, skip = s.units_skipped;
  if (s.units_done === n) return `All ${n} units done`;
  if (skip === n) return `${unitRange(s)} · skipped`;
  return s.units_done || skip ? [s.units_done && `${s.units_done} done`, skip && `${skip} skipped`, n - s.units_done - skip && `${n - s.units_done - skip} to go`].filter(Boolean).join(", ") : unitRange(s);
}

// ------------------------------------------------------------------ where they are
function firstRun(d) {
  const box = el("div", "st-glass st-panel first-run");
  box.append(el("div", "st-label", "Welcome"), el("h2", "", "Where do you want to start?"));
  box.append(el("p", "st-muted", `The course has ${d.totals.items} words, phrases and patterns in ${d.totals.units} units. Start at the very beginning, or take a short test and skip what you already know.`));
  const row = el("div", "st-actions");
  const a = el("button", "st-btn primary", "Start with unit 1"); a.id = "pa-go"; a.onclick = () => startNode(d.current);
  const b = el("button", "st-btn glass", "I know some: test me"); b.onclick = () => openJumpPicker();
  row.append(a, b); box.append(row);
  return box;
}

function openJumpPicker() {
  const d = pathState.data;
  const sheet = $("#g-sheet"); sheet.innerHTML = "";
  sheet.append(sheetHead("", "Skip ahead", "Pick where you think you are. You get 15 questions on everything before it. With 12 right you go on from there; if only the first part goes well, you start where that ends."));
  const list = el("div", "st-rows");
  d.sections.slice(1).filter((s) => s.units[0].state === "locked").forEach((s) => {
    const b = el("button", "st-row");
    b.append(el("span", "st-row-num", String(s.units[0].no)));
    const t = el("span"); t.append(el("b", "", s.title), el("small", "", `From unit ${s.units[0].no}. ${s.goal}`)); b.append(t);
    b.onclick = () => { closeSheet(); startNode(`jump:${s.units[0].id}`); };
    list.append(b);
  });
  sheet.append(list);
  openSheet();
}

const GO = { lesson: (n) => `Start ${STEP_NAME.lesson(n).toLowerCase()}`, grammar: () => "Work out the rule", story: (n) => (isChat(n) ? "Open the chat" : "Open the scene"), check: (n) => (n.score ? "Take the check again" : "Take the unit check") };

function hereCard(d, cur) {
  const { s, u, n } = cur, at = u.nodes.indexOf(n) + 1, box = el("section", "here-card"); box.setAttribute("aria-label", "Where you are");
  const head = el("header", "here-head"), c = el("div", "here-copy");
  c.append(el("div", "st-label", `You're in unit ${u.no} of ${d.totals.units}`), el("h2", "", u.title), el("p", "", u.goal));
  const g = el("button", "st-btn glass small", "Guidebook"); g.type = "button"; g.onclick = () => openGuide(u.id);
  head.append(el("span", "st-outline here-num", String(u.no)), c, g);

  // The step to do now. Somebody who stopped in the middle of it goes on at the question they had got to.
  const mine = d.open_run?.node === n.id, half = d.open_run && !mine ? d.open_run : null;
  const go = el("div", "here-go"), b = el("button", "st-btn primary"); b.id = "pa-go"; b.type = "button";
  b.append(mine ? `Go on with ${n.kind === "grammar" ? "the rule" : STEP_NAME[n.kind](n).toLowerCase()}` : GO[n.kind](n), el("kbd", "", " ↵"));
  if (n.kind === "story" && mine) b.firstChild.textContent = isChat(n) ? "Go on with the chat" : "Go on with the scene";
  b.onclick = () => (mine ? resumeRun(d.open_run.id) : startNode(n.id));
  const say = el("p", "here-say"); say.append(el("b", "", `Step ${at} of ${u.nodes.length}`), ` ${n.kind === "grammar" ? ruleName(n) : STEP_NAME[n.kind](n)}`);
  if (mine) say.append(el("small", "", `You stopped at question ${Math.min(d.open_run.pos + 1, d.open_run.total)} of ${d.open_run.total}.`));
  go.append(say, b);
  if (mine) { const fresh = el("button", "flag-go", "Start over"); fresh.type = "button"; fresh.onclick = () => startNode(n.id, true); go.append(fresh); }
  if (n.kind === "story") {
    const nx = u.nodes[at]; // a scene never holds anybody up
    if (nx?.state === "open") { const skip = el("button", "st-btn glass", "Skip to the unit check"); skip.type = "button"; skip.onclick = () => startNode(nx.id); go.append(skip); }
  }
  box.append(head, stepBar(u.nodes), go);
  if (half) box.append(leftHalfway(half));
  if (d.added) {
    const then = d.added.then && nodeById(d, d.added.then);
    box.append(el("p", "here-note", `New since you were here: ${d.added.steps === 1 ? "one step" : `${d.added.steps} steps`} in units you've done.`
      + (then ? ` After that you go on with unit ${then.u.no}, ${then.u.title}.` : "")));
  }
  box.append(stepList(u));
  return box;
}

// Another thing they stopped halfway through, such as a test to skip ahead: named, and one tap away.
function leftHalfway(run) {
  const p = el("p", "here-note"), b = el("button", "flag-go", "Finish it"); b.type = "button"; b.onclick = () => resumeRun(run.id);
  p.append(`You left “${run.title}” at question ${Math.min(run.pos + 1, run.total)} of ${run.total}. `, b);
  return p;
}

function courseDone(d) {
  const box = el("section", "here-card"), b = el("button", "st-btn primary", "Keep it fresh in Practice"); b.id = "pa-go"; b.onclick = () => show("practice");
  box.append(el("div", "st-label", `${d.totals.units} of ${d.totals.units} units`), el("h2", "", "You've done the whole course"),
    el("p", "", "Every word still comes back when it's due. Write, read and talk with what you have."), b);
  return box;
}

const stepState = (n) => (n.state === "current" ? "here" : n.state);
function stepBar(nodes) {
  const bar = el("div", "step-bar"); bar.setAttribute("aria-hidden", "true");
  nodes.forEach((n) => bar.append(el("i", stepState(n))));
  return bar;
}

// ------------------------------------------------------------------ the steps of a unit, each with its name and how it went
function stepList(u) {
  const ol = el("ol", "step-list");
  u.nodes.forEach((n) => ol.append(stepRow(u, n)));
  return ol;
}
function stepRow(u, n) {
  const li = el("li", `step ${n.kind} ${stepState(n)}`); li.dataset.id = n.id;
  const t = el("span", "step-t"); t.append(el("b", "", STEP_NAME[n.kind](n)), stepSub(u, n));
  li.append(el("span", "step-icon", STEP_ICON[n.kind](n)), t);
  const end = el("span", "step-end");
  if (n.state === "done" || n.state === "skipped") {
    const skipped = n.state === "skipped";
    end.append(el("span", "step-mark" + (skipped ? " skipped" : ""), skipped ? "Skipped" : n.score ? `✓ ${n.score.right}/${n.score.total}` : "✓ Done"));
    const again = el("button", "st-btn glass small", skipped ? "Do it" : "Again"); again.type = "button";
    again.setAttribute("aria-label", `${skipped ? "Do" : "Do again:"} ${STEP_NAME[n.kind](n)}`); again.onclick = () => startNode(n.id, n.times > 0); end.append(again);
    if (n.kind === "story" && n.times) { const say = el("button", "st-btn glass small", "Say the lines"); say.type = "button"; say.onclick = () => startNode(`say:${n.id}`); end.prepend(say); }
  } else if (n.state === "current") { li.setAttribute("aria-current", "step"); end.append(el("span", "st-pill here-pill", "You're here")); }
  else if (n.state === "open") { const go = el("button", "st-btn glass small", "Start"); go.type = "button"; go.setAttribute("aria-label", `Start ${STEP_NAME[n.kind](n)}`); go.onclick = () => startNode(n.id); end.append(go); }
  li.append(end);
  return li;
}
function stepSub(u, n) {
  const s = el("small");
  if (n.state === "skipped" && n.kind !== "lesson") s.textContent = n.kind === "grammar" ? "A rule your test took for known" : "You can still take it";
  else if (n.kind === "lesson" && n.items.length) { s.lang = "pap"; s.textContent = n.items.map((i) => i.form).join(" · "); }
  else s.textContent = n.kind === "lesson" ? `${many(n.size, "new word")} to work out`
    : n.kind === "grammar" ? (n.state === "done" ? "A rule you've worked out" : "Work the rule out from examples, then use it")
    : n.kind === "story" && isChat(n) ? (n.state === "done" ? "You've had this chat" : "Messages on your phone, written the way people text. You can skip it")
    : n.kind === "story" ? (n.state === "done" ? "You've read this scene" : "A scene with this unit's words. You can skip it")
    : n.kept ? `You had ${n.kept} right today, and those count. Only the ${n.score.total - n.kept} that slipped ${n.score.total - n.kept === 1 ? "is" : "are"} asked again`
    : n.score && n.state !== "done" ? `Best so far ${n.score.right} of ${n.score.total}. ${Math.ceil(n.size * 0.8)} of ${n.size} finishes the unit`
    : `${n.size} questions. ${Math.ceil(n.size * 0.8)} right finishes the unit`;
  return s;
}

// ------------------------------------------------------------------ one section, unit by unit
function sectionBlock(d, s, cur, begun) {
  const sec = el("section", "sec-block"); sec.id = `sec-${s.n}`;
  const away = cur && s !== cur.s, head = el("header", "sec-head" + (away || !begun ? " big" : "")), c = el("div", "sec-copy");
  c.append(el("div", "st-label", `${unitRange(s)} of ${d.totals.units}`), el("h2", "", s.title), el("p", "st-muted", s.goal));
  head.append(c);
  if (away) { const back = el("button", "st-btn primary small", `Back to unit ${cur.u.no}`); back.type = "button"; back.onclick = () => { pathState.section = null; drawCourse(); window.scrollTo({ top: 0 }); }; head.append(back); }
  sec.append(head);
  const list = el("div", "unit-list");
  s.units.forEach((u) => list.append(unitRow(s, u, cur)));
  sec.append(list);
  return sec;
}

function unitLine(u, cur) {
  if (cur && u === cur.u) return ["here", `You're here · step ${u.nodes.indexOf(cur.n) + 1} of ${u.steps}`];
  const check = u.nodes.find((n) => n.kind === "check");
  if (u.state === "skipped") return ["skipped", "Skipped by your test"];
  if (u.state === "done") return ["done", check?.score ? `✓ Aced · ${check.score.right} of ${check.score.total}` : "✓ Done"];
  if (u.state === "open") return ["open", `${many(u.nodes.filter((n) => n.state === "open" && n.kind !== "story").length, "step")} left`];
  return ["", `Not started · ${many(u.words, "word")}${u.patterns ? `, ${many(u.patterns, "rule")}` : ""}`];
}

function unitRow(s, u, cur) {
  const here = cur && u === cur.u, [cls, line] = unitLine(u, cur), wrap = el("div", `unit ${here ? "here" : u.state}`); wrap.id = `unit-${u.id}`;
  const b = el("button", "unit-row"), t = el("span", "unit-t"); b.type = "button";
  t.append(el("b", "", u.title), el("small", "", u.goal));
  b.append(el("span", "unit-n", String(u.no)), t, el("span", "unit-state " + cls, line));
  wrap.append(b);
  if (here) { b.onclick = () => window.scrollTo({ top: 0, behavior: "smooth" }); return wrap; } // its steps are open at the top of the page
  const inner = el("div", "unit-open");
  const fold = (shut) => {
    if (!shut && !inner.childElementCount) fillUnit(inner, s, u);
    inner.hidden = shut; b.setAttribute("aria-expanded", String(!shut));
  };
  b.onclick = () => { fold(!inner.hidden); pathState.opened[inner.hidden ? "delete" : "add"](u.id); };
  fold(!pathState.opened.has(u.id));
  wrap.append(inner);
  return wrap;
}

function fillUnit(box, s, u) {
  const row = el("div", "st-actions"), g = el("button", "st-btn glass small", "Guidebook"); g.type = "button"; g.onclick = () => openGuide(u.id);
  if (u.state === "locked") {
    const j = el("button", "st-btn glass small", `Skip ahead to unit ${u.no}`); j.type = "button"; j.onclick = () => startNode(`jump:${u.id}`);
    row.append(j, g, el("span", "st-muted small", "A test of up to 15 questions on the units before it. 80% right opens this one."));
  } else row.append(g);
  box.append(stepList(u), row);
}

// ------------------------------------------------------------------ beside the course: today, and things to do with what's there
function renderToday(d) {
  const st = d.stats;
  $("#pa-refresh").hidden = d.due < 5;
  $("#pa-refresh-label").textContent = d.due > 12 ? `Refresh 12 of ${d.due} words due` : `Refresh ${d.due} words that are due`;
  $("#pa-refresh").onclick = () => startNode("refresh");
  $("#pa-streak").textContent = st.streak;
  $("#pa-best").textContent = st.streak_alive ? (st.best_streak > st.streak ? `best ${st.best_streak}` : "keep it going") : st.streak ? "do a lesson today to keep it" : "do a lesson to start one";
  $("#pa-xp").textContent = st.xp_today;
  const frac = Math.min(1, st.xp_today / st.goal);
  const fg = $("#pa-ring-fg"); fg.style.strokeDasharray = `${frac * 97.4} 97.4`;
  $("#pa-ring").classList.toggle("met", frac >= 1);
  $("#pa-goal-text").textContent = frac >= 1 ? `Daily goal met: ${st.goal} XP` : `${st.goal - st.xp_today} XP to today's goal`;
  $$("#pa-goal button").forEach((b) => {
    b.setAttribute("aria-pressed", String(Number(b.dataset.g) === st.goal));
    b.onclick = async () => { await api(`/api/learners/${state.learner.id}`, { method: "PATCH", body: { daily_xp: Number(b.dataset.g) } }); loadPath(); };
  });
  const wk = $("#pa-week"); wk.innerHTML = "";
  const max = Math.max(st.goal, ...st.week.map((w) => w.xp));
  st.week.forEach((w) => {
    const c = el("div", "wk" + (w.xp >= st.goal ? " met" : ""));
    const bar = el("span"); const i = el("i"); i.style.height = `${Math.round((100 * w.xp) / max)}%`; bar.append(i);
    c.append(bar, el("small", "", new Date(w.day + "T12:00").toLocaleDateString(undefined, { weekday: "narrow" })));
    c.title = `${w.day}: ${w.xp} XP`;
    wk.append(c);
  });
  $("#pa-words").textContent = d.words; $("#pa-words-k").textContent = d.words === 1 ? "Word learned" : "Words learned";
  $("#pa-rules").textContent = d.patterns; $("#pa-rules-k").textContent = d.patterns === 1 ? "Rule learned" : "Rules learned";
  $("#pa-xptotal").textContent = st.xp_total;
}

// The story, a question to write about and a real text: one line each, and only what can be done now.
function renderMore(d) {
  const ul = $("#pa-more"); ul.innerHTML = "";
  const row = (label, title, sub, go, pap) => {
    const li = el("li"), b = el("button", "more-row"), t = el("b", "", title); b.type = "button"; if (pap) t.lang = "pap";
    b.append(el("span", "st-label", label), t, el("small", "", sub)); b.onclick = go; li.append(b); ul.append(li);
  };
  const s = d.story;
  if (s?.next?.open && d.current !== s.next.node) row("Story", s.next.title_en, `${s.next.label} is waiting for you`, () => startNode(s.next.node));
  if (s?.say) row("Story", `Say the lines of ${s.say.label.toLowerCase()}`, "You've read it. Now you speak", () => startNode(s.say.node));
  if (s?.read) row("Story", "Read it back from the start", `${s.read} of ${s.total} scenes and chats so far`, () => openChapter(d.sections[0].units[0].id));
  const w = d.writing;
  row("Write", w.ask || OWN_CHOICE.ask, w.en || OWN_CHOICE.en, () => show("writing"), true);
  if (d.read) row("Read", d.read.title, `A real text: ${d.read.en}. You've met ${pct(d.read.share)} of its words`, () => openReading(d.read.id), true);
}

document.addEventListener("keydown", (e) => {
  if (state.view === "path" && e.key === "Enter" && document.activeElement === document.body && $("#g-sheet").hidden) { e.preventDefault(); $("#pa-go")?.click(); }
});

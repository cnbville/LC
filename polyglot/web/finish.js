// What a step shows when it's over: how it went, where that leaves the unit, and what comes next.
// A passed check is the moment that counts, so it gets a screen of its own. Loads after course.js.

const BESIDE = new Set(["chain", "drill", "patterns"]);  // runs that start from the Grammar page
const homeOf = (kind) => (kind === "sentences" ? "practice" : BESIDE.has(kind) ? "grammar" : "path");
const BACK = { grammar: "Back to Grammar", practice: "Back to Practice", path: "Back to the course" };
const PASS_SHARE = 0.8;
$("#t-sentences").onclick = () => startNode("sentences");

function showSummary(s) {
  lesson.finished = true; lesson.ex = null;
  $("#ls-ex").hidden = true; $("#ls-foot").hidden = true;
  $("#ls-bar").style.width = "100%"; $("#ls-count").textContent = "";
  const box = $("#ls-sum"); box.innerHTML = ""; box.hidden = false;
  const aced = Boolean(s.unit?.complete);
  const side = s.kind === "story" || s.kind === "chain";  // sentences to read back, so the dictionary stays beside them
  $("#view-lesson").classList.toggle("aced-view", aced); $("#view-lesson").classList.toggle("end-view", !side);
  if (s.kind === "story") { leaveScene(); sceneSummary(box, s); }
  else if (s.kind === "chain") { leaveChain(); chainSummary(box, s); }
  else if (aced) unitAced(box, s);
  else if (s.kind === "check") checkMissed(box, s);
  else if (s.kind === "jump") jumpDone(box, s);
  else stepDone(box, s);
  $("#ls-tally").hidden = true;
  summaryButtons(box, s);
}

// The top of every end screen: a big number, what happened, and a line on how it went.
function endHero(num, kicker, title, line) {
  const hero = el("div", "sum-hero"), c = el("div", "sum-copy");
  c.append(el("div", "st-kicker", kicker), el("h1", "", title), el("p", "st-hero-line", line));
  hero.append(el("span", "st-outline sum-num", num), c);
  return hero;
}
const wentLine = (s) => `${s.right} of ${s.total} right first time${s.hints ? `, ${many(s.hints, "hint")}` : ""}, ${Math.max(1, Math.round(s.seconds / 60))} min.`;

// The unit's steps with the one just done, so it's plain how far along they are.
function unitStrip(s) {
  const u = s.unit, box = el("div", "unit-strip"), done = u.steps.filter((x) => x.done).length;
  const bar = el("div", "step-bar"); bar.setAttribute("aria-hidden", "true");
  const next = u.steps.findIndex((x) => !x.done);
  u.steps.forEach((x, k) => bar.append(el("i", x.done ? "done" : k === next ? "here" : "")));
  const t = el("p"); t.append(el("b", "", `Unit ${u.no} · ${u.title}`), ` ${done} of ${many(u.steps.length, "step")} done`);
  box.append(t, bar);
  return box;
}

function stepDone(box, s) {
  const mend = s.node.startsWith("mend:"), step = s.step;
  const title = mend ? "Ready for another go" : s.kind === "grammar" && step ? ruleName({ title: step.name }) : step?.kind === "lesson" ? (s.accuracy === 1 ? "Perfect lesson" : `Lesson ${s.node.split(".l")[1]} done`) : s.accuracy === 1 ? "All of it right" : "Done";
  box.append(endHero(`+${s.xp}`, s.kind === "grammar" ? "XP · you worked it out" : "XP", title, wentLine(s)));
  if (s.unit && !mend) box.append(unitStrip(s));
  box.append(dayTiles(s));
  if (s.items.length) box.append(el("h2", "sum-h", "What you worked with"), itemList(s.items));
}

function dayTiles(s) {
  const tiles = el("div", "st-tiles sum-tiles");
  [[pct(s.accuracy), "Right first time"], [s.stats.streak, "Day streak"], [`${s.stats.xp_today}/${s.stats.goal}`, "Today's XP"]]
    .forEach(([v, k]) => { const d = el("div"); d.append(el("b", "", String(v)), el("small", "", k)); tiles.append(d); });
  return tiles;
}

function itemList(items, bars = true) {
  const ul = el("ul", "sum-items");
  items.forEach((it) => {
    const li = el("li"), t = el("span"), b = el("b", "", it.form); b.lang = "pap"; t.append(b, el("small", "", it.gloss)); li.append(t);
    if (it.new) li.append(el("span", "st-pill gold", "New"));
    if (bars) { const bar = el("span", "mbar"); const i = el("i"); i.style.width = `${Math.round(it.mastery * 100)}%`; bar.append(i); li.append(bar); }
    ul.append(li);
  });
  return ul;
}

// ------------------------------------------------------------------ the unit is finished
function unitAced(box, s) {
  const u = s.unit, hero = el("div", "aced"), c = el("div", "aced-copy");
  c.append(el("div", "st-kicker", u.again ? "Still yours" : "Unit complete"), el("h1", "", `You've aced unit ${u.no}`),
    el("p", "st-hero-line", `${stopped(u.title)} ${s.right === s.total ? `All ${s.total}` : `${s.right} of ${s.total}`} right in the check, +${s.xp} XP.`));
  hero.append(el("span", "aced-num", String(u.no)), c);
  box.append(hero);
  const far = el("div", "aced-far"), ticks = el("span", "ticks wide"); ticks.setAttribute("aria-hidden", "true");
  u.section_units.forEach((x) => ticks.append(el("i", x.no === u.no ? "done new" : x.state)));
  const here = u.section_units.filter((x) => x.state === "done").length;
  far.append(el("b", "", u.section_done ? `That's all of “${u.section_title}” done` : `${here} of ${many(u.section_units.length, "unit")} of “${u.section_title}” done`), ticks,
    el("small", "", `${u.units_done} of ${u.units} units in the whole course`));
  box.append(far);
  const can = el("div", "aced-can"); can.append(el("h2", "sum-h", "Yours now"), el("p", "", u.goal)); box.append(can);
  if (u.rules.length) {
    const ul = el("ul", "aced-rules");
    u.rules.forEach((r) => { const li = el("li"); li.append(el("b", "", r.title), marked(r.example)); ul.append(li); });
    can.append(ul);
  }
  box.append(el("h2", "sum-h", `${many(u.words.length, "word")} from this unit`), wordList(u.words));
  if (s.missed.length) box.append(el("p", "st-muted", `Not quite there yet: ${s.missed.map((m) => m.form).join(", ")}. ${s.missed.length === 1 ? "It comes" : "They come"} back in the next lessons.`));
}
function wordList(words) {
  const ul = el("ul", "aced-words");
  words.forEach((w) => { const li = el("li"), b = el("b", "", w.form); b.lang = "pap"; li.append(b, el("small", "", w.gloss)); ul.append(li); });
  return ul;
}

function checkMissed(box, s) {
  const need = Math.ceil(s.total * PASS_SHARE);
  box.append(endHero(`${s.right}/${s.total}`, `Unit ${s.unit.no} check`, "Almost there", `${need} right finishes unit ${s.unit.no}. ${need - s.right === 1 ? "One more and it's yours." : "Practise what slipped, then take it again."}`));
  box.append(unitStrip(s));
  if (s.missed.length) box.append(el("h2", "sum-h", "These slipped"), itemList(s.missed, false));
}

function jumpDone(box, s) {
  const u = s.unit, went = `${s.right} of ${s.total} right.`;
  const span = (ns) => (ns[ns.length - 1] - ns[0] === ns.length - 1 ? `${ns[0]} to ${ns[ns.length - 1]}` : `${ns.slice(0, -1).join(", ")} and ${ns[ns.length - 1]}`);
  const list = (ns) => (ns.length === 1 ? `Unit ${ns[0]} is` : `Units ${span(ns)} are`) + " skipped.";
  if (u) box.append(endHero(String(u.no), s.passed ? "You skipped ahead" : "Part of the way", `You're in unit ${u.no} now`,
    s.passed ? `${went} ${list(u.skipped)} Their words come back a few at a time, to check that they're really there.` : `${went} ${Math.ceil(s.total * PASS_SHARE)} takes you all the way. The first part went well, so ${list(u.skipped).replace("Unit", "unit")}`));
  else box.append(endHero(`${s.right}/${s.total}`, "Skip ahead", "Not yet", `${Math.ceil(s.total * PASS_SHARE)} right skips ahead. You go on where you were.`));
  if (s.missed.length) box.append(el("h2", "sum-h", u ? "Worth a look on the way" : "These you didn't know yet"), itemList(s.missed, false));
}

// ------------------------------------------------------------------ and now
function nextLabel(s) {
  const n = s.next_step, same = s.unit && n.unit === s.unit.no;
  const what = n.kind === "story" ? (n.name.startsWith("Chat: ") ? "a chat on your phone" : "the story") : n.kind === "check" ? "the unit check" : n.kind === "grammar" ? "how it works" : n.name.toLowerCase();
  if (s.unit?.complete || (s.kind === "jump" && s.unit)) return `Start unit ${n.unit}: ${n.title}`;
  return same ? `Next: ${what}` : `On with unit ${n.unit}: ${what}`;
}

function summaryButtons(box, s) {
  const row = el("div", "st-actions"), home = homeOf(s.kind), add = (cls, text, go) => { const b = el("button", "st-btn " + cls, text); b.type = "button"; b.onclick = go; row.append(b); return b; };
  let first;
  const missed = s.kind === "check" && !s.passed && s.missed.length, mend = s.node.startsWith("mend:");
  if (missed) {
    first = add("primary", s.missed.length === 1 ? "Practise the one you missed" : `Practise the ${s.missed.length} you missed`, () => startNode(`mend:${s.unit.id}`));
    add("glass", "Take the check again", () => startNode(s.node, true));
  } else if (mend) first = add("primary", `Take the unit ${s.unit.no} check again`, () => startNode(`${s.unit.id}.check`, true));
  else if (home !== "path") first = add("primary", "Another round", () => startNode(s.node));
  else if (s.next) first = add("primary", nextLabel(s), () => startNode(s.next));
  else first = add("primary", BACK.path, () => show("path"));
  first.append(el("kbd", "", " ↵"));
  if (s.kind === "story" && !s.memory) add("glass", "Now say the lines yourself", () => startNode(`say:${s.node}`));
  if (s.next || home !== "path") add("glass", BACK[home], () => show(home));
  // The way on sits right under the title: what follows is there to read, not to scroll past.
  box.firstChild.after(row);
  if (s.stats.xp_today >= s.stats.goal && s.stats.xp_today - s.xp < s.stats.goal) toast(["Daily goal met: ", el("b", "", `${s.stats.goal} XP`)]);
  first.focus({ preventScroll: true });
  window.scrollTo(0, 0);
}

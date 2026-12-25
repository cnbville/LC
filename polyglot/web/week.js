// The Progress page's look back on seven days: what was done, what stuck, what slipped, and the sentences made.
// Loads after path.js and grammar.js, whose helpers (startNode, openSheet, sheetHead, openPattern) it uses when called.

const week = { back: 0, seq: 0, now: null };
const dayName = (iso, how) => new Date(iso + "T12:00").toLocaleDateString(undefined, how);
const things = (n, one, many) => `${n} ${n === 1 ? one : many || one + "s"}`;
const hours = (m) => (m < 60 ? `${m} min` : m % 60 ? `${Math.floor(m / 60)} h ${String(m % 60).padStart(2, "0")}` : `${m / 60} h`);

async function loadWeek(back) {
  const seq = ++week.seq;
  const w = await api(`/api/learners/${state.learner.id}/week?back=${back}`);
  if (seq !== week.seq || state.view !== "progress") return;
  week.back = back; week.now = w;
  $("#wk-name").textContent = back === 0 ? "The last seven days" : back === 1 ? "The seven days before" : `${back} weeks ago`;
  $("#wk-range").textContent = `${dayName(w.from, { day: "numeric", month: "short" })} – ${dayName(w.to, { day: "numeric", month: "short" })}`;
  $("#wk-back").disabled = !w.earlier; $("#wk-next").disabled = back === 0;
  $$(".wk-cols").forEach((x) => (x.hidden = !w.total.days));
  weekLine(w); weekTiles(w); weekChart(w); weekDid(w); weekStuck(w); weekSlipped(w); weekSaid(w); weekNew(w);
  if (w.so_far) sinceStart(w.so_far);
}
$("#wk-back").onclick = () => loadWeek(week.back + 1);
$("#wk-next").onclick = () => loadWeek(Math.max(0, week.back - 1));

// ------------------------------------------------------------------ in one sentence, in numbers, by day
function weekLine(w) {
  const t = w.total, line = $("#wk-line"); line.innerHTML = "";
  if (!t.days) {
    line.append(w.back ? "Nothing in these seven days." : "Nothing yet in these seven days. One lesson is enough to start.");
    if (!w.back) { const b = el("button", "st-btn primary", "To the course"); b.type = "button"; b.onclick = () => show("path"); line.append(b); }
    return;
  }
  line.append("You learned on ", el("b", "", `${t.days} of 7 days`), ". ");
  if (t.back >= 5) line.append(`${t.back} things came back after two days or more away, and `, el("b", "", `${t.kept} of them were still there`), ".");
  else if (t.tries) line.append(el("b", "", `${t.right} of ${t.tries}`), " answers were right at the first go.");
}

function weekTiles(w) {
  const t = w.total, b = w.before, box = $("#wk-tiles"); box.innerHTML = "";
  box.hidden = !t.days;
  const share = (x) => (x.tries ? pct(x.right / x.tries) : "–");
  [[t.lessons, "Lessons", b?.lessons], [t.patterns, "New in grammar", b?.patterns], [t.words, "New words", b?.words],
   [share(t), "Right first time", b && share(b)], [t.written, "Sentences written", b?.written], [hours(t.minutes), "Time", b && hours(b.minutes)]]
    .forEach(([v, k, was]) => {
      const d = el("div"); d.append(el("b", "", String(v)), el("small", "", k));
      if (b?.days) d.append(el("small", "wk-was", `${was} the week before`));
      box.append(d);
    });
}

// Seven columns of XP. The day that is pointed at, tapped or reached with the keyboard is told in words below.
function weekChart(w) {
  const box = $("#wk-chart"); box.innerHTML = "";
  const top = Math.max(w.goal * 1.25, ...w.days.map((d) => d.xp));
  const plot = el("div", "wk-plot"), goal = el("div", "wk-goal"); plot.style.setProperty("--goal", w.goal / top); goal.append(el("span", "", `goal ${w.goal}`)); plot.append(goal);
  const pick = (d, b) => {
    $$(".wk-col", box).forEach((x) => x.classList.toggle("on", x === b));
    $("#wk-day").textContent = dayWords(d);
  };
  w.days.forEach((d) => {
    const b = el("button", "wk-col"); b.type = "button"; b.setAttribute("aria-label", dayWords(d));
    const bar = el("span", "wk-bar"); bar.style.height = `${(100 * d.xp) / top}%`; bar.dataset.v = d.xp || "";
    const slot = el("span", "wk-slot"); slot.append(bar);
    b.append(slot, el("small", "", dayName(d.day, { weekday: "short" })));
    b.onpointerenter = b.onfocus = b.onclick = () => pick(d, b);
    plot.append(b);
  });
  box.append(plot);
  const busy = w.days.map((d) => d.xp), k = w.back === 0 && busy[6] ? 6 : busy.lastIndexOf(Math.max(...busy));
  pick(w.days[k], $$(".wk-col", box)[k]);
}
function dayWords(d) {
  const got = [d.lessons && things(d.lessons, "lesson"), d.scenes && things(d.scenes, "scene"), d.reads && things(d.reads, "text") + " read", d.tries && `${d.right} of ${d.tries} right`,
    d.new && `${d.new} new`, d.written && things(d.written, "sentence") + " written"].filter(Boolean);
  return `${dayName(d.day, { weekday: "long", day: "numeric", month: "long" })}: ${got.length ? `${got.join(", ")}. ${d.xp} XP.` : d.day === week.now.to && !week.back ? "nothing yet." : "a day off."}`;
}

// ------------------------------------------------------------------ what was worked on
function weekDid(w) {
  const box = $("#wk-did"); box.innerHTML = "";
  const part = (title, rows) => { if (rows.length) { const ul = el("ul"); ul.append(...rows); box.append(el("h3", "st-label", title), ul); } };
  part("Units", w.units.map((u) => {
    const li = el("li", "wk-unit"), t = el("span");
    t.append(el("b", "", u.jumped ? `Jumped ahead to ${u.title}` : u.title)); if (u.goal) t.append(el("small", "", u.goal));
    li.append(t);
    if (!u.jumped) li.append(el("span", "wk-step" + (u.done === u.steps ? " done" : ""), u.done === u.steps ? "✓ done" : `${u.done} of ${u.steps}`));
    return li;
  }));
  part("New in grammar", w.patterns.map((p) => {
    const li = el("li"), b = el("button", "wk-item", p.title); b.type = "button"; b.append(el("small", "", p.rule)); b.onclick = () => openPattern(p.id); li.append(b); return li;
  }));
  part("The story", w.scenes.map((s) => {
    const li = el("li"), b = el("button", "wk-item"); b.type = "button"; const t = el("span", "", s.title); t.lang = "pap";
    b.append(t, el("small", "", `Scene ${s.chapter}: ${s.title_en}`)); b.onclick = () => startNode(s.node); li.append(b); return li;
  }));
  part("Read", w.reads.map((s) => {
    const li = el("li"), b = el("button", "wk-item"); b.type = "button"; const t = el("span", "", s.title); t.lang = "pap";
    b.append(t, el("small", "", s.title_en)); b.onclick = () => openReading(s.id); li.append(b); return li;
  }));
  if (!box.children.length) box.append(el("p", "st-muted", w.total.tries ? "Practice outside the course." : "Nothing in these seven days."));
}

// ------------------------------------------------------------------ what stuck and what slipped
function weekItem(x, right, more) {
  const li = el("li"), b = el("button", "wk-item"); b.type = "button"; b.onclick = () => openItem(x);
  const f = el("span", "", x.form); if (!x.pattern) f.lang = "pap";
  b.append(f); if (!x.pattern) b.append(el("small", "", x.gloss));
  li.append(b, el("span", "wk-side", right));
  if (more) li.append(more);
  return li;
}

function weekStuck(w) {
  const box = $("#wk-stuck"), t = w.total; box.innerHTML = "";
  if (!t.back) { box.append(el("p", "st-muted", "Nothing has come back after a break yet. Words and patterns return a few days after you meet them, and this is where you'll see whether they stayed.")); return; }
  const n = el("p", "wk-big"); n.append(el("b", "", pct(t.kept / t.back)), el("span", "", `${t.kept} of ${t.back}`)); box.append(n);
  if (w.before?.back >= 5) box.append(el("p", "st-muted small", `${pct(w.before.kept / w.before.back)} the week before`));
  const ul = el("ul", "wk-list"); w.stuck.slice(0, 7).forEach((x) => ul.append(weekItem(x, things(x.away, "day"))));
  box.append(ul);
}

function weekSlipped(w) {
  const box = $("#wk-slip"); box.innerHTML = "";
  $("#wk-slip-n").textContent = w.slipped.length ? String(w.slipped.length) : "";
  if (!w.slipped.length) { box.append(el("p", "st-muted", w.total.tries ? "Nothing. Everything you missed was right again later." : "Nothing to see yet.")); return; }
  if (w.again) {
    const go = el("button", "st-btn primary block", `Go over ${w.again === 1 ? "it" : `these ${w.again}`} again`); go.type = "button"; go.onclick = () => startNode("again");
    box.append(go);
  }
  const ul = el("ul", "wk-list");
  w.slipped.slice(0, 7).forEach((x) => {
    const s = el("p", "wk-where"); const p = el("span", "", x.pap); p.lang = "pap"; s.append(p); if (x.en) s.append(el("small", "", x.en));
    ul.append(weekItem(x, x.seen === 1 ? "missed once" : `missed ${x.missed} of ${x.seen}`, s));
  });
  box.append(ul);
  if (w.slipped.length > 7) box.append(el("p", "st-muted small", `and ${w.slipped.length - 7} more`));
}

// ------------------------------------------------------------------ sentences and words
function weekSaid(w) {
  const box = $("#wk-said"); box.innerHTML = "";
  const list = (title, rows) => { if (rows.length) { const ul = el("ul"); ul.append(...rows); box.append(el("h3", "st-label", title), ul); } };
  const line = (pap, en) => { const li = el("li"), p = el("p", "sentence small-s", pap); p.lang = "pap"; li.append(p); if (en) li.append(el("p", "st-muted small", en)); return li; };
  list("In your own words", w.yours.map((x) => line(x.pap, x.about)));
  list("The longest you put together", w.made.map((x) => line(x.pap, x.en)));
  if (w.total.texts) {
    const p = el("p", "wk-texts", `${things(w.total.written, "sentence")} in ${things(w.total.texts, "text")} on the Write page. `);
    const b = el("button", "flag-go", "Read them again"); b.type = "button"; b.onclick = () => show("writing"); p.append(b); box.append(p);
  } else if (!w.back && w.total.days) {
    const p = el("p", "wk-texts", "You haven't written about your own days this week. "); const b = el("button", "flag-go", "Three sentences will do"); b.type = "button"; b.onclick = () => show("writing"); p.append(b); box.append(p);
  }
  $("#wk-said-card").hidden = !box.children.length;
}

function weekNew(w) {
  const box = $("#wk-new"); box.innerHTML = "";
  $("#wk-new-card").hidden = !w.words.length; $("#wk-new-n").textContent = `${w.words.length} new`;
  w.words.forEach((x) => { const b = el("button", "wk-word"); b.type = "button"; const f = el("b", "", x.form); f.lang = "pap"; b.append(f, el("small", "", x.gloss.split(/[;,(]/)[0].trim())); b.onclick = () => openItem(x); box.append(b); });
}

// ------------------------------------------------------------------ since the start
function sinceStart(f) {
  const box = $("#wk-far"); box.innerHTML = "";
  const row = (name, [n, of], note) => {
    const d = el("div"); d.append(el("b", "", String(n)), el("span", "", name));
    const t = el("span", "wk-meter"); const i = el("i"); i.style.width = `${(100 * n) / of}%`; i.hidden = !n; t.append(i);
    d.append(t, el("small", "", note || `of ${of}`)); box.append(d);
  };
  row("lessons", f.lessons); row("words", f.words); row("patterns", f.patterns); row("scenes read", f.scenes);
  [[f.written, "sentences of your own", "on the Write page"], [f.days, f.days === 1 ? "day" : "days", f.best_streak > 1 ? `best run: ${f.best_streak} in a row` : ""]]
    .forEach(([n, name, note]) => { const d = el("div"); d.append(el("b", "", String(n)), el("span", "", name), el("small", "", note)); box.append(d); });
}

// A word opens its dictionary entry, a pattern its rule.
async function openItem(x) {
  if (x.pattern) return openPattern(x.id);
  const parts = x.form.split(/\s*[/,]\s*/), group = parts.every((w) => !/\s/.test(w)); // "un, dos, tres" are three words
  const found = await Promise.all((group ? parts : [x.form]).map(lookup));
  const sheet = $("#g-sheet"); sheet.innerHTML = ""; sheet.append(sheetHead(group && parts.length > 1 ? "Words" : "Word", x.form));
  if (found.every(Boolean)) found.forEach((e) => { const box = el("div", "entry"); renderEntry(box, e, { short: true }); sheet.append(box); });
  else { const box = el("div", "entry"), h = el("h2", "entry-word", x.form); h.lang = "pap"; box.append(h, el("p", "", x.gloss)); sheet.append(box); }
  openSheet();
}

// Interactive Polyglot web client. Plain JS, no build step.
const $ = (s) => document.querySelector(s);
const token = new URLSearchParams(location.search).get("token") || localStorage.getItem("pg_token") || "";
if (token) localStorage.setItem("pg_token", token);

const state = { learner: JSON.parse(localStorage.getItem("pg_learner") || "null"), session: null, busy: false };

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

function show(view) {
  document.querySelectorAll(".view").forEach((v) => v.classList.add("hidden"));
  if (!state.learner) return $("#pick").classList.remove("hidden");
  $("#" + view).classList.remove("hidden");
  document.querySelectorAll("nav button").forEach((b) => b.classList.toggle("active", b.dataset.view === view));
  if (view === "profile") loadProfile();
  if (view === "content") loadContent();
}
document.querySelectorAll("nav button").forEach((b) => (b.onclick = () => show(b.dataset.view)));

function add(text, who = "tutor") {
  const d = document.createElement("div");
  d.className = "msg " + who;
  d.textContent = text;
  $("#log").appendChild(d);
  d.scrollIntoView({ behavior: "smooth", block: "end" });
  return d;
}

function setMode(mode) {
  // idle | talking | break
  $("#start").classList.toggle("hidden", mode !== "idle");
  $("#say").classList.toggle("hidden", mode !== "talking");
  $("#break").classList.toggle("hidden", mode !== "break");
  $("#end").classList.toggle("hidden", mode === "idle");
}

async function call(fn) {
  if (state.busy) return;
  state.busy = true;
  const typing = add("…", "tutor typing");
  document.querySelectorAll("#controls button").forEach((b) => (b.disabled = true));
  try {
    const r = await fn();
    typing.remove();
    r.messages.forEach((m) => add(m));
    state.session = r.session_id;
    if (r.session_over) {
      setMode("idle");
      await rateAndEnd();
    } else setMode(r.break_offered ? "break" : "talking");
  } catch (e) {
    typing.remove();
    add("Something went wrong: " + e.message, "system");
  } finally {
    state.busy = false;
    document.querySelectorAll("#controls button").forEach((b) => (b.disabled = false));
  }
}

$("#start").onclick = () => call(() => api(`/api/learners/${state.learner.id}/sessions`, { method: "POST" }));
$("#say").onsubmit = (e) => {
  e.preventDefault();
  const t = e.target.text.value.trim();
  if (!t) return;
  add(t, "me");
  e.target.text.value = "";
  call(() => api(`/api/sessions/${state.session}/messages`, { method: "POST", body: { text: t } }));
};
$("#say textarea").addEventListener("keydown", (e) => {
  if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); $("#say").requestSubmit(); }
});
$("#hint").onclick = () => { add("(hint)", "me"); call(() => api(`/api/sessions/${state.session}/hint`, { method: "POST" })); };
$("#continue").onclick = () => call(() => api(`/api/sessions/${state.session}/continue`, { method: "POST" }));
$("#stop").onclick = () => rateAndEnd();
$("#end").onclick = () => rateAndEnd();

async function rateAndEnd() {
  if (!state.session) return;
  const dlg = $("#rate");
  dlg.showModal();
  await new Promise((r) => dlg.addEventListener("close", r, { once: true }));
  const f = dlg.querySelector("form");
  const difficulty = f.difficulty.value || null;
  const fun = f.fun.checked;
  try {
    const r = await api(`/api/sessions/${state.session}/end`, { method: "POST", body: { difficulty, fun } });
    add(`Session saved. Model cost this session: $${r.cost_usd.toFixed(3)}`, "system");
  } catch (e) { add("Could not save the session: " + e.message, "system"); }
  state.session = null;
  setMode("idle");
}

// ---- learners
async function loadLearners() {
  const list = await api("/api/learners");
  const ul = $("#learners");
  ul.innerHTML = "";
  list.forEach((l) => {
    const li = document.createElement("li");
    const b = document.createElement("button");
    b.className = "secondary";
    b.textContent = `${l.name}${l.placed ? ` · level ${l.level}` : " · new"}`;
    b.onclick = () => { state.learner = l; localStorage.setItem("pg_learner", JSON.stringify(l)); show("chat"); };
    li.appendChild(b);
    ul.appendChild(li);
  });
}
$("#new-learner").onsubmit = async (e) => {
  e.preventDefault();
  const f = e.target;
  try {
    const l = await api("/api/learners", { method: "POST", body: {
      name: f.name.value.trim(), support_language: f.support_language.value,
      interests: f.interests.value.split(",").map((s) => s.trim()).filter(Boolean) } });
    state.learner = l; localStorage.setItem("pg_learner", JSON.stringify(l)); show("chat");
  } catch (err) { alert(err.message); }
};

// ---- profile
async function loadProfile() {
  const p = await api(`/api/learners/${state.learner.id}/profile`);
  const pct = (x) => (x == null ? "–" : Math.round(x * 100) + "%");
  $("#stats").innerHTML = "";
  [["Level", p.placed ? p.level : "not placed"], ["Success (last 20)", pct(p.success_rate)],
   ["Hints needed", p.hint_dependence], ["Reading", pct(p.skills?.reading)], ["Writing", pct(p.skills?.writing)], ["Sessions", p.sessions], ["Model cost", "$" + p.model_cost_usd.toFixed(2)]]
    .forEach(([k, v]) => { const d = document.createElement("div"); d.innerHTML = `<span class="muted"></span><b></b>`;
      d.querySelector("span").textContent = k; d.querySelector("b").textContent = v; $("#stats").appendChild(d); });
  $("#notes").value = p.teaching_notes || "";
  $("#pinned").value = p.pinned_notes || "";
  const tb = $("#items tbody");
  tb.innerHTML = "";
  p.items.forEach((it) => {
    const tr = document.createElement("tr");
    const due = it.next_due ? new Date(it.next_due + "Z").toLocaleDateString() : "";
    tr.innerHTML = `<td></td><td class="muted"></td><td><div class="bar"><i style="width:${Math.round(it.mastery * 100)}%"></i></div></td><td class="muted"></td>`;
    tr.children[0].textContent = it.form + (it.mastered ? " ✓" : "");
    tr.children[1].textContent = it.gloss;
    tr.children[3].textContent = due;
    tb.appendChild(tr);
  });
  const s = $("#strategy");
  s.innerHTML = "";
  Object.entries(p.strategy).forEach(([dial, arms]) => {
    const best = Object.entries(arms).sort((a, b) => b[1].mean - a[1].mean)[0];
    const d = document.createElement("div");
    d.className = "dial";
    d.innerHTML = "<b></b><span class='muted'></span>";
    d.querySelector("b").textContent = dial.replaceAll("_", " ");
    d.querySelector("span").textContent = Object.entries(arms)
      .map(([a, v]) => `${a.replaceAll("_", " ")} ${Math.round(v.mean * 100)}% (${v.pulls})`).join(" · ") + `  → leaning: ${best[0].replaceAll("_", " ")}`;
    s.appendChild(d);
  });
}
$("#save-notes").onclick = async () => {
  await api(`/api/learners/${state.learner.id}`, { method: "PATCH", body: { teaching_notes: $("#notes").value, pinned_notes: $("#pinned").value } });
  $("#save-notes").textContent = "Saved";
  setTimeout(() => ($("#save-notes").textContent = "Save notes"), 1500);
};

// ---- content
async function loadContent() {
  const list = await api("/api/content");
  const ul = $("#content-list");
  ul.innerHTML = "";
  list.forEach((c) => { const li = document.createElement("li"); li.textContent = `${c.kind}: ${c.title}`; ul.appendChild(li); });
}
$("#new-content").onsubmit = async (e) => {
  e.preventDefault();
  const f = e.target;
  await api("/api/content", { method: "POST", body: { title: f.title.value, kind: f.kind.value, url: f.url.value, text: f.text.value } });
  f.reset();
  loadContent();
};

if ("serviceWorker" in navigator) navigator.serviceWorker.register("/sw.js");
api("/api/health").then((h) => ($("#lang").textContent = h.language + (h.provider === "scripted" ? " · demo" : ""))).catch(() => {});
loadLearners();
setMode("idle");
show("chat");

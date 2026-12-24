"""The course path: sections, units, lessons, exercises, checks and jump-ahead tests, all offline."""

import random
import re

from fastapi.testclient import TestClient

from polyglot.api import create_app
from polyglot.config import Settings
from polyglot.db import Episode, Learner, make_session_factory
from polyglot.dictionary import load_dictionary
from polyglot.engine.course import load_course
from polyglot.engine.exercises import CHOICE
from polyglot.engine.lesson import Path
from polyglot.engine.patterns import load_patterns
from polyglot.langpack import PACKS_DIR, load_pack

PACK = "papiamentu_cw"


class NoModel:
    def __getattr__(self, name):
        raise AssertionError("the path called the model")


def path(tmp_path, seed=1):
    S = make_session_factory(f"sqlite:///{tmp_path / 'p.db'}")
    db = S()
    learner = Learner(name="t")
    db.add(learner)
    db.flush()
    p = Path(db, load_pack(PACK), load_dictionary(PACK), load_course(PACK), Settings(), random.Random(seed))
    return db, learner, p


def solve(pack, ep, right=True):
    sc = ep.scene
    t = sc["type"]
    if not right:
        return {"answer": "qqq", "option": "qqq", "order": ["qqq"], "token": "qqq"}
    if t in CHOICE:
        return {"option": sc["answer"]}
    if t == "build":
        return {"order": sc["order"]}
    if t == "spot":
        return {"token": sc["form"].split()[0]}
    if t == "gap":
        return {"answer": sc["form"]}
    return {"answer": pack.items[ep.item_id].gloss.split(",")[0].split("(")[0]}


def play(db, learner, p, node, right=lambda i: True):
    run = p.start(learner, node)
    r = p.exercise(learner, run)
    i = 0
    while "exercise" in r:
        ep = db.get(Episode, r["exercise"]["id"])
        a = p.answer(learner, run, **solve(p.pack, ep, right(i)))
        if not a.get("done"):
            p.answer(learner, run, **solve(p.pack, ep, False))
        r = p.advance(learner, run)
        i += 1
    return run, r["summary"]


def test_course_covers_every_item_once():
    pack, c = load_pack(PACK), load_course(PACK)
    placed = [i for u in c.units.values() for i in u.items]
    assert sorted(placed) == sorted(pack.items) and len(placed) == len(set(placed))
    assert len(c.sections) == 10 and len(c.units) >= 60
    lessons = [n for n in c.nodes.values() if n.kind == "lesson"]
    assert len(lessons) >= 200 and all(1 <= len(n.items) <= 5 for n in lessons)
    teachable = sum(len(u.teachable) for u in c.units.values())
    assert teachable / len(pack.items) > 0.98  # nearly everything can be learned offline now


def test_every_pattern_is_found_in_sentences():
    pack = load_pack(PACK)
    bank = load_patterns(load_dictionary(PACK), PACK)
    for it in pack.items.values():
        if it.kind == "pattern":
            assert bank.has(it.id), it.id
    # Spot checks that the matcher reads grammar, not just words.
    tab = [s.pap for s, _ in bank.sentences_for("tabata")]
    assert any("tabata traha" in s for s in tab)
    assert not any(s.startswith("Si,") for s, _ in [(x.pap, m) for x, m in bank.sentences_for("si_if")])


def test_course_sentences_use_curacao_spelling():
    pack = load_pack(PACK)
    text = (PACKS_DIR / PACK / "course_sentences.txt").read_text(encoding="utf-8")
    bad = set()
    for line in text.splitlines():
        if " | " not in line or line.startswith("#"):
            continue
        for w in re.findall(r"[^\W\d_]+(?:['’][^\W\d_]+)*", line.split(" | ")[0]):
            lw = w.lower()
            if w != lw and not pack._accepted(lw):
                continue  # a name
            if "'" not in lw and lw != "n" and not pack._accepted(lw):
                bad.add(lw)
    assert not bad, bad
    d = load_dictionary(PACK)
    assert sum(s.authored for s in d.sentences) > 1400


def test_first_lessons_are_short_and_beginner_sized(tmp_path):
    db, learner, p = path(tmp_path)
    assert p.current(learner) == "s1u1.l1"
    run = p.start(learner, "s1u1.l1")
    assert 7 <= len(run.queue) <= 14
    r = p.exercise(learner, run)
    words = r["exercise"]["tokens"]
    assert sum(1 for t in words if re.search(r"\w", t["t"])) <= 8  # a short course sentence, not a news paragraph


def test_lesson_mistakes_come_back_and_progress_moves_on(tmp_path):
    db, learner, p = path(tmp_path)
    run, s = play(db, learner, p, "s1u1.l1", right=lambda i: i != 0)
    assert any(q["mode"] == "retry" for q in run.queue)  # the first one, missed, came back at the end
    assert s["xp"] >= 10 and s["total"] >= 7
    assert p.current(learner) == "s1u1.l2"
    st = p.status(learner)
    assert st["stats"]["streak"] == 1 and st["stats"]["xp_today"] == s["xp"]
    assert st["sections"][0]["units"][0]["nodes"][0]["state"] == "done"


def test_unit_check_and_jump_ahead(tmp_path):
    db, learner, p = path(tmp_path)
    run, s = play(db, learner, p, "s1u1.check", right=lambda i: False)
    assert s["passed"] is False and not any(q["mode"] == "retry" for q in run.queue)
    run, s = play(db, learner, p, "jump:s2u1")
    assert s["passed"] is True
    assert p.current(learner).startswith("s2u1")
    st = p.status(learner)
    assert all(u["tested_out"] or u["state"] == "done" for u in st["sections"][0]["units"])


def test_refresh_takes_due_words(tmp_path):
    db, learner, p = path(tmp_path)
    play(db, learner, p, "s1u1.l1")
    run = p.start(learner, "refresh")
    assert run.queue and all(q["mode"] == "review" for q in run.queue)


def test_path_api_offline(tmp_path):
    cfg = Settings(database_url=f"sqlite:///{tmp_path / 'a.db'}")
    c = TestClient(create_app(cfg, llm=NoModel()))
    lid = c.post("/api/learners", json={"name": "Cain"}).json()["id"]
    st = c.get(f"/api/learners/{lid}/path").json()
    assert st["current"] == "s1u1.l1" and st["totals"]["lessons"] >= 200
    r = c.post(f"/api/learners/{lid}/lessons", json={"node": st["current"]}).json()
    rid, ex = r["run"]["id"], r["exercise"]
    assert ex["prompt"] and ex["type"]
    h = c.post(f"/api/lessons/{rid}/hint").json()
    assert h["hint"]
    a = c.post(f"/api/lessons/{rid}/answer", json={"answer": "zz", "option": "zz", "order": ["zz"], "token": "zz"}).json()
    n = c.post(f"/api/lessons/{rid}/next").json()
    assert n["run"]["pos"] == 1 and ("exercise" in n)
    assert c.get(f"/api/lessons/{rid}").json()["run"]["id"] == rid
    g = c.get(f"/api/learners/{lid}/units/s1u1").json()
    assert g["phrases"] and g["coming"] > 0
    assert c.patch(f"/api/learners/{lid}", json={"daily_xp": 50}).json()["ok"]
    assert c.get(f"/api/learners/{lid}/path").json()["stats"]["goal"] == 50
    assert c.post(f"/api/learners/{lid}/lessons", json={"node": "jump:s3u1"}).json()["run"]["kind"] == "jump"
    assert c.post(f"/api/learners/{lid}/lessons", json={"node": "nope"}).status_code == 404

"""What the Learn page says about where a learner is: only what was really done counts, and a unit is finished with a word of praise."""

import random
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from test_path import PACK, NoModel, path, play, solve

from polyglot import repair
from polyglot.api import create_app
from polyglot.config import Settings
from polyglot.db import Episode, Learner, LearnerItem, StudySession, make_session_factory, utcnow
from polyglot.engine.course import load_course
from polyglot.engine.lesson import CHECK_ITEMS, JUMP_ITEMS
from polyglot.engine.loop import Tutor
from polyglot.engine.placement import Placement


def units_of(st):
    return [u for s in st["sections"] for u in s["units"]]


def skip_to(learner, p, unit_id):
    """As after a passed test: everything before this unit was skipped."""
    p._open_up_to(learner, unit_id)
    p.db.flush()


# ------------------------------------------------------------------ the level test
def test_the_level_test_ticks_nothing_off(tmp_path):
    """Seven questions put a learner at level 6, and 350 words nobody had asked about were written down as learned."""
    db, learner, p = path(tmp_path)
    pl = Placement(p.pack, Settings())
    pl.start(learner)
    done = False
    while not done:
        item = pl.probe_item(learner)
        done = pl.update(learner, item, p.pack.items[item].difficulty <= 6)
    assert learner.placed and learner.level >= 4 and len(pl.assumed_known(learner)) > 100  # the tutor still knows where to start
    db.flush()
    assert p.profile.all(learner) == []
    st = p.status(learner)
    assert st["current"] == "s1u1.l1" and st["place"] is None and st["words"] == st["patterns"] == 0
    assert all(u["steps_done"] == 0 and u["learned"] == 0 for u in units_of(st))
    assert [u["state"] for u in units_of(st)] == ["current"] + ["locked"] * (len(units_of(st)) - 1)
    tutor = Tutor(db, None, p.pack, Settings())
    assert len(tutor._assumed(learner)) > 100
    run, _ = play(db, learner, p, "s1u1.l1")  # and the sentences are those of unit 1, not of level 6
    eps = [db.get(Episode, i) for i in run.episode_ids]
    assert max(len(e.scene["pap"].split()) for e in eps) <= 8


def test_old_guesses_are_taken_out_once(tmp_path):
    S = make_session_factory(f"sqlite:///{tmp_path / 'old.db'}")
    units = load_course(PACK).units
    skipped, (never, probed, once, lesson) = units["s1u2"].teachable[0], units["s1u3"].teachable[:4]
    with S() as s:
        lr = Learner(name="t", placed=True, level=6.0, preferences={"tested_out": ["s1u2"], "daily_xp": 30})
        s.add(lr)
        s.flush()
        ss = StudySession(learner_id=lr.id, mode="placement", started_at=utcnow(), ended_at=utcnow())
        s.add(ss)
        s.flush()
        s.add(Episode(session_id=ss.id, learner_id=lr.id, item_id=probed, kind="probe", finished=True, started_at=utcnow(), finished_at=utcnow(), outcome={"success": True}))
        guess = lambda i, **kw: s.add(LearnerItem(learner_id=lr.id, item_id=i, **{"mastery": .6, "assumed_from_placement": True, **kw}))
        guess(never)
        guess(probed)  # one of the test's questions, and right
        guess(skipped)  # in a unit skipped by a test on the Learn page
        guess(once, mastery=.6 * .55 + .2, hint_history=[0])  # asked once since
        s.add(LearnerItem(learner_id=lr.id, item_id=lesson, mastery=.4, hint_history=[0]))
        s.commit()
    assert repair.run(S, PACK) == 1
    with S() as s:
        left = {li.item_id: li for li in s.query(LearnerItem)}
        assert set(left) == {probed, skipped, once, lesson}
        assert left[probed].hint_history and .4 < left[probed].mastery < .6 and not left[probed].assumed_from_placement
        assert left[skipped].assumed_from_placement and left[skipped].mastery == .6
        assert abs(left[once].mastery - .2) < .001 and abs(left[lesson].mastery - .4) < .001
        assert s.query(Learner).one().preferences["daily_xp"] == 30
    copies = list(tmp_path.glob("old-backup-*.db"))
    assert len(copies) == 1
    with make_session_factory(f"sqlite:///{copies[0]}")() as s:
        assert s.query(LearnerItem).count() == 5  # as it was before
    with S() as s:  # what is skipped after this is no old guess
        s.add(LearnerItem(learner_id=s.query(Learner).one().id, item_id=never, mastery=.6, assumed_from_placement=True))
        s.commit()
    assert repair.run(S, PACK) == 0
    with S() as s:
        assert s.query(LearnerItem).count() == 5


# ------------------------------------------------------------------ finishing a unit
def through(db, learner, p, unit_id, story=True):
    for nd in p.course.units[unit_id].nodes:
        if nd.kind in ("lesson", "grammar"):
            play(db, learner, p, nd.id)
        elif nd.kind == "story" and story:
            run = p.start(learner, nd.id)
            run.pos = len(run.queue)
            p.finish(learner, run)


def test_a_passed_check_finishes_the_unit_and_says_so(tmp_path):
    db, learner, p = path(tmp_path)
    through(db, learner, p, "s1u1")
    st = p.status(learner)
    me = units_of(st)[0]
    assert st["current"] == "s1u1.check" and me["state"] == "current" and me["steps_done"] == me["steps"] - 1 and st["totals"]["units_done"] == 0
    assert st["here"]["name"] == "Unit check" and st["here"]["unit"] == 1 and st["here"]["step"] == st["here"]["steps"] == me["steps"]
    run, s = play(db, learner, p, "s1u1.check")
    u = s["unit"]
    assert s["passed"] and u["complete"] and not u["again"] and (u["no"], u["next_unit"]["no"], u["units_done"]) == (1, 2, 1) and not u["section_done"]
    assert u["words"] and all(w["form"] and w["gloss"] for w in u["words"]) and u["rules"][0]["example"]
    assert s["next"] == s["next_step"]["node"] == p.course.units["s1u2"].nodes[0].id and s["next_step"]["unit"] == 2
    st = p.status(learner)
    assert [x["state"] for x in units_of(st)[:3]] == ["done", "current", "locked"] and units_of(st)[1]["steps_done"] == 0
    assert play(db, learner, p, "s1u1.check")[1]["unit"]["again"]  # a second time it isn't news


def test_the_last_unit_of_a_section_closes_the_section(tmp_path):
    db, learner, p = path(tmp_path)
    last = p.course.sections[0].units[-1]
    skip_to(learner, p, last.id)
    through(db, learner, p, last.id, story=False)  # the scene was left out: the unit can be finished all the same
    u = play(db, learner, p, f"{last.id}.check")[1]["unit"]
    assert u["complete"] and u["section_done"] and u["next_unit"]["section"] == 2
    assert [x["state"] for x in u["section_units"]] == ["skipped"] * (last.no - 1) + ["done"] and u["units_done"] == 1


def test_a_missed_check_asks_only_what_slipped(tmp_path):
    db, learner, p = path(tmp_path)
    through(db, learner, p, "s1u1")
    run, s = play(db, learner, p, "s1u1.check", right=lambda i: i >= 3)
    assert s["passed"] is False and not s["unit"]["complete"] and len(s["missed"]) == 3 and all(x["gloss"] for x in s["missed"])
    assert s["next"] == "s1u1.check" and len(run.queue) <= CHECK_ITEMS
    missed = [x["id"] for x in s["missed"]]
    node = next(n for n in units_of(p.status(learner))[0]["nodes"] if n["kind"] == "check")
    assert node["kept"] == s["total"] - 3 and node["score"] == {"right": s["total"] - 3, "total": s["total"]}
    mend = p.start(learner, "mend:s1u1")
    assert {q["item"] for q in mend.queue} == set(missed)
    play(db, learner, p, "mend:s1u1")
    again = p.start(learner, "s1u1.check")
    assert sorted(q["item"] for q in again.queue) == sorted(missed)
    run, s = play(db, learner, p, "s1u1.check", right=lambda i: i != 0)
    assert s["passed"] and s["unit"]["complete"] and (s["right"], s["total"]) == (node["size"] - 1, node["size"])
    assert p.missed_in_check(learner, "s1u1") == []


def test_mending_needs_something_missed(tmp_path):
    c = TestClient(create_app(Settings(database_url=f"sqlite:///{tmp_path / 'a.db'}"), llm=NoModel()))
    lid = c.post("/api/learners", json={"name": "Sam"}).json()["id"]
    assert c.post(f"/api/learners/{lid}/lessons", json={"node": "mend:s1u1"}).status_code == 409
    assert c.post(f"/api/learners/{lid}/lessons", json={"node": "mend:nope"}).status_code == 404


# ------------------------------------------------------------------ skipping ahead
def test_a_test_that_goes_wrong_late_still_moves_the_learner(tmp_path):
    """Right in everything about units 1 and 2, lost from unit 3 on: the course starts at unit 3, not back at the beginning."""
    db, learner, p = path(tmp_path)
    run = p.start(learner, "jump:s2u1")
    assert len(run.queue) == JUMP_ITEMS
    r = p.exercise(learner, run)
    while "exercise" in r:
        ep = db.get(Episode, r["exercise"]["id"])
        good = p.course.units[p.course.item_unit[ep.item_id]].no <= 2
        for _ in range(3):
            if not ep.finished:
                p.answer(learner, run, **solve(p.pack, ep, good))
        r = p.advance(learner, run)
    s = r["summary"]
    assert s["passed"] is False and s["unit"]["no"] == 3 and s["unit"]["skipped"] == [1, 2] and s["next"] == p.course.units["s1u3"].nodes[0].id
    st = p.status(learner)
    assert [u["state"] for u in units_of(st)[:4]] == ["skipped", "skipped", "current", "locked"] and st["totals"] | {"units_done": 0, "units_skipped": 2} == st["totals"]


def test_skipped_words_dont_all_come_back_tomorrow(tmp_path):
    db, learner, p = path(tmp_path)
    skip_to(learner, p, "s3u1")
    due = [li.next_due.date() for li in p.profile.all(learner)]
    assert len(due) > 80 and max(due.count(d) for d in set(due)) <= 8


# ------------------------------------------------------------------ stopping halfway
def test_a_step_left_halfway_is_named_and_picked_up(tmp_path):
    db, learner, p = path(tmp_path)
    run = p.start(learner, "s1u1.l1")
    p.exercise(learner, run)
    assert p.status(learner)["open_run"] is None  # opened, and nothing answered
    for _ in range(3):
        ep = db.get(Episode, run.episode_ids[run.pos])
        p.answer(learner, run, **solve(p.pack, ep))
        p.advance(learner, run)
    left = p.status(learner)["open_run"]
    assert left["id"] == run.id and left["pos"] == 3 and left["where"]["unit"] == 1 and left["where"]["name"]
    assert p.start(learner, "s1u1.l1").id == run.id
    other = p.start(learner, "s1u1.l1", fresh=True)
    assert other.id != run.id and other.pos == 0
    assert p.status(learner)["open_run"] is None  # started over, and an older half isn't dug up
    run.started_at = other.started_at = utcnow() - timedelta(days=30)
    db.flush()
    assert p.start(learner, "s1u1.l1").id not in (run.id, other.id)


def test_a_half_step_is_still_offered_after_something_else(tmp_path):
    db, learner, p = path(tmp_path)
    play(db, learner, p, "s1u1.l1")
    half = p.start(learner, p.current(learner))
    p.exercise(learner, half)
    p.answer(learner, half, **solve(p.pack, db.get(Episode, half.episode_ids[0])))
    p.advance(learner, half)
    play(db, learner, p, "s1u1.l1")
    assert p.status(learner)["open_run"]["id"] == half.id


# ------------------------------------------------------------------ not the same words over and over
def test_a_word_that_was_right_today_isnt_reviewed_again_today(tmp_path):
    db, learner, p = path(tmp_path)
    right = set()
    for node in ("s1u1.l1", "s1u1.l2", "s1u1.l3", "s1u2.l1"):
        run, _ = play(db, learner, p, node)
        again = [r["item"] for r in run.results if r["mode"] == "review" and p.pack.items[r["item"]].kind != "pattern"]
        assert not right & set(again), node
        right |= {r["item"] for r in run.results if r["success"]}


def test_a_whole_sentence_counts_for_every_due_word_in_it(tmp_path):
    db, learner, p = path(tmp_path)
    for i in ("mi", "bebe", "kofi", "awa"):
        db.add(LearnerItem(learner_id=learner.id, item_id=i, mastery=.5, hint_history=[0], days_correct=["2026-01-01"], spacing_stage=2, next_due=utcnow() - timedelta(days=1)))
    db.flush()
    due = {li.item_id for li in p.profile.due(learner)}
    use = next(u for u in p.ex.pool.uses("bebe") if any(x.s.id == u.s.id for x in p.ex.pool.uses("kofi")))
    ep = p.ex._new_episode(learner, p.pack.items["bebe"], use.s, "build", {"form": use.form, "at": list(use.at), "order": use.s.pap.split(), "tiles": use.s.pap.split()}, {"mode": "review"})
    out = p.ex.answer(learner, ep, order=use.s.pap.split())
    assert out["success"]
    also = set(ep.scene["also_counted"])
    assert "kofi" in also and "bebe" not in also and also <= due
    assert {li.item_id for li in p.profile.due(learner)} == due - also - {"bebe"}


def test_practice_keeps_to_the_unit_and_its_sentences(tmp_path):
    db, learner, p = path(tmp_path)
    learner.level = 6.0  # from the tutor's test
    play(db, learner, p, "s1u1.l1")
    near = set(p.course.units["s1u1"].items) | set(p.course.units["s1u2"].items)
    assert set(p.coming(learner)) <= near and p.level(learner) < 1
    c = TestClient(create_app(Settings(database_url=f"sqlite:///{tmp_path / 'p.db'}"), llm=NoModel()))
    db.commit()
    for _ in range(12):
        t = c.post(f"/api/learners/{learner.id}/practice").json()["task"]
        assert db.get(Episode, t["id"]).item_id in near
        while not c.post(f"/api/practice/{t['id']}/hint").json()["hint"].get("done"):
            pass


# ------------------------------------------------------------------ every claim on the page, after every step
@pytest.mark.parametrize("seed,share", [(1, 1.0), (2, .8), (3, .6)])
def test_the_page_never_claims_more_than_was_done(tmp_path, seed, share):
    db, learner, p = path(tmp_path, seed)
    rng = random.Random(seed)
    opened, passed, xp = set(), set(), 0
    for _ in range(26):
        cur = p.current(learner)
        node = cur if rng.random() < .85 else rng.choice([n for n in p._done(learner)[0] if not n.endswith(".story")] or [cur])
        if node.endswith(".story"):
            run = p.start(learner, node)
            run.pos = len(run.queue)
            s = p.finish(learner, run)["summary"]
        else:
            run, s = play(db, learner, p, node, right=lambda i: rng.random() < share)
        uid = node.split(".")[0]
        opened.add(uid)
        if run.kind == "check":
            assert bool(s["unit"]["complete"]) == bool(run.passed)
            if run.passed:
                passed.add(uid)
        st = p.status(learner)
        assert s["next"] == st["current"] == st["here"]["node"] and s["next_step"] == st["here"] and st["here"]["name"]
        assert sum(n["state"] == "current" for u in units_of(st) for n in u["nodes"]) == 1
        for u in units_of(st):
            assert u["id"] in opened or (u["steps_done"] == 0 and u["learned"] == 0 and u["state"] in ("locked", "current")), u["id"]
            assert (u["state"] == "done") == (u["id"] in passed), u["id"]
            assert all(n["title"] and not (n["state"] == "locked" and n["items"]) for n in u["nodes"])
        assert st["totals"]["units_done"] == len(passed) and st["totals"]["units_skipped"] == 0
        assert st["stats"]["xp_total"] > xp
        xp = st["stats"]["xp_total"]

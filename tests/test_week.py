"""The look back on seven days: new, stuck, slipped, and another round on what slipped."""

from datetime import date, timedelta

from fastapi.testclient import TestClient
from test_path import NoModel, path, play

from polyglot.api import create_app
from polyglot.config import Settings
from polyglot.db import Episode, LearnerText, StudySession, make_session_factory, utcnow
from polyglot.engine.week import AGAIN, Week


def answered(db, learner, item, ago, right=True, hints=0, mode="review", type="build", **scene):
    """One answer, given some days ago."""
    at = utcnow() - timedelta(days=ago)
    ss = StudySession(learner_id=learner.id, mode="path", started_at=at, ended_at=at + timedelta(minutes=1))
    db.add(ss)
    db.flush()
    ep = Episode(session_id=ss.id, learner_id=learner.id, item_id=item, kind="lesson", finished=True, started_at=at, finished_at=at, max_rung=hints,
                 scene={"type": type, "mode": mode, "pap": "Mi ta bebe awa.", "en": "I'm drinking water.", "tries": 1, **scene},
                 outcome={"success": right, "type": type, "rungs": hints})
    db.add(ep)
    db.flush()
    return ep


def test_stuck_means_right_without_help_after_two_days_away(tmp_path):
    db, learner, p = path(tmp_path)
    for item, days, hints in (("awa", (9, 1), 0), ("kofi", (2, 1), 0), ("pan", (6, 1), 2)):
        answered(db, learner, item, days[0])
        answered(db, learner, item, days[1], hints=hints)
    w = Week(p).report(learner)
    assert [(x["id"], x["away"]) for x in w["stuck"]] == [("awa", 8)]  # kofi was seen the day before, pan needed a hint
    assert (w["total"]["back"], w["total"]["kept"]) == (2, 1)
    assert w["total"]["words"] == 2  # awa was new the week before
    assert w["before"]["words"] == 1 and w["earlier"]


def test_slipped_is_put_right_on_another_try_but_not_by_the_second_go_in_the_same_lesson(tmp_path):
    db, learner, p = path(tmp_path)
    answered(db, learner, "awa", 1, right=False, pap="E awa ta kayente.", en="The water is hot.")
    answered(db, learner, "awa", 1, right=True, mode="retry", pap="Mi ke awa.")
    answered(db, learner, "kofi", 3, right=False)
    answered(db, learner, "kofi", 1)  # right the next time
    for ago, ok in ((4, False), (3, True), (2, False), (1, True)):
        answered(db, learner, "pan", ago, right=ok)  # right last time, but half of the tries went wrong
    w = Week(p).report(learner)
    assert {x["id"]: (x["missed"], x["seen"]) for x in w["slipped"]} == {"pan": (2, 4), "awa": (1, 1)}
    assert next(x for x in w["slipped"] if x["id"] == "awa")["pap"] == "E awa ta kayente."
    assert w["again"] == 2 and not any(x["id"] in ("pan", "awa") for x in w["stuck"])
    assert (w["total"]["right"], w["total"]["tries"]) == (3, 7)  # the second go is not counted


def test_a_week_agrees_with_the_lesson_that_was_played(tmp_path):
    db, learner, p = path(tmp_path)
    first = p.course.order[0]
    run, summary = play(db, learner, p, first, right=lambda i: i != 2)
    w = Week(p).report(learner)
    today = w["days"][-1]
    assert today["day"] == date.today().isoformat() and len(w["days"]) == 7 and w["total"]["days"] == 1
    assert (today["right"], today["tries"]) == (summary["right"], summary["total"]) and today["xp"] == run.xp and today["lessons"] == 1
    assert {x["id"] for x in w["words"]} == set(p.course.nodes[first].items) and today["new"] == len(w["words"])
    unit = p.course.unit_of(first)
    assert w["units"] == [{"id": unit.id, "section": 1, "index": 1, "title": unit.title, "goal": unit.goal, "done": 1,
                           "steps": sum(1 for n in unit.nodes if n.kind != "story")}]
    assert w["before"] is None and not w["earlier"] and w["so_far"]["lessons"][0] == 1 and w["so_far"]["at"]["title"] == unit.title


def test_the_longest_sentences_made_without_help(tmp_path):
    db, learner, p = path(tmp_path)
    for pap, kw in (("Mi ta na kas.", {}), ("Mi ta bai kas awor.", {}), ("Bon dia, mi ta bai trabou awor.", {"hints": 1}), ("E kachó ta drumi riba e kama.", {"tries": 2}),
                    ("Un kòfi, por fabor, i un pida pan tambe.", {"type": "fill"}), ("Awa.", {}), ("Mi mama ta na kas.", {})):
        answered(db, learner, "awa", 1, **{"pap": pap, **kw})
    assert [m["pap"] for m in Week(p).report(learner)["made"]] == ["Mi ta bai kas awor.", "Mi mama ta na kas.", "Mi ta na kas."]


def test_grammar_lessons_give_new_patterns_and_sentences_of_your_own(tmp_path):
    db, learner, p = path(tmp_path)
    node = next(n for n in p.course.order if p.course.nodes[n].kind == "grammar")
    play(db, learner, p, node)
    w = Week(p).report(learner)
    pattern = p.course.nodes[node].items[0]
    assert [x["id"] for x in w["patterns"]] == [pattern] and w["patterns"][0]["title"] == p.ex.grammar[pattern]["title"] and w["patterns"][0]["rule"]
    assert w["total"]["patterns"] == 1 and w["total"]["words"] == 0
    assert len(w["yours"]) == 1 and w["yours"][0]["about"] == p.ex.grammar[pattern]["title"]


def test_time_left_open_is_not_time_studied(tmp_path):
    db, learner, p = path(tmp_path)
    ep = answered(db, learner, "awa", 0)
    ss = db.get(StudySession, ep.session_id)
    ss.started_at, ss.ended_at = utcnow() - timedelta(hours=9), utcnow()
    assert Week(p).report(learner)["total"]["minutes"] == 2


def test_an_earlier_week_shows_only_that_week(tmp_path):
    db, learner, p = path(tmp_path)
    answered(db, learner, "awa", 8, right=False)
    answered(db, learner, "kofi", 1)
    db.add(LearnerText(learner_id=learner.id, text="Mi ta na kas.", sentences=1, words=4, xp=5, day=(date.today() - timedelta(days=8)).isoformat()))
    db.flush()
    w = Week(p).report(learner, back=1)
    assert [x["id"] for x in w["words"]] == ["awa"] and [x["id"] for x in w["slipped"]] == ["awa"] and w["again"] == 0
    assert w["total"]["written"] == 1 and w["total"]["xp"] == 5 and w["so_far"] is None and w["before"] is None and not w["earlier"]
    assert w["to"] == (date.today() - timedelta(days=7)).isoformat()


def test_going_over_what_slipped(tmp_path):
    cfg = Settings(database_url=f"sqlite:///{tmp_path / 'w.db'}")
    c = TestClient(create_app(cfg, llm=NoModel()))
    lid = c.post("/api/learners", json={"name": "W"}).json()["id"]
    empty = c.get(f"/api/learners/{lid}/week").json()
    assert empty["total"]["days"] == 0 and empty["slipped"] == [] and empty["again"] == 0 and empty["so_far"]["lessons"][0] == 0
    with make_session_factory(cfg.database_url)() as s:
        class L:  # the helper only needs an id
            id = lid
        for item in ("awa", "kofi", "pan"):
            answered(s, L, item, 1, right=False)
        s.commit()
    w = c.get(f"/api/learners/{lid}/week").json()
    assert w["again"] == 3
    r = c.post(f"/api/learners/{lid}/lessons", json={"node": "again"}).json()
    assert r["run"]["total"] == 6 and "slipped" in r["run"]["title"] and r["run"]["kind"] == "review"
    assert c.get(f"/api/learners/{lid}/week?back=-3").json()["back"] == 0 and c.get(f"/api/learners/{lid}/week?back=9999").status_code == 200
    with make_session_factory(cfg.database_url)() as s:  # a lot slipped: one round takes the worst, once each
        class L:
            id = lid
        for item in ("dushi", "kas", "bon", "mama", "tata", "ruman", "amigu", "kome", "bebe", "bai", "laman"):
            answered(s, L, item, 0, right=False)
        s.commit()
    assert c.post(f"/api/learners/{lid}/lessons", json={"node": "again"}).json()["run"]["total"] == AGAIN


def test_nothing_slipped_still_gives_a_round(tmp_path):
    db, learner, p = path(tmp_path)
    play(db, learner, p, p.course.order[0])
    assert Week(p).again(learner) == []
    run = p.start(learner, "again", Week(p).again(learner))
    assert run.queue and "exercise" in p.exercise(learner, run)

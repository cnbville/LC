"""The library on the Read page: real texts, how much of one a learner can read, and what counts as read."""

import pytest
from fastapi.testclient import TestClient
from test_path import path, play

from polyglot.api import create_app
from polyglot.config import Settings
from polyglot.dictionary import load_dictionary
from polyglot.engine.readings import AGAIN_XP, READ_XP, SURE, Library, load_readings, parse_readings
from polyglot.engine.week import Week

PACK = "papiamentu_cw"


def library(tmp_path):
    db, learner, p = path(tmp_path)
    return db, learner, p, Library(p, PACK)


def test_every_text_is_whole():
    texts = load_readings(PACK)
    assert len(texts) >= 20 and len({r.id for r in texts}) == len(texts)
    for r in texts:
        assert len(r.sentences) >= 5 and len(r.questions) >= 2, r.id
        assert all(pap and en for pap, en in r.sentences) and r.article, r.id
        for q in r.questions:
            assert len({q.right, *q.wrong}) == 1 + len(q.wrong) >= 3, (r.id, q.ask)


def test_every_word_in_a_text_can_be_looked_up(tmp_path):
    """Each word is spelled the official way and has a translation. Only names have none."""
    _, _, _, lib = library(tmp_path)
    d = load_dictionary(PACK)
    for r in lib.readings:
        names = lib.names(r)
        for pap, _ in r.sentences:
            for t in d.read(pap):
                if "key" in t and t["t"].lower().replace("’", "'") not in names:
                    assert t["matched"] in SURE and t["brief"] or t["t"] == "papiamento", (r.id, t)  # the text on spelling names both


def test_a_broken_text_says_where():
    for bad, says in (("Bon dia. | Hello.", "before the first text"), ("# a | A | A | A | X\nBon dia.", "Papiamentu | English"),
                      ("# a | A | A | A | X\nBon dia. | Hello.\n? 2 | Who? = a / b / c", "a question is")):
        with pytest.raises(ValueError, match=says.replace("|", r"\|")):
            parse_readings(bad)


def test_how_much_they_can_read_grows_with_the_course(tmp_path):
    db, learner, p, lib = library(tmp_path)
    before = lib.shelf(learner)
    assert {t["share"] for t in before["texts"]} == {0} and lib.suggestion(learner) is None
    assert before["texts"][0]["id"] != before["texts"][-1]["id"] and lib.ease(lib.reading(before["texts"][0]["id"])) > lib.ease(lib.reading(before["texts"][-1]["id"]))
    play(db, learner, p, "s1u1.l1")
    db.flush()
    after = lib.shelf(learner)["texts"]
    assert after[0]["share"] > 0 and [t["share"] for t in after] == sorted((t["share"] for t in after), reverse=True)
    r = lib.reading("mars")
    assert lib.share(r, {w for i in p.course.item_unit for w in p._item_words(i)}) > 0.6


def test_a_text_of_their_own_is_marked_the_same_way(tmp_path):
    """A song pasted in: each line starts with a capital, and those words are words, not names."""
    db, learner, p, lib = library(tmp_path)
    for item in ("un_dos_tres", "mi"):
        p.profile.get(learner, item)
    db.flush()
    t = {x["t"]: x for x in lib.own(learner, "DUSHI KÒRSOU\nDos stul, mi dushi\nMi mama Djuna ta kanta") if x["t"].strip(" ,\n")}
    assert t["Dos"]["known"] and t["Mi"]["known"] and not t["DUSHI"]["known"] and not t["kanta"]["known"]
    assert t["Djuna"]["name"] and "name" not in t["Dos"]


def test_a_wrong_pick_shows_the_place_and_not_the_answer(tmp_path):
    c = TestClient(create_app(Settings(database_url=f"sqlite:///{tmp_path}/r.db", llm_provider="scripted")))
    lid = c.post("/api/learners", json={"name": "Reader"}).json()["id"]
    base = f"/api/learners/{lid}/readings"
    d = c.get(f"{base}/mars").json()
    r = next(x for x in load_readings(PACK) if x.id == "mars")
    assert [set(q) for q in d["questions"]] == [{"ask", "options"}] * len(r.questions)  # nothing that gives it away
    q = r.questions[0]
    assert c.post(f"{base}/mars/check", json={"n": 0, "option": q.wrong[0]}).json() == {"right": False, "at": q.at}
    assert c.post(f"{base}/mars/check", json={"n": 0, "option": q.right}).json()["right"]
    assert c.post(f"{base}/mars/check", json={"n": 40, "option": "x"}).status_code == 404
    assert c.post(f"{base}/mars/finish", json={"picks": []}).status_code == 422
    assert c.get(f"{base}/nothing").status_code == 404
    assert d["source"]["licence"] == "CC BY-SA 4.0" and "".join(t["t"] for t in d["paragraphs"][0][0]["tokens"]) == r.sentences[0][0]
    out = c.post(f"{base}/mars/finish", json={"picks": [q.right for q in r.questions], "seconds": 90}).json()
    assert out["right"] == out["of"] == len(r.questions) and out["next"]["id"] != "mars"
    week = c.get(f"/api/learners/{lid}/week").json()
    assert [x["id"] for x in week["reads"]] == ["mars"] and week["total"]["reads"] == 1 and week["total"]["lessons"] == 0 and week["total"]["minutes"] == 2
    assert c.get(f"/api/learners/{lid}/path").json()["open_run"] is None


def test_a_text_counts_for_the_day_and_in_full_only_once(tmp_path):
    db, learner, p, lib = library(tmp_path)
    r = lib.reading("yuana")
    at = p.status(learner)["current"]
    first = lib.finish(learner, r, [q.wrong[0] if i == 0 else q.right for i, q in enumerate(r.questions)])
    assert first["xp"] == READ_XP + len(r.questions) - 1 and not first["again"]
    second = lib.finish(learner, r, [q.right for q in r.questions])
    assert second["xp"] == AGAIN_XP and second["again"]
    stats = p.stats(learner)
    assert stats["xp_today"] == first["xp"] + second["xp"] and stats["streak"] == 1 and stats["lessons"] == 0
    assert p.status(learner)["current"] == at  # the course itself hasn't moved
    done = next(t for t in lib.shelf(learner)["texts"] if t["id"] == "yuana")["done"]
    assert (done["right"], done["of"]) == (len(r.questions) - 1, len(r.questions))  # the first go is what counts
    assert Week(p, lib.readings).report(learner)["total"]["reads"] == 2


def test_a_scene_can_be_read_back_with_your_own_lines_in_it(tmp_path):
    db, learner, p, lib = library(tmp_path)
    assert lib.chapters(learner) == [] and lib.chapter(learner, "s1u1") is None
    run = p.start(learner, "s1u1.story")
    scene = p.play.story.scene("s1u1")
    n = next(i for i, s in enumerate(scene.steps) if s.kind in ("reply", "build", "own"))
    run.results = [{"step": n, "success": True, "said": {"tokens": [{"t": "Mi"}, {"t": " "}, {"t": "nòmber"}, {"t": " "}, {"t": "ta"}, {"t": " "}, {"t": "Zara"}], "en": "My name is Zara."}}]
    run.finished_at, run.day = run.started_at, "2026-01-01"
    db.flush()
    assert [c["unit"] for c in lib.chapters(learner)] == ["s1u1"]
    c = lib.chapter(learner, "s1u1")
    mine = next(x for x in c["lines"] if x.get("who") == "You")
    assert mine["en"] == "My name is Zara." and mine["tokens"][-1] == {"t": "Zara", "name": True} and mine["tokens"][0]["key"] == "mi"
    assert c["next"] is None

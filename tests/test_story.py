"""The story: one scene per unit, spelled right, within reach of the learner, and playable from start to finish."""

import random

import pytest
from fastapi.testclient import TestClient

from polyglot.api import create_app
from polyglot.config import Settings
from polyglot.db import Learner, make_session_factory
from polyglot.dictionary import Sentence, load_dictionary, words_of
from polyglot.engine.course import load_course
from polyglot.engine.lesson import Path
from polyglot.engine.patterns import _orig_words, load_patterns
from polyglot.engine.scene_play import ScenePlay
from polyglot.engine.story import ACTS, StoryError, load_story, parse_story
from polyglot.langpack import load_pack

PACK = "papiamentu_cw"


def path(tmp_path):
    db = make_session_factory(f"sqlite:///{tmp_path / 's.db'}")()
    learner = Learner(name="t")
    db.add(learner)
    db.flush()
    return db, learner, Path(db, load_pack(PACK), load_dictionary(PACK), load_course(PACK), Settings(), random.Random(3))


def met_by(p, unit):
    """The words a learner has met when the unit's scene comes up."""
    out = set(p.ex.pool.names)
    for nid in p.course.order:
        if nid == f"{unit}.story":
            return out
        for i in p.course.nodes[nid].items:
            out |= p._item_words(i)
    raise AssertionError(unit)


def fits(step, ex):
    """The answer that goes with a step."""
    if step.options:
        return {"option": next(o.text for o in step.options if o.right)}
    return {"order": ex._plain_words(step.pap)} if step.kind == "build" else {"answer": step.pap}


def test_every_unit_has_one_scene_in_order():
    story, c = load_story(PACK), load_course(PACK)
    assert [s.unit for s in story.scenes] == [u.id for u in c.units_in_order()]
    for u in c.units_in_order():
        kinds = [n.kind for n in u.nodes]
        assert kinds.count("story") == 1 and kinds.index("story") == len(kinds) - 2  # after the lessons, before the check
    assert story.title and all(w in story.cast for s in story.scenes for w in s.speakers)
    for s in story.scenes:
        acts = [x for x in s.steps if x.kind in ACTS]
        assert 5 <= len(acts) <= 10, s.unit
        assert any(x.kind in ("build", "own") for x in acts), s.unit  # the learner always says something of their own


def test_scenes_are_spelled_right_and_stay_within_reach(tmp_path):
    db, learner, p = path(tmp_path)
    pack, story = p.pack, p.play.story
    bad, heavy = [], []
    for s in story.scenes:
        own = {w for k in s.glosses for w in words_of(k)}
        for text in s.papiamentu():
            origs, breaks, _ = _orig_words(text)
            for i, w in enumerate(origs):
                lw = w.lower()
                name = w[:1].isupper() and (lw in p.play.names or (i > 0 and i not in breaks))
                if not (name or "'" in lw or pack._accepted(lw) or lw in own):
                    bad.append((s.unit, w))
        fresh = p.play.fresh_words(s, met_by(p, s.unit))
        assert all(f["gloss"] for f in fresh), s.unit
        if len(fresh) > 10:
            heavy.append((s.unit, [f["form"] for f in fresh]))
    assert not [b for b in bad if not b[1].startswith("Bondiahospital") and b[1] != "n"], bad  # a jumbled line, and mi n' sa
    assert not heavy, heavy


def test_questions_can_be_answered_from_the_scene(tmp_path):
    db, learner, p = path(tmp_path)
    play = p.play
    for s in play.story.scenes:
        met = met_by(p, s.unit)
        screen = play.screen(s, met, 1)
        last: list[str] = []
        for i, x in enumerate(s.steps):
            if x.kind in ("line", "tell"):
                last.append(x.pap)
            elif x.kind == "guess":
                seen = [w for t in last[-2:] for w in words_of(t)]
                assert all(w in seen for w in words_of(x.words[0].replace("...", " "))), (s.unit, x.words)
                held = [t for st in screen["steps"][:i] for t in st.get("tokens", []) if t.get("hold") == i]
                assert held, (s.unit, x.words)  # its meaning isn't given away by a tap
            elif x.kind == "build":
                assert x.en, (s.unit, x.prompt)  # the read-through shows what the line means
                tiles = [t.lower() for t in screen["steps"][i]["tiles"]]
                assert all(w.lower() in tiles for w in p.ex._plain_words(x.pap))
            if x.kind in ACTS:
                assert play.check(s, i, 0, met, **fits(x, p.ex))["done"], (s.unit, i, x.pap)
                assert not play.check(s, i, 0, met, option="qqq", order=["qqq"], answer="qqq zzz")["done"]
                assert play.check(s, i, 1, met, give_up=True)["said"]
            if x.options:
                assert len({o.text.lower() for o in x.options}) == len(x.options), (s.unit, x.prompt)


def test_own_lines_are_checked_for_spelling_and_the_word_asked_for(tmp_path):
    db, learner, p = path(tmp_path)
    s = p.play.story.scene("s1u2")
    at = next(i for i, x in enumerate(s.steps) if x.kind == "own")  # "tell Djuna your name", with nòmber
    met = met_by(p, "s1u2")
    say = lambda t: p.play.check(s, at, 0, met, answer=t)
    assert not say("Mi ta Robin")["done"]  # fine Papiamentu, but not with the word asked for
    assert "xyzzy" in say("Mi nòmber ta xyzzy")["text"]
    ok = say("Mi nomber ta Robin.")
    assert ok["done"] and "nòmber" in ok["text"] and any(t["t"] == "nòmber" for t in ok["said"]["tokens"])


def test_a_scene_is_played_and_can_be_picked_up_again(tmp_path):
    c = TestClient(create_app(Settings(database_url=f"sqlite:///{tmp_path / 'a.db'}", llm_provider="scripted")))
    lid = c.post("/api/learners", json={"name": "t"}).json()["id"]
    r = c.post(f"/api/learners/{lid}/lessons", json={"node": "s1u1.story"}).json()
    run, scene = r["run"]["id"], load_story(PACK).scene("s1u1")
    ex = Path(None, load_pack(PACK), load_dictionary(PACK), load_course(PACK), Settings()).ex
    acts = ScenePlay.acts(scene)
    assert r["run"]["total"] == len(acts)
    assert "right" not in str(r["scene"]["steps"][acts[0]])
    wrong = next(o.text for o in scene.steps[acts[0]].options if not o.right)
    first = c.post(f"/api/lessons/{run}/answer", json={"option": wrong}).json()
    assert not first["done"] and first["text"]
    for i in acts[:2]:
        assert c.post(f"/api/lessons/{run}/answer", json=fits(scene.steps[i], ex)).json()["done"]
    again = c.get(f"/api/lessons/{run}").json()  # closed and opened again: the first two answers are still there
    assert [x["step"] for x in again["scene"]["results"]] == acts[:2] and again["scene"]["steps"] == r["scene"]["steps"]
    assert c.get(f"/api/learners/{lid}/path").json()["open_run"]["id"] == run
    for i in acts[2:]:
        assert c.post(f"/api/lessons/{run}/answer", json=fits(scene.steps[i], ex)).json()["done"]
    s = c.post(f"/api/lessons/{run}/next").json()["summary"]
    assert s["right"] == len(acts) - 1 and s["total"] == len(acts) and s["xp"] > 0
    assert any(x["who"] == "You" for x in s["transcript"]) and s["title"] == scene.title
    d = c.get(f"/api/learners/{lid}/path").json()
    assert d["story"]["read"] == 1 and d["story"]["next"]["node"] == "s1u2.story" and not d["story"]["next"]["open"]


def test_every_scene_can_be_said_from_memory(tmp_path):
    db, learner, p = path(tmp_path)
    for sc in p.play.story.scenes:
        met = met_by(p, sc.unit)
        steps = p.play.from_memory(sc, met)
        shown = p.play.screen(sc, met, 1, frozenset(steps))["steps"]
        assert {i for i, s in enumerate(sc.steps) if s.kind in ("reply", "build", "own")} <= set(steps)
        assert not any(x["kind"] in ("ask", "guess") for x in shown)
        for i in steps:
            if shown[i]["kind"] != "say":
                continue
            s = sc.steps[i]
            line = next(o.text for o in s.options if o.right) if s.options else s.pap
            assert shown[i]["en"] and line not in str(shown[i]), (sc.unit, i)  # the English is there, the answer isn't
            got = p.play.check(sc, i, 0, met, answer=line.lower().rstrip(".!?"), memory=True)
            assert got["done"] and got["ok"], (sc.unit, line)
            for o in s.options:
                assert o.right or not p.play.check(sc, i, 0, met, answer=o.text, memory=True)["done"], (sc.unit, o.text)


def test_saying_the_lines_of_a_scene(tmp_path):
    c = TestClient(create_app(Settings(database_url=f"sqlite:///{tmp_path / 'a.db'}", llm_provider="scripted")))
    lid = c.post("/api/learners", json={"name": "t"}).json()["id"]
    start = lambda node: c.post(f"/api/learners/{lid}/lessons", json={"node": node})
    assert start("say:s1u1.story").status_code == 404  # not read yet
    run = start("s1u1.story").json()["run"]["id"]
    while c.post(f"/api/lessons/{run}/hint").json().get("already") is None:
        pass
    assert not c.post(f"/api/lessons/{run}/next").json()["summary"]["memory"]
    assert c.get(f"/api/learners/{lid}/path").json()["story"]["say"] is None  # read today: another day is soon enough
    r = start("say:s1u1.story").json()
    run, steps = r["run"]["id"], r["scene"]["steps"]
    say = lambda t: c.post(f"/api/lessons/{run}/answer", json={"answer": t}).json()
    first = next(s for s in steps if s["kind"] == "say")
    assert first["en"] == "Good morning!" and r["scene"]["memory"]
    assert say("Bon dia!")["ok"]
    miss = say("Kon bo ta?")  # Tante Mira asks "Kon ta bai?"
    assert not miss["done"] and miss["can_claim"] and any(t.get("slip") for t in miss["tokens"])
    mine = c.post(f"/api/lessons/{run}/claim").json()
    assert mine["done"] and not mine["ok"] and "".join(t["t"] for t in mine["said"]["tokens"]) == "Kon bo ta?" and mine["example"]
    miss = say("Mi ta xyzzy")
    assert not miss["done"] and not miss["can_claim"] and "xyzzy" in miss["text"]
    again = c.get(f"/api/lessons/{run}").json()["scene"]  # closed and opened again
    assert again["memory"] and again["steps"] == steps and len(again["results"]) == 2
    while c.post(f"/api/lessons/{run}/hint").json().get("already") is None:
        pass
    s = c.post(f"/api/lessons/{run}/next").json()["summary"]
    assert s["memory"] and s["right"] == 1 and c.get(f"/api/learners/{lid}/path").json()["story"]["said"] == 1


def test_skipping_the_story_never_holds_the_path_up(tmp_path):
    db, learner, p = path(tmp_path)
    u = p.course.units["s1u1"]
    for nd in u.nodes:
        if nd.kind == "story":
            continue
        run = p.start(learner, nd.id)
        run.results = [{"item": nd.items[0], "type": "pick", "mode": "use", "success": True, "rungs": 0}]
        p.finish(learner, run)
        if nd.id.endswith("l3"):
            assert p.current(learner) == "s1u1.story"  # offered when its turn comes
    assert p.current(learner) == p.course.units["s1u2"].nodes[0].id
    st = p.status(learner)
    unit = st["sections"][0]["units"][0]
    assert unit["state"] == "done" and {n["kind"]: n["state"] for n in unit["nodes"]}["story"] == "open"
    assert st["story"]["next"]["open"]


def test_story_file_mistakes_are_caught():
    ok = "# s1u1 | A | B\nMira: Bon dia! | Hi!\n> Bon dia! | Hi!\nx Ayó! | Bye! | Not yet.\n"
    assert len(parse_story(ok).scenes) == 1
    for bad in ("Mira: Bon dia! | Hi!", "# s1u1 | A", "# s1u1 | A | B\nBon dia", "# s1u1 | A | B\n> Bon dia! | Hi!",
                "# s1u1 | A | B\n? What? = only one", "# s1u1 | A | B\nx Ayó! | Bye!"):
        with pytest.raises(StoryError):
            parse_story(bad)


def test_a_scene_uses_the_grammar_of_its_unit():
    """What a grammar step teaches comes back in the scene at the end of the unit: said to the learner, or by them."""
    d, course, story = load_dictionary(PACK), load_course(PACK), load_story(PACK)
    bank = load_patterns(d, PACK)
    missing = []
    for u in course.units_in_order():
        said = []
        for s in story.scene(u.id).steps:
            said += [o.text for o in s.options if o.right] if s.kind == "reply" else [s.pap] if s.pap else []
        lines = [Sentence(id=f"{u.id}:{i}", pap=t, en="", source="story", words=words_of(t), authored=True) for i, t in enumerate(said)]
        for node in u.nodes:
            if node.kind == "grammar" and not any(bank.find(node.items[0], s) for s in lines):
                missing.append(f"{u.id}: {node.items[0]}")
    assert not missing, missing

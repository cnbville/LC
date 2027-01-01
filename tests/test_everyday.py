"""Everyday Papiamentu: the short forms people say and text. They count as right, and the app says what they're short for."""

import random

import pytest
from fastapi.testclient import TestClient

from polyglot.api import create_app
from polyglot.config import Settings
from polyglot.db import Learner, make_session_factory
from polyglot.dictionary import load_dictionary, words_of
from polyglot.engine.course import load_course
from polyglot.engine.desk import Desk
from polyglot.engine.lesson import Path
from polyglot.engine.story import load_story
from polyglot.engine.typed import closest
from polyglot.everyday import read_everyday, ways
from polyglot.langpack import PACKS_DIR, load_pack, read_yaml

PACK = "papiamentu_cw"


@pytest.fixture(scope="module")
def d():
    return load_dictionary(PACK)


@pytest.fixture(scope="module")
def course():
    db = make_session_factory("sqlite://")()
    lr = Learner(name="Everyday")
    db.add(lr)
    db.flush()
    return Path(db, load_pack(PACK), load_dictionary(PACK), load_course(PACK), Settings(), random.Random(3)), lr


@pytest.mark.parametrize("short,whole", [
    ("m'a bai", "mi a bai"), ("b'a kome kaba", "bo a kome kaba"), ("mi'n sa", "mi no sa"), ("e'n ke", "e no ke"),
    ("m'a mira e t'otro kas", "mi a mira e ta otro kas"), ("esaki ta p'abo", "esaki ta pa abo"), ("fo'i trabou", "for di trabou"),
    ("awo mi ta bai", "awor mi ta bai"), ("ki bo ta hasi", "kiko bo ta hasi"), ("mane ayera", "manera ayera"), ("mi ta gusta bo", "mi gusta bo"),
])
def test_a_short_form_is_written_out(d, short, whole):
    full, back = d.everyday.full(words_of(short))
    assert full == words_of(whole) and len(back) == len(full) and back == sorted(back)


@pytest.mark.parametrize("fine", ["ki ora bo ta bini", "trint'i dos", "bis'é mañan", "pa bo", "e ta bon", "e n'é", "el a bai", "p'é"])
def test_what_isnt_a_short_form_stays(d, fine):
    assert d.everyday.text(fine)[0] == fine


def test_mi_n_sa_has_its_apostrophe_apart(d):
    assert d.everyday.text("Mi n' sa.")[0] == "Mi no sa."
    assert d.everyday.text("M'a bai!")[0] == "Mi a bai!"


def test_every_form_of_the_list_is_explained(d):
    every = d.everyday
    for w, (whole, en) in every.short.items():
        assert en and whole and all(d.lookup(x) for x in whole), w
        assert d.lookup(w), (w, "has no entry and no explanation")
    got = d.lookup("m'a")
    assert "mi a" in str(got)
    assert set(every.only_before) <= set(every.short) and every.loose_ta and every.in_print


def test_a_typed_line_may_be_short(course):
    p, _ = course
    for model, typed, says in (("Mi a bai playa.", "M'a bai playa", "m'a"), ("Mi no sa.", "mi'n sa", "mi'n"), ("Awor mi ta bai.", "awo mi ta bai", "awo"),
                               ("M'a kome kaba.", "Mi a kome kaba", "m'a")):
        every = p.ex.d.everyday
        h = closest(words_of(typed), [words_of(model)], lambda t, i, g, j: "" if t[i] == g[j] else None, every.full)
        assert h.right and says in every.note(words_of(typed), words_of(model)), (model, typed)


def test_a_gap_may_be_filled_the_short_way(course):
    p, lr = course
    known = set(p.ex.pool.names).union(*(p._item_words(i) for n in p.course.order[:150] for i in p.course.nodes[n].items))
    it = next(i for i in p.pack.items.values() if i.form == "awor")
    ep = p.ex._make_kind(lr, it, "gap", known, set(), {"shown": p.ex._shown(lr, it.id), "met": known, "mode": "review"})
    out = p.ex.answer(lr, ep, answer="awo")
    assert out["success"] and "“awo” for “awor”" in out["note"]


def test_a_line_of_ones_own_may_be_short(course):
    p, _ = course
    assert p.ex.check_own("a_past", "M'a bai playa ayera.")["ok"]
    assert p.ex.check_own("no_negation", "Mi'n ke bebe awa.")["ok"]


def test_the_write_page_tells_short_forms_from_mistakes(course):
    p, lr = course
    text = "M'a bai playa ayera. Mi n' sa unda e ta awo. P'esei mi'n a yam'é. Mi ta mi"
    r = Desk(p, PACK).read(lr, text, done=False)
    assert not r["notes"]
    assert [(x["said"], x["full"], [text[a:z] for a, z in x["at"]]) for x in r["short"]] == [
        ("m'a", "mi a", ["M'a"]), ("n'", "no", ["n'"]), ("awo", "awor", ["awo"]), ("mi'n", "mi no", ["mi'n"])]  # p'esei is in the newspaper as well
    used = {x["id"] for x in r["used"]}
    assert {"a_past", "no_negation", "ma_ba"} <= used and "nan_people" not in used
    assert Desk(p, PACK).read(lr, "Mi a bai playa.", done=True)["short"] == []


def test_ma_the_word_for_but_is_no_short_form(course):
    p, lr = course
    r = Desk(p, PACK).read(lr, "Mi ke bai, ma mi no por.", done=True)
    assert not r["short"] and "ma_ba" not in {x["id"] for x in r["used"]}


def test_how_people_really_say_it(tmp_path):
    rows, usage = ways(PACK), read_yaml(PACKS_DIR / PACK / "everyday_usage.yaml")["points"]
    items = load_pack(PACK).items
    units = load_course(PACK).units
    every = read_everyday(PACK)
    assert len(rows) >= 8 and len({w["id"] for w in rows}) == len(rows)
    for w in rows:
        assert w["title"] and w["text"] and w["pairs"] and all(x["full"] and x["en"] for x in w["pairs"]), w["id"]  # some are never shortened
        assert all(0 <= s["pct"] <= 100 and s["short"] <= s["all"] and s["all"] >= 20 for s in w["share"].values()), w["id"]
        assert not w["learn"] or w["learn"] in items or w["learn"] in units, w["id"]
    assert all(p in usage for w in every.ways for p in w["counts"])
    c = TestClient(create_app(Settings(database_url=f"sqlite:///{tmp_path / 'e.db'}", llm_provider="scripted")))
    lid = c.post("/api/learners", json={"name": "t"}).json()["id"]
    got = c.get(f"/api/learners/{lid}/grammar").json()["everyday"]
    assert len(got) == len(rows) and any(w.get("pattern") for w in got)


def test_chats_are_numbered_apart_from_the_story():
    story, course = load_story(PACK), load_course(PACK)
    order = [u.id for u in course.units_in_order()]
    assert [s.unit for s in story.scenes] == order  # one for every unit, in the order of the course
    chats = [s for s in story.scenes if s.chat]
    assert len(chats) >= 20 and not chats[0].unit == order[0]
    assert [story.label(s.unit) for s in chats] == [f"Chat {n}" for n in range(1, len(chats) + 1)]
    told = [s for s in story.scenes if not s.chat]
    assert [story.label(s.unit) for s in told] == [f"Scene {n}" for n in range(1, len(told) + 1)]
    assert all(course.nodes[f"{s.unit}.story"].title.startswith("Chat: " if s.chat else "Story: ") for s in story.scenes)


def test_the_people_in_the_chats_write_the_way_people_do(d):
    """Once the course has explained m'a and mi'n, most chats have short forms in them; before that, none has."""
    chats = [s for s in load_story(PACK).scenes if s.chat]
    short = [bool(s.unit and any(d.everyday.used(words_of(x.pap)) for x in s.steps if x.pap)) for s in chats]
    start = [s.unit for s in chats].index(next(u.id for u in load_course(PACK).units_in_order() if "ma_ba" in u.items))
    assert not any(short[:start]) and sum(short[start:]) >= 0.6 * len(short[start:])

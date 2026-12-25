"""The Write page: the questions, reading a text over, saving it, and the learner's own sentences turned around."""

import random
import re
from datetime import date

import pytest
from fastapi.testclient import TestClient

from polyglot.api import create_app
from polyglot.config import Settings
from polyglot.db import LearnerItem, LearnerText, make_session_factory
from polyglot.dictionary import load_dictionary
from polyglot.engine.course import load_course
from polyglot.engine.desk import NUDGE, PromptError, load_prompts, own_sentence, parse_prompts, pieces
from polyglot.engine.grammar import load_grammar
from polyglot.engine.lint import Lint
from polyglot.engine.proof import Proof
from polyglot.engine.story import load_story
from polyglot.langpack import PACKS_DIR, load_pack

PACK = "papiamentu_cw"


@pytest.fixture(scope="module")
def d():
    return load_dictionary(PACK)


@pytest.fixture()
def app(tmp_path):
    cfg = Settings(database_url=f"sqlite:///{tmp_path / 'd.db'}", llm_provider="scripted")
    c = TestClient(create_app(cfg))
    c.lid = c.post("/api/learners", json={"name": "Desk"}).json()["id"]
    c.db = make_session_factory(cfg.database_url)
    return c


def met(c, *items, mastery=0.6):
    with c.db() as s:
        s.add_all(LearnerItem(learner_id=c.lid, item_id=i, mastery=mastery, contexts=[], days_correct=[]) for i in items)
        s.commit()


def save(c, text, **kw):
    r = c.post(f"/api/learners/{c.lid}/texts", json={"text": text, "prompt": "who", **kw})
    assert r.status_code == 200, r.text
    return r.json()


# ------------------------------------------------------------------ the questions
def test_questions_fit_the_course(d):
    ps, course, grammar, pack = load_prompts(PACK), load_course(PACK), load_grammar(PACK), load_pack(PACK)
    assert len(ps) >= 45 and len({p.id for p in ps}) == len(ps)
    order = [u.id for u in course.units_in_order()]
    assert [order.index(p.unit) for p in ps] == sorted(order.index(p.unit) for p in ps)  # in the order of the course
    unit_of = {i: u.id for u in course.units.values() for i in u.items}
    for p in ps:
        assert len(p.starts) == 3 and all(a and b for a, b in p.starts) and any("…" in a for a, _ in p.starts), p.id
        assert p.goals and all(g in grammar for g in p.goals), p.id
        assert all(order.index(unit_of[g]) <= order.index(p.unit) for g in p.goals), (p.id, "asks for a pattern that comes later")
        assert len(p.lines) >= 4 and p.who and p.about, p.id
    names = load_story(PACK).names | {w.lower() for p in ps for w in p.who.split()}
    proof = Proof(pack, d)
    for p in ps:
        for pap, en in [*p.lines, (p.ask, p.en)]:
            rep = proof.read(pap, names)
            assert not rep.slips and en, (p.id, pap, [s.said for s in rep.slips])


def test_a_broken_question_says_where():
    with pytest.raises(PromptError):
        parse_prompts("# who | s1u2 | Ken bo ta?\nMi ta Djuna. | I'm Djuna.\n", "t")


# ------------------------------------------------------------------ reading over
def test_sentences_know_where_they_stand():
    text = "Mi ta bon.  \nBo ta bon?\n\nE kas  ta grandi"
    ps = pieces(text)
    assert [p.text for p in ps] == ["Mi ta bon.", "Bo ta bon?", "E kas ta grandi"]
    last = ps[2]
    assert text[last.at[0]:last.at[-1] + 1] == "E kas  ta grandi"


def test_reading_over_marks_the_spot_and_nudges_first(app):
    text = "Mi ta tin un kachó. Ayera e a kome. Mi ta papia papiamentu hopi bon"
    r = app.post(f"/api/learners/{app.lid}/texts/read", json={"text": text, "prompt": "who"}).json()
    by = {n["said"].lower(): n for n in r["notes"]}
    slip = by["ta tin"]
    assert slip["kind"] == "slip" and slip["better"] == "tin" and [text[a:z] for a, z in slip["at"]] == ["ta tin"]
    assert "tin" not in slip["text"].split() and slip["why"]  # the first remark doesn't give it away
    assert slip["pattern"] in load_grammar(PACK)
    assert by["e"]["better"].lower() == "el"
    assert r["sentences"] == 3 and r["words"] == 15


def test_the_word_being_typed_is_left_alone(app):
    url = f"/api/learners/{app.lid}/texts/read"
    half = {"text": "Mi ta bai lamn", "prompt": ""}
    assert not app.post(url, json=half).json()["notes"]
    assert [n["said"] for n in app.post(url, json={**half, "done": True}).json()["notes"]] == ["lamn"]


def test_a_name_stays_a_name(app):
    url = f"/api/learners/{app.lid}/texts/read"
    body = {"text": "Mi ta papia ku xandrik awe.", "prompt": "", "done": True}
    assert any(n["said"] == "xandrik" for n in app.post(url, json=body).json()["notes"])
    app.post(f"/api/learners/{app.lid}/own-words", json={"word": "xandrik"})
    assert not app.post(url, json=body).json()["notes"]


def test_every_grammar_check_has_a_hint_that_opens_a_real_pattern(d):
    src = (PACKS_DIR.parent / "engine" / "lint.py").read_text(encoding="utf-8")
    rules = set(re.findall(r'add\([^\n]*"([a-z_]+)"\)\n', src))
    grammar = load_grammar(PACK)
    assert rules and rules <= set(NUDGE), rules - set(NUDGE)
    assert all(not p or p in grammar for _, p in NUDGE.values()), [p for _, p in NUDGE.values() if p and p not in grammar]


@pytest.mark.parametrize(("said", "right"), [
    ("Mi mester un outo.", "Mi mester di un outo."),
    ("Nos mester kòfi.", "Nos mester di kòfi."),
    ("Mi ta bai na skol.", "Mi ta bai skol."),
    ("Nos ta bolbe na kas.", "Nos ta bolbe kas."),
    ("Mi ta hamber.", "Mi tin hamber."),
    ("Mi no ta hopi soño.", "Mi no tin hopi soño."),
    ("Mi ta 30 aña.", "Mi tin 30 aña."),
    ("E ta mas haltu ke mi.", "E ta mas haltu ku mi."),
    ("Nos a kome piska.", "Nos a kome piská."),
    ("Mi ta kushiná aros.", "Mi ta kushina aros."),
    ("Unda ta bo kas?", "Unda bo kas ta?"),
    ("Unda tabata e yabinan?", "Unda e yabinan tabata?"),
    ("Lo nos bai laman.", "Nos lo bai laman."),
    ("Mi no ta sabi unda e buki ta.", "Mi no sa unda e buki ta."),
    ("Mi mester di bai.", "Mi mester bai."),
    ("Mi a ta malu.", "Mi tabata malu."),
    ("El a tabata na kas.", "E tabata na kas."),
    ("Mi mas bon amigu ta Djuna.", "Mi mihó amigu ta Djuna."),
    ("Ayera mi ta malu.", "Ayera mi tabata malu."),
    ("Ayera e ta na skol.", "Ayera e tabata na skol."),
])
def test_new_checks_put_it_right(d, said, right):
    lint = Lint(d)
    slips = lint.check(said)
    assert slips and lint.fix(said, slips) == right


@pytest.mark.parametrize("fine", [
    "Mi mester bai.", "Mi mester di bo.", "Mi ta bai na e skol di mi yu.", "Mi ta na skol.", "E ta friu.", "E kuminda ta kushiná.",
    "Mi ke bai kas.", "E tabata 25 aña pasá.", "E ta mas haltu ku mi.", "Mi ta bai piska ku mi tata.", "Nos ta kansá.", "Mi ta bai na kas di Djuna.",
    "Unda bo ta biba?", "Unda nan ta traha e outonan?", "Lo mi bai.", "Lo bo por bini?", "Mi tin mester di bai.", "Mi mester di yudansa.", "Desde ayera e ta malu.",
    "Mi ta bon.", "Mi mihó amigu ta malu.", "Nos tin mas bon dosente.", "Mi no sa unda e ta.",
])
def test_new_checks_leave_right_sentences_alone(d, fine):
    assert not Lint(d).check(fine), [(s.said, s.better, s.rule) for s in Lint(d).check(fine)]


# ------------------------------------------------------------------ saving
def test_saving_counts_for_the_day_and_for_what_was_met(app):
    met(app, "a_past", "tin_have")
    r = save(app, "Ayera mi a bai laman. Mi tin un kachó. Mi ta tin sed")
    assert r["text"]["sentences"] == 3 and 4 < r["text"]["xp"] <= 20
    assert {p["id"] for p in r["first"]} >= {"a_past", "tin_have"}
    st = app.get(f"/api/learners/{app.lid}/path").json()
    assert st["stats"]["xp_today"] == r["text"]["xp"] and st["stats"]["streak"] == 1 and st["writing"]["texts"] == 1
    with app.db() as s:
        items = {li.item_id: li for li in s.query(LearnerItem).filter_by(learner_id=app.lid)}
        assert "writing" in items["a_past"].contexts
        assert set(items) == {"a_past", "tin_have"}  # nothing the learner hasn't met turns up as known
        t = s.get(LearnerText, r["text"]["id"])
        assert t.day == date.today().isoformat() and "a_past" in t.credited
    again = save(app, "Ayera mi a bai laman. Mi tin un kachó.", id=r["text"]["id"])
    assert again["text"]["id"] == r["text"]["id"] and app.get(f"/api/learners/{app.lid}/texts").json()["stats"]["texts"] == 1


def test_an_empty_text_and_somebody_elses(app):
    assert app.post(f"/api/learners/{app.lid}/texts", json={"text": "  ", "prompt": "who"}).status_code == 422
    mine = save(app, "Mi ta bon.")["text"]["id"]
    other = app.post("/api/learners", json={"name": "Other"}).json()["id"]
    assert app.post(f"/api/learners/{other}/texts", json={"text": "Mi ta bon.", "prompt": "who", "id": mine}).status_code == 404
    assert app.delete(f"/api/texts/{mine}").status_code == 200 and app.get(f"/api/texts/{mine}").status_code == 404


def test_todays_question_moves_on(app):
    url = f"/api/learners/{app.lid}/texts"
    home = app.get(url).json()
    assert home["today"] == "who" and [p["id"] for p in home["prompts"] if p["open"]][0] == "who"
    save(app, "Mi ta bon.")
    left = [p["id"] for p in home["prompts"] if p["open"] and p["id"] != "who"]
    assert app.get(url).json()["today"] == (left[-1] if left else "")
    with app.db() as s:  # a day later it may come round again
        s.query(LearnerText).update({"day": "2026-01-01"})
        s.commit()
    assert app.get(url).json()["today"] == (left[-1] if left else "who")


def test_the_tutor_reads_texts_only_when_told_to(app):
    url = f"/api/learners/{app.lid}/texts"
    assert app.get(url).json()["share"] is False
    app.patch(f"/api/learners/{app.lid}", json={"tutor_reads_texts": True})
    assert app.get(url).json()["share"] is True


# ------------------------------------------------------------------ turned around
@pytest.mark.parametrize(("text", "kw", "out"), [
    ("Mi ta kome aros.", {"when": "past"}, "Mi a kome aros."),
    ("Mi ta kome aros.", {"when": "later"}, "Lo mi kome aros."),
    ("E ta kome aros.", {"when": "past"}, "El a kome aros."),
    ("E ta kome aros.", {"when": "past", "no": True}, "E no a kome aros."),
    ("Nos ta kontentu.", {"when": "was"}, "Nos tabata kontentu."),
    ("Mi ruman ta kontentu.", {"when": "later"}, "Mi ruman lo ta kontentu."),
    ("Mi tin un kachó.", {"when": "was"}, "Mi tabatin un kachó."),
    ("Mi tin un kachó.", {"subj": "bo", "ask": True}, "Bo tin un kachó?"),
    ("Awe mi no ta bai skol.", {"no": False}, "Awe mi ta bai skol."),
])
def test_one_thing_changed(d, text, kw, out):
    assert own_sentence(text, d).say(**kw) == out


@pytest.mark.parametrize("text", ["Mi ta kere ku e ta bini.", "Bo ta bini?", "Kiko bo ta hasi.", "Mi a bai i mi a bini.", "Akinan ta mi kas.", "Bon dia."])
def test_what_isnt_one_plain_clause_is_left_alone(d, text):
    assert own_sentence(text, d) is None


def test_turning_a_sentence_around(app):
    met(app, "no_negation", "a_past", "lo_future", "tabata", "pronouns", "el_a")
    r = save(app, "Mi ta bebe kòfi ku mi ruman.")
    turns = r["turns"]
    assert 1 <= len(turns) <= 3 and all(not t["state"] and not t["target"] for t in turns)
    tid = r["text"]["id"]
    assert [t["todo"] for t in app.get(f"/api/texts/{tid}").json()["turns"]] == [t["todo"] for t in turns]  # the same every time
    url = f"/api/texts/{tid}/turns"
    first = app.post(url, json={"n": 0, "answer": "Mi mi mi"}).json()
    assert first["state"] == "" and first["target"] == ""
    shown = app.post(url, json={"n": 0, "answer": "Mi mi mi"}).json()
    assert shown["state"] == "shown" and shown["target"]
    if len(turns) > 1:
        want = {"Say that it isn't so.": "mi no ta bebe kòfi ku mi ruman", "Say that it already happened.": "mi a bebe kòfi ku mi ruman",
                "Say that it used to be like that.": "mi tabata bebe kòfi ku mi ruman", "Say that it's still to come.": "lo mi bebe kofi ku mi ruman",
                "Say it about somebody else: he or she.": "e ta bebe kòfi ku su ruman", "Say it about all of us: we.": "nos ta bebe kòfi ku nos ruman",
                "Ask a friend if the same goes for them.": "bo ta bebe kòfi ku bo ruman?"}[turns[1]["todo"]]
        right = app.post(url, json={"n": 1, "answer": want}).json()
        assert right["state"] == "right"
    assert app.post(url, json={"n": 9, "answer": "x"}).status_code == 404


def test_a_scene_is_set_in_the_learners_own_text_only_when_allowed(app):
    """Off by default. When it's on, the text goes along with the scene's instruction and nothing else changes."""
    save(app, "Mi ta biba na Otrobanda ku mi pushi. Mi ta traha den un snèk.")
    from polyglot.adapters.demo import demo_responder
    from polyglot.adapters.llm import ScriptedLLM
    from polyglot.db import Learner
    from polyglot.engine.loop import Tutor

    def sent(allowed):
        with app.db() as s:
            lr = s.get(Learner, app.lid)
            lr.placed, lr.level, lr.preferences = True, 1.0, {**(lr.preferences or {}), "tutor_reads_texts": allowed}
            llm = ScriptedLLM(demo_responder)
            for seed in range(6):
                Tutor(s, llm, load_pack(PACK), Settings(), rng=random.Random(seed)).start_session(lr)
            s.rollback()
            return [m["content"] for c in llm.calls for m in c["messages"][-1:]]

    assert not any("Otrobanda ku mi pushi" in m for m in sent(False))
    with_text = [m for m in sent(True) if "<learner_text>" in m]
    assert with_text and len(with_text) < 6 and "Otrobanda ku mi pushi" in with_text[0]  # some scenes, not all

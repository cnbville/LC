"""The course path: sections, units, lessons, exercises, checks and jump-ahead tests, all offline."""

import random
import re

from fastapi.testclient import TestClient

from polyglot.api import create_app
from polyglot.config import Settings
from polyglot.db import Episode, Learner, LearnerItem, LessonRun, make_session_factory, utcnow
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
    if t in ("build", "transform"):
        return {"order": sc["order"]}
    if t == "rule":
        return {}
    if t == "write":
        return {"answer": sc["example"]}
    if t == "say":
        return {"answer": sc["pap"]}
    if t == "spot":
        return {"token": sc["form"].split()[0]}
    if t == "gap":
        return {"answer": sc["form"]}
    return {"answer": pack.items[ep.item_id].sense(sc["form"]).split(",")[0].split("(")[0]}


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


def test_every_unit_teaches_some_grammar_and_nothing_comes_before_what_it_needs():
    pack, c = load_pack(PACK), load_course(PACK)
    for u in c.units.values():
        n = sum(1 for x in u.nodes if x.kind == "grammar")
        assert 1 <= n <= 3, (u.id, n)
        # Never two new rules in a row: there is a lesson, or the start of the unit, between them.
        kinds = [x.kind for x in u.nodes]
        assert not any(a == b == "grammar" for a, b in zip(kinds, kinds[1:])), u.id
    place = {i: k for k, i in enumerate(i for s in c.sections for u in s.units for i in u.items)}
    for it in pack.items.values():
        if it.kind == "pattern":
            assert all(place[r] < place[it.id] for r in it.requires), (it.id, it.requires)
            assert it.difficulty == int(re.match(r"s(\d+)u", c.item_unit[it.id]).group(1)), it.id
    assert set(c.grammar_node) == {i.id for i in pack.items.values() if i.kind == "pattern"}


def test_a_finished_grammar_lesson_counts_wherever_it_is_taught_now(tmp_path):
    db, learner, p = path(tmp_path)
    run, _ = play(db, learner, p, p.course.grammar_node["tin_ku"])
    run.node_id = "s7u3.g3"  # the number it had before the grammar was spread over the course
    db.flush()
    done, _, finished = p._done(learner)
    here = p.course.grammar_node["tin_ku"]
    assert here in done and finished[here] == 1 and "s7u3.g3" not in done


def test_steps_added_behind_the_learner_are_announced(tmp_path):
    db, learner, p = path(tmp_path)
    assert p.status(learner)["added"] is None  # nobody has been anywhere yet
    order = [n for n in p.course.order if p.course.nodes[n].kind != "story"]
    far = order.index("s2u2.g1") if "s2u2.g1" in order else 30
    new = [n for n in order[:far] if p.course.nodes[n].kind == "grammar"][:2]  # the course got two steps since
    for n in order[:far]:
        if n not in new:
            nd = p.course.nodes[n]
            db.add(LessonRun(learner_id=learner.id, node_id=n, kind=nd.kind, queue=[{"item": i} for i in nd.items[:1]],
                             passed=True, finished_at=utcnow()))
    db.flush()
    st = p.status(learner)
    assert st["current"] == new[0] and st["added"] == {"steps": 2, "then": order[far]}
    learner.preferences = {**(learner.preferences or {}), "tested_out": [p.course.nodes[n].id.split(".")[0] for n in new]}
    db.flush()
    st = p.status(learner)
    assert st["added"] is None and st["current"] == order[far]


def test_words_from_the_tutor_are_not_a_place_on_the_path(tmp_path):
    """Words that are known from elsewhere don't tick off a lesson nobody has opened, and don't make a unit look begun."""
    db, learner, p = path(tmp_path)
    ahead = next(n for n in p.course.order if n.startswith("s3u1.") and p.course.nodes[n].kind == "lesson")
    db.add_all([LearnerItem(learner_id=learner.id, item_id=i, mastery=0.8, hint_history=[0]) for i in p.course.nodes[ahead].items])
    db.flush()
    st = p.status(learner)
    assert not p._done(learner)[0] and st["current"] == "s1u1.l1" and st["added"] is None and st["place"] is None
    assert st["totals"]["done_lessons"] == 0 and all(u["steps_done"] == 0 for s in st["sections"] for u in s["units"])
    assert next(u for u in st["sections"][2]["units"] if u["id"] == "s3u1")["state"] == "locked"
    for n in p.course.order[:p.course.order.index("s1u1.story")]:
        play(db, learner, p, n)
    assert p.current(learner) == "s1u1.story"  # and no scene is left out on the way there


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
    order = list(p.course.nodes)
    assert p.current(learner) == order[order.index("s1u1.l1") + 1]
    st = p.status(learner)
    assert st["stats"]["streak"] == 1 and st["stats"]["xp_today"] == s["xp"]
    assert st["sections"][0]["units"][0]["nodes"][0]["state"] == "done"


def test_no_word_is_asked_twice_in_a_row(tmp_path):
    """What stood between two questions about one word can drop out while the lesson runs; then another word goes first."""
    db, learner, p = path(tmp_path)
    run = p._new_run(learner, "s1u1.l1", "lesson", [{"item": "danki", "mode": "intro"}, {"item": "danki", "mode": "use"},
                                                    {"item": "mi", "mode": "intro"}, {"item": "mi", "mode": "use"}])
    asked, r = [], p.exercise(learner, run)
    while "exercise" in r:
        ep = db.get(Episode, r["exercise"]["id"])
        asked.append((ep.item_id, run.queue[run.pos]["mode"]))
        p.answer(learner, run, **solve(p.pack, ep))
        r = p.advance(learner, run)
    assert asked == [("danki", "intro"), ("mi", "intro"), ("danki", "use"), ("mi", "use")]


def test_tiles_never_lie_in_the_right_order(tmp_path):
    _, _, p = path(tmp_path)
    for words, extra in ((["bon", "dia"], []), (["bon", "dia", "Tante", "Mira"], []), (["mi", "ta", "bon"], ["bo", "a"])):
        for _ in range(60):
            tiles = p.ex._mixed(words, extra)
            assert sorted(tiles) == sorted(words + extra) and [t for t in tiles if t in words] != words
    assert p.ex._mixed(["ban"], []) == ["ban"]  # one word has only one order


def test_the_same_kind_of_question_comes_twice_in_a_row_at_most(tmp_path):
    for seed in (1, 2):
        (tmp_path / str(seed)).mkdir()
        db, learner, p = path(tmp_path / str(seed), seed)
        for _ in range(20):  # units 1 to 3
            node = p.current(learner)
            if node.endswith(".story"):  # read to the end
                run = p.start(learner, node)
                run.pos, run.results = len(run.queue), []
                p.finish(learner, run)
                continue
            run, _ = play(db, learner, p, node)
            kinds = [r["type"] for r in run.results]
            assert all(len(set(kinds[i:i + 3])) > 1 for i in range(len(kinds) - 2)), (node, kinds)


def test_unit_check_and_jump_ahead(tmp_path):
    db, learner, p = path(tmp_path)
    run, s = play(db, learner, p, "s1u1.check", right=lambda i: False)
    assert s["passed"] is False and not any(q["mode"] == "retry" for q in run.queue)
    run, s = play(db, learner, p, "jump:s2u1")
    assert s["passed"] is True
    assert p.current(learner).startswith("s2u1")
    st = p.status(learner)
    assert [u["state"] for u in st["sections"][0]["units"]] == ["skipped"] * len(st["sections"][0]["units"])  # passed over is not the same as done
    assert (st["totals"]["units_done"], st["totals"]["units_skipped"]) == (0, len(st["sections"][0]["units"]))


def test_refresh_takes_due_words(tmp_path):
    db, learner, p = path(tmp_path)
    play(db, learner, p, "s1u1.l1")
    run = p.start(learner, "refresh")
    assert run.queue and all(q["mode"] == "review" for q in run.queue)


def test_path_api_offline(tmp_path):
    cfg = Settings(database_url=f"sqlite:///{tmp_path / 'a.db'}")
    c = TestClient(create_app(cfg, llm=NoModel()))
    lid = c.post("/api/learners", json={"name": "Sam"}).json()["id"]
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
    assert [r["title"] for r in g["rules"]] == ["ta + describing word"] and not g["rules"][0]["met"] and not g["rules"][0]["rule"]  # the rule comes after a go at it
    assert not any(p["met"] for p in g["phrases"] if p["item"] not in {m["id"] for m in g["met"]})
    assert c.patch(f"/api/learners/{lid}", json={"daily_xp": 50}).json()["ok"]
    assert c.get(f"/api/learners/{lid}/path").json()["stats"]["goal"] == 50
    assert c.post(f"/api/learners/{lid}/lessons", json={"node": "jump:s3u1"}).json()["run"]["kind"] == "jump"
    assert c.post(f"/api/learners/{lid}/lessons", json={"node": "nope"}).status_code == 404


def test_grammar_lessons_teach_structure_in_the_path(tmp_path):
    c = load_course(PACK)
    grammar = [n for n in c.nodes.values() if n.kind == "grammar"]
    assert len(grammar) >= 60  # one "How it works" lesson per sentence pattern
    s1 = [n for n in c.nodes.values() if n.id.startswith("s1u")]
    assert sum(n.kind == "grammar" for n in s1) >= 5  # structure from the very first section
    db, learner, p = path(tmp_path)
    g = next(n for n in grammar if n.items == ["a_past"])
    run = p.start(learner, g.id)
    kinds = [q.get("kind") for q in run.queue if q["item"] == "a_past"]
    assert kinds[:2] == ["notice", "rule"]  # work it out first, then the rule
    assert {"judge", "transform", "build", "write"} <= set(kinds)
    run, s = play(db, learner, p, g.id)
    assert s["right"] >= s["total"] - 1


def test_word_lessons_mix_in_structure(tmp_path):
    db, learner, p = path(tmp_path)
    for node in ["s1u1.l1", next(n for n in p.course.nodes if n.startswith("s1u1.g"))]:
        play(db, learner, p, node)
    run = p.start(learner, p.current(learner))
    assert any(q["mode"] == "use" and p.pack.items[q["item"]].kind == "pattern" for q in run.queue)


def test_tense_changes_and_wrong_versions():
    from polyglot.engine.grammar import parse_clause, transform_for, variants_for
    d = load_dictionary(PACK)
    c = parse_clause("Mi a kome pan.", d)
    assert c and c.tense == "past" and c.render("future") == "Lo mi kome pan."
    assert parse_clause("E a bai kas.", d).render("past") == "El a bai kas."
    t = transform_for("no_negation", "Mi ta traha awe.", d, random.Random(1))
    assert t["target"] == "Mi no ta traha awe." or t["source"] == "Mi no ta traha awe."
    wrong = variants_for("no_negation", "Mi no ta traha awe.", d)
    assert "Mi ta no traha awe." in wrong and "Mi no ta traha awe." not in wrong
    assert variants_for("adj_after_noun", "E ta un kas grandi.", d) == ["E ta un grandi kas."]


def test_own_sentences_are_checked_for_spelling_and_the_pattern(tmp_path):
    db, learner, p = path(tmp_path)
    ex = p.ex
    assert ex.check_own("a_past", "Mi a bai playa.")["ok"]
    assert ex.check_own("a_past", "Mi a bai plaia.")["why"] == "spelling"
    assert ex.check_own("a_past", "Mi ta bai playa.")["why"] == "pattern"
    assert ex.check_own("a_past", "Ok")["why"] == "short"
    assert ex.check_own("tin_have", "Tin pan?")["ok"]  # two words are a whole sentence here


def test_own_sentences_may_be_about_anybody(tmp_path):
    """Not only "mi" and "Djuna": the family, the children and a friend's name too."""
    db, learner, p = path(tmp_path)
    for item, text in [("a_past", "Mi mama a bebe kòfi."), ("a_past", "Tom a kome piská."), ("ke_verb", "E muchanan ke bai laman."),
                       ("no_negation", "Mi mama no ta traha awe."), ("tabata", "Mi ruman tabata hunga den kaya."),
                       ("object_after_verb", "Anna ta yuda mi."), ("tin_have", "Mi amigu tin un outo."), ("bare_verbs", "Sophie sa kushina.")]:
        got = p.ex.check_own(item, text)
        assert got["ok"], (item, text, got["text"])
    assert p.ex.check_own("ora_when", "Awe Tom ta wak ki ora e mester bai.")["why"] == "pattern"  # what time, not when


def test_every_card_asks_for_a_sentence_it_would_accept_itself(tmp_path):
    """Each grammar step ends with a question about the learner's own life. The example answers that question."""
    db, learner, p = path(tmp_path)
    for item, g in p.ex.grammar.items():
        assert len(g["own"]) >= 2, item
        assert len({ask for ask, _, _ in g["own"]}) == len(g["own"]), item
        for ask, pap, en in g["own"]:
            got = p.ex.check_own(item, pap)
            assert got["ok"] and not got["accents"], (item, pap, got.get("text"))
            assert ask[-1] in ".?!" and en[-1] in ".?!", (item, ask, en)


def test_the_question_changes_and_a_name_costs_no_try(tmp_path):
    db, learner, p = path(tmp_path)
    ex = p.ex
    asked = []
    for _ in range(3):
        ep = ex.make(learner, "a_past", "use", set(), set(), {"kind": "write"})
        asked.append(ex.public(ep)["prompt"])
        for _ in range(4):  # Xanneke is on no list: the learner is told, and may say it's a name
            got = ex.answer(learner, ep, answer="Xanneke a kome piská.")
            assert not got["done"] and got["names"] == ["Xanneke"] and got["tries"] == 0
        learner.preferences = {**(learner.preferences or {}), "own_words": ["Xanneke"]}
        assert ex.answer(learner, ep, answer="Xanneke a kome piská.")["success"]
        learner.preferences = {}
    assert asked[0] != asked[1] and asked[2] == asked[0]  # both questions, in turn


def test_a_word_comes_back_in_another_sentence(tmp_path):
    """Knowing a word means understanding it in a sentence that's new. Also when the last one was long ago."""
    db, learner, p = path(tmp_path)
    for item in ("kas", "kome", "a_past", "si_if"):
        first = []
        for _ in range(4):
            ep = p.ex.make(learner, item, "review", set(), set())
            first.append(ep.scene["sentence"])
            for _ in range(90):  # as if a week of other exercises had gone by
                db.add(Episode(session_id=ep.session_id, learner_id=learner.id, item_id="ta", kind="lesson", scene={"sentence": "x"}))
            db.flush()
        assert len(set(first)) == 4, (item, first)


def test_words_taught_together_each_have_their_own_meaning(tmp_path):
    """"diesun, diesdos" is one entry of the course, but a question is about one of the two."""
    db, learner, p = path(tmp_path)
    twelve = p.pack.items["diesun_diesdos"]
    assert twelve.sense("diesdos") == "twelve" and twelve.gloss == "eleven, twelve" and not p.pack.items["mira"].senses
    known = {w for n in p.course.order[:90] for i in p.course.nodes[n].items for w in p._item_words(i)}
    seen = set()
    for _ in range(12):
        ep = p.ex.make(learner, twelve.id, "intro", known, set(), {"kind": "pick"})
        ep = p.ex._make_kind(learner, twelve, "pick", known, set(), {"shown": p.ex._shown(learner, twelve.id)})
        seen.add(ep.scene["form"])
        assert ep.scene["answer"] == twelve.sense(ep.scene["form"])
        assert {"eleven", "twelve"} <= set(ep.scene["options"])
    assert seen == {"diesun", "diesdos"}
    assert p.ex._meaning_matches(twelve, "diesdos", "twelve") and p.ex._meaning_matches(twelve, "diesdos", "12")
    assert not p.ex._meaning_matches(twelve, "diesdos", "eleven") and not p.ex._meaning_matches(twelve, "diesdos", "11")


def test_the_list_of_learners_says_where_each_one_is(tmp_path):
    db, learner, p = path(tmp_path)
    assert p.place(learner) is None and p.status(learner)["place"] is None
    play(db, learner, p, "s1u1.l1")
    db.flush()
    here = p.place(learner)
    assert (here["section"], here["unit"], here["title"], here["step"]) == (1, 1, p.course.units["s1u1"].title, 2)
    learner.preferences = {"tested_out": [u.id for u in p.course.units_in_order()][:-1]}
    assert p.place(learner)["section"] == 10  # the steps left behind in the first units are no reason to call it section 1
    assert p.place(learner)["unit"] == len(p.course.units)  # units are numbered through the whole course, not from 1 in every section
    learner.preferences = {"tested_out": [u.id for u in p.course.units_in_order()]}
    assert p.place(learner) == {}


def test_a_word_that_joins_a_finished_lesson_comes_in_the_next_one(tmp_path):
    db, learner, p = path(tmp_path)
    first, later = [n for n in p.course.order if p.course.nodes[n].kind == "lesson"][:2]
    play(db, learner, p, first)
    word = p.course.nodes[first].items[-1]
    asked = lambda: [q["item"] for q in p.start(learner, later).queue if q["mode"] == "intro"]
    assert word not in asked()
    db.delete(p.profile.get(learner, word))  # as if the course had got this word only now
    db.flush()
    assert word in asked()

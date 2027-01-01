"""The exercise where the learner types a whole sentence: what counts as right, and what is said when it isn't."""

import random

from polyglot.config import Settings
from polyglot.db import Learner, make_session_factory
from polyglot.dictionary import apostrophes, load_dictionary, words_of
from polyglot.engine.course import load_course
from polyglot.engine.lesson import Path
from polyglot.engine.orders import orders
from polyglot.engine.typed import closest, hold
from polyglot.langpack import load_pack

PACK = "papiamentu_cw"
exact = lambda typed, i, goal, j: "" if typed[i] == goal[j] else None


def lesson(tmp_path, upto=150):
    db = make_session_factory(f"sqlite:///{tmp_path}/t.db")()
    lr = Learner(name="Typed")
    db.add(lr)
    db.flush()
    p = Path(db, load_pack(PACK), load_dictionary(PACK), load_course(PACK), Settings(), random.Random(3))
    known = set(p.ex.pool.names)
    for n in p.course.order[:upto]:
        for i in p.course.nodes[n].items:
            known |= p._item_words(i)
    return p, lr, known


def say(p, lr, known, item, seed=1):
    p.ex.rng.seed(seed)
    ep = p.ex._make_kind(lr, p.pack.items[item], "say", known, set(), {"shown": p.ex._shown(lr, item), "met": known, "mode": "review"})
    assert ep is not None and ep.scene["type"] == "say"
    return ep


def test_a_typed_line_is_held_against_every_right_way():
    h = hold("mi ta bebe awa".split(), "mi ta bebe kòfi".split(), exact)
    assert h.odd == ["", "", "", "other"] and not h.missing and h.off == 1 and h.close
    h = hold("mi bebe un kòfi".split(), "mi ta bebe kòfi".split(), exact)
    assert h.missing == ["ta"] and h.odd == ["", "", "extra", ""] and not h.moved
    assert hold("kòfi bebe mi ta".split(), "mi ta bebe kòfi".split(), exact).moved
    assert hold([], ["mi"], exact).missing == ["mi"]
    h = closest("awe mi ta traha".split(), [["Mi", "ta", "traha", "awe"], ["awe", "mi", "ta", "traha"]], exact)
    assert h.right and h.goal[0] == "awe"
    assert [t["t"] for t in hold(["mi", "bai"], ["mi", "ta", "bai"], exact).marked("Mi, bai!") if t.get("slip")] == []


def test_what_counts_as_right(tmp_path):
    p, lr, known = lesson(tmp_path)

    def answer(item, change, has=""):
        ep = next(e for e in (say(p, lr, known, item, seed) for seed in range(1, 60)) if has in e.scene["pap"])
        return ep, p.ex.answer(lr, ep, answer=change(ep.scene["pap"]))

    ep, out = answer("kofi", lambda s: s)
    assert out["done"] and out["success"] and out["correct"] == ep.scene["pap"]
    _, out = answer("kofi", lambda s: s.lower().replace("ò", "o").rstrip(".?!"))
    assert out["success"] and "kòfi" in out["note"]  # an accent short is right, and said
    _, out = answer("traha", lambda s: s.replace("ta traha", "ta trahando"), has="ta traha")
    assert out["success"] and "trahando" in out["note"]
    _, out = answer("bo", lambda s: s.replace("Bo ", "Boso ").replace(" bo ", " boso "), has="Bo ")
    assert out["success"] and "boso" in out["note"]
    ep = say(p, lr, known, "lo_future", 3)
    other = next(o for o in ep.scene["orders"])
    assert p.ex.answer(lr, ep, answer=" ".join(other))["success"]


def test_an_apostrophe_may_look_different_or_be_missing(tmp_path):
    p, _, _ = lesson(tmp_path, upto=5)
    assert apostrophes("Mi a mir´é i mir`é, ´un´") == "Mi a mir'é i mir'é, ´un'"
    held = closest(words_of("mi a mire"), [words_of("Mi a mir'é")], p.ex._same_word)
    assert held.right and "apostrophe" in held.notes[0]
    assert not closest(words_of("mi a mira"), [words_of("Mi a mir'é")], p.ex._same_word).right


def test_mi_gusta_and_mi_ta_gusta_are_both_right():
    also = lambda s: [" ".join(o) for o in orders(s, s.rstrip(".?!").split())]
    assert "Mi ta gusta músika" in also("Mi gusta músika.")
    assert "Kuantu e kosta" in also("Kuantu e ta kosta?") and "Mi no ta gusta esaki" in also("Mi no gusta esaki.")
    assert also("Mi ta kere ku e ta bini.") == [] and also("Mi no a gusta e buki.") == [] and also("Bo ke sinti kon ta?") == []


def test_a_miss_says_what_is_off_and_then_shows_the_sentence(tmp_path):
    p, lr, known = lesson(tmp_path)
    ep = next(e for e in (say(p, lr, known, "mester", 2) for _ in range(20)) if "mester di" not in e.scene["pap"])  # mester + verb
    out = p.ex.answer(lr, ep, answer=ep.scene["pap"].replace("mester", "mester ta"))
    assert not out["done"] and "mester" in out["text"] and any(t.get("slip") for t in out["tokens"])  # the reason, not just "wrong"
    assert p.ex.answer(lr, ep, answer=ep.scene["pap"])["success"]
    ep = say(p, lr, known, "awa", 2)
    out = p.ex.answer(lr, ep, answer=ep.scene["pap"].replace("awa", "awua"))
    assert not out["done"] and "awua" in out["text"]
    out = p.ex.answer(lr, ep, answer=ep.scene["pap"].replace("awa", "kòfi"))
    assert out["done"] and not out["success"] and out["yours_tokens"] and not out["can_claim"]  # the word it was about isn't there
    ep = say(p, lr, known, "awa", 2)
    for _ in range(2):
        out = p.ex.answer(lr, ep, answer=ep.scene["pap"].rstrip(".?!") + " awor")
    assert out["done"] and not out["success"] and out["can_claim"] and p.ex.claim(lr, ep)["ok"]


def test_it_comes_for_what_they_know_well_and_only_with_words_they_have_met(tmp_path):
    p, lr, known = lesson(tmp_path, upto=60)
    kinds = {i: [p.ex.make(lr, i, "review", known, set(), {"met": known, "mode": "review"}).scene["type"] for _ in range(12)] for i in ("kofi", "a_past")}
    assert not any("say" in k for k in kinds.values())  # nothing is known yet
    for i in kinds:
        p.profile.get(lr, i).mastery = 0.8
    p.db.flush()
    eps = [p.ex.make(lr, i, m, known, set(), {"met": known, "mode": m}) for i in kinds for m in ("review", "use", "check", "retry") for _ in range(12)]
    said = [e.scene for e in eps if e.scene["type"] == "say"]
    assert said and {s["mode"] for s in said} <= {"review", "use"}
    for s in said:
        assert all(p.ex._is_known(w, known) for w in words_of(s["pap"])) and s["en"]
    ep = next(e for e in eps if e.scene["type"] == "say")
    shown = p.ex.public(ep)
    assert shown["english"] == ep.scene["en"] and not shown["tokens"] and not shown["tiles"] and not shown["options"]
    assert ep.scene["order"][0] in p.ex.hint(lr, ep)["hint"]["text"]
    assert p.ex.hint(lr, ep)["hint"]["done"]

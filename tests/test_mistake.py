"""Wrong answers get a remark about the learner's own words, not a general "not quite"."""
import random

from polyglot.db import Episode
from polyglot.engine.mistake import sentence_mistake, tile_mistake, word_mistake

from test_path import path

GOAL = ["despues", "di", "áwaseru", "tur", "kos", "ta", "bèrdè"]
GLOSS = {"di": "of, from", "ke": "want; wanna", "último": "last, latest"}.get


def said(got, final=False):
    return tile_mistake(got, [GOAL], final=final, gloss=lambda w: GLOSS(w) or "")["text"]


def test_a_word_left_out_is_named_and_placed_not_called_a_wrong_order():
    got = ["despues", "áwaseru", "tur", "kos", "ta", "bèrdè"]
    first = said(got)
    assert "order is right" in first and "missing" in first and "between “despues” and “áwaseru”" in first
    assert "di" not in first.replace("despues", "")  # the first try doesn't give the word away
    assert said(got, final=True) == "You left out “di” (of, from)."


def test_a_word_that_isnt_in_the_sentence_is_named():
    got = [*GOAL, "último"]
    assert said(got) == "“último” doesn’t belong in this sentence. The rest is right."
    assert said(got, final=True) == "“último” (last, latest) is not in this sentence."
    swapped = ["despues", "ke", *GOAL[2:]]
    assert "“ke”" in said(swapped) and "“ke” (want) is not in this sentence. You left out “di” (of, from)." == said(swapped, final=True)


def test_one_word_in_the_wrong_place():
    got = ["despues", "di", "áwaseru", "ta", "tur", "kos", "bèrdè"]
    assert "Only “ta” is in the wrong place" in said(got)
    assert said(got, final=True) == "All the right words, but “ta” goes right after “kos”."


def test_unfinished_and_other_orders():
    assert said(GOAL[:3]) == "Right so far. 4 more words to go."
    other = ["tur", "kos", "ta", "bèrdè", "despues", "di", "áwaseru"]
    assert tile_mistake(["tur", "kos", "bèrdè", "ta"], [GOAL, other], final=True)["text"] == "3 words are missing."
    assert "Which word does it start with?" in said(["ta", "kos", "despues", "bèrdè", "di", "tur", "áwaseru"])


def test_choices_and_typed_words():
    split = lambda s: s.lower().strip(".").split()
    assert sentence_mistake("E kas grandi.", "E kas ta grandi.", split) == "Yours leaves out “ta”."
    assert sentence_mistake("E kas a grandi.", "E kas ta grandi.", split) == "Yours has “a” where it needs “ta”."
    assert word_mistake("último", lambda w: GLOSS(w) or "", right="di") == "“último” means “last, latest”."
    assert word_mistake("dii", lambda w: GLOSS(w) or "", right="di", known=False) == "“dii” is close: check the spelling."


def test_a_lesson_build_with_a_word_left_out(tmp_path):
    """The case from the screenshot: right order, one word missing. The remark says so, and the rule of the
    lesson's pattern isn't offered as the reason when the slip had nothing to do with it."""
    db, learner, p = path(tmp_path)
    seen = 0
    for node in [n for n in p.course.nodes][:40]:
        run = p.start(learner, node)
        r = p.exercise(learner, run)
        while "exercise" in r:
            ep = db.get(Episode, r["exercise"]["id"])
            sc = ep.scene
            if sc["type"] == "build" and len(sc["order"]) >= 4:
                keys = {sc["order"][i].lower() for i in sc.get("keys", [])}
                drop = next((i for i in range(1, len(sc["order"]) - 1) if sc["order"][i].lower() not in keys), None)
                if drop is not None:
                    got = sc["order"][:drop] + sc["order"][drop + 1:]
                    a = p.answer(learner, run, order=got)
                    assert not a["done"] and "missing" in a["text"] and "order" not in a["text"].replace("order is right", ""), a["text"]
                    a = p.answer(learner, run, order=got)
                    assert a["done"] and a["mistake"].startswith(f"You left out “{sc['order'][drop].lower()}”"), a
                    if sc.get("pattern"):
                        assert a.get("note") is None
                    seen += 1
                    r = p.advance(learner, run)
                    continue
            from test_path import solve
            p.answer(learner, run, **solve(p.pack, ep, True))
            r = p.advance(learner, run)
        if seen >= 3:
            break
    assert seen >= 3


def test_other_english_shapes_of_the_meaning_count(tmp_path):
    """Kòrsou ta mas chikí ku Hulanda: "smaller" shows chikí is understood. No "runner" for kore, though."""
    db, learner, p = path(tmp_path)
    ex = p.ex
    item = lambda form: next(i for i in ex.pack.items.values() if form in ex._forms(i))
    assert ex._meaning_matches(item("chikí"), "chikí", "smaller")
    assert ex._meaning_matches(item("chikí"), "chikí", "the smallest")
    assert ex._meaning_matches(item("grandi"), "grandi", "bigger")
    assert ex._meaning_matches(item("bunita"), "bunita", "prettier")
    assert not ex._meaning_matches(item("chikí"), "chikí", "bigger")
    assert not ex._meaning_matches(item("kore"), "kore", "runner")


def test_a_missed_word_is_explained_by_what_it_does_in_the_sentence(tmp_path):
    """E kas grandi aki: leaving out aki loses "this". Its dictionary meaning ("here") isn't in the English, so the
    rule says what it does instead. A word whose meaning is in the English keeps its plain meaning."""
    db, learner, p = path(tmp_path)
    ex = p.ex
    pap, en = "E kas grandi aki ta di mi tata.", "This big house is my dad's."
    goal = ex._plain_words(pap)
    why = ex._why_here(pap, en, [w.lower() for w in goal])
    text = lambda drop: tile_mistake([w for w in goal if w != drop], [goal], final=True, gloss=ex.d.lookup_brief, why=why)["text"]
    assert "this" in text("aki") and "(here)" not in text("aki")
    assert text("mi") == "You left out “mi” (I, me, my)."
    assert text("grandi") == "You left out “grandi” (big)."  # a rule about order doesn't explain a missing word


def test_a_right_pick_from_the_hint_list_is_shown_as_right(tmp_path):
    """Un kòfi, ___ : after the hints, picking the right word from the list is right. The answer marks it as the right
    one (it comes back later because the list helped) instead of drawing it in red; a wrong pick is named."""
    from test_path import solve
    db, learner, p = path(tmp_path)
    seen = 0
    for node in list(p.course.nodes)[:40]:
        run = p.start(learner, node)
        r = p.exercise(learner, run)
        while "exercise" in r:
            ep = db.get(Episode, r["exercise"]["id"])
            if ep.scene["type"] == "gap":
                opts = None
                while not opts:
                    h = p.hint(learner, run)["hint"]
                    opts = h.get("options")
                form = ep.scene["form"]
                wrong = next(o for o in opts if o != form)
                a = p.answer(learner, run, option=wrong)
                assert not a["done"] and f"“{wrong}”" in a["text"], a
                a = p.answer(learner, run, option=form)
                assert a["verdict"] == "right_with_options" and a["correct"] == form
                seen += 1
            else:
                p.answer(learner, run, **solve(p.pack, ep, True))
            r = p.advance(learner, run)
        if seen >= 2:
            break
    assert seen >= 2

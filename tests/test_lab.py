"""The Grammar page: what the sentence lab says, how it reads the learner's sentence, the chain, the map and the drills."""

import random
from dataclasses import replace
from itertools import product

import pytest
from fastapi.testclient import TestClient

from polyglot.api import create_app
from polyglot.config import Settings
from polyglot.db import LearnerItem, LessonRun, make_session_factory
from polyglot.dictionary import load_dictionary
from polyglot.engine.lab import Lab, Spec, marked_english
from polyglot.engine.proof import Proof
from polyglot.langpack import load_pack

PACK = "papiamentu_cw"


@pytest.fixture(scope="module")
def lab():
    return Lab(Proof(load_pack(PACK), load_dictionary(PACK)))


@pytest.fixture
def app(tmp_path):
    url = f"sqlite:///{tmp_path / 'l.db'}"
    client = TestClient(create_app(Settings(database_url=url, llm_provider="scripted")))
    return client, make_session_factory(url), client.post("/api/learners", json={"name": "t"}).json()["id"]


def every_spec(lab):
    """All plain sentences, and a good handful of the ones with a time, a question and "it"."""
    for who, when, neg, verb in product(lab.who, lab.when, (False, True), lab.verbs):
        yield Spec(who, when, neg, verb)
    rng = random.Random(4)
    pick = lambda table: rng.choice(["", *table])
    for _ in range(2500):
        verb = rng.choice(list(lab.verbs))
        whats = [str(i) for i in range(len(lab.verbs[verb]["what"]))] + (["it"] if lab.verbs[verb].get("it") else [])
        yield Spec(rng.choice(list(lab.who)), rng.choice(list(lab.when)), rng.random() < 0.3, verb, rng.choice(whats), pick(lab.time), pick(lab.ask))


def test_everything_the_lab_says_is_right_papiamentu(lab):
    said = 0
    for sp in every_spec(lab):
        if lab.trouble(sp):
            continue
        s = lab.say(sp)
        r = lab.proof.read(s.pap, {"djuna", "punda"})
        assert r.clean, (s.pap, r.unknown, [x.why for x in r.slips])
        assert s.en[0].isupper() and s.en[-1] == ("?" if sp.ask else "."), s.en
        assert "".join(p["t"] for p in s.parts).lower().replace(" ", "") == s.pap[:-1].lower().replace(" ", "")
        said += 1
    assert said > 5500


@pytest.mark.parametrize("sp,pap,en", [
    (Spec("she", "past", False, "kumpra", "it", "yesterday"), "El a kumpr'é ayera.", "She bought it yesterday."),
    (Spec("she", "past", True, "kumpra", "it"), "E no a kumpr'é.", "She didn't buy it."),
    (Spec("mi", "will", True, "kome"), "Lo mi no kome piská.", "I won't eat fish."),
    (Spec("nos", "will", False, "kome"), "Nos lo kome piská.", "We'll eat fish."),
    (Spec("mi", "wanted", False, "kome"), "Mi tabata ke kome piská.", "I wanted to eat fish."),
    (Spec("djuna", "could", True, "kome"), "Djuna no por a kome piská.", "Djuna couldn't eat fish."),
    (Spec("bo", "now", False, "kome", ask="kiko"), "Kiko bo ta kome?", "What are you eating?"),
    (Spec("mi", "past", False, "kome", ask="ken"), "Ken a kome piská?", "Who ate fish?"),
])
def test_word_for_word(lab, sp, pap, en):
    s = lab.say(sp)
    assert (s.pap, s.en) == (pap, en)


def test_choices_that_do_not_go_together_come_with_a_reason(lab):
    clashes = [Spec("mi", "now", time="yesterday"), Spec("mi", "past", time="tomorrow"), Spec("mi", "just", True), Spec("mi", "going", verb="bai"),
               Spec("mi", "now", verb="drumi", ask="kiko")]
    for sp in clashes:
        got = lab.trouble(sp)
        assert got and got["text"] and len(got["parts"]) == 2, sp
        assert lab.show(sp.json())["trouble"] == got


def test_every_right_way_to_write_it_is_accepted(lab):
    rng = random.Random(9)
    for sp in rng.sample([s for s in every_spec(lab) if not lab.trouble(s)], 500):
        for text in lab.accepts(sp):
            assert lab.check(sp, text + ("?" if sp.ask else ""))["ok"], (sp, text)


FISH = Spec("she", "past", True, "kome")  # E no a kome piská.


@pytest.mark.parametrize("sp,text,ok,says", [
    (FISH, "e no a kome piska", True, "piská"),  # the accent is mentioned, not counted
    (FISH, "E n' a kome piská", True, ""),
    (FISH, "El a kome piská.", False, "She ate fish."),  # right Papiamentu for something else
    (FISH, "E no kome piská.", False, "when"),
    (FISH, "El no a kome piská.", False, "Here it's e: e no"),
    (FISH, "E no a kome fish", False, "piská"),
    (FISH, "Mi kas ta grandi", False, "quite another sentence"),
    (FISH, "", False, "Type"),
    (Spec("nos", "will", False, "kome"), "Lo nos kome piská.", True, "usual order"),
    (Spec("mi", "will", False, "kome"), "Mi ta bai kome piská.", True, "ta bai is going to"),
    (Spec("mi", "must", False, "kome"), "Mi tin ku kome piská.", True, "tin ku"),
    (Spec("mi", "past", False, "kome", time="yesterday"), "Ayera mi a kome piská.", True, ""),
    (Spec("bo", "now", False, "kome", ask="yesno"), "Bo ta kome piská", False, "missing at the end"),
    (Spec("bo", "now", False, "kome", ask="yesno"), "bo ta kome piska?", True, "piská"),
])
def test_the_answer_to_what_the_learner_wrote(lab, sp, text, ok, says):
    got = lab.check(sp, text)
    assert got["ok"] is ok, got
    assert says in (got.get("note", "") if ok else got["text"]), got


def test_a_chain_changes_one_thing_at_a_time(lab):
    known = set(lab.proof.pack.items)
    some = {"ta_present", "a_past", "lo_future", "pronouns", "no_negation"}
    more = some | {"questions", "tabata", "verb_e_contraction", "ke_por_mester", "el_a", "kaba_di", "ta_bai_future"}
    abouts = set()
    for seed, met in product(range(40), (set(), some, more)):
        steps = lab.chain(random.Random(seed), met)
        assert len(steps) == 8
        said = [lab.english(lab.spec(steps[0]["from"]))] + [lab.english(lab.spec(s["to"])) for s in steps]
        assert len(set(said)) == len(said)  # never the same sentence twice
        for n, s in enumerate(steps):
            old, new = lab.spec(s["from"]), lab.spec(s["to"])
            assert n == 0 or steps[n - 1]["to"] == s["from"]
            assert not lab.trouble(new) and s["item"] in known
            changed = {k for k in s["to"] if s["to"][k] != s["from"][k]}
            # One part at a time; only a new time word may bring its when-word along, and a new verb its thing.
            assert s["about"] in changed and changed <= {s["about"], *({"when"} if s["about"] == "time" else set()), *({"what"} if s["about"] == "verb" else set())}
            assert lab.when[new.when]["item"] in met or new.when in ("now", "past", "will")
            shown = lab.change(s)
            assert any(w.get("new") for w in shown["to"]) or len(lab.english(new)) < len(lab.english(old)), (said[n], said[n + 1])
            after = lab.result(s)
            assert after["note"], (after["pap"], s["about"])  # every step has something to notice
            assert lab.check(new, after["pap"])["ok"] and not lab.check(new, lab.say(old).pap)["ok"]
            abouts.add(s["about"])
    assert abouts == {"who", "when", "neg", "verb", "what", "time", "ask"}


def test_the_new_english_words_are_marked():
    new = lambda a, b: [w["t"] for w in marked_english(a, b) if w.get("new")]
    assert new("I'm eating fish.", "You're eating fish.") == ["You're"]
    assert new("She ate fish.", "She didn't eat fish.") == ["didn't", "eat"]
    assert new("We'll eat fish.", "We'll eat fish tomorrow.") == ["tomorrow"]


def play(client, run, answer):
    r = client.post(f"/api/lessons/{run}/answer", json={"answer": answer})
    assert r.status_code == 200, r.text
    return r.json()


def test_a_chain_from_start_to_finish(app, lab):
    client, factory, lid = app
    r = client.post(f"/api/learners/{lid}/lessons", json={"node": "chain"}).json()
    run, n, firsts = r["run"]["id"], 0, 0
    while "chain" in r:
        with factory() as db:
            step = db.get(LessonRun, run).queue[n]
        right = lab.say(lab.spec(step["to"])).pap
        assert r["chain"]["pap"] == lab.say(lab.spec(step["from"])).pap and right not in str(r["chain"])
        if n == 0:  # wrong three times: shown, and on
            tries = [play(client, run, r["chain"]["pap"]) for _ in range(3)]
            assert [t["done"] for t in tries] == [False, False, True] and not tries[-1]["ok"] and tries[-1]["said"]["pap"] == right
        elif n == 1:  # one hint: the sentence with a gap, then right
            h = client.post(f"/api/lessons/{run}/hint").json()
            assert h["hint"] and h["text"] and (h["parts"] is None or any(p["t"] == "" for p in h["parts"]))  # never the whole answer
            got = play(client, run, right)
            assert got["ok"] and not got["first"]
        else:
            got = play(client, run, right)
            assert got["ok"] and got["first"]
            firsts += 1
        assert play(client, run, right).get("already")  # answered is answered
        r = client.post(f"/api/lessons/{run}/next").json()
        n += 1
    s = r["summary"]
    assert (s["kind"], s["total"], s["right"]) == ("chain", 8, firsts) and s["xp"] >= 8 and len(s["chain"]) == 9
    with factory() as db:  # nothing was met in the course yet, so nothing is counted as learned
        assert db.query(LearnerItem).filter_by(learner_id=lid).count() == 0


def test_the_map_has_every_pattern_and_every_pattern_a_card(app):
    client, _, lid = app
    m = client.get(f"/api/learners/{lid}/grammar").json()
    rows = [p for g in m["groups"] for p in g["patterns"]]
    assert m["total"] == len(rows) == len({p["id"] for p in rows}) == 102 and len(m["groups"]) == 10
    assert all(p["find"] for p in rows)  # every rule can be found by what it is for
    assert m["met"] == m["solid"] == m["due"] == 0 and m["next"] in {p["id"] for p in rows}
    assert all(p["state"] == "new" and "*" in p["example"] for p in rows)
    for p in rows:
        c = client.get(f"/api/learners/{lid}/grammar/{p['id']}").json()
        assert c["title"] == p["title"] and c["rule"] and c["right"] in c["options"] and len(c["options"]) >= 2
        assert len(c["look"]) >= 2 and len(c["examples"]) >= 2, p["id"]
        assert all(any(t.get("mark") or t.get("target") for t in e["tokens"]) for e in c["examples"]), p["id"]
        assert c["story"] == []  # no scene was read yet
    assert client.get(f"/api/learners/{lid}/grammar/nope").status_code == 404


def test_practising_one_pattern_and_the_mix(app):
    client, factory, lid = app
    start = lambda node: client.post(f"/api/learners/{lid}/lessons", json={"node": node})
    assert start("drill:nope").status_code == 404
    for pattern in ("a_past", "lo_future", "no_negation"):
        r = start(f"drill:{pattern}").json()
        run, types = r["run"]["id"], []
        assert r["run"]["kind"] == "drill"
        while "exercise" in r:
            types.append(r["exercise"]["type"])
            assert len(types) < 25
            r = client.post(f"/api/lessons/{run}/next").json()
        assert types[0] in ("notice", "judge", "transform", "pfill") and len(types) >= 5
        assert r["summary"]["xp"] == 8
    m = client.get(f"/api/learners/{lid}/grammar").json()
    assert m["met"] == 3
    r = start("patterns").json()
    assert r["run"]["kind"] == "patterns" and r["exercise"]
    with factory() as db:
        assert {q["item"] for q in db.get(LessonRun, r["run"]["id"]).queue} <= {"a_past", "lo_future", "no_negation"}


def test_whole_sentences_from_the_practice_page(app):
    client, factory, lid = app
    start = lambda: client.post(f"/api/learners/{lid}/lessons", json={"node": "sentences"})
    assert start().status_code == 409  # nothing to make a sentence of yet
    known = ["kas", "kome", "kofi", "pan", "awa", "mi_ta_bon", "danki", "un_dos_tres", "a_past", "ta_present", "kacho", "bebe", "grandi", "dushi"]
    with factory() as db:
        db.add_all([LearnerItem(learner_id=lid, item_id=i, mastery=.7) for i in known if i in load_pack("papiamentu_cw").items])
        db.commit()
    r = start().json()
    assert r["run"]["title"] == "Whole sentences" and r["run"]["total"] >= 6
    asked = []
    while "exercise" in r:
        x = r["exercise"]
        asked.append(x["type"])
        if x["type"] == "say":
            assert x["english"] and "pap" not in x
        r = client.post(f"/api/lessons/{r['run']['id']}/next").json()
    assert set(asked[:6]) <= {"say", "build"} and asked[:6].count("say") >= 3 and r["summary"]["kind"] == "sentences"


def test_the_lab_route(app):
    client, _, _ = app
    o = client.get("/api/lab").json()
    assert {"who", "when", "verbs", "time", "ask"} <= set(o) and all(v["what"] for v in o["verbs"])
    now = replace(FISH, neg=False)
    r = client.post("/api/lab", json={"now": now.json(), "before": FISH.json()}).json()
    assert r["pap"] == "El a kome piská." and r["parts"][0] == {"role": "who", "t": "El", "new": True} and "el" in r["note"]
    assert client.post("/api/lab", json={"now": {"who": "nobody", "verb": 3}}).json()["pap"] == "Mi ta kome piská."

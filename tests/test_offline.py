"""Offline mode: dictionary, reader and practice, with no model at all."""

from urllib.parse import quote

import pytest
from fastapi.testclient import TestClient

from polyglot.api import create_app
from polyglot.config import Settings
from polyglot.db import LearnerItem, make_session_factory
from polyglot.dictionary import load_dictionary
from polyglot.langpack import load_pack


class NoModel:
    """Any call to the model fails: offline features must never need one."""

    def __getattr__(self, name):
        raise AssertionError("offline mode called the model")


def client(tmp_path):
    cfg = Settings(database_url=f"sqlite:///{tmp_path / 't.db'}")
    return TestClient(create_app(cfg, llm=NoModel()))


def test_dictionary_lookups():
    d = load_dictionary("papiamentu_cw")
    assert d.stats()["translated"] > 4000 and d.stats()["with_english"] > 900
    assert d.resolve("kas") == ("kas", "exact")
    assert d.resolve("cas")[0] == "kas"  # Aruban spelling finds the Curaçao word
    assert d.resolve("amigonan") == ("amigu", "plural")
    assert d.resolve("manan")[0] == "mañan"  # typed without the tilde
    assert d.resolve("pagá")[0] == "paga"
    e = d.lookup("kas")
    assert "house" in e["en"][0] and e["examples"] and e["aruba"] == "cas"
    assert d.search("house")[0]["word"] == "kas"
    assert d.search("to eat")[0]["word"] == "kome"
    toks = [t for t in d.read("Mi ta bai cas.") if t.get("key")]
    assert [t["key"] for t in toks] == ["mi", "ta", "bai", "kas"] and toks[-1]["aruban"]


def test_dictionary_api_and_saved_words(tmp_path):
    c = client(tmp_path)
    assert c.get("/api/health").json()["offline"]["headwords"] > 15000
    assert c.get("/api/dictionary/search", params={"q": "kas"}).json()[0]["word"] == "kas"
    assert c.get("/api/dictionary/say", params={"q": "I'm hungry"}).json()[0]["pap"] == "Mi tin hamber."
    assert c.get("/api/dictionary/word/cas").json()["word"] == "kas"
    assert c.get("/api/dictionary/word/zzzqqq").status_code == 404
    # grammar is in the dictionary too, and every entry for a pattern opens its rule, slashes in the name or not
    por = next(r for r in c.get("/api/dictionary/word/por").json()["related"] if r["rule"] == "ke_verb")
    assert c.get("/api/dictionary/word/" + quote(por["word"], safe="")).json()["rule"] == "ke_verb" and "/" in por["word"]
    assert any(r["rule"] == "a_past" for r in c.get("/api/dictionary/search", params={"q": "past"}).json())
    assert c.get("/api/dictionary/word/kas").json()["rule"] is None
    # what the learner has met, the shakiest first; words that are taught together stand on their own
    lid = c.post("/api/learners", json={"name": "Kim"}).json()["id"]
    assert c.get(f"/api/learners/{lid}/met").json() == []
    with make_session_factory(f"sqlite:///{tmp_path / 't.db'}")() as s:
        s.add_all([LearnerItem(learner_id=lid, item_id=i, mastery=m) for i, m in (("kas", .9), ("un_dos_tres", .2), ("lo_future", .1))])
        s.commit()
    met = c.get(f"/api/learners/{lid}/met").json()
    assert [(x["word"], x["brief"]) for x in met] == [("un", "one"), ("dos", "two"), ("tres", "three"), ("kas", "house, home")]
    b = c.get("/api/dictionary/browse", params={"letter": "k"}).json()
    assert b["total"] > 200 and all(r["word"].lower().startswith("k") for r in b["rows"])
    lid = c.post("/api/learners", json={"name": "Sam"}).json()["id"]
    c.post(f"/api/learners/{lid}/words", json={"word": "dushi"})
    assert c.get(f"/api/learners/{lid}/words").json()[0]["word"] == "dushi"
    c.delete(f"/api/learners/{lid}/words/dushi")
    assert c.get(f"/api/learners/{lid}/words").json() == []
    r = c.post("/api/read", json={"text": "Bon dia, kon ta bai?", "learner_id": lid}).json()
    assert any(t.get("key") == "dia" for t in r["tokens"])


def _right_answer(task, pack):
    it = pack.items[task["item"]]
    form = it.form.split("/")[0].strip().strip("?!").lower()
    if task["type"] == "spot":
        return {"token": form.split()[0]}
    if task["type"] == "meaning":
        return {"answer": f"I think it means {it.gloss.split(',')[0]} because of the rest"}
    return {"answer": form}


def test_practice_each_kind_counts_in_the_profile(tmp_path):
    c = client(tmp_path)
    pack = load_pack("papiamentu_cw")
    lid = c.post("/api/learners", json={"name": "Sam"}).json()["id"]
    for kind in ("spot", "meaning", "gap"):
        t = c.post(f"/api/learners/{lid}/practice", params={"kind": kind}).json()["task"]
        assert t["type"] == kind and t["tokens"]
        if kind == "gap":
            assert any(x.get("gap") for x in t["tokens"]) and not any(x.get("target") for x in t["tokens"])
        if kind == "meaning":
            assert any(x.get("target") for x in t["tokens"])
        r = c.post(f"/api/practice/{t['id']}/answer", json=_right_answer(t, pack)).json()
        assert r["done"] and r["success"], (kind, t, r)
        assert r["entry"] and r["full"]["tokens"]
    p = c.get(f"/api/learners/{lid}/profile").json()
    assert p["in_progress_count"] >= 1 and p["skills"]["reading"] > 0 and p["skills"]["writing"] > 0
    assert p["sessions"] == 1  # offline work is grouped into one session for time spent
    assert c.get(f"/api/learners/{lid}/open-session").json()["session"] is None  # never resumed as a tutor chat


def test_hint_ladder_ends_in_the_answer_and_claim(tmp_path):
    c = client(tmp_path)
    lid = c.post("/api/learners", json={"name": "Sam"}).json()["id"]
    t = c.post(f"/api/learners/{lid}/practice", params={"kind": "meaning"}).json()["task"]
    steps = []
    for _ in range(t["max_rungs"]):
        h = c.post(f"/api/practice/{t['id']}/hint").json()["hint"]
        steps.append(h["step"])
        if h["step"] == "options":
            assert len(h["options"]) >= 2
    assert steps[-1] == "reveal" and h["done"] and not h["success"] and h["can_claim"]
    assert c.post(f"/api/practice/{t['id']}/claim").json()["ok"]
    assert not c.post(f"/api/practice/{t['id']}/claim").json()["ok"]  # only once
    t2 = c.post(f"/api/learners/{lid}/practice", params={"kind": "spot"}).json()["task"]
    forms = {f.strip().lower() for f in load_pack("papiamentu_cw").items[t2["item"]].form.replace("/", " ").split()}
    d = load_dictionary("papiamentu_cw")
    wrong = next(x["t"] for x in t2["tokens"] if x["t"].isalpha() and x["t"].lower() not in forms
                 and d.resolve(x["t"])[0] not in forms)
    r = c.post(f"/api/practice/{t2['id']}/answer", json={"token": wrong}).json()
    assert r["done"] is False and r["verdict"] == "not_yet"


def test_forms_of_a_verb_say_what_they_mean():
    """The word lists give every form the verb's own translation, or none."""
    d = load_dictionary("papiamentu_cw")
    for word, en, of in [("kumprá", "bought", "kumpra"), ("kumpr'é", "buy it / him / her", "kumpra"), ("trahando", "working", "traha"), ("nasé", "born", "nase"),
                         ("kit'é", "take it / him / her off", "kita"), ("habrié", "open it / him / her", "habri"), ("kansá", "tired", "kansa")]:
        r = d.lookup(word)
        assert r["en"][0] == en and r["form_of"] == of and of in r["note"], r
    # Not in the lists: the verb's own entry, with a line on how the form is made.
    assert d.lookup("bendí")["note"] == "bendí is the done-form of bende (sell): the end turns into í." and d.lookup("bendí")["en"] == ["sold"]
    assert d.lookup("skirbié")["word"] == "skirbi" and "melted onto it" in d.lookup("skirbié")["note"]
    # A word tapped in a text shows what it means as it stands there.
    for word, brief in [("bendí", "sold"), ("skirbié", "write it / him / her"), ("kartanan", "letters; cards"), ("hendenan", "people"), ("paisnan", "countries; lands"),
                        ("piskadónan", "fishermen"), ("t'esaki", "it's this (ta esaki)"), ("n", "not (no, said fast)")]:
        assert d.lookup_brief(word) == brief
    assert [t["brief"] for t in d.read("E kasnan bendí.") if "brief" in t][1:] == ["houses, homes", "sold"]
    assert d.lookup("piská")["en"] == ["fish"] and not d.lookup("piská")["form_of"]


@pytest.mark.parametrize("q,first", [("went", "bai"), ("bought", "kumpra"), ("sang", "kanta"), ("looked for", "buska"), ("tired", "kansá"), ("closed", "será"),
                                     ("i", "mi"), ("not", "no"), ("house", "kas"), ("fish", "piská")])
def test_search_from_english_finds_the_right_word_first(q, first):
    words = [r["word"] for r in load_dictionary("papiamentu_cw").search(q)]
    assert first in words[:2], words[:5]


@pytest.mark.parametrize("q,first", [
    ("come", "bini"), ("red", "kòrá"), ("may", "mei"), ("bus", "bùs"), ("talk", "papia"), ("walk", "kana"), ("moment", "momentu"), ("need", "mester"),
    ("what", "kiko"), ("leg", "pia"), ("or", "òf"), ("but", "pero"), ("go", "bai"), ("under", "bou"), ("these", "esakinan"), ("shark", "tribon"), ("know", "sa"),
    ("people", "hende"), ("huis", "kas"), ("perro", "kachó"), ("kind", "sorto"), ("kome", "kome"), ("for", "for"), ("sea", "laman"), ("cas", "kas"), ("kumpra", "kumpra")])
def test_the_everyday_word_comes_before_one_that_only_looks_like_the_question(q, first):
    """"come" is how Aruba writes kome (to eat), "red" how it writes ret (a net); who types them in English wants bini and kòrá."""
    words = [r["word"] for r in load_dictionary("papiamentu_cw").search(q)]
    assert words[0] == first, words[:5]


def test_a_few_words_together():
    d = load_dictionary("papiamentu_cw")
    first = lambda q: [r["word"] for r in d.search(q)]
    assert first("to be")[0] == "ta" and first("the house")[0] == "kas" and first("my mother")[0] == "mama"
    assert "mi tin hamber" in first("I am hungry") and first("how are you")[:2].count("kon ta bai?") == 1
    assert first("mi ta bai kas") == ["mi", "ta", "bai", "kas"] and first("un kas") == ["un", "kas"]
    assert {"bai", "laman"} <= set(first("we went to the sea with xyzzy"))


def test_course_words_are_written_the_way_the_course_writes_them():
    d, pack = load_dictionary("papiamentu_cw"), load_pack("papiamentu_cw")
    forms = " ".join(i.form for i in pack.items.values())
    assert [e.word for e in d.entries.values() if e.items and e.word[:1].isupper() and e.word not in forms] == []


def test_forms_of_english_verbs():
    from polyglot import english as en
    assert [f("put on") for f in (en.past, en.done, en.doing, en.does)] == ["put on", "put on", "putting on", "puts on"]
    assert [f("write") for f in (en.past, en.done, en.doing, en.does)] == ["wrote", "written", "writing", "writes"]
    assert [en.doing(v) for v in ("stop", "lie", "see", "dye", "begin", "open")] == ["stopping", "lying", "seeing", "dyeing", "beginning", "opening"]
    assert en.done("carry") == "carried" and en.done("play") == "played" and en.does("watch") == "watches" and en.does("cry") == "cries"
    assert en.with_object("look for", "it") == "look for it" and en.with_object("take off", "it") == "take it off"


@pytest.mark.parametrize("q,first", [("how are you", "kon ta bai?"), ("I'm fine!", "mi ta bon"), ("let's go", "ban"), ("don't worry", "no wòri"),
                                     ("What is your name?", "ki bo nòmber ta?"), ("kon ta bai", "kon ta bai?"), ("I want coffee", "mi"), ("tonight", "awe nochi"),
                                     ("the day before yesterday", "ántayera"), ("to turn off", "paga")])
def test_what_people_say_in_more_than_one_word_is_found_whole(q, first):
    assert load_dictionary("papiamentu_cw").search(q)[0]["word"] == first


def test_an_english_sentence_without_a_match_gives_its_words_in_order():
    """ "I" is mi here and not i (and), "looking for" is buska, "do" says nothing."""
    words = [r["word"] for r in load_dictionary("papiamentu_cw").search("I'm looking for my keys")]
    assert words[:3] == ["mi", "ta", "buska"] and "hasi" not in [r["word"] for r in load_dictionary("papiamentu_cw").search("do you work today")][:4]


def test_a_whole_sentence_is_answered_with_sentences():
    d = load_dictionary("papiamentu_cw")
    assert d.say("I'm hungry")[0] == d.say("i am hungry?")[0]
    assert d.say("I'm hungry")[0]["pap"] == "Mi tin hamber." and not d.say("I'm hungry")[0]["near"]
    assert all("bai kas" in s["pap"].lower() and s["en"] for s in d.say("bai kas"))  # Papiamentu works too
    near = d.say("I have two children")  # nobody says just this in the course: what comes closest
    assert near and all(s["near"] for s in near) and "yu" in near[0]["pap"]
    assert "mi tin hamber" not in [r["word"] for r in d.related("mi tin hamber")] and d.related("hamber")
    assert d.say("I live in Berlin")[0]["pap"].startswith("Mi ta biba na")  # a name nobody uses here
    assert d.say("I'm sick")[0]["pap"] == "Mi ta malu."  # ill in the course
    assert d.say("house") == [] and d.say("quantum physics lecture") == [] and d.say("?!") == []

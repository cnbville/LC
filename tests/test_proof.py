"""The offline check of what the learner writes: no false alarms on real sentences, and the common slips found."""

import re
from pathlib import Path

import pytest
import yaml

from polyglot.dictionary import load_dictionary
from polyglot.engine.proof import Proof
from polyglot.langpack import load_pack

PACK = Path(__file__).parents[1] / "polyglot" / "language_packs" / "papiamentu_cw"


@pytest.fixture(scope="module")
def proof():
    return Proof(load_pack("papiamentu_cw"), load_dictionary("papiamentu_cw"))


SLIPS = [  # as a learner writes it, as it should be
    ("Mi ta tin un kachó.", "Mi tin un kachó."),
    ("Bo ta por yuda mi?", "Bo por yuda mi?"),
    ("Mi ke ta bai playa.", "Mi ke bai playa."),
    ("E mucha nan ta hunga.", "E muchanan ta hunga."),
    ("Mi ta mira e buki-nan.", "Mi ta mira e bukinan."),
    ("Mi ta no bai.", "Mi no ta bai."),
    ("E a bai kas.", "El a bai kas."),
    ("El ta bai kas.", "E ta bai kas."),
    ("Mi tin dos rumannan.", "Mi tin dos ruman."),
    ("Mi a kumpra hopi bukinan.", "Mi a kumpra hopi buki."),
    ("Nos tin un grandi kas.", "Nos tin un kas grandi."),
    ("Unda ta bo biba?", "Unda bo ta biba?"),
    ("Mi ta a bai Punda.", "Mi a bai Punda."),
    ("Mi ta bai a kome.", "Mi ta bai kome."),
    ("Mi ta bo yuda.", "Mi ta yuda bo."),
    ("Mi a trahá ayera.", "Mi a traha ayera."),
    ("Mi ta traha ayera.", "Mi a traha ayera."),
    ("Mi a bai playa mañan.", "Lo mi bai playa mañan."),
    ("Nos a bai playa mañan.", "Nos lo bai playa mañan."),
    ("E buki ta riba e.", "E buki ta riba dje."),
    ("Mi ta bai ku e.", "Mi ta bai kuné."),
    ("Mi a mira e.", "Mi a mir'é."),
    ("Mi ta stima bo muchu.", "Mi ta stima bo hopi."),
    ("Si, mi ta bai.", "Sí, mi ta bai."),
    ("Mi kome piská.", "Mi ta kome piská."),
    ("Mi ta huma nunka.", "Mi no ta huma nunka."),
    ("Mi ta kansa.", "Mi ta kansá."),
]


@pytest.mark.parametrize("said,right", SLIPS)
def test_common_slips_are_found_and_put_right(proof, said, right):
    r = proof.read(said)
    assert not r.unknown and r.slips, said
    assert r.better == right
    assert proof.read(right).clean  # and what it says instead is itself fine
    assert all(s.why and len(s.why) < 170 for s in r.slips)


def test_the_course_itself_is_clean(proof):
    """Any alarm on a sentence of the course is either a mistake in the course or in the check."""
    texts = [ln.split("|")[0].strip() for f in ("course_sentences.txt", "item_sentences.txt") for ln in (PACK / f).read_text(encoding="utf-8").splitlines()
             if "|" in ln and not ln.startswith("#")]
    grammar = yaml.safe_load((PACK / "grammar.yaml").read_text(encoding="utf-8"))["grammar"]
    texts += [j["right"] for c in grammar.values() for j in c.get("judge", [])] + [x for c in grammar.values() for ch in c.get("change", []) for x in ch[1:]]
    assert len(texts) > 3500
    alarms = [(t, [s.why for s in proof.lint.check(t)]) for t in texts if proof.lint.check(t)]
    assert not alarms, alarms[:5]


@pytest.mark.parametrize("said", ["E dia nan a bini tabata kayente.", "Den e kas nan ta kome.", "Mi a mira nan.", "E ta kumpra CD-nan."])
def test_nan_is_they_as_well(proof, said):
    assert not proof.read(said).slips


def test_unknown_words_get_a_suggestion(proof):
    r = proof.read("Mi ta tin un house")
    assert r.unknown == [{"word": "house", "suggest": ["kas"], "lang": "English", "name": False}] and "kas" in r.unknown_text()
    assert proof.read("Mi casa ta grandi").unknown[0]["lang"] == "Spanish"
    assert "kumpra" in proof.read("Mi ta kumpa pan").unknown[0]["suggest"]
    assert proof.read("Mi ta bai xqzwv").unknown[0]["suggest"] == []


def test_accents_and_names_are_no_trouble(proof):
    r = proof.read("mi ke un kofi ku Djuna")
    assert r.clean and r.fixed == "mi ke un kòfi ku Djuna" and r.accents == [("kofi", "kòfi")]
    assert proof.read("Mi n' ta bai, t'ami ta kansá.").clean
    assert proof.read("").text == "" and proof.read("?!").clean


def test_a_sentence_may_start_with_somebodys_name(proof):
    """At the start every word has a capital, so there a name looks just like a mistake."""
    for name in ("Anna", "John", "Sophie", "Tom", "Iris", "Kevin", "Jurickson", "Nel"):
        r = proof.read(f"{name} ta bini awe.")
        assert r.clean and r.fixed.startswith(name), (name, r.unknown, r.accents)
    r = proof.read("Xanneke ta bini awe.")  # on no list, so the learner can say that it's a name
    assert [u["name"] for u in r.unknown] == [True] and proof.read("Xanneke ta bini awe.", {"xanneke"}).clean
    assert not proof.read("tom ta bini awe.").accents == []  # without its capital it's the word tòm
    assert proof.read("House ta grandi.").unknown[0]["suggest"] == ["kas"]


def test_marks_point_at_the_words(proof):
    t = "Awe mi ta tin dos bukinan."
    for s in proof.read(t).slips:
        assert t[s.start:s.end] == s.said
        assert re.search(re.escape(s.better), proof.read(t).better)


def test_the_name_of_the_language(proof):
    """Papiamento is how Aruba writes it; it turns up in Curaçao texts too, but only when they speak about Aruba."""
    r = proof.read("Mi ta siña Papiamento.")
    assert r.unknown_text() == "“Papiamento” is the Aruban spelling. On Curaçao: Papiamentu."
    assert proof.read("Mi ta siña Papiamentu.").clean
    assert "Aruban" not in proof.read("Mi tin mucho trabou.").unknown_text()

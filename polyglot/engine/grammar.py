"""Grammar for the "How it works" lessons: the explanations, and sentences changed on purpose.

Two kinds of exercise need a sentence that is not in the bank:

  judge      "Which one says: I ate fish?"  The real sentence among versions of it with the tense
             changed, the no in the wrong place, -nan after a number, the adjective before the noun ...
  transform  "Say it in the past."  The learner rebuilds the sentence with another marker.

Both work on short, plain clauses only (person + marker + verb ...), which is where these rules are
learnt. A sentence that doesn't fit the shape is skipped rather than guessed at, so nothing the
learner is told is right can be wrong Papiamentu.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache

from ..dictionary import Dictionary
from ..langpack import PACKS_DIR, read_yaml
from ..number_words import NUMBERS

PRONOUNS = {"mi", "bo", "e", "el", "nos", "boso", "nan"}
NAMES = ["Tante Mira", "Shon Rudy", "Mener Eduard", "Djuna", "Mama", "Tata", "Kompa Nanzi"]
TIME_WORDS = {"ayera", "mañan", "kaba", "ainda", "nunka", "semper", "pasá", "otro", "awor", "trempan", "lat", "promé"}
NEG_WORDS = {"mas", "nada", "niun", "ningun", "nunka", "tampoko", "ni", "ainda"}
TENSES = ("present", "past", "future", "was")
TENSE_LABEL = {"present": "now (ta)", "past": "it happened (a)", "future": "it will happen (lo)", "was": "was doing (tabata)"}


@lru_cache(maxsize=4)
def _grammar_file(pack_name: str) -> dict:
    return read_yaml(PACKS_DIR / pack_name / "grammar.yaml")


def load_grammar(pack_name: str) -> dict:
    """pattern id -> its lesson: question, rule, tasks."""
    return _grammar_file(pack_name).get("grammar", {})


def load_find(pack_name: str) -> dict[str, str]:
    """pattern id -> the words it can be found by, besides its title and example."""
    return _grammar_file(pack_name).get("find", {})


def load_groups(pack_name: str) -> dict[str, str]:
    """group id -> title, in the order of the grammar map."""
    return _grammar_file(pack_name).get("groups", {})


@dataclass
class Clause:
    subj: str  # as written mid-sentence: "mi", "Djuna", "Tante Mira"
    neg: bool
    tense: str  # present | past | future | was
    verb: str
    rest: str  # everything after the verb, punctuation included

    @property
    def timed(self) -> bool:
        """A time word ties the sentence to one tense: "mi a bini mañan" would be nonsense."""
        return bool(TIME_WORDS & {w.lower() for w in re.findall(r"[^\W\d_]+", self.rest)})

    @property
    def negative_bound(self) -> bool:
        """no ... mas, no ... nada: taking the no away (or adding one) would break the sentence."""
        return bool(NEG_WORDS & {w.lower() for w in re.findall(r"[^\W\d_]+", self.rest)})

    def render(self, tense: str | None = None, neg: bool | None = None) -> str:
        t = tense or self.tense
        n = self.neg if neg is None else neg
        subj = self.subj
        if subj == "el":
            subj = "e"
        no = " no" if n else ""
        if t == "future":
            # lo stands before mi and bo, and after everyone else: lo mi bai, nos lo bai, Djuna lo bai.
            s = f"lo {subj}{no} {self.verb}" if subj in ("mi", "bo") else f"{subj} lo{no} {self.verb}"
        else:
            marker = {"present": "ta", "past": "a", "was": "tabata"}[t]
            if t == "past" and subj == "e" and not n:
                subj = "el"  # e becomes el right before a
            s = f"{subj}{no} {marker} {self.verb}"
        s = s + self.rest
        return s[0].upper() + s[1:]


_SUBJ = r"(?P<subj>" + "|".join(re.escape(n) for n in NAMES) + r"|[Mm]i|[Bb]o|[Ee]l?|[Nn]os|[Bb]oso|[Nn]an)"
_PLAIN = re.compile(r"^" + _SUBJ + r" (?P<neg>no )?(?P<m>ta|a|tabata) (?P<verb>[^\W\d_]+)(?P<rest>.*)$")
_LO = [re.compile(r"^" + who + r" (?P<neg>no )?(?P<verb>[^\W\d_]+)(?P<rest>.*)$") for who in (r"[Ll]o " + _SUBJ, _SUBJ + r" lo")]


def parse_clause(text: str, d: Dictionary) -> Clause | None:
    """A sentence that starts with person + (no) + ta/a/tabata + verb, or with lo mi ... / nos lo ... + (no) + verb."""
    text = text.strip()
    m = _PLAIN.match(text)
    tense = None
    if m:
        tense = {"ta": "present", "a": "past", "tabata": "was"}[m.group("m")]
    else:
        m = next((x for x in (rx.match(text) for rx in _LO) if x), None)
        if m:
            tense = "future"
    if not m:
        return None
    verb = m.group("verb")
    e = d.entries.get(verb.lower())
    pos = {p.strip() for p in (e.pos if e else "").split(",")}
    # Only real action verbs: "mi ta kansá" (an adjective) has no past with a.
    if "verb" not in pos:
        return None
    if verb.lower() in {"ta", "tin", "ke", "por", "mester", "sa", "tabata", "no", "lo", "a", "nase", "muri", "konosé",
                        "kere", "gusta", "stima", "meresé", "nifiká", "konsistí", "dependé"}:
        return None
    rest = m.group("rest")
    # Keep it to one simple clause: no second marker, no comma-joined second half.
    if re.search(r"\b(ta|a|lo|tabata|si|ora|ku)\b", rest.lower()) or "," in rest or len(rest.split()) > 5:
        return None
    subj = m.group("subj")
    if subj.lower() in PRONOUNS:
        subj = subj.lower()
    return Clause(subj, bool(m.group("neg")), tense, verb, rest)


# --------------------------------------------------------------------- transforms
TRANSFORMS = {
    # pattern -> list of (from tense, from neg, to tense, to neg, instruction)
    "ta_present": [("past", False, "present", False, "Say it's happening now (ta).")],
    "a_past": [("present", False, "past", False, "Say it already happened (a).")],
    "lo_future": [("present", False, "future", False, "Say it will happen (lo).")],
    "tabata": [("present", False, "was", False, "Say it was going on (tabata).")],
    "el_a": [("present", False, "past", False, "Say it already happened (a).")],
    "no_negation": [("present", False, "present", True, "Make it negative (not)."),
                    ("past", False, "past", True, "Make it negative (didn't)."),
                    ("future", False, "future", True, "Make it negative (won't).")],
}


def transform_for(pattern_id: str, text: str, d: Dictionary, rng) -> dict | None:
    """Pick one change the sentence allows for this pattern: {instruction, source, target}."""
    c = parse_clause(text, d)
    if not c:
        return None
    allowed = lambda t: not (c.timed and t[0] != t[2]) and not (c.negative_bound and t[1] != t[3])
    opts = [t for t in TRANSFORMS.get(pattern_id, []) if t[0] == c.tense and t[1] == c.neg and allowed(t)]
    if pattern_id == "el_a":
        opts = [t for t in opts if c.subj in ("e", "el")]
    if not opts:
        # Run it the other way: show the changed sentence, ask for this one.
        back = [t for t in TRANSFORMS.get(pattern_id, []) if t[2] == c.tense and t[3] == c.neg and allowed(t)]
        if pattern_id == "el_a" and c.subj not in ("e", "el"):
            back = []
        if not back:
            return None
        frm_t, frm_n, _, _, instr = rng.choice(back)
        return {"instruction": instr, "source": c.render(frm_t, frm_n), "target": c.render()}
    _, _, to_t, to_n, instr = rng.choice(opts)
    return {"instruction": instr, "source": c.render(), "target": c.render(to_t, to_n)}


# --------------------------------------------------------------------- judge
def variants_for(pattern_id: str, text: str, d: Dictionary) -> list[str]:
    """Other versions of the sentence that do NOT say the same thing (or aren't Papiamentu)."""
    out: list[str] = []
    c = parse_clause(text, d)
    if pattern_id in ("ta_present", "a_past", "lo_future", "tabata") and c and not c.timed:
        out = [c.render(t) for t in TENSES if t != c.tense]
    elif pattern_id == "el_a" and c and c.subj in ("e", "el") and c.tense == "past" and not c.neg and not c.timed:
        right = c.render()
        out = [right.replace("El a ", "E a ", 1), c.render("present").replace("E ta ", "El ta ", 1), c.render("future")]
    elif pattern_id == "no_negation" and c and c.neg and c.tense != "future":
        marker = {"present": "ta", "past": "a", "was": "tabata"}[c.tense]
        s = c.render()
        subj = s.split(" no ")[0]
        tail = s[len(subj) + len(" no " + marker + " "):]
        out = [f"{subj} {marker} no {tail}", f"No {subj[0].lower() + subj[1:] if subj.split()[0].lower() in PRONOUNS else subj} {marker} {tail}",
               *([] if c.negative_bound else [c.render(neg=False)])]
    elif pattern_id == "number_no_nan":
        m = re.search(r"\b(" + "|".join(NUMBERS) + r") ([^\W\d_]+)\b", text)
        if m and not m.group(2).endswith("nan") and m.group(2).lower() in d.entries and "noun" in d.entries[m.group(2).lower()].pos:
            out = [text[:m.start(2)] + m.group(2) + "nan" + text[m.end(2):]]
    elif pattern_id == "adj_after_noun":
        for m in re.finditer(r"\b(?=([Uu]n|[Ee]) ([^\W\d_]+) ([^\W\d_]+)\b)", text):
            n, a = m.group(2), m.group(3)
            if a.lower() in d.entries and "adjective" in d.entries[a.lower()].pos and n.lower() in d.entries and "noun" in d.entries[n.lower()].pos:
                i = m.start(2)
                out = [text[:i] + a + " " + n + text[i + len(n) + 1 + len(a):]]
                break
    elif pattern_id == "ta_be_adj":
        m = re.match(r"^(.*?)\bta ([^\W\d_]+)([.!?]?)$", text)
        adj = m.group(2).lower() if m else ""
        e = d.entries.get(adj)
        if m and len(m.group(1).split()) <= 3 and e and "adjective" in e.pos and "verb" not in e.pos:
            out = [(m.group(1) + m.group(2) + m.group(3)).strip()]
    elif pattern_id == "plural_nan":
        m = re.search(r"\b([Ee]) ([^\W\d_]+)nan\b", text)
        if m and m.group(2).lower() in d.entries:
            out = [text[:m.start(2)] + m.group(2) + text[m.end(2) + 3:]]
    return [v for v in dict.fromkeys(out) if v and v != text]

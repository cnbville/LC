"""The common slips in a learner's own Papiamentu, found offline and explained in a sentence.

The spelling check says whether each word exists. This looks at how the words stand together: "mi ta tin"
(tin takes no ta), "mi ta no bai" (no goes first), "dos muchanan" (no -nan after a number), "un grandi kas"
(the describing word comes after). Every rule was held against 4 million words of real Curaçao text and
against all the course's own sentences: a slip is only reported where real text (almost) never does it.

A rule says nothing when it isn't sure. No slip found does not mean the sentence is right, only that none
of these mistakes is in it, and the app says so.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from ..dictionary import Dictionary
from ..number_words import NUMBERS

WORD = re.compile(r"[^\W\d_]+(?:['’][^\W\d_]*)?|\d+")
PERSON = {"mi", "bo", "e", "nos", "boso", "nan"}
NO_TA = {"ke": "want", "tin": "have", "sa": "know", "por": "can", "mester": "have to"}
QUESTION = {"kiko", "unda", "ken", "kon", "pakiko", "kuantu", "dikon"}
# Verbs that stand without ta, a or lo even in a plain sentence.
BARE = {"ta", "tabata", "tabatin", "tin", "ke", "ker", "por", "mester", "sa", "a", "lo", "no", "n", "konosé", "gusta", "stima", "kere", "debe", "yama",
        "meresé", "nifiká", "bal", "kosta", "falta", "parse", "nase", "dependé", "spera", "kòrda", "deseá", "prefer", "preferá", "mes", "tambe",
        "ta'", "bai", "ban", "wèl", "dushi", "bin", "tende", "para", "keda", "konta", "konsistí", "mustra", "representá", "pertenesé", "sigui"}
# Describing words English speakers put in front. Left out are the ones real text does put first (bon, promé, dushi, nobo, bunita ...).
AFTER = {"grandi", "chikí", "kòrá", "blou", "bèrdè", "blanku", "pretu", "hel", "maron", "kayente", "friu", "karu", "barata", "kansá", "haltu", "largu",
         "kòrtiku", "fuerte", "limpi", "shushi", "kontentu", "riku", "pober", "gordo", "flaku", "malu", "nèchi", "pisá", "fásil", "difísil",
         "interesante", "importante", "nesesario", "trankil", "sigur", "peligroso", "modèrno", "lihé"}
MOMENT = {"dia", "ora", "siman", "luna", "aña", "biaha", "bes", "momento", "momentu", "tempu", "mainta", "atardi", "anochi", "nochi"}  # "e dia nan a bini"
LITTLE = {"riba", "den", "di", "bou", "kontra", "banda"}  # little words after which e becomes dje
KEEP_NAN = {"e", "mi", "bo", "su", "nos", "nan", "boso", "esaki", "akí", "tur"}  # "e dos muchanan" is fine
PAST_TIME = {"ayera", "antayera", "anochi"}
FUTURE_TIME = {"mañan"}
MARKERS = {"ta", "a", "lo", "tabata", "tabatin"}
# Places you go to without na (real text: bai skol, bai kas, bai Punda; "bai na skol" never).
PLACES = {"kas", "skol", "stat", "laman", "playa", "kama", "trabou", "misa", "punda", "otrobanda", "hulanda", "kòrsou", "boneiru", "aruba",
          "hospital", "banko", "botika", "supermerkado", "tienda", "snèk", "aeropuerto", "universidat", "sine", "parke", "museo", "mondi", "kunuku", "pòmp"}
# What you have, not what you are: tin hamber. With e and nan, friu can be about a thing, so there it is left alone.
HAVE = {"hamber": "hungry", "set": "thirsty", "soño": "sleepy", "miedu": "afraid", "rason": "right", "bèrgwensa": "ashamed", "friu": "cold", "kalor": "hot"}
VERY = {"hopi", "masha", "muchu", "asina", "basta"}
# Things a person does; the form with the accent is about the thing they did it to (arros kushiná).
DOES = {"kushina", "kumpra", "bende", "skirbi", "lesa", "kanta", "baila", "landa", "traha", "papia", "studia", "kana", "huma", "laba", "limpia", "skucha"}
FAMILY = {"mama", "tata", "ruman", "amigu", "amiga", "bisiña", "wela", "welo", "tanta", "tio", "yu", "kasá", "omo"}
_PLAIN = str.maketrans("áéíóú", "aeiou")


@dataclass(frozen=True)
class Slip:
    start: int  # characters in the text
    end: int
    said: str
    better: str  # what should stand there; "" when the words should go
    why: str
    rule: str

    def json(self) -> dict:
        return {"start": self.start, "end": self.end, "said": self.said, "better": self.better, "why": self.why, "rule": self.rule}


@dataclass
class _W:
    t: str  # lower case
    o: str  # as written
    a: int
    z: int
    part: int  # which piece between commas and full stops
    first: bool  # opens the sentence
    abbr: bool = False  # e.o., a.i.
    stuck: bool = False  # joined to the word before it with a hyphen


class Lint:
    def __init__(self, d: Dictionary):
        self.d = d

    # ------------------------------------------------------------------ word classes
    def _pos(self, w: str) -> set[str]:
        e = self.d.entries.get(w)
        return {p.strip() for p in e.pos.split(",")} if e else set()

    def _verb(self, w: str) -> bool:
        return "verb" in self._pos(w)

    def _plain_verb(self, w: str) -> bool:
        """A verb and nothing else, in its plain form (not kushiná, which is also "cooked")."""
        p = self._pos(w)
        return "verb" in p and not p & {"noun", "adjective"} and w[-1] not in "áéíóú"

    def _from_ndo(self, w: str) -> str | None:
        for stem in (w[:-3], re.sub(r"i?endo$", "", w)):
            for v in (stem, stem + "e", stem + "i"):
                if self._verb(v):
                    return v
        return None

    def _noun(self, w: str) -> bool:
        return "noun" in self._pos(w)

    def _plural(self, w: str) -> str | None:
        """The bare noun behind a word in -nan."""
        if w.endswith("nan") and len(w) > 5 and w not in self.d.entries or w.endswith("nan") and w[:-3] in self.d.entries and self._noun(w[:-3]):
            return w[:-3] if self._noun(w[:-3]) else None
        return None

    def _glued(self, verb: str) -> str:
        """verb + e: mira -> mir'é, hasi -> hasié."""
        plain = verb.translate(_PLAIN)
        return plain + "é" if plain.endswith("i") else plain[:-1] + "'é"

    # ------------------------------------------------------------------ the check
    def words(self, text: str) -> list[_W]:
        out, part, last, fresh = [], 0, 0, True
        for m in WORD.finditer(text):
            gap = text[last:m.start()]
            if re.search(r"[.?!;:,\n]", gap):
                part += 1
                fresh = fresh or bool(re.search(r"[.?!;:\n]", gap))
            o = m.group(0).replace("’", "'")
            abbr = bool(re.match(r"\.\w", text[m.end():m.end() + 2]))
            out.append(_W(o.lower().rstrip("'") if o.lower() != "n'" else "n'", o, m.start(), m.end(), part, fresh, abbr, gap == "-"))
            last, fresh = m.end(), False
        return out

    def check(self, text: str) -> list[Slip]:
        ws = self.words(text)
        slips: list[Slip] = []

        def add(i: int, j: int, better: str, why: str, rule: str) -> None:
            """Words i..j (j not included) should be `better`."""
            a, z = ws[i].a, ws[j - 1].z
            if any(s.start < z and a < s.end for s in slips):
                return  # one remark per spot
            if ws[i].o[:1].isupper() and better:
                better = better[0].upper() + better[1:]
            slips.append(Slip(a, z, text[a:z], better, why, rule))

        for i, w in enumerate(ws):
            nxt = ws[i + 1] if i + 1 < len(ws) and ws[i + 1].part == w.part else None
            two = ws[i + 2] if nxt and i + 2 < len(ws) and ws[i + 2].part == w.part else None
            prev = ws[i - 1] if i and ws[i - 1].part == w.part else None
            for rule in (self._ta_bare, self._no_place, self._el, self._loose_nan, self._plural_twice, self._adjective, self._question, self._doubled,
                         self._between, self._object_first, self._accent, self._link, self._last_word, self._opener,
                         self._mester_di, self._to_place, self._have, self._than, self._better, self._fish, self._lo_first):
                rule(ws, i, w, nxt, two, prev, add)
        self._no_marker(ws, add)
        self._time(ws, add)
        self._never(ws, add)
        return sorted(slips, key=lambda s: s.start)

    def fix(self, text: str, slips: list[Slip]) -> str:
        """The text with every slip put right."""
        capital = text[:1].isupper()
        for s in sorted(slips, key=lambda s: -s.start):
            before, after = text[:s.start], text[s.end:]
            text = before + s.better + after if s.better else before.rstrip() + (" " if after[:1].isalnum() else "") + after.lstrip()
        text = re.sub(r"  +", " ", text).strip()
        return text[:1].upper() + text[1:] if capital else text

    # ------------------------------------------------------------------ one mistake each
    def _ta_bare(self, ws, i, w, nxt, two, prev, add):
        if w.t in ("ta", "a") and nxt and nxt.t in NO_TA:
            # "loke ta por bira", "manera ta tin": after loke, ku and manera real text does have it; a person before ta never.
            if prev is None or prev.t not in PERSON | {"no", "lo"} and not prev.o[:1].isupper():
                return
            past = {"tin": "tabatin", "ke": "tabata ke", "por": "por a", "mester": "mester a"}  # "el a sa di ..." is said: he managed to
            if w.t == "ta":
                add(i, i + 2, nxt.t, f"{nxt.t} ({NO_TA[nxt.t]}) never takes ta: just {nxt.t}.", "ta_bare")
            elif prev.t != "lo" and nxt.t in past:
                add(i, i + 2, past[nxt.t], f"a doesn't go before {nxt.t}. For the past, say {past[nxt.t]}.", "a_bare")
        elif w.t == "ta" and nxt and nxt.t == "sabi" and two and two.t in QUESTION | {"ken", "kende", "ku", "si", "loke", "algu", "nada", "esei", "esaki", "e"}:
            add(i, i + 2, "sa", "To know is sa here, without ta: just sa.", "ta_bare")  # "e ta sabi", he is wise, is fine
        elif w.t in ("ke", "por", "mester") and nxt and nxt.t == "ta" and two and self._plain_verb(two.t):
            if prev and prev.t in PERSON | {"no"} or prev and prev.o[:1].isupper():
                add(i, i + 2, w.t, f"After {w.t} comes the verb itself: {w.t} {two.t}. No ta in between.", "ta_after")

    def _no_place(self, ws, i, w, nxt, two, prev, add):
        if w.t in ("ta", "a", "tabata", "tin", "ke", "por", "mester", "sa") and nxt and nxt.t == "no" and two and two.t not in ("solamente", "únikamente", "mas"):
            if prev and (prev.t in PERSON | {"el"} or prev.o[:1].isupper()):
                add(i, i + 2, f"no {w.t}", f"no goes before {w.t}, right after the person: no {w.t}.", "no_place")
        elif w.t == "no" and nxt and nxt.t in PERSON and two and two.t in MARKERS | set(NO_TA) and w.first:
            who = nxt.t
            add(i, i + 3, f"{who} no {two.t}", f"no comes after the person: {who} no {two.t}.", "no_place")

    def _el(self, ws, i, w, nxt, two, prev, add):
        if w.t == "e" and nxt and nxt.t == "a" and two and (self._verb(two.t) and not self._noun(two.t) or two.t in ("bai", "bini", "bin", "ta")):
            add(i, i + 1, "el", "Right before a, e becomes el: el a.", "el_a")
        elif w.t == "el" and nxt and nxt.t != "a" and nxt.t in MARKERS | set(NO_TA) | {"no"}:
            add(i, i + 1, "e", f"el is only for right before a. Here it's e: e {nxt.t}.", "el_a")

    def _loose_nan(self, ws, i, w, nxt, two, prev, add):
        """The plural written apart: "mucha-nan", "e mucha nan". But "e dia nan a bini" is the day they came, "den e kas
        nan ta kome" says what they do in there, and CD-nan is how it's written."""
        if not nxt or nxt.t != "nan" or not self._noun(w.t) or self._verb(w.t) or not w.o[1:].islower():
            return
        if not nxt.stuck:
            if prev is None or prev.t not in ("e", "mi", "bo", "su", "nos", "boso"):
                return
            follows = two is None or two.t in ("di", "i", "den", "na", "riba") or two.t in AFTER
            opens = prev.first and two is not None and two.t in MARKERS | set(NO_TA) | {"no"} and w.t not in MOMENT
            if not follows and not opens:
                return
        add(i, i + 2, w.o + "nan", f"For more than one, nan is written onto the word: {w.t}nan.", "loose_nan")

    def _plural_twice(self, ws, i, w, nxt, two, prev, add):
        if nxt is None:
            return
        bare = self._plural(nxt.t)
        if not bare:
            return
        number = w.t in NUMBERS or w.t.isdigit() and w.t != "1"
        if number and prev:
            before = ws[i - 2] if i > 1 and ws[i - 2].part == w.part else None
            between = prev.t in MARKERS | set(NO_TA) | {"no", "ku", "di"} or self._verb(prev.t)
            if prev.t in KEEP_NAN or before and before.t in KEEP_NAN and not between:
                return  # "e dos muchanan", "e último tres añanan": with e, both are said
        if number:
            add(i + 1, i + 2, bare, f"After a number there is no -nan: {w.o.lower()} {bare}.", "number_nan")
        elif w.t in ("un", "hopi", "algun", "kada", "kuantu"):
            what = {"un": "un is one", "kada": "kada means each one"}.get(w.t, f"{w.t} already says there are several")
            add(i + 1, i + 2, bare, f"{what[0].upper() + what[1:]}, so no -nan: {w.t} {bare}.", "number_nan")

    def _adjective(self, ws, i, w, nxt, two, prev, add):
        if w.t in ("un", "e", "mi", "bo", "su") and nxt and two and nxt.t in AFTER:
            noun = two.t if self._noun(two.t) else (self._plural(two.t) and two.t)
            if noun and "adjective" not in self._pos(two.t) and not (self._verb(two.t) and w.t in PERSON):
                add(i + 1, i + 3, f"{two.o} {nxt.t}", f"The describing word comes after the thing: {two.o} {nxt.t}.", "adjective")

    def _question(self, ws, i, w, nxt, two, prev, add):
        if w.t in QUESTION and nxt and nxt.t in ("ta", "a", "tabata") and two and two.t in PERSON - {"e"} and i + 3 < len(ws):
            verb = ws[i + 3]
            if verb.part == w.part and verb.t not in MARKERS and self._verb(verb.t) and not self._noun(verb.t):
                add(i + 1, i + 3, f"{two.t} {nxt.t}", f"After {w.t} the order stays the same as in a normal sentence: {w.t} {two.t} {nxt.t} {verb.t}.", "question")
        if w.t == "unda" and nxt and nxt.t in ("ta", "tabata") and two and two.t in PERSON | {"su", "un"}:
            rest = [x for x in ws[i + 2:] if x.part == w.part]  # what is being looked for, up to the end
            if 1 < len(rest) < 7 and not any(x.t in MARKERS | set(NO_TA) | {"ku"} for x in rest):
                add(i + 1, i + 2 + len(rest), f"{' '.join(x.o for x in rest)} {nxt.t}", f"First what you're looking for, {nxt.t} last: Unda {' '.join(x.o for x in rest)} {nxt.t}?", "question")

    def _lo_first(self, ws, i, w, nxt, two, prev, add):
        """"Lo nos bai": lo goes before mi and bo only."""
        if w.t == "lo" and nxt and nxt.t in ("nos", "nan", "boso") and two and (two.t == "no" or two.t in MARKERS | set(NO_TA) or self._verb(two.t)):
            add(i, i + 2, f"{nxt.t} lo", f"lo comes first only with mi and bo: lo mi, lo bo, but {nxt.t} lo.", "lo_first")

    def _doubled(self, ws, i, w, nxt, two, prev, add):
        pair = (w.t, nxt.t if nxt else "")
        if pair in {("ta", "a"), ("ta", "tabata"), ("a", "tabata"), ("tabata", "a"), ("a", "ta")} and two and self._verb(two.t) and prev and prev.t in PERSON | {"el"}:
            keep = "tabata" if "tabata" in pair else "a"
            add(i, i + 2, keep, f"One of the two is enough: {pair[0]} and {pair[1]} both set the time. Use {keep} for the past.", "doubled")

        elif pair in {("a", "ta"), ("a", "tabata")} and two and prev:
            if prev.t == "el":
                add(i - 1, i + 2, "e tabata", "Was is one word: tabata, without a. And el goes back to e.", "doubled")
            elif prev.t in PERSON | {"no"}:
                add(i, i + 2, "tabata", "Was is one word: tabata, without a.", "doubled")

    def _between(self, ws, i, w, nxt, two, prev, add):
        """Words that slip in where two verbs should stand together."""
        if not (nxt and two and self._plain_verb(two.t)):
            if w.t == "sin" and nxt and nxt.t.endswith("ndo") and (v := self._from_ndo(nxt.t)):
                add(i + 1, i + 2, v, f"After sin the verb stands bare: sin {v}.", "between")
            return
        if w.t == "bai" and nxt.t == "a" and prev and prev.t in ("ta", "ke", "mester", "por"):
            add(i, i + 2, "bai", f"Nothing goes between bai and the next verb: bai {two.t}.", "between")
        elif w.t == "bai" and nxt.t == "ta" and prev and prev.t in PERSON and prev.first:
            add(i, i + 2, "ta bai", f"One ta, then bai, then the verb: ta bai {two.t}.", "between")
        elif w.t == "ban" and nxt.t == "ta":
            add(i, i + 2, "ban", f"ban already says let's: ban {two.t}.", "between")
        elif w.t == "sin" and nxt.t == "ta":
            add(i, i + 2, "sin", f"After sin the verb stands bare: sin {two.t}.", "between")
        elif w.t == "bolbe" and nxt.t in ("a", "ta") and prev and prev.t in PERSON:
            add(i, i + 2, f"{nxt.t} bolbe", f"{nxt.t} comes first, then bolbe, then the verb: {nxt.t} bolbe {two.t}.", "between")
        elif w.t == "tin" and nxt.t == "ta" and prev and prev.t in PERSON:
            add(i, i + 2, "tin ku", f"\"Have to\" is tin ku, and then the verb: tin ku {two.t}.", "between")

    def _object_first(self, ws, i, w, nxt, two, prev, add):
        """"Mi ta bo yuda": the one who gets the help comes after the verb."""
        if w.t in ("ta", "a", "tabata") and nxt and nxt.t in PERSON - {"e"} and two and self._plain_verb(two.t) and prev and prev.t in PERSON | {"el"}:
            after = ws[i + 3].t if i + 3 < len(ws) and ws[i + 3].part == w.part else ""
            if after not in MARKERS and prev.t != nxt.t:
                add(i + 1, i + 3, f"{two.t} {nxt.t}", f"The person it is done to comes after the verb: {two.t} {nxt.t}.", "object")

    def _accent(self, ws, i, w, nxt, two, prev, add):
        """"Mi a trahá": with an accent at the end it is the finished thing (hasí = made), not the doing."""
        if not (nxt and prev and prev.t in PERSON | {"el"}):
            return
        plain = self.d.plain_of_done(nxt.t) or nxt.t
        if w.t == "a" and plain != nxt.t and self._verb(plain) and not self._verb(nxt.t):
            add(i + 1, i + 2, plain, f"After a the verb has no accent at the end: {plain}. {nxt.t} describes a thing that is done.", "accent")
        elif w.t == "ta" and nxt.t == "kansa" and two is None:
            add(i + 1, i + 2, "kansá", "Tired is kansá, with an accent. kansa is the verb.", "accent")
        elif w.t in ("ta", "tabata") and plain != nxt.t and plain in DOES and prev.t in ("mi", "bo", "nos", "boso"):
            add(i + 1, i + 2, plain, f"What you do has no accent at the end: {plain}. {nxt.t} is about the thing it was done to.", "accent")

    def _link(self, ws, i, w, nxt, two, prev, add):
        """The little words that join: e hende ku ..., hopi mas ..., and -ndo with its ta."""
        if w.t == "ken" and prev and self._noun(prev.t) and nxt and nxt.t in ("ta", "a", "tabata") and ws[0].t not in QUESTION and i > 1:
            add(i, i + 1, "ku", f"Who, that and which are all ku here: {prev.t} ku {nxt.t} ...", "ku")
        elif w.t == "mas" and nxt and nxt.t in ("hopi", "muchu") and two and "adjective" in self._pos(two.t):
            add(i, i + 2, f"{nxt.t} mas", f"Much more is {nxt.t} mas, in that order.", "hopi_mas")
        elif w.t in PERSON and w.first and nxt and nxt.t.endswith("ndo") and self._from_ndo(nxt.t):
            add(i, i + 2, f"{w.t} ta {nxt.t}", f"-ndo still needs ta: {w.t} ta {nxt.t}.", "ndo")

    def _last_word(self, ws, i, w, nxt, two, prev, add):
        if nxt is not None or prev is None:
            return
        if w.abbr or w.o == "E":
            return
        if w.t == "e" and prev.t in LITTLE:
            add(i, i + 1, "dje", f"After {prev.t}, e becomes dje: {prev.t} dje.", "dje")
        elif w.t == "e" and prev.t == "pa":
            add(i - 1, i + 1, "p'é", "pa and e melt together: p'é.", "dje")
        elif w.t == "e" and prev.t == "ku":
            add(i - 1, i + 1, "kuné", "ku and e melt together: kuné.", "dje")
        elif w.t == "e" and self._verb(prev.t) and prev.t not in MARKERS and len(prev.t) > 3:
            glued = self._glued(prev.t)
            add(i - 1, i + 1, glued, f"After a verb, e is glued on: {glued}.", "glued")
        elif w.t == "muchu" and prev.t not in ("ku",):
            add(i, i + 1, "hopi", "At the end it's hopi (a lot). muchu is \"too\" and needs a word after it: muchu karu.", "muchu")

    def _opener(self, ws, i, w, nxt, two, prev, add):
        if not w.first or i + 1 >= len(ws) or ws[i + 1].part == w.part:
            return  # only "Si, ..." and "No, ...": a word on its own before a comma
        if w.t == "si" and ws[i + 1].t in PERSON | {"danki", "tin", "klaro", "dushi", "mama", "tata", "ta"}:
            add(i, i + 1, "sí", "Yes is sí, with an accent. si is \"if\".", "si")

    def _mester_di(self, ws, i, w, nxt, two, prev, add):
        """"Mi mester un outo": to need a thing is mester di; mester alone is for things to do."""
        if w.t != "mester" or not nxt or not prev or not (prev.t in PERSON | {"no"} or prev.o[:1].isupper() or self._noun(prev.t)):
            return
        e = self.d.entries.get(nxt.t)
        known = e is not None and e.level is not None and self._noun(nxt.t) and not self._verb(nxt.t) and nxt.t not in ("pa", "manera", "ser", "regla")
        thing = nxt.t in ("un", "su", "hopi") or nxt.t in NUMBERS or nxt.t.isdigit() or known
        if thing and not (two and (two.t in MARKERS | set(NO_TA) | {"ku"} or self._plain_verb(two.t) and nxt.t not in ("un", "su"))):
            add(i, i + 1, "mester di", f"To need something is mester di: mester di {nxt.o}. Without di it means \"must\", and a verb follows.", "mester_di")
        elif nxt.t == "di" and two and self._plain_verb(two.t) and not self._noun(two.t) and two.t not in PERSON:
            add(i, i + 2, "mester", f"Must do is mester with the verb right after it: mester {two.t}. mester di goes with things.", "mester_di")

    def _to_place(self, ws, i, w, nxt, two, prev, add):
        """"Mi ta bai na skol": going to school, home or into town takes no na."""
        if w.t in ("bai", "ban", "bolbe") and nxt and nxt.t == "na" and two and two.t in PLACES:
            after = ws[i + 3] if i + 3 < len(ws) and ws[i + 3].part == w.part else None
            if not (after and after.t in ("di", "ku", "pa")):
                add(i, i + 3, f"{w.t} {two.o}", f"You go there without na: {w.t} {two.o}. na is for being there: na {two.o}.", "to_place")

    def _have(self, ws, i, w, nxt, two, prev, add):
        """"Mi ta hamber", "Mi ta 30 aña": hunger, sleep, fear and years are things you have."""
        if w.t not in ("ta", "tabata") or not nxt or not prev or prev.t not in PERSON | {"no"}:
            return
        who = prev.t if prev.t != "no" else ws[i - 2].t if i > 1 else ""
        have = "tin" if w.t == "ta" else "tabatin"
        what = two if nxt.t in VERY and two else nxt
        if who in PERSON and what.t in HAVE and not (who in ("e", "nan") and what.t in ("friu", "kalor")):
            last = ws.index(what) + 1
            if last == len(ws) or ws[last].part != w.part or not self._noun(ws[last].t):
                add(i, i + 1, have, f"{HAVE[what.t][0].upper() + HAVE[what.t][1:]} is something you have, not something you are: {who} {have} {what.t}.", "have")
        elif who in PERSON and (nxt.t.isdigit() or nxt.t in NUMBERS) and two and two.t == "aña":
            if i + 3 >= len(ws) or ws[i + 3].part != w.part or ws[i + 3].t == "awor":
                add(i, i + 1, have, f"Your years are something you have: {who} {have} {nxt.o} aña.", "have")

    def _than(self, ws, i, w, nxt, two, prev, add):
        """"Mas grandi ke mi": than is ku."""
        if w.t in ("mas", "ménos") and nxt and two and two.t == "ke" and "adjective" in self._pos(nxt.t) and i + 3 < len(ws) and ws[i + 3].part == w.part:
            add(i + 2, i + 3, "ku", f"Than is ku: {w.t} {nxt.t} ku {ws[i + 3].o}.", "than")

    def _better(self, ws, i, w, nxt, two, prev, add):
        """"Esaki ta mas bon": better is mihó. "Mas bon dosente", more good teachers, is fine."""
        if w.t == "mas" and nxt and nxt.t == "bon" and (prev and prev.t in PERSON | {"su", "un"} or not (two and (self._noun(two.t) or self._plural(two.t)))):
            add(i, i + 2, "mihó", "Better is a word of its own: mihó.", "better")

    def _fish(self, ws, i, w, nxt, two, prev, add):
        if w.t == "piska" and prev and prev.t in ("kome", "kumpra", "bende", "kushina", "hasa", "un", "hopi", "ku"):
            add(i, i + 1, "piská", "The fish is piská, with an accent. piska is what the fisherman does.", "accent_word")

    # ------------------------------------------------------------------ the sentence as a whole
    def _no_marker(self, ws, add):
        """"Mi kome piská": when? A person and an action need ta, a or lo between them, at least in a main sentence."""
        for i, w in enumerate(ws):
            if not w.first or not (w.t in PERSON - {"e"}) or i + 1 >= len(ws) or ws[i + 1].part != w.part:
                continue
            v = ws[i + 1]
            if v.t in BARE or v.t.endswith("'é") or not self._verb(v.t) or self._noun(v.t) or "adjective" in self._pos(v.t):
                continue
            if i + 2 < len(ws) and ws[i + 2].part == w.part and ws[i + 2].t in MARKERS | set(NO_TA) | {"no"}:
                continue  # "mi studio ta ...": the word is a thing here
            add(i, i + 2, f"{w.t} ta {v.t}", f"When? Put ta (now, usually), a (it's done) or lo (later) with {v.t}: {w.t} ta {v.t}, {w.t} a {v.t}, "
                + (f"lo {w.t} {v.t}." if w.t in ("mi", "bo") else f"{w.t} lo {v.t}."), "no_marker")

    def _time(self, ws, add):
        """Yesterday with ta, tomorrow with a. Only in a sentence with one marker, so nothing else can explain it."""
        for part in {w.part for w in ws}:
            idx = [i for i, w in enumerate(ws) if w.part == part]
            marks = [i for i in idx if ws[i].t in MARKERS]
            words = {ws[i].t for i in idx}
            if len(marks) != 1 or words & {"ku", "si", "ora", "loke", "di", "for", "te", "pa", "desde"}:
                continue
            m = marks[0]
            if m == 0 or m + 1 >= len(ws):
                continue
            who, what = ws[m - 1], ws[m + 1]
            if ws[m].t == "ta" and words & {"ayera", "antayera"} and who.t in PERSON and not self._verb(what.t) and (what.t in ("na", "un") or "adjective" in self._pos(what.t)):
                add(m, m + 1, "tabata", f"Yesterday is over: was is tabata, not ta: {who.t} tabata {what.t}.", "time")
                continue
            if not self._verb(what.t) or what.t in ("ta", "tin"):
                continue
            if ws[m].t == "ta" and words & {"ayera", "antayera"}:
                if who.t == "e":
                    add(m - 1, m + 1, "el a", "Yesterday is over: use a, not ta. And e becomes el before a.", "time")
                else:
                    add(m, m + 1, "a", "Yesterday is over: use a (it happened) or tabata (it was going on), not ta.", "time")
            elif ws[m].t in ("a", "tabata") and words & FUTURE_TIME and who.t in PERSON | {"el"}:
                p = "e" if who.t == "el" else who.t
                add(m - 1, m + 1, f"lo {p}" if p in ("mi", "bo") else f"{p} lo", "Tomorrow is still to come: use lo, or ta.", "time")

    def _never(self, ws, add):
        """"Mi ta huma nunka": at the end, nunka keeps the no."""
        for i, w in enumerate(ws):
            last = i + 1 == len(ws) or ws[i + 1].part != w.part
            if w.t != "nunka" or not last:
                continue
            idx = [k for k in range(i) if ws[k].part == w.part]
            if not idx or any(ws[k].t in ("no", "n'", "ni", "niun", "o", "òf", "ku", "podisé", "kasi", "mas") for k in idx):
                continue
            m = next((k for k in idx if ws[k].t in ("ta", "a", "tabata", "tin", "ke", "por", "sa", "mester")), None)
            if m is not None and m > 0:
                who = "e" if ws[m - 1].t == "el" else None
                if who:
                    add(m - 1, m + 1, f"e no {ws[m].t}", "With nunka at the end, the no has to stay: e no a ... nunka.", "nunka")
                else:
                    add(m, m + 1, f"no {ws[m].t}", f"With nunka at the end, the no has to stay: no {ws[m].t} ... nunka.", "nunka")

"""The exercises about sentence structure: how a pattern works, not what a word means.

  notice     two to four short sentences side by side and a question about what changes between them
  rule       the explanation, after the learner has had a go
  judge      "Which one means: I want to eat?": the right sentence among ones built wrong, and why
  transform  "Say that you want to": the learner rebuilds a sentence the pattern's way
  pfill      the key word is taken out: choose it from words that would say something else
  build      the English is given: put the words in order
  say        the English is given: type the whole sentence
  write      a question about the learner's own life, answered with the pattern; the example answers the same question

The questions, the wrong sentences and the changes are written by hand, one set per pattern (grammar.yaml).
Tenses, no, -nan and the place of describing words can also be changed by rule (grammar.py), so there
the bank's sentences give new tasks each time.
"""

from __future__ import annotations

import re

from ..db import Episode
from ..dictionary import Sentence, words_of
from ..langpack import Item
from .grammar import transform_for, variants_for
from .patterns import Match

BUILD_MAX = 9  # words; longer sentences are too fiddly to put in order
MARKERS = ["ta", "a", "lo", "no", "tabata", "e"]
NO_GAP = {"n_contraction", "t_contraction", "ma_ba", "pk_contraction", "i_short", "reduplication"}  # the rest of the sentence would give the word away
KINDS = {
    "intro": ["notice", "judge", "pfill", "build"],
    "use": ["transform", "judge", "build", "pfill"],
    "review": ["transform", "judge", "build", "pfill"],
    "check": ["judge", "transform", "build", "pfill"],
    "retry": ["judge", "transform", "build", "pfill"],
}


class PatternTasks:
    """Mixed into Exercises, which brings the sentence bank, the costs and the tiles."""

    def _pattern_kinds(self, mode: str, forced: str | None) -> list[str]:
        kinds = list(KINDS[mode])
        if mode in ("use", "review", "check", "retry"):
            self.rng.shuffle(kinds)
        if forced:
            kinds = [forced] + ([] if forced in ("notice", "rule", "write") else [k for k in kinds if k != forced])
        return kinds

    def shows(self, pattern: str) -> tuple[str, str]:
        """One sentence that has the pattern in it, from its question; the other rows are there for the contrast."""
        look = (self.grammar.get(pattern) or {}).get("look") or [("", "")]
        for n, (pap, en) in enumerate(look):
            text = pap.replace("*", "")
            if self.patterns.find(pattern, Sentence(id=f"look:{pattern}:{n}", pap=text, en=en, source="grammar", words=words_of(text), authored=True)):
                return pap, en
        return tuple(look[-1])

    def _make_pattern(self, learner, it: Item, k: str, known: set[str], avoid: set[str], extra: dict) -> Episode | None:
        g = self.grammar.get(it.id) or {}
        shown = extra["shown"]
        level = self._level(learner)
        hits = [((self._cost(s, known, level, k) + shown.cost(s.id) + (1 if s.id in avoid else 0)), n, s, m)
                for n, (s, m) in enumerate(self.patterns.sentences_for(it.id))
                if s.en and (s.id not in avoid or k in ("rule", "write"))]  # an example may come back, a task may not
        hits.sort(key=lambda h: h[:2])
        sc = getattr(self, f"_p_{k}")(it, g, hits, known, avoid, shown)
        if sc is None:
            return None
        s, m, scene = sc
        base = {"pattern": True, "keys": m.keys if m else [], "span": [m.start, m.end] if m else [0, 0],
                "form": s.words[m.keys[0]] if m else it.form}
        return self._new_episode(learner, it, s, k, {**base, **scene}, extra)

    # ------------------------------------------------------------------ one kind each
    def _p_notice(self, it, g, hits, known, avoid, shown):
        if not g.get("look"):
            return None
        options = [g["right"], *g["wrong"]]
        self.rng.shuffle(options)
        if hits:
            _, _, s, m = hits[0]
        else:
            pap, en = g["look"][-1]
            s, m = self._made(f"g:{it.id}:look", pap.replace("*", ""), en), None
        return s, m, {"look": g["look"], "ask": g["ask"], "options": options, "answer": g["right"]}

    def _p_rule(self, it, g, hits, known, avoid, shown):
        if not g or not hits:
            return None
        # Three examples, with different key words where the pattern has them (mir'é, dun'é, bis'é).
        picks, seen = [], set()
        for h in [*hits[:12], *hits[:3]]:
            key = h[2].words[h[3].keys[0]]
            if len(picks) < 3 and h not in picks and (key not in seen or len(seen) >= len({x[2].words[x[3].keys[0]] for x in hits[:12]})):
                picks.append(h)
                seen.add(key)
        examples = [{"pap": s.pap, "en": s.en, "tokens": self._marked({"pap": s.pap, "keys": m.keys, "span": [m.start, m.end]})}
                    for _, _, s, m in picks]
        table = g.get("table") or [[p.replace("*", ""), en] for p, en in g.get("look", [])]
        return hits[0][2], hits[0][3], {"title": g.get("title", it.form), "rule": g.get("rule", ""), "table": table,
                                        "mistake": g.get("mistake", ""), "examples": examples}

    def _p_judge(self, it, g, hits, known, avoid, shown):
        tasks = []
        for n, j in enumerate(g.get("judge") or []):
            sid = f"g:{it.id}:judge:{n}"
            if sid not in avoid:
                tasks.append((0.1 * n + shown.cost(sid), sid, j))
        for cost, _, s, m in hits[:25]:
            if len(s.words) <= BUILD_MAX + 2 and (wrong := variants_for(it.id, s.pap, self.d)):
                tasks.append((0.15 + cost, s.id, (s, m, wrong)))
        if not tasks:
            return None
        _, sid, t = min(tasks, key=lambda x: x[0])
        if isinstance(t, dict):
            s = self._made(sid, t["right"], t["en"])
            m, wrong, why = self.patterns.find(it.id, s), list(t["wrong"]), t.get("why", "")
        else:
            (s, m, wrong), why = t, ""
        options = [s.pap, *wrong[:3]]
        self.rng.shuffle(options)
        return s, m, {"options": options, "answer": s.pap, "why": why}

    def _p_transform(self, it, g, hits, known, avoid, shown):
        tasks = []
        for n, (todo, source, target) in enumerate(g.get("change") or []):
            sid = f"g:{it.id}:change:{n}"
            if sid not in avoid:
                tasks.append((0.1 * n + shown.cost(sid), sid, {"instruction": todo, "source": source, "target": target}))
        for cost, _, s, m in hits[:25]:
            if len(s.words) <= BUILD_MAX and (t := transform_for(it.id, s.pap, self.d, self.rng)):
                tasks.append((0.15 + cost, s.id, t))
        if not tasks:
            return None
        _, sid, t = min(tasks, key=lambda x: x[0])
        s = self._made(sid, t["target"], "")
        have = set(s.words)
        # The words that have to go are the best wrong tiles; after them, words of the pattern's own kind.
        pool = [w for w in self._plain_words(t["source"]) if w.lower() not in have]
        fill = g.get("fill")
        pool += [w for w in (fill if isinstance(fill, list) else [x for v in (fill or {}).values() for x in v]) if w not in have] + MARKERS
        return s, self.patterns.find(it.id, s), {**t, **self._tiles_for(t["target"], pool)}

    def _p_pfill(self, it, g, hits, known, avoid, shown):
        if it.id in NO_GAP:
            return None
        for _, _, s, m in hits[:12]:
            keys = [i for i in m.keys if not isinstance(g.get("fill"), dict) or s.words[i] in g["fill"]]
            self.rng.shuffle(keys)
            for i in keys:
                options = self._fill_options(it, g, s, i)
                if len(options) >= 2:
                    options = [*options[:3], s.words[i]]
                    self.rng.shuffle(options)
                    return s, m, {"blank": i, "form": s.words[i], "answer": s.words[i], "options": options}
        return None

    def _p_build(self, it, g, hits, known, avoid, shown):
        for _, _, s, m in hits:
            if 2 <= len(s.words) <= BUILD_MAX:
                return s, m, self._tiles(s, known, it)
        return None

    def _p_say(self, it, g, hits, known, avoid, shown):
        return next(((s, m, self._said(s)) for _, _, s, m in hits if self._sayable(s, known)), None)

    def _p_write(self, it, g, hits, known, avoid, shown):
        asks = []
        for n, (ask, pap, en) in enumerate(g.get("own") or []):
            s = self._made(f"g:{it.id}:own:{n}", pap, en)
            asks.append((0.1 * n + shown.cost(s.id), n, ask, s))
        if not asks:
            return None
        _, _, ask, s = min(asks, key=lambda a: a[:2])
        return s, self.patterns.find_own(it.id, s), {"title": g.get("title", it.form), "own": ask, "example": s.pap, "example_en": s.en, "max_tries": 3}

    # ------------------------------------------------------------------ parts
    @staticmethod
    def _made(sid: str, pap: str, en: str) -> Sentence:
        """A sentence of the grammar file, in the shape the exercises work with."""
        return Sentence(id=sid, pap=pap, en=en, source="grammar", words=words_of(pap), authored=True)

    def _fill_options(self, it: Item, g: dict, s: Sentence, at: int) -> list[str]:
        """Words that fit the gap but say something else. Never one that would be just as right."""
        word = s.words[at]
        fill = g.get("fill")
        if isinstance(fill, dict):
            fill = fill.get(word)
        if fill:
            alike = {w for group in g.get("same") or [] if word in group for w in group}
            out = [w for w in fill if w != word and w not in alike]
            self.rng.shuffle(out)
            return out
        return self._forms_beside(it, word)

    def _forms_beside(self, it: Item, word: str) -> list[str]:
        """The same word in the shapes it could be confused with: mucha, muchanan; kushina, kushiná."""
        if it.id in ("plural_nan", "number_no_nan"):
            stem = word[:-3] if word.endswith("nan") and len(word) > 5 else word
            return [w for w in (stem, stem + "nan", stem + "s") if w != word]
        if it.id == "verb_e_contraction":
            verb = self._verb_of(word)
            return [f"{verb} mi", f"{verb} nan", f"{verb} nos"] if verb else []
        if it.id in ("participle", "gerund_ndo"):
            verb = self._verb_of(word)
            if not verb:
                return []
            ndo, done = self._ndo(verb), self.d.done_form(verb)
            # "Mi ta traha" also says "I'm working", so the plain verb is no wrong answer for -ndo.
            shapes = [done, f"a {verb}"] if it.id == "gerund_ndo" else [verb, ndo or f"a {verb}"]
            return [w for w in shapes if w and w != word]
        if it.id == "imperative":  # Bini!, not Ta bini!; for "No bini!" the no itself is the question
            return ["ta", "lo"] if word == "no" else [f"ta {word}", f"a {word}"]
        if it.id == "bare_verbs":
            return [f"ta {word}", f"lo {word}"]
        if it.id == "verb_subject":
            return [w for w in (self._ndo(word), f"ta {word}", f"a {word}") if w]
        if it.id == "do_doer":
            verb = self.patterns.verb_of_doer(word)
            return [w for w in (verb, self._ndo(verb), f"a {verb}") if w] if verb else []
        if it.id == "mente_adverb":
            plain = self._plain_of_mente(word)
            return [plain, f"mas {plain}"] if plain else []
        out = self.pool.contrast(word)
        self.rng.shuffle(out)
        return out

    def _ndo(self, verb: str) -> str | None:
        """traha -> trahando, kome -> komiendo, if that form exists."""
        d, stem = self.d.entries, verb[:-1]
        return next((w for w in (verb + "ndo", stem + "iendo", stem + "endo") if w in d or self.pack._accepted(w)), None)

    def _plain_of_mente(self, word: str) -> str | None:
        """normalmente -> normal, probablemente -> probabel, kompletamente -> kompletu."""
        stem = word.removesuffix("mente")
        tries = [stem, re.sub(r"ble$", "bel", stem), stem[:-1] + "u", stem[:-1] + "o"]
        return next((w for w in tries if (e := self.d.entries.get(w)) and "adjective" in e.pos), None)

    def _verb_of(self, word: str) -> str | None:
        """The plain verb behind mir'é, kushiná or trahando."""
        def is_verb(w: str) -> bool:
            e = self.d.entries.get(w)
            return bool(e and "verb" in e.pos)
        if word.endswith("'é"):
            return next((word[:-2] + v for v in "aeiou" if is_verb(word[:-2] + v)), None)
        if word.endswith("ndo"):
            for stem in (word[:-3], re.sub(r"i?endo$", "", word)):
                for w in (stem, stem + "e", stem + "i", stem + "a"):
                    if is_verb(w):
                        return w
            return None
        if word.endswith("ié") and is_verb(word[:-1]):  # hasié: a verb in -i keeps its i
            return word[:-1]
        return self.d.plain_of_done(word)

    def _look_rows(self, sc: dict) -> list[dict]:
        """The sentences of a notice question as tokens, with the *marked* part flagged."""
        rows = []
        for pap, en in sc.get("look", []):
            tokens, on = [], False
            for part in pap.split("*"):
                tokens += [{**t, "mark": True} if on else t for t in self._plain(part)]
                on = not on
            rows.append({"tokens": tokens, "en": en})
        return rows


__all__ = ["PatternTasks", "KINDS", "BUILD_MAX", "Match"]

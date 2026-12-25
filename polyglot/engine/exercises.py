"""The lesson exercises: every one is built on a sentence, so a word is always met in use.

On top of the three offline tasks (spot, meaning, gap) a lesson can use:

  pick       a word is marked in a sentence: choose what it means           (first meeting, no English)
  translate  a Papiamentu sentence: choose the English that matches it      (whole-sentence reading)
  fill       a word is taken out: choose it from four                       (second meeting)
  build      the English is given: put the Papiamentu words in order        (writing, word order)
  notice     a grammar pattern is marked: choose what it does               (first meeting of a pattern)
  pfill      the key of a grammar pattern is taken out: choose it           (using a pattern)
  rule       the pattern explained: title, rule, a small table, examples    (after the learner has had a go)
  judge      "Which one says: I ate fish?": the sentence among changed ones (the rule, by contrast)
  transform  "Say it in the past": rebuild the sentence with another marker  (using the rule)
  write      "Write your own sentence with ta + verb": typed, checked for   (making your own)
             spelling and for the pattern, offline

Choosing from options counts for less than writing or typing, as everywhere in the app.
"""

from __future__ import annotations

import random
import re

from sqlalchemy.orm import Session

from ..config import Settings
from ..db import Episode, Learner, StudySession, utcnow
from ..dictionary import Dictionary, Sentence, words_of
from ..langpack import Item, LanguagePack, _bare
from .offline import OfflinePractice
from .grammar import load_grammar, transform_for, variants_for
from .orders import fit_case, orders
from .patterns import load_patterns, _orig_words

CHOICE = {"pick", "translate", "fill", "notice", "pfill", "judge"}
TILES = {"build", "transform"}
WITH_HELP = {"pick", "meaning", "translate", "gap", "fill", "pfill", "notice"}  # untaught words can be tapped for their meaning
CREDIT = {"spot": 0.6, "gap": 0.9, "pick": 0.35, "translate": 0.35, "fill": 0.5, "build": 0.8, "notice": 0.5, "pfill": 0.6,
          "judge": 0.5, "transform": 0.8, "write": 0.9}
MARKERS = ["ta", "a", "lo", "tabata", "no", "ku", "pa", "di", "na", "mas", "e", "el", "ya", "kaba", "si", "ora", "tin",
           "bai", "bini", "laga", "sin", "otro", "nunka", "ni", "sea", "òf", "asina", "komo", "maske", "ounke"]
BUILD_MAX = 9  # words; longer sentences are too fiddly to put in order


class Exercises(OfflinePractice):
    def __init__(self, db: Session, pack: LanguagePack, dictionary: Dictionary, settings: Settings,
                 rng: random.Random | None = None, pack_name: str = "papiamentu_cw"):
        super().__init__(db, pack, dictionary, settings, rng, pack_name)
        self.patterns = load_patterns(dictionary, pack_name)
        self.grammar = load_grammar(pack_name)
        self.session_id: int | None = None  # set by the lesson runner: episodes go into the lesson's session

    def _session(self, learner: Learner) -> StudySession:
        if self.session_id:
            ss = self.db.get(StudySession, self.session_id)
            if ss:
                ss.ended_at = utcnow()
                return ss
        return super()._session(learner)

    # ------------------------------------------------------------------ building
    def make(self, learner: Learner, item_id: str, mode: str, known: set[str], avoid: set[str], extra: dict | None = None) -> Episode | None:
        """One exercise for an item. mode: intro | use | review | check | retry."""
        it = self.pack.items[item_id]
        lvl = learner.level or 0
        forced = (extra or {}).get("kind")
        if it.kind == "pattern":
            kinds = {"intro": ["notice", "pfill"], "use": ["transform", "judge", "build", "pfill"],
                     "review": ["transform", "judge", "build", "pfill", "notice"],
                     "check": ["judge", "transform", "build", "pfill"], "retry": ["judge", "build", "pfill", "notice"]}[mode]
            if mode in ("use", "review", "check"):
                self.rng.shuffle(kinds)
            if forced:
                kinds = [forced] + ([] if forced in ("rule", "write") else [k for k in kinds if k != forced])
        else:
            if mode == "intro":
                kinds = ["spot", "pick", "translate", "meaning"] if self.rng.random() < 0.6 else ["pick", "spot", "translate", "meaning"]
            elif mode in ("use", "retry"):
                kinds = ["fill", "build", "gap"] if lvl < 3 else ["fill", "build", "gap", "meaning"]
                self.rng.shuffle(kinds)
            elif mode == "check":
                kinds = ["gap", "build", "meaning"]
                self.rng.shuffle(kinds)
                kinds += ["fill", "translate"]
            else:
                kinds = ["gap", "build", "meaning", "translate", "fill"]
                self.rng.shuffle(kinds)
        for k in kinds:
            ep = self._make_kind(learner, it, k, known, avoid, extra or {})
            if ep is not None:
                return ep
        return None

    def _make_kind(self, learner, it: Item, k: str, known, avoid, extra) -> Episode | None:
        lvl = learner.level or 0
        if it.kind == "pattern":
            hits = [(s, m) for s, m in self.patterns.sentences_for(it.id) if s.id not in avoid and s.en]
            if not hits:
                return None
            if k == "build":
                hits = [(s, m) for s, m in hits if s.en and 2 <= len(s.words) <= BUILD_MAX]
            elif k in ("notice", "rule", "write"):
                hits = [(s, m) for s, m in hits if s.en] or hits
            elif k == "judge":
                hits = [(s, m) for s, m in hits if s.en and len(s.words) <= BUILD_MAX + 2 and variants_for(it.id, s.pap, self.d)]
            elif k == "transform":
                hits = [(s, m) for s, m in hits if len(s.words) <= BUILD_MAX and transform_for(it.id, s.pap, self.d, self.rng)]
            if k == "rule" and it.id not in self.grammar:
                return None
            if not hits:
                return None
            recent = extra.get("recent") or {}
            s, m = min(hits, key=lambda h: self._cost(h[0], known, lvl, k) + self._seen_cost(recent, h[0].id))
            keys = [s.words[i] for i in m.keys]
            scene = {"pattern": True, "keys": m.keys, "span": [m.start, m.end], "form": keys[0]}
            if k == "notice":
                scene["options"] = self._pattern_options(it)
                scene["answer"] = it.gloss
            elif k == "pfill":
                scene["blank"] = m.keys[0]
                scene["answer"] = keys[0]
                scene["options"] = self._marker_options(it, keys[0])
            elif k == "build":
                scene.update(self._tiles(s, known, it))
            elif k == "rule":
                g = self.grammar[it.id]
                ex = sorted((h for h in hits if h[0].en), key=lambda h: self._cost(h[0], known, lvl, k))[:3]
                scene.update({"title": g.get("title", it.form), "rule": g.get("rule", ""), "table": g.get("table") or [],
                              "mistake": g.get("mistake", ""),
                              "examples": [{"pap": x.pap, "en": x.en, "tokens": self._marked({"pap": x.pap, "keys": mm.keys, "span": [mm.start, mm.end]})}
                                           for x, mm in ex]})
            elif k == "judge":
                opts = [s.pap] + variants_for(it.id, s.pap, self.d)[:3]
                self.rng.shuffle(opts)
                scene.update({"options": opts, "answer": s.pap})
            elif k == "transform":
                t = transform_for(it.id, s.pap, self.d, self.rng)
                scene.update({"instruction": t["instruction"], "source": t["source"], "target": t["target"]})
                scene.update(self._tiles_for(t["target"], extra_pool=["ta", "a", "lo", "no", "tabata", "el", "e"]))
            elif k == "write":
                g = self.grammar.get(it.id, {})
                scene.update({"title": g.get("title", it.form), "example": s.pap, "example_en": s.en, "max_tries": 2})
            return self._new_episode(learner, it, s, k, scene, extra)
        uses = [u for u in self.pool.uses(it.id) if u.s.en and u.s.id not in avoid]
        if k == "build":
            uses = [u for u in uses if 2 <= len(u.s.words) <= BUILD_MAX]
        elif k == "spot":
            uses = [u for u in uses if self._cue(it, u.s) and len(set(u.s.words) - set(words_of(u.form))) >= 2]
        elif k in ("fill", "gap"):
            uses = [u for u in uses if len(u.s.words) > len(u.at)] or uses
        if not uses:
            return None
        recent = extra.get("recent") or {}
        cost = lambda u: (self._cost(u.s, known, lvl, k) + self._seen_cost(recent, u.s.id) - (0.15 if u.own else 0)
                          + (0.4 if len(u.at) > len(words_of(u.form)) else 0))
        uses.sort(key=cost)
        u = uses[0]
        s, form = u.s, u.form
        scene: dict = {"form": form, "at": list(u.at)}
        if k == "spot":
            scene["cue"] = self._cue(it, s)
        elif k == "pick":
            scene["options"] = self._meaning_options(it, form, known, extra.get("mates", []))
            scene["answer"] = it.gloss
            second = next((x for x in uses[1:4] if x.form == form and len(x.s.words) > 1), None)
            if second:  # the same word in a second sentence: two contexts to work it out from
                scene["second"] = {"pap": second.s.pap, "en": second.s.en, "at": list(second.at), "form": second.form}
                scene["also"] = [second.s.id]
        elif k == "fill":
            scene["options"] = self._word_options(it, form, known, extra.get("mates", []), set(s.words))
            scene["answer"] = form
        elif k == "translate":
            opts = self._translation_options(s)
            if len(opts) < 3:
                return None
            scene["options"] = opts
            scene["answer"] = s.en
        elif k == "build":
            scene.update(self._tiles(s, known, it))
        return self._new_episode(learner, it, s, k, scene, extra)

    def _cost(self, s: Sentence, known: set[str], level: float, kind: str = "") -> float:
        """Short sentences made of words the learner has met. Real text (news, government) only for reading,
        once the learner is ready for it; writing and grammar stay with the course's own plain sentences."""
        target_len = 5 + 1.5 * min(level, 6)
        unknown = sum(1 for w in s.words if not self._is_known(w, known))
        c = unknown / max(1, len(s.words)) + 0.05 * max(0, len(s.words) - target_len)
        if s.level is not None and s.level > level + 1.5:
            c += 0.3
        if not s.authored:
            c += 1.2 if kind not in ("translate", "meaning", "spot", "pick") else 0.9 if level < 5 else 0.35 if level < 7 else 0.05
        return c + self.rng.random() * 0.15

    @staticmethod
    def _is_known(w: str, known: set[str]) -> bool:
        return w in known or (w.endswith("nan") and w[:-3] in known)

    def _new_episode(self, learner, it: Item, s: Sentence, k: str, scene: dict, extra: dict) -> Episode:
        ss = self._session(learner)
        base = {"type": k, "sentence": s.id, "pap": s.pap, "en": s.en, "source": s.origin, "authored": s.authored,
                "tries": 0, "answered": False, "max_tries": 1 if k in CHOICE else 2, "mode": extra.get("mode", "")}
        base.update(scene)
        if k == "rule":
            base["max_tries"] = 0
        if extra.get("met") is not None and k in WITH_HELP:
            texts = [s.pap] + ([scene["second"]["pap"]] if scene.get("second") else [])
            base["help"] = self._word_help(texts, scene, extra["met"])
        ep = Episode(session_id=ss.id, learner_id=learner.id, item_id=it.id, kind="lesson", step=k, scene=base)
        self.db.add(ep)
        self.db.flush()
        return ep

    def _word_help(self, texts: list[str], scene: dict, met: set[str]) -> dict[str, str]:
        """What the words mean that the course has not taught yet, for a tap on them. Never the word being asked."""
        target = set(words_of(scene.get("form", "")))
        out: dict[str, str] = {}
        for text in texts:
            origs, breaks, _ = _orig_words(text)
            for i, w in enumerate(origs):
                lw = w.lower()
                if lw in out or lw in target or self._is_known(lw, met) or (w[:1].isupper() and i > 0 and i not in breaks):
                    continue
                e = self.d.lookup_brief(lw)
                if e:
                    out[lw] = e
        return out

    @staticmethod
    def _with_help(tokens: list[dict], sc: dict) -> list[dict]:
        help_ = sc.get("help") or {}
        if not help_:
            return tokens
        return [{**t, "help": help_[t["t"].lower()]} if not t.get("target") and not t.get("gap") and t["t"].lower() in help_ else t
                for t in tokens]

    # ------------------------------------------------------------------ options
    def _word_options(self, it: Item, form: str, known: set[str], mates: list[str], present: set[str]) -> list[str]:
        picks = self._rivals(it, form, 3, known, mates, skip=present)
        opts = list(dict.fromkeys([f for _, f in picks] + [form]))
        self.rng.shuffle(opts)
        return opts

    def _meaning_options(self, it: Item, form: str, known: set[str], mates: list[str]) -> list[str]:
        opts = list(dict.fromkeys([o.gloss for o, _ in self._rivals(it, form, 3, known, mates)] + [it.gloss]))
        self.rng.shuffle(opts)
        return opts

    def _marker_options(self, it: Item, answer: str) -> list[str]:
        variants = []
        if answer.endswith("nan") and len(answer) > 5:
            variants.append(answer[:-3])
        elif answer in self.d.entries and "noun" in self.d.entries[answer].pos:
            variants.append(answer + "nan")
        pool = [w for w in self.patterns.key_words(it.id) | set(MARKERS) if w != answer and w not in variants]
        self.rng.shuffle(pool)
        opts = list(dict.fromkeys(variants + pool))[:3] + [answer]
        self.rng.shuffle(opts)
        return opts

    def _pattern_options(self, it: Item) -> list[str]:
        pool = [o for o in self.pack.items.values() if o.kind == "pattern" and o.id != it.id and abs(o.difficulty - it.difficulty) <= 3]
        picks = self.rng.sample(pool, min(3, len(pool)))
        opts = [o.gloss for o in picks] + [it.gloss]
        self.rng.shuffle(opts)
        return opts

    def _translation_options(self, s: Sentence) -> list[str]:
        """Two wrong translations from sentences of about the same length and level, sharing words if possible."""
        cands = [x for x in self.d.sentences if x.en and x.id != s.id and x.authored == s.authored and abs(len(x.words) - len(s.words)) <= 2]
        if len(cands) < 2:
            return []
        overlap = lambda x: len(set(x.words) & set(s.words))
        cands.sort(key=lambda x: (-overlap(x), self.rng.random()))
        picks = cands[:6]
        self.rng.shuffle(picks)
        opts = list(dict.fromkeys([x.en for x in picks if x.en != s.en][:2] + [s.en]))
        self.rng.shuffle(opts)
        return opts

    def _plain_words(self, text: str) -> list[str]:
        """The words for the tiles: lower case where only the start of a sentence made it a capital."""
        words, breaks, _ = _orig_words(text)
        return [w.lower() if (i == 0 or i in breaks) and self.pack._accepted(w.lower()) and not (i + 1 < len(words) and i + 1 not in breaks
                and w.lower() in ("shon", "mener") and words[i + 1][:1].isupper()) else w for i, w in enumerate(words)]

    def _tiles_for(self, text: str, extra_pool: list[str]) -> dict:
        """Tiles for a sentence that isn't in the bank (a changed one): its words plus two wrong markers."""
        words = self._plain_words(text)
        pool = [w for w in extra_pool if w not in {x.lower() for x in words}]
        self.rng.shuffle(pool)
        tiles = words + pool[:2]
        self.rng.shuffle(tiles)
        return {"tiles": tiles, "order": words, "orders": orders(text, words)}

    def _tiles(self, s: Sentence, known: set[str] | None = None, it: Item | None = None) -> dict:
        """The sentence's words, plus two that could be mistaken for one of them: another little word, another
        word of the same sort. A random word from nowhere would be no choice at all."""
        words = self._plain_words(s.pap)
        have = {w.lower() for w in words}
        pool: list[str] = []
        for w in self.rng.sample(sorted(have), len(have)):
            fam = [f for f in self.pool.contrast(w) if " " not in f and f not in have and (known is None or f in known)]
            if fam:
                pool.append(self.rng.choice(fam))
        if it is not None and it.kind != "pattern" and self._forms(it):
            pool += [f for _, f in self._rivals(it, self._forms(it)[0], 2, known, skip=have) if " " not in f]
        extra: list[str] = []
        for w in dict.fromkeys(pool):
            if w not in have and not any(self.pool.alike(w, x) for x in have) and len(extra) < (2 if len(words) > 2 else 1):
                extra.append(w)
        alt = [self._plain_words(a) for a in s.alt]
        tiles = words + extra
        self.rng.shuffle(tiles)
        return {"tiles": tiles, "order": words, "orders": orders(s.pap, words) + alt}

    # ------------------------------------------------------------------ showing
    def public(self, ep: Episode) -> dict:
        sc = ep.scene
        k = sc["type"]
        if k in ("spot", "meaning", "gap"):
            out = self._public(ep)
            out["source"] = sc["source"]
            out["authored"] = sc.get("authored", False)
            out["choice"] = False
            out["tokens"] = self._with_help(out["tokens"], sc)
            return out
        it = self.pack.items[ep.item_id]
        tokens = self._marked(sc) if sc.get("pattern") else self._tokens(sc["pap"], sc["form"], sc.get("at"))
        english = ""
        second = None
        if k == "pick":
            shown, prompt = tokens, "What does the marked word mean here?"
            if sc.get("second"):
                x = sc["second"]
                second = self._with_help(self._tokens(x["pap"], x["form"], x["at"]), sc)
                prompt = "The same word in two sentences. What does it mean?"
        elif k == "translate":
            shown, prompt = [{"t": t["t"]} for t in tokens], "Which English matches this sentence?"
        elif k == "fill":
            shown = [{"t": "_____", "gap": True} if t.get("target") else {"t": t["t"]} for t in tokens]
            prompt, english = "Which word goes in the gap?", sc["en"]
        elif k == "notice":
            shown, prompt, english = tokens, "What does the marked part do here?", sc["en"]
        elif k == "pfill":
            shown = self._marked(sc, blank=True)
            prompt, english = "Which word goes in the gap?", sc["en"]
        elif k == "build":
            shown, prompt, english = [], "Put the words in order to say this in Papiamentu.", sc["en"]
        elif k == "rule":
            shown, prompt, english = [], sc["title"], ""
        elif k == "judge":
            shown, prompt, english = [], "Which one means this?", sc["en"]
        elif k == "transform":
            shown = self._plain(sc["source"])
            prompt, english = sc["instruction"], ""
        elif k == "write":
            shown, prompt, english = [], f"Write your own sentence with {it.form}.", ""
        else:
            shown, prompt = tokens, ""
        hidden_opts = set(sc.get("removed", []))
        return {
            "id": ep.id, "type": k, "item": it.id, "level": it.difficulty, "prompt": prompt,
            "tokens": self._with_help(shown, sc), "second": second,
            "english": english, "clue": None, "source": sc["source"], "authored": sc.get("authored", False),
            "options": [o for o in sc.get("options", []) if o not in hidden_opts] if k in CHOICE else None,
            "tiles": sc.get("tiles") if k in TILES else None, "placed": sc.get("placed", []),
            "choice": k in CHOICE, "rung": ep.hint_rung, "max_rungs": len(self._ladder(k)), "pattern": bool(sc.get("pattern")),
            "new": sc.get("mode") == "intro",
            "rule": {"title": sc["title"], "text": sc["rule"], "table": sc["table"], "mistake": sc["mistake"],
                     "examples": sc["examples"]} if k == "rule" else None,
            "write": {"title": sc["title"], "example": sc.get("example") if ep.hint_rung else None} if k == "write" else None,
            "gloss": it.gloss if k in ("write", "transform", "judge") else None,
        }

    @staticmethod
    def _plain(text: str) -> list[dict]:
        from ..dictionary import TOKEN
        return [{"t": t} for t in TOKEN.findall(text)]

    def _marked(self, sc: dict, blank: bool = False) -> list[dict]:
        """Tokens of the sentence with the pattern's span marked (and its key blanked)."""
        from ..dictionary import TOKEN, WORDLIKE

        keys = set(sc.get("keys", []))
        a, b = sc.get("span", [0, 0])
        out, wi = [], -1
        for t in TOKEN.findall(sc["pap"]):
            if WORDLIKE.match(t):
                wi += 1
                if blank and wi == sc.get("blank"):
                    out.append({"t": "_____", "gap": True})
                else:
                    out.append({"t": t, **({"target": True} if wi in keys else {}), **({"span": True} if a <= wi < b else {})})
            else:
                out.append({"t": t, **({"span": True} if a <= wi < b - 1 and wi >= a else {})})
        return out

    # ------------------------------------------------------------------ hints and answers
    def _ladder(self, kind: str) -> list[str]:
        if kind in CHOICE:
            return ["fifty", "reveal"]
        if kind in TILES:
            return ["first", "reveal"]
        if kind == "write":
            return ["example", "reveal"]
        if kind == "rule":
            return []
        return super()._ladder(kind)

    def hint(self, learner: Learner, ep: Episode) -> dict:
        sc = dict(ep.scene)
        k = sc["type"]
        if k not in CHOICE and k not in TILES and k not in ("write", "rule"):
            return super().hint(learner, ep)
        ladder = self._ladder(k)
        if sc.get("answered") or ep.hint_rung >= len(ladder):
            return {"hint": None}
        step = ladder[ep.hint_rung]
        ep.hint_rung += 1
        ep.max_rung = max(ep.max_rung, ep.hint_rung)
        out: dict = {"rung": ep.hint_rung, "step": step}
        if step == "fifty":
            wrong = [o for o in sc.get("options", []) if o != sc["answer"]]
            gone = self.rng.sample(wrong, max(0, len(wrong) - 1))
            sc["removed"] = gone
            out["removed"] = gone
            out["text"] = "Two of them can't be right. They're gone."
        elif step == "example":
            out["example"] = sc["example"]
            out["text"] = f"Here's one: {sc['example']} ({sc['example_en']}). Now make your own, change a word or two."
        elif step == "first":
            n = max(1, len(sc["order"]) // 2)
            sc["placed"] = sc["order"][:n]
            out["placed"] = sc["placed"]
            out["text"] = "It starts like this."
        else:
            ep.scene = sc
            out.update(self._reveal(learner, ep, sc, credit=0.0, success=False))
            self.db.flush()
            return {"hint": out}
        ep.scene = sc
        self.db.flush()
        return {"hint": out}

    def answer(self, learner: Learner, ep: Episode, answer: str | None = None, token: str | None = None,
               option: str | None = None, order: list[str] | None = None) -> dict:
        sc = dict(ep.scene)
        k = sc["type"]
        if sc.get("answered"):
            return {"done": True, "already": True}
        if k == "rule":
            return self.seen_rule(ep)
        if k == "write":
            return self._answer_write(learner, ep, sc, answer or "")
        if k not in CHOICE and k not in TILES:
            out = super().answer(learner, ep, answer=answer, token=token, option=option)
            if not out.get("done") and ep.scene.get("tries", 0) >= sc.get("max_tries", 3):
                return self._reveal(learner, ep, dict(ep.scene), credit=0.0, success=False, verdict="wrong")
            return out
        sc["tries"] = sc.get("tries", 0) + 1
        ep.scene = sc
        base = CREDIT[k]
        credit = max(0.1, base - 0.15 * ep.max_rung)
        other_order = False
        if k in TILES:
            got = [w.lower() for w in (order or [])]
            right = got == [w.lower() for w in sc["order"]]
            if not right and any(got == [w.lower() for w in o] for o in sc.get("orders") or []):
                right, other_order = True, True
            if not right and sc["tries"] < sc.get("max_tries", 2):
                self.db.flush()
                text = "Not quite in that order. Look at the English again." if k == "build" else "Not quite. Which little word changes, and where does it go?"
                return {"done": False, "verdict": "not_yet", "tries": sc["tries"], "text": text}
        else:
            right = (option or "").strip() == sc["answer"]
        if right:
            out = self._reveal(learner, ep, sc, credit=credit, success=True, verdict="right")
            if other_order:
                out["note"] = "Your order is just as right: " + fit_case(order or []) + "."
            return out
        out = self._reveal(learner, ep, sc, credit=0.0, success=False, verdict="wrong")
        out["chosen"] = option
        return out

    def _reveal(self, learner: Learner, ep: Episode, sc: dict, *, credit: float, success: bool, verdict: str = "shown") -> dict:
        out = super()._reveal(learner, ep, sc, credit=credit, success=success, verdict=verdict)
        it = self.pack.items[ep.item_id]
        if sc.get("pattern"):
            out["full"]["tokens"] = self._marked(sc)
            out["note"] = self.patterns.note(it.id)
            out["entry"] = None
        out["full"]["authored"] = sc.get("authored", False)
        if sc["type"] in CHOICE:
            out["correct"] = sc["answer"]
        if sc.get("second"):
            x = sc["second"]
            out["second"] = {"tokens": self._tokens(x["pap"], x["form"], x["at"]), "en": x["en"]}
        if sc["type"] == "build":
            out["correct"] = " ".join(sc["order"])
        if sc["type"] == "transform":
            out["correct"] = sc["target"]
            out["full"]["pap"] = sc["target"]
            out["full"]["en"] = ""
            out["full"]["tokens"] = self._plain(sc["target"])
        if sc["type"] == "judge":
            out["chosen_wrong"] = None
        if sc["type"] == "write":
            out["correct"] = sc["example"]
            out["yours"] = sc.get("yours")
            out["yours_tokens"] = sc.get("yours_tokens")
        return out

    # ------------------------------------------------------------------ rule cards and writing
    def seen_rule(self, ep: Episode) -> dict:
        """A rule card has no answer: reading it finishes it, and nothing is scored."""
        sc = dict(ep.scene)
        sc["answered"] = True
        ep.scene = sc
        ep.step = "done"
        ep.finished = True
        ep.finished_at = utcnow()
        ep.outcome = {"success": True, "credit": 0.0, "rungs": 0, "verdict": "read", "type": "rule"}
        self.db.flush()
        return {"done": True, "verdict": "read", "success": True, "rule": True}

    def check_own(self, item_id: str, text: str, key: str = "own") -> dict:
        """Is a learner's own sentence spelled with known words, and does it use the pattern? Offline, no model."""
        words = words_of(text)
        origs, breaks, _ = _orig_words(text)
        if len(words) < 3:
            return {"ok": False, "why": "short", "text": "Write a whole sentence: at least three words."}
        unknown = []
        for i, (w, o) in enumerate(zip(words, origs)):
            if self.pack._accepted(w) or w.endswith("nan") and self.pack._accepted(w[:-3]):
                continue
            if o[:1].isupper() and i > 0 and i not in breaks:
                continue  # a name
            if "'" in w:
                continue
            unknown.append(o)
        s = Sentence(id=f"own:{key}", pap=text, en="", source="learner", words=words)
        self.patterns._orig.pop(s.id, None)
        m = self.patterns.find(item_id, s)
        self.patterns._orig.pop(s.id, None)
        tokens = self._marked({"pap": text, "keys": m.keys, "span": [m.start, m.end]}) if m else self._plain(text)
        if unknown:
            return {"ok": False, "why": "spelling", "unknown": unknown, "tokens": tokens,
                    "text": "I don't know " + ", ".join(unknown) + ". Check the spelling, or use words from the lessons."}
        if not m:
            return {"ok": False, "why": "pattern", "tokens": tokens,
                    "text": f"Every word checks out, but I can't find “{self.pack.items[item_id].form}” in it."}
        return {"ok": True, "tokens": tokens}

    def _answer_write(self, learner: Learner, ep: Episode, sc: dict, text: str) -> dict:
        text = text.strip()
        sc["tries"] = sc.get("tries", 0) + 1
        got = self.check_own(ep.item_id, text, key=str(ep.id))
        sc["yours"], sc["yours_tokens"] = text, got.get("tokens")
        ep.scene = sc
        if got["ok"]:
            credit = max(0.1, CREDIT["write"] - 0.15 * ep.max_rung)
            out = self._reveal(learner, ep, sc, credit=credit, success=True, verdict="right")
            out["text"] = ("It uses the pattern and every word is spelled right. I can check spelling and the pattern, "
                           "not whether it means what you wanted.")
            return out
        if sc["tries"] < sc.get("max_tries", 2):
            self.db.flush()
            return {"done": False, "verdict": "not_yet", "tries": sc["tries"], "text": got["text"] + " Try once more.", "tokens": got.get("tokens")}
        out = self._reveal(learner, ep, sc, credit=0.0, success=False, verdict="wrong")
        out["text"] = got["text"]
        return out

    def _record(self, learner: Learner, ep: Episode, credit: float, success: bool):
        sc = ep.scene
        # A second success inside one lesson helps mastery but doesn't push the next check out.
        advance = sc.get("mode") not in ("use", "retry")
        li = self.profile.record(learner, ep.item_id, credit=credit, context=f"lesson:{sc['type']}", rungs=ep.max_rung,
                                 spacing="short", success=success, advance=advance)
        skill = "writing" if sc["type"] in ("gap", "build", "transform", "write") else "reading"
        self.profile.update_skill(learner, skill, {"used_target_correctly": success, "verdict": "correct" if success else "wrong"})
        self.profile.update_level(learner, self.pack)
        return li

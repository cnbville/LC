"""The lesson exercises: every one is built on a sentence, so a word is always met in use.

On top of the three offline tasks (spot, meaning, gap) a lesson can use:

  pick       a word is marked in a sentence: choose what it means           (first meeting, no English)
  translate  a Papiamentu sentence: choose the English that matches it      (whole-sentence reading)
  fill       a word is taken out: choose it from four                       (second meeting)
  build      the English is given: put the Papiamentu words in order        (writing, word order)
  say        the English is given: type the whole sentence                  (writing, for what they know well)

The exercises about sentence structure (notice, rule, judge, transform, pfill, build, write) are in
pattern_tasks.py. Sentences the learner writes are checked offline for spelling and for the pattern.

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
from .grammar import load_grammar
from .mistake import sentence_mistake, tile_mistake, word_mistake
from .orders import orders, other_order_note
from .pattern_tasks import BUILD_MAX, PatternTasks
from .patterns import Match, load_patterns, _orig_words
from .proof import Proof
from .story import load_story
from .typed import Held, closest

CHOICE = {"pick", "translate", "fill", "notice", "pfill", "judge"}
TILES = {"build", "transform"}
WHOLE = {"build", "say"}  # the learner puts the whole sentence together, so every word in it has been used
TWO_WORDS = {"ban_lets", "t_contraction", "verb_e_contraction", "imperative", "tin_have",  # Ban landa! Tin pan?
             "ta_it_is", "bin_verb", "strong_ami", "bare_adverb", "numa_soft"}  # Ta bon! Bin kome! Ami tambe! Kore lihé! Bai numa!
WITH_HELP = {"pick", "meaning", "translate", "gap", "fill", "pfill", "notice"}  # untaught words can be tapped for their meaning
CREDIT = {"spot": 0.6, "gap": 0.9, "pick": 0.35, "translate": 0.35, "fill": 0.5, "build": 0.8, "notice": 0.5, "pfill": 0.6,
          "judge": 0.5, "transform": 0.8, "write": 0.9, "say": 1.0}
SAY_FROM = 0.65  # mastery from which a word or pattern can come back as a whole sentence to type
SAY_SHARE = 0.4  # and how often it then does
SAY_MAX = 7  # words


def _english(text: str) -> str:
    """Two sentences with the same English say the same thing, whatever their full stops."""
    return text.strip().lower().rstrip(".!")


class Exercises(PatternTasks, OfflinePractice):
    def __init__(self, db: Session, pack: LanguagePack, dictionary: Dictionary, settings: Settings,
                 rng: random.Random | None = None, pack_name: str = "papiamentu_cw"):
        super().__init__(db, pack, dictionary, settings, rng, pack_name)
        self.patterns = load_patterns(dictionary, pack_name)
        self.grammar = load_grammar(pack_name)
        self.proof = Proof(pack, dictionary)
        self.story_names = frozenset(load_story(pack_name).names)
        self._by_english: dict[str, list[Sentence]] = {}
        for s in dictionary.sentences:
            if s.authored and s.en:
                self._by_english.setdefault(_english(s.en), []).append(s)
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
        lvl = self._level(learner)
        forced = (extra or {}).get("kind")
        if it.kind == "pattern":
            kinds = self._pattern_kinds(mode, forced)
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
            if forced:
                kinds = [forced, *kinds]
        if forced == "say":  # whole sentences were asked for: typed, or else put together from tiles
            kinds = ["say", "build"]
        extra = {**(extra or {}), "shown": self._shown(learner, item_id)}
        li = self.profile.get(learner, item_id, create=False)
        if not forced and mode in ("review", "use") and li and li.mastery >= SAY_FROM and self.rng.random() < SAY_SHARE:
            kinds = ["say", *kinds]
        last = (extra.get("before") or [])[-2:]
        if not forced and len(last) == 2 and last[0] == last[1]:  # the same kind of question twice already: another one first
            kinds.sort(key=lambda k: k == last[0])
        for within in (True, False):  # first only with sentences they can follow; if that leaves nothing, with any
            for k in kinds:
                ep = self._make_kind(learner, it, k, known, avoid, {**extra, "within": within})
                if ep is not None:
                    return ep
        return None

    def _make_kind(self, learner, it: Item, k: str, known, avoid, extra) -> Episode | None:
        lvl = self._level(learner)
        if it.kind == "pattern":
            return self._make_pattern(learner, it, k, known, avoid, extra)
        uses = [u for u in self.pool.uses(it.id) if u.s.en and u.s.id not in avoid]
        if k == "build":
            uses = [u for u in uses if 2 <= len(u.s.words) <= BUILD_MAX]
        elif k == "say":
            uses = [u for u in uses if self._sayable(u.s, known)]
        elif k == "spot":
            uses = [u for u in uses if self._cue(it, u.s, u.form) and len(set(u.s.words) - set(words_of(u.form))) >= 2]
        elif k in ("fill", "gap"):
            uses = [u for u in uses if len(u.s.words) > len(u.at)] or uses
        if not uses:
            return None
        shown = extra["shown"]
        cost = lambda u: (self._cost(u.s, known, lvl, k) + shown.cost(u.s.id) - (0.15 if u.own else 0)
                          + (0.4 if len(u.at) > len(words_of(u.form)) else 0))
        uses.sort(key=cost)
        u = uses[0]
        if extra.get("within") and sum(1 for w in u.s.words if not self._is_known(w, known)) > max(2, len(u.s.words) // 4):
            return None  # most of it would be new: another kind of exercise has an easier sentence
        s, form = u.s, u.form
        scene: dict = {"form": form, "at": list(u.at)}
        if k == "spot":
            scene["cue"] = self._cue(it, s, form)
        elif k == "pick":
            scene["option_words"] = {}
            scene["options"] = self._meaning_options(it, form, known, extra.get("mates", []), scene["option_words"])
            scene["answer"] = it.sense(form)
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
        elif k == "say":
            scene.update(self._said(s))
        return self._new_episode(learner, it, s, k, scene, extra)

    def _sayable(self, s: Sentence, known: set[str]) -> bool:
        """Short, plain and made of words they have all met: then they can be asked to write it from nothing."""
        return s.authored and 2 <= len(s.words) <= SAY_MAX and "(" not in s.en and all(self._is_known(w, known) for w in s.words)

    def _said(self, s: Sentence) -> dict:
        """The sentence and every other way the course has of saying the same English."""
        words = self._plain_words(s.pap)
        same = [x for x in self._by_english.get(_english(s.en), []) if x.id != s.id]
        return {"order": words, "orders": [*orders(s.pap, words), *(self._plain_words(a) for a in s.alt), *(self._plain_words(x.pap) for x in same)]}

    def _cost(self, s: Sentence, known: set[str], level: float, kind: str = "") -> float:
        """Short sentences made of words the learner has met. Real text (news, government) only for reading,
        once the learner is ready for it; writing and grammar stay with the course's own plain sentences."""
        target_len = 5 + 1.5 * min(level, 6)
        unknown = sum(1 for w in s.words if not self._is_known(w, known))
        c = unknown / max(1, len(s.words)) + 0.05 * max(0, len(s.words) - target_len)
        c += 0.5 * max(0, unknown - max(1, round(len(s.words) / 6)))  # one new word can be worked out from the rest, three can't: rather a sentence they've had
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

    def _meaning_options(self, it: Item, form: str, known: set[str], mates: list[str], owners: dict | None = None) -> list[str]:
        rivals = self._rivals(it, form, 3, known, mates)
        if owners is not None:  # which word each wrong meaning belongs to, to say so after a wrong pick
            owners.update({f: o.sense(f) for o, f in rivals})
        opts = list(dict.fromkeys([o.sense(f) for o, f in rivals] + [it.sense(form)]))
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
        out = [w.lower() if (i == 0 or i in breaks) and self.pack._accepted(w.lower()) and not (i + 1 < len(words) and i + 1 not in breaks
               and w.lower() in ("shon", "mener") and words[i + 1][:1].isupper()) else w for i, w in enumerate(words)]
        return ["n'" if w == "n" else w for w in out]

    def _tiles_for(self, text: str, extra_pool: list[str]) -> dict:
        """Tiles for a sentence that isn't in the bank (a changed one): its words plus two wrong markers."""
        words = self._plain_words(text)
        pool = [w for w in dict.fromkeys(extra_pool) if w.lower() not in {x.lower() for x in words}]
        return {"tiles": self._mixed(words, pool[:2]), "order": words, "orders": orders(text, words)}

    def _mixed(self, words: list[str], extra: list[str]) -> list[str]:
        """The tiles in any order but the right one: reading them off from left to right would be no question."""
        tiles = words + extra
        for _ in range(20):
            self.rng.shuffle(tiles)
            if [t for t in tiles if t not in extra] != words:
                break
        return tiles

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
        return {"tiles": self._mixed(words, extra), "order": words, "orders": orders(s.pap, words) + alt}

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
            shown, prompt = [], sc["ask"]
        elif k == "pfill":
            shown = self._marked(sc, blank=True)
            prompt, english = "Which word goes in the gap?", sc["en"]
        elif k == "build":
            shown, prompt, english = [], "Put the words in order to say this in Papiamentu.", sc["en"]
        elif k == "say":
            shown, prompt, english = [], "Write this in Papiamentu.", sc["en"]
        elif k == "rule":
            shown, prompt, english = [], sc["title"], ""
        elif k == "judge":
            shown, prompt, english = [], "Which one means this?", sc["en"]
        elif k == "transform":
            shown = self._plain(sc["source"])
            prompt, english = sc["instruction"], ""
        elif k == "write":
            shown, prompt, english = [], sc.get("own") or f"Write your own sentence with {it.form}.", ""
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
            "write": {"title": sc["title"], "form": it.form, "gloss": it.gloss} if k == "write" else None,
            "look": self._look_rows(sc) if k == "notice" else None,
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
        if kind in TILES or kind == "say":
            return ["first", "reveal"]
        if kind == "write":
            return ["example", "reveal"]
        if kind == "rule":
            return []
        return super()._ladder(kind)

    def hint(self, learner: Learner, ep: Episode) -> dict:
        sc = dict(ep.scene)
        k = sc["type"]
        if k not in CHOICE and k not in TILES and k not in ("write", "rule", "say"):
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
            out["text"] = "Two of them can't be right. They're gone." if len(gone) > 1 else "One of them can't be right. It's gone."
        elif step == "example":
            out["example"] = sc["example"]
            out["text"] = f"Here's one: {sc['example']} ({sc['example_en']}). Now make your own, change a word or two."
        elif step == "first":
            n = max(1, len(sc["order"]) // 2)
            if k == "say":
                out["text"] = "It starts like this: " + " ".join(sc["order"][:n]) + " …"
            else:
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
        if k == "say":
            return self._answer_say(learner, ep, sc, answer or "")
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
            if not right:
                goals = [sc["order"], *(sc.get("orders") or [])]
                last = sc["tries"] >= sc.get("max_tries", 2)
                pap = sc.get("target") if k == "transform" else sc.get("pap")
                why = self._why_here(pap, sc.get("en") or "", [w.lower() for w in sc["order"]]) if last and pap else None
                miss = tile_mistake(order or [], goals, final=last, gloss=self.d.lookup_brief, why=why)
                if not last:
                    self.db.flush()
                    return {"done": False, "verdict": "not_yet", "tries": sc["tries"], "text": miss["text"], "words": miss["words"]}
                out = self._reveal(learner, ep, sc, credit=0.0, success=False, verdict="wrong")
                out["mistake"] = miss["text"]
                if miss["words"]:  # the side panel shows the word that went wrong, not the one that went right
                    out["entry"] = self.d.lookup(miss["words"][0]) or out.get("entry")
                if out.get("note") and out["note"] in miss["text"]:
                    out["note"] = None
                # The pattern's rule only helps when the slip was in the pattern's own words.
                keys = {sc["order"][i].lower() for i in sc.get("keys", []) if i < len(sc["order"])} if k == "build" else set()
                if sc.get("pattern") and k == "build" and not keys & set(miss["words"]):
                    out["note"] = None
                return out
        else:
            right = (option or "").strip() == sc["answer"]
        if right:
            out = self._reveal(learner, ep, sc, credit=credit, success=True, verdict="right")
            if other_order:
                out["note"] = other_order_note(order or [], sc["order"])
            return out
        out = self._reveal(learner, ep, sc, credit=0.0, success=False, verdict="wrong")
        out["chosen"] = option
        out["mistake"] = self._choice_mistake(sc, option or "")
        return out

    def _why_words(self, pap: str, words: list[str]) -> dict[str, str]:
        """For the words of a sentence, what a rule says they do there: aki in "e kas grandi aki" makes it "this"."""
        s = Sentence(id=f"why:{pap}", pap=pap, en="", source="course", words=words_of(pap))
        out: dict[str, str] = {}
        try:
            for pid in self.patterns.specs:
                note = self.patterns.note(pid)
                if not note:
                    continue
                m = self.patterns.find(pid, s)
                for i in (m.keys if m else []):
                    out.setdefault(s.words[i].lower(), note)
        finally:
            self.patterns._orig.pop(s.id, None)
        return {w: n for w, n in out.items() if w in words}

    def _why_here(self, pap: str, en: str, words: list[str]) -> dict[str, str]:
        """The rules worth saying for words of this sentence. A word whose dictionary meaning is in the English
        ("mi" = my in "my dad") needs no rule; one whose meaning isn't ("aki" = here, in "this big house") does."""
        from .mistake import short_gloss

        said = set(re.findall(r"[a-z]+", en.lower().replace("n't", " not")))
        def shown(w: str) -> bool:
            parts = [x.strip() for x in re.split(r"[,;/]", short_gloss(self.d.lookup_brief(w)).lower())]
            return any(x and all(y in said for y in x.split()) for x in parts)
        return {w: n for w, n in self._why_words(pap, words).items() if not en or not shown(w)}

    def _choice_mistake(self, sc: dict, chosen: str) -> str:
        """Why the picked option isn't it, said about the pick itself."""
        k = sc["type"]
        if not chosen:
            return ""
        if k in ("fill", "pfill"):
            return word_mistake(chosen, self.d.lookup_brief, right=sc["answer"])
        if k == "judge":
            return sentence_mistake(chosen, sc["answer"], words_of)
        if k == "translate":
            other = next((x for x in self.d.sentences if x.en == chosen), None)
            return f"That one would be: {other.pap}" if other and other.pap != sc.get("pap") else ""
        if k == "pick":
            owner = next((w for w, g in (sc.get("option_words") or {}).items() if g == chosen), None)
            return f"“{chosen}” is what “{owner}” means." if owner else ""
        return ""

    def _reveal(self, learner: Learner, ep: Episode, sc: dict, *, credit: float, success: bool, verdict: str = "shown") -> dict:
        out = super()._reveal(learner, ep, sc, credit=credit, success=success, verdict=verdict)
        it = self.pack.items[ep.item_id]
        if sc.get("pattern"):
            out["full"]["tokens"] = self._marked(sc)
            out["note"] = sc.get("why") or self.patterns.note(it.id)
            out["entry"] = None
        out["full"]["authored"] = sc.get("authored", False)
        if sc["type"] in CHOICE:
            out["correct"] = sc["answer"]
        if sc.get("second"):
            x = sc["second"]
            out["second"] = {"tokens": self._tokens(x["pap"], x["form"], x["at"]), "en": x["en"]}
        if sc["type"] == "build":
            out["correct"] = " ".join(sc["order"])
        if sc["type"] == "say":
            out["correct"] = sc["pap"]
            out["yours_tokens"] = None if success else sc.get("yours_tokens")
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

    def names_for(self, learner: Learner) -> frozenset[str]:
        """People and places this learner writes about: from the course, the story, and the words they told us to leave alone."""
        mine = {w.lower() for w in (learner.preferences or {}).get("own_words", [])}
        return frozenset(mine | self.story_names | self.pool.names | set(words_of(learner.name)))

    def check_own(self, item_id: str, text: str, key: str = "own", names: frozenset[str] = frozenset()) -> dict:
        """A learner's own sentence: known words, the pattern in it, and none of the common slips. Offline, no model."""
        words = words_of(text)
        least = 2 if item_id in TWO_WORDS else 3
        if len(words) + sum("'" in w for w in words) < least:  # m'a is mi and a: two words
            return {"ok": False, "why": "short", "text": f"Write a whole sentence: at least {'two' if least == 2 else 'three'} words."}
        rep = self.proof.read(text, names or self.pool.names | self.story_names)
        m = self._own_match(item_id, rep.fixed, key)
        if not m:  # "M'a kome" has the a of the past in it: look again with the short forms written out
            whole, back = self.d.everyday.text(rep.fixed)
            if whole != rep.fixed and (w := self._own_match(item_id, whole, key)):
                m = Match(back[w.start], back[w.end - 1] + 1, sorted({back[k] for k in w.keys}))
        if rep.unknown:
            return {"ok": False, "why": "spelling", "unknown": [u["word"] for u in rep.unknown], "tokens": rep.marked(), "text": rep.unknown_text(),
                    "names": [u["word"] for u in rep.unknown if u["name"]]}
        if rep.slips:
            things = "Two things: " if len(rep.slips) > 1 else "One thing: "
            return {"ok": False, "why": "slip", "tokens": rep.marked(), "slips": [x.json() for x in rep.slips], "better": rep.better,
                    "text": "Every word is spelled right. " + things + " ".join(x.why for x in rep.slips[:2])}
        if not m:
            return {"ok": False, "why": "pattern", "tokens": self._plain(rep.fixed),
                    "text": f"Nothing wrong with it, but it isn't an example of “{self.pack.items[item_id].form}”."}
        return {"ok": True, "tokens": self._marked({"pap": rep.fixed, "keys": m.keys, "span": [m.start, m.end]}), "accents": rep.accents}

    def _own_match(self, item_id: str, text: str, key: str) -> Match | None:
        s = Sentence(id=f"own:{key}", pap=text, en="", source="learner", words=words_of(text))
        self.patterns._orig.pop(s.id, None)
        m = self.patterns.find_own(item_id, s)
        self.patterns._orig.pop(s.id, None)
        return m

    def _answer_write(self, learner: Learner, ep: Episode, sc: dict, text: str) -> dict:
        text = text.strip()
        got = self.check_own(ep.item_id, text, key=str(ep.id), names=self.names_for(learner))
        # A word that may be somebody's name costs no try: the list of names is ours, not the learner's.
        if not got.get("names") or len(got["names"]) < len(got["unknown"]):
            sc["tries"] = sc.get("tries", 0) + 1
        sc["yours"], sc["yours_tokens"] = text, got.get("tokens")
        ep.scene = sc
        if got["ok"]:
            credit = max(0.1, CREDIT["write"] - 0.15 * ep.max_rung)
            out = self._reveal(learner, ep, sc, credit=credit, success=True, verdict="right")
            fixed = got.get("accents")
            out["text"] = ("It uses the pattern, the spelling is right and there's no common slip in it. Whether it says what you meant, I can't tell."
                           if not fixed else "Right, except for the accents: " + ", ".join(b for _, b in fixed) + ".")
            return out
        if sc.get("tries", 0) < sc.get("max_tries", 3):
            self.db.flush()
            return {"done": False, "verdict": "not_yet", "tries": sc.get("tries", 0), "text": got["text"] + " Try again.", "tokens": got.get("tokens"),
                    "names": got.get("names", [])}
        out = self._reveal(learner, ep, sc, credit=0.0, success=False, verdict="wrong")
        out["text"] = got["text"] + (f" Put right, it's: {got['better']}" if got.get("better") else "")
        return out

    # ------------------------------------------------------------------ a whole sentence, typed
    def _same_word(self, typed: list[str], i: int, goal: list[str], j: int) -> str | None:
        """None if the typed word can't stand here; else what to say about it, "" for nothing."""
        a, b = typed[i], goal[j]
        if a == b:
            return ""
        if {a, b} == {"bo", "boso"}:
            return "“Bo” is you for one person, “boso” for more. Both are right here."
        if _bare(a) == _bare(b):
            return f"With its accent it's “{b}”."
        if "'" in b and "'" not in a and _bare(a) == _bare(b).replace("'", ""):
            return f"With its apostrophe it's “{b}”."
        if i and j and typed[i - 1] == goal[j - 1] and goal[j - 1] in ("ta", "tabata") and (self._ndo(b) == a or self._ndo(a) == b):
            return f"“{goal[j - 1]} {a}” and “{goal[j - 1]} {b}” both say it."
        return f"“{a}” works here too." if self.pool.alike(a, b) else None

    def _answer_say(self, learner: Learner, ep: Episode, sc: dict, text: str) -> dict:
        text = " ".join(text.split())
        every = self.d.everyday
        got = closest(words_of(text), [sc["order"], *(sc.get("orders") or [])], self._same_word, every.full)
        sc["tries"] = sc.get("tries", 0) + 1
        sc["yours"], sc["yours_tokens"] = text, got.marked(text)
        ep.scene = sc
        if got.right:
            out = self._reveal(learner, ep, sc, credit=max(0.1, CREDIT["say"] - 0.15 * ep.max_rung - 0.1 * (sc["tries"] - 1)), success=True, verdict="right")
            notes, usual = list(dict.fromkeys(got.notes)), [w.lower() for w in sc["order"]]
            if got.back:
                notes.append(every.note(words_of(text), got.model))
            if got.model != usual:
                notes.append(other_order_note(got.model, sc["order"]) if sorted(got.model) == sorted(usual) else f"You can also say: {sc['pap']}")
            if notes:
                out["note"] = " ".join(notes)
            return out
        rep = self.proof.read(text, self.names_for(learner))
        if sc["tries"] < sc.get("max_tries", 2):
            self.db.flush()
            return {"done": False, "verdict": "not_yet", "tries": sc["tries"], "text": self._what_is_off(got, rep), "tokens": sc["yours_tokens"]}
        out = self._reveal(learner, ep, sc, credit=0.0, success=False, verdict="wrong")
        # Good Papiamentu that has the word in question may simply be a way of putting it that the course doesn't have.
        mine = {_bare(w) for w in got.words}
        out["can_claim"] = got.close and not rep.unknown and not rep.slips and all(_bare(w) in mine for w in words_of(sc["form"]))
        return out

    @staticmethod
    def _what_is_off(got: Held, rep, stuck: str = "take a hint") -> str:
        """One remark, the most useful one first: a word that doesn't exist, a slip with its reason, the order, a word too few."""
        if rep.unknown:
            return rep.unknown_text()
        if rep.slips:
            return rep.slips[0].why
        if got.moved:
            return "All the right words. Now look at the order."
        wrong, extra = got.odd.count("other"), got.odd.count("extra")
        if got.missing and not wrong and not extra:
            return "So far so good, but a word is missing." if len(got.missing) == 1 else f"So far so good, but {len(got.missing)} words are missing."
        if extra and not wrong and not got.missing:
            return "Nearly. The marked word is one too many." if extra == 1 else "Nearly. The marked words shouldn't be there."
        if got.close:
            return "Nearly. Look at the marked word again." if wrong + extra == 1 else "Nearly. Look at the marked words again."
        return f"Not quite. Read the English again, or {stuck}."

    def _record(self, learner: Learner, ep: Episode, credit: float, success: bool):
        sc = ep.scene
        # A second success inside one lesson helps mastery but doesn't push the next check out.
        advance = sc.get("mode") not in ("use", "retry")
        li = self.profile.record(learner, ep.item_id, credit=credit, context=f"lesson:{sc['type']}", rungs=ep.max_rung,
                                 spacing=self._spacing(learner, ep.item_id), success=success, advance=advance)
        if success and sc["type"] in WHOLE and ep.max_rung <= 1:
            self._count_the_rest(learner, ep)
        skill = "writing" if sc["type"] in ("gap", "build", "transform", "write", "say") else "reading"
        self.profile.update_skill(learner, skill, {"used_target_correctly": success, "verdict": "correct" if success else "wrong"})
        self.profile.update_level(learner, self.pack)
        return li

    def _count_the_rest(self, learner: Learner, ep: Episode) -> None:
        """A whole sentence put together without help says something about every word in it. The ones that were due for a
        check have had it now: asking for each of them on its own as well would be the same words all over again."""
        sid, also = ep.scene.get("sentence"), []
        for li in self.profile.due(learner):
            it = self.pack.items.get(li.item_id)
            if it is None or it.kind == "pattern" or it.id == ep.item_id or not li.hint_history or not any(u.s.id == sid for u in self.pool.uses(it.id)):
                continue
            self.profile.record(learner, it.id, credit=CREDIT["build"], context="lesson:within", rungs=0, spacing=self._spacing(learner, it.id), success=True, band=False)
            also.append(it.id)
        if also:
            ep.scene = {**ep.scene, "also_counted": also}

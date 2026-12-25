"""The sentence lab: how a Papiamentu sentence is put together, by changing one part of it at a time.

A sentence here is a choice for each part (who, when, not, which verb, what, which time, what kind of question)
and `say` puts it together in Papiamentu and in English, with every word labelled by the part it plays.
The learner picks in meanings ("will", "she", "not") and sees which words of the sentence move:

  now -> it happened     Mi ta kome.      Mi a kome.
  I -> she               Mi a kome.       El a kome.
  not                    El a kome.       E no a kome.

`chain` strings such changes together as a run of quick typing steps: each sentence is the one before with
one thing changed. An answer that isn't the one asked for is looked up among the neighbouring sentences,
so the learner hears what they did say ("that says: she's eating fish") instead of only that it's wrong.

The parts come from lab.yaml. The engine knows the rules for plain sentences only, and offers nothing else.
"""

from __future__ import annotations

import random
import re
from dataclasses import dataclass, replace
from difflib import SequenceMatcher
from functools import lru_cache

import yaml

from ..langpack import PACKS_DIR, _bare
from .proof import Proof, _distance

PARTS = ("who", "when", "neg", "verb", "what", "time", "ask")
CONTRACT = {"I": "I", "you": "you", "she": "she", "he": "he", "we": "we", "they": "they"}
BASE = {"now", "past", "will"}  # what the chain always uses; the other when-words join once their pattern was met

ROLE_ASKS = {"who": "Who does it?", "when": "When? Is it now, over, or still to come?", "neg": "Is it yes or no?", "verb": "What do they do?",
             "what": "Look at what it's done to.", "time": "Look at the time.", "ask": "Which question word?"}
ROLE_MISSING = {"who": "The person is missing: who does it?", "when": "The word that says when is missing. Without it nobody knows if it's now, over or still to come.",
                "neg": "The no is missing.", "verb": "The verb is missing.", "what": "What? That word is missing.",
                "time": "The time is missing.", "ask": "The question word is missing."}


# What each small word before the verb says about when.
SMALL_WORDS = {
    "now": "ta is for what's going on now and for what usually happens. The verb itself stays as it is.",
    "past": "a says it happened. That one small word is the whole past: the verb itself stays as it is.",
    "was": "tabata is for what was going on, or what used to happen.",
    "going": "ta bai, then the verb: going to do it. lo says nearly the same.",
    "just": "a kaba di, then the verb: it happened a moment ago.",
}


@dataclass(frozen=True)
class Spec:
    who: str = "mi"
    when: str = "now"
    neg: bool = False
    verb: str = "kome"
    what: str = "0"  # number in the verb's list, "it", or "" for nothing
    time: str = ""
    ask: str = ""

    def json(self) -> dict:
        return {k: getattr(self, k) for k in PARTS}


@dataclass
class Said:
    parts: list[dict]  # {"role", "t"} in sentence order
    pap: str
    en: str
    notes: list[dict]  # {"about": [parts], "text"}


@lru_cache(maxsize=2)
def _data(pack_name: str) -> dict:
    raw = yaml.safe_load((PACKS_DIR / pack_name / "lab.yaml").read_text(encoding="utf-8"))
    return {k: {x["id"]: x for x in raw[k]} for k in ("who", "when", "verbs", "time", "ask")}


class Lab:
    def __init__(self, proof: Proof, pack_name: str = "papiamentu_cw"):
        self.proof = proof
        d = _data(pack_name)
        self.who, self.when, self.verbs, self.time, self.ask = d["who"], d["when"], d["verbs"], d["time"], d["ask"]

    # ------------------------------------------------------------------ what can be chosen
    def options(self) -> dict:
        return {
            "who": [{"id": k, "label": v["label"]} for k, v in self.who.items()],
            "when": [{"id": k, "label": v["label"]} for k, v in self.when.items()],
            "verbs": [{"id": k, "label": v["en"][0], "pap": k,
                       "what": [{"id": str(i), "label": en, "pap": pap} for i, (pap, en, _) in enumerate(v["what"])]
                       + ([{"id": "it", "label": "him / her" if v.get("person") else "it"}] if v.get("it") else [])} for k, v in self.verbs.items()],
            "time": [{"id": k, "label": v["en"]} for k, v in self.time.items()],
            "ask": [{"id": k, "label": v["label"]} for k, v in self.ask.items()],
        }

    def spec(self, raw: dict) -> Spec:
        """A choice as it comes from the screen; anything unknown falls back to the plain sentence."""
        base = Spec()
        verb = raw.get("verb") if raw.get("verb") in self.verbs else base.verb
        what = str(raw.get("what") if raw.get("what") is not None else "0")
        if not (what == "" or what == "it" and self.verbs[verb].get("it") or what.isdigit() and int(what) < len(self.verbs[verb]["what"])):
            what = "0"
        pick = lambda name, table, default: raw.get(name) if raw.get(name) in table else default
        return Spec(pick("who", self.who, base.who), pick("when", self.when, base.when), bool(raw.get("neg")), verb, what,
                    pick("time", self.time, ""), pick("ask", self.ask, ""))

    def trouble(self, sp: Spec) -> dict | None:
        """Two choices that don't go together, and why. The reason is part of the lesson."""
        when, verb = self.when[sp.when], self.verbs[sp.verb]
        if sp.time and sp.when not in self.time[sp.time]["fits"]:
            t = self.time[sp.time]
            fits = [self.when[w]["pap"] for w in t["fits"][:3]]
            return {"parts": ["when", "time"], "text": f"{t['pap']} ({t['en']}) and {when['pap']} ({when['label']}) don't go together. With {t['pap']} use {_or(fits)}."}
        if sp.when == "just" and sp.neg:
            return {"parts": ["when", "neg"], "text": "a kaba di says it has just happened. There's no \"not\" for that."}
        if sp.when == "going" and sp.verb in ("bai", "bini"):
            return {"parts": ["when", "verb"], "text": f"ta bai already has bai in it. With {sp.verb} just say ta {sp.verb}, or lo."}
        what = self._what(sp)
        if what and what[2] == "person" and _names(self.who[sp.who]["pap"]) & _names(what[0]) and sp.ask != "ken":
            return {"parts": ["who", "what"], "text": "That's the same person twice."}
        if sp.ask == "kiko" and (sp.what == "it" or what and what[2] != "thing"):
            return {"parts": ["ask", "what"], "text": "kiko asks for a thing, so it needs a verb you do to a thing."}
        if sp.ask == "ken" and sp.what == "it" and verb.get("person"):
            return {"parts": ["ask", "what"], "text": "One unknown person is enough: pick a name for the other one."}
        return None

    # ------------------------------------------------------------------ putting it together
    def say(self, sp: Spec) -> Said:
        parts = self._papiamentu(sp)
        end = "?" if sp.ask else "."
        text = " ".join(p["t"] for p in parts)
        pap = text[0].upper() + text[1:] + end
        parts = [{"role": p["role"], "t": p["t"]} for p in parts]
        parts[0]["t"] = parts[0]["t"][0].upper() + parts[0]["t"][1:]
        return Said(parts, pap, self.english(sp), self.notes(sp))

    def _what(self, sp: Spec) -> list | None:
        v = self.verbs[sp.verb]
        return v["what"][int(sp.what)] if sp.what.isdigit() else None

    def _papiamentu(self, sp: Spec) -> list[dict]:
        who = "ken" if sp.ask == "ken" else self.who[sp.who]["pap"]
        when, verb, what = self.when[sp.when]["pap"], self.verbs[sp.verb], self._what(sp)
        no = [{"role": "neg", "t": "no"}] if sp.neg else []
        if sp.when == "will":
            lo, person = {"role": "when", "t": "lo"}, {"role": "who", "t": who}
            out = ([lo, person] if who in ("mi", "bo") else [person, lo]) + no
        else:
            if who == "e" and when.split()[0] == "a" and not sp.neg:
                who = "el"
            out = [{"role": "who", "t": who}, *no, {"role": "when", "t": when}]
        out.append({"role": "verb", "t": verb["it"] if sp.what == "it" else sp.verb})
        if what and not (sp.ask == "kiko" or sp.ask == "unda" and what[2] == "place"):
            out.append({"role": "what", "t": what[0]})
        if sp.time:
            out.append({"role": "time", "t": self.time[sp.time]["pap"]})
        if sp.ask in ("kiko", "unda", "kiora", "pakiko"):
            out.insert(0, {"role": "ask", "t": self.ask[sp.ask]["pap"].lower()})
        return out

    def english(self, sp: Spec) -> str:
        w = self.who[sp.who]
        who, form = ("who", "she") if sp.ask == "ken" else (w["en"], w["as"])
        base, s_form, ing, past, done = self.verbs[sp.verb]["en"]
        what = self._what(sp)
        habit = self.verbs[sp.verb].get("habit") or bool(sp.time and self.time[sp.time].get("habit"))
        if sp.time in ("awor", "tonight", "tomorrow", "awe"):
            habit = False
        be, was = {"I": "am", "she": "is", "we": "are"}[form], "were" if form == "we" else "was"
        do, have = ("does", "has") if form == "she" else ("do", "have")
        # helper, what follows it, and the plain statement when the helper would be do/does/did
        helper, rest, plain = {
            "now": (do, base, s_form if form == "she" else base) if habit else (be, ing, ""),
            "was": ("did", f"use to {base}", f"used to {base}") if habit else (was, ing, ""),
            "past": ("did", base, past),
            "will": ("will", base, ""),
            "going": (be, f"going to {base}", ""),
            "just": (have, f"just {done}", ""),
            "want": (do, f"want to {base}", f"{'wants' if form == 'she' else 'want'} to {base}"),
            "can": ("can", base, ""),
            "must": (do, f"have to {base}", f"{have} to {base}"),
            "wanted": ("did", f"want to {base}", f"wanted to {base}"),
            "could": ("could", base, ""),
            "hadto": ("did", f"have to {base}", f"had to {base}"),
        }[sp.when]
        tail = ""
        if sp.what == "it":
            tail = ("him" if self.verbs[sp.verb].get("person") else "it")
        elif what and not (sp.ask == "kiko" or sp.ask == "unda" and what[2] == "place"):
            tail = what[1]
        # "looking for my key", but "What are you looking for?" keeps the for by itself
        after = [rest, tail, self.time[sp.time]["en"] if sp.time else ""]
        if sp.ask and sp.ask != "ken":
            first = {"yesno": "", "kiko": "What", "unda": "Where", "kiora": "What time", "pakiko": "Why"}[sp.ask]
            if sp.neg and who == "I" and helper == "am":
                head = [first, "am I not"]
            else:
                head = [first, _not(helper) if sp.neg else helper, who]
        elif sp.neg:
            if who in CONTRACT and helper in ("am", "is", "are"):
                head = [f"{who}'{ {'am': 'm', 'is': 's', 'are': 're'}[helper] }", "not"]
            else:
                head = [who, _not(helper)]
        elif plain:
            head, after[0] = [who], plain
        elif who in CONTRACT and helper in ("am", "is", "are", "will"):
            head = [f"{who}'{ {'am': 'm', 'is': 's', 'are': 're', 'will': 'll'}[helper] }"]
        else:
            head = [who, helper]
        text = " ".join(x for x in [*head, *after] if x)
        return text[0].upper() + text[1:] + ("?" if sp.ask else ".")

    def notes(self, sp: Spec) -> list[dict]:
        """What there is to notice about this sentence; the screen shows the ones about what was just changed."""
        who = self.who[sp.who]["pap"]
        out = []
        add = lambda about, text: out.append({"about": about, "text": text})
        ken = sp.ask == "ken"
        if not ken and who == "e" and self.when[sp.when]["pap"].split()[0] == "a":
            if sp.neg:
                add(["who", "when", "neg"], "With no in between it stays e: e no a. Only right before a does it become el.")
            else:
                add(["who", "when", "neg"], "Right before a, e becomes el.")
        elif not ken and who == "e":
            add(["who"], "e is he, she and it. Who is meant comes from the story.")
        if sp.when == "will":
            if who in ("mi", "bo") and not ken:
                add(["who", "when"], f"lo stands before {who}. With e, nos, boso, nan and names it comes after them.")
            else:
                add(["who", "when"], "lo comes after the person here. Only mi and bo have it in front: lo mi, lo bo.")
        if sp.when in SMALL_WORDS:
            add(["when"], SMALL_WORDS[sp.when])
        if sp.when in ("want", "can", "must"):
            add(["when"], f"There's no ta here: {self.when[sp.when]['pap']} stands on its own, and the verb follows bare.")
        if sp.when == "wanted":
            add(["when"], "ke takes tabata for the past, not a.")
        if sp.when in ("could", "hadto"):
            add(["when"], f"The past goes the other way round here: {self.when[sp.when]['pap']}, with a after it.")
        if sp.neg:
            add(["neg"], "no comes right after the person" + (" and lo" if sp.when == "will" else "") + ", before everything else.")
        if sp.what == "it":
            add(["what", "verb"], f"e (it, him, her) melts onto the verb: {sp.verb} + e = {self.verbs[sp.verb]['it']}.")
        if sp.ask == "yesno":
            add(["ask"], "The words stay in the same order. Only the question mark, or your voice, makes it a question.")
        elif ken:
            add(["ask", "who"], "ken takes the place of the person, and the rest stays as it was.")
        elif sp.ask:
            add(["ask"], "The question word goes first. After it the order stays the same: no turning around.")
        if sp.when != "will":
            add(["who"], "The verb never changes, whoever does it.")
        if sp.time:
            add(["time"], f"{self.time[sp.time]['pap']} can stand at the end or right at the front. The rest keeps its order.")
        # What there is to see when something was taken out, or only the words are other ones.
        if not sp.neg:
            add(["neg"], "Take no out, and everything else stays where it was.")
        if not sp.ask:
            add(["ask"], "As a plain sentence it has the same order as the question.")
        if not sp.time:
            add(["time"], f"{self.when[sp.when]['pap']} still says when, also without the time word.")
        if sp.what.isdigit():
            add(["what", "verb"], "Who, when, does, what: another verb goes in the same frame.")
        return out

    # ------------------------------------------------------------------ what the learner typed
    def accepts(self, sp: Spec) -> list[str]:
        """Every way to write this sentence that is right: lo on either side, the time word in front, n' for no."""
        parts = self._papiamentu(sp)
        out = [[p["t"] for p in parts]]
        if sp.when == "will" and sp.ask != "ken":
            i = next(k for k, p in enumerate(parts) if p["role"] in ("who", "when"))
            swapped = [p["t"] for p in parts]
            swapped[i], swapped[i + 1] = swapped[i + 1], swapped[i]
            out.append(swapped)
        if sp.time and sp.ask in ("", "yesno"):
            out += [[t[-1], *t[:-1]] for t in list(out)]
        texts = [" ".join(t) for t in out]
        return texts + [t.replace(" no ", " n' ") for t in texts if " no " in t]

    def check(self, sp: Spec, text: str) -> dict:
        """ok, or what the learner's sentence says instead and where it goes off."""
        text = " ".join(text.split())
        got = _key(text)
        if not got:
            return {"ok": False, "why": "empty", "text": "Type the new sentence."}
        want = self.say(sp)
        right = self.accepts(sp)
        if any(got == _key(r) for r in right):
            if sp.ask in ("", "yesno") and text.endswith("?") != (sp.ask == "yesno"):
                return {"ok": False, "why": "mark", "text": "The words are right, but this says it, it doesn't ask it. What's missing at the end?" if sp.ask
                        else "The words are right, but with a question mark it's a question."}
            note = ""
            if not any(_words(text) == _words(r) for r in right):
                r = next(r for r in right if got == _key(r))
                missing = [b for a, b in zip(_words(text), _words(r)) if a != b]
                note = "Watch the accents: " + ", ".join(missing) + "."
            elif _words(text) != _words(want.pap) and sp.when == "will" and "lo" in _words(text)[:3]:
                note = f"Also said. The usual order is: {want.pap}"
            return {"ok": True, "note": note}
        for other, note in self._just_as_good(sp):
            if any(got == _key(r) for r in self.accepts(other)):
                return {"ok": True, "note": note + f" With {self.when[sp.when]['pap']} it's: {want.pap}"}
        if sp.when in ("must", "hadto"):
            have = "tin ku" if sp.when == "must" else "tabatin ku"
            if any(got == _key(r.replace(self.when[sp.when]["pap"], have, 1)) for r in right):
                return {"ok": True, "note": f"That works too: {have} is also have to. With {self.when[sp.when]['pap']} it's: {want.pap}"}
        near = self._neighbour(sp, got)
        if near:
            return {"ok": False, "why": "other", "says": self.english(near),
                    "text": f"That's right Papiamentu, but it says “{self.english(near)}”"}
        rep = self.proof.read(text, {"djuna", "punda"})
        if rep.unknown:
            return {"ok": False, "why": "spelling", "text": rep.unknown_text(), "tokens": rep.marked()}
        if rep.slips:
            return {"ok": False, "why": "slip", "text": rep.slips[0].why, "tokens": rep.marked()}
        return {"ok": False, "why": "order", "text": self._where(sp, text)}

    def _just_as_good(self, sp: Spec):
        """English doesn't tell will from going to, or must from have to."""
        if sp.when == "will" and sp.verb not in ("bai", "bini"):
            yield replace(sp, when="going"), "That works too: ta bai is going to."
        if sp.when == "going":
            yield replace(sp, when="will"), "That works too: lo is will."
        if sp.time in ("tomorrow", "tonight") and sp.when in ("will", "going"):
            yield replace(sp, when="now"), "That works too: with a time still to come, ta is enough."

    def _neighbour(self, sp: Spec, got: list[str]) -> Spec | None:
        """The sentence the learner did write, if it's this one with one or two parts different."""
        whats = [str(i) for i in range(len(self.verbs[sp.verb]["what"]))] + (["it"] if self.verbs[sp.verb].get("it") else []) + [""]
        choices = {"who": list(self.who), "when": list(self.when), "neg": [False, True], "what": whats, "time": ["", *self.time], "ask": ["", *self.ask]}
        found = []
        for i, a in enumerate(choices):
            for x in choices[a]:
                one = replace(sp, **{a: x})
                if one != sp:
                    found.append((1, one))
                for b in list(choices)[i + 1:]:
                    if x != getattr(sp, a):
                        found += [(2, replace(one, **{b: y})) for y in choices[b] if y != getattr(sp, b)]
        seen = set()
        for _, s in sorted(found, key=lambda f: f[0]):
            if s in seen or self.trouble(s):
                continue
            seen.add(s)
            if any(got == _key(r) for r in self.accepts(s)[:2]):
                return s
        return None

    def _where(self, sp: Spec, text: str) -> str:
        """Where a sentence goes off, in a few words. It names the place, not the answer."""
        got = _key(text)
        right = min(self.accepts(sp), key=lambda r: -SequenceMatcher(None, got, _key(r), autojunk=False).ratio())
        want = _key(right)
        if sorted(got) == sorted(want):
            return "The right words, but in another order."
        if SequenceMatcher(None, got, want, autojunk=False).ratio() < 0.5:
            return "That's quite another sentence. Take the one above and change only what's marked."
        said, roles = _words(text), self._roles(sp, right)
        for op, a, b, c, d in SequenceMatcher(None, got, want, autojunk=False).get_opcodes():
            if op == "replace" and b - a == d - c == 1:
                if _distance(got[a], want[c], 2) <= (1 if len(want[c]) < 5 else 2):
                    return f"Check the spelling of “{said[a]}”."
                return f"“{said[a]}” isn't what goes there. {ROLE_ASKS[roles[c]]}"
            if op == "delete":
                return "There's a word too many: " + " ".join(f"“{w}”" for w in said[a:b]) + "."
            if op == "insert":
                return ROLE_MISSING[roles[c]]
            if op == "replace":
                return f"Look at “{' '.join(said[a:b])}” again. {ROLE_ASKS[roles[c]]}"
        return "Not quite. Compare it with the sentence before."

    def _roles(self, sp: Spec, text: str) -> list[str]:
        """The part each word of an accepted sentence plays."""
        left = [(w, p["role"]) for p in self._papiamentu(sp) for w in _key(p["t"])]
        out = []
        for w in _key(text):
            k = next((k for k, (x, _) in enumerate(left) if x == w or x == "no" and w == "n'"), 0)
            out.append(left.pop(k)[1])
        return out

    # ------------------------------------------------------------------ one change after another
    def chain(self, rng: random.Random, met: set[str], steps: int = 8) -> list[dict]:
        """[{"from", "to", "about", "item"}]: a row of sentences, each the last one with one thing changed."""
        whens = [w for w, x in self.when.items() if w in BASE or x["item"] in met]
        if not {"a_past", "tabata"} <= met:
            whens = [w for w in whens if w not in ("wanted", "could", "hadto")]
        verb = rng.choice(list(self.verbs))
        sp = Spec(rng.choice(["mi", "nos", "nan", "djuna"]), "now", False, verb, "0")
        if self.trouble(sp):
            sp = replace(sp, who="mi", what="1")
        out: list[dict] = []
        count: dict[str, int] = {}
        seen = {self.english(sp)}
        last = ""
        while len(out) < steps:
            weight = {"who": 3, "when": 4, "neg": 3, "time": 2.5, "ask": 2 if "questions" in met or len(out) > 3 else 0.6, "what": 1.2, "verb": 0.8}
            dims = [d for d in weight if d != last and count.get(d, 0) < (3 if d in ("who", "when") else 2)]
            dims.sort(key=lambda d: -rng.random() ** (1 / weight[d]))
            step = next(((d, s) for d in dims for s in self._moves(sp, d, whens, met, rng) if self.english(s) not in seen and not self._stands(sp, s)), None)
            if step is None:
                break
            dim, new = step
            out.append({"from": sp.json(), "to": new.json(), "about": dim, "item": self._item(sp, new, dim)})
            seen.add(self.english(new))
            count[dim] = count.get(dim, 0) + 1
            sp, last = new, dim
        return out

    def _stands(self, old: Spec, new: Spec) -> bool:
        """Would the sentence as it is already pass for the new one? "E ta bini mañan" does for "she'll come tomorrow".
        Then there's nothing to change. (A question mark is something: check() asks for it.)"""
        if new.ask == "yesno" != old.ask:
            return False
        got = _key(self.say(old).pap)
        return any(got == _key(r) for s in (new, *(o for o, _ in self._just_as_good(new))) for r in self.accepts(s))

    def _moves(self, sp: Spec, dim: str, whens: list[str], met: set[str], rng) -> list[Spec]:
        """Sentences one change away in this part, in random order. A new time word brings its when-word along."""
        if dim == "who":
            out = [replace(sp, who=w) for w in self.who if self.who[w]["pap"] != self.who[sp.who]["pap"]] if sp.ask != "ken" else []
        elif dim == "when":
            out = [replace(sp, when=w) for w in whens if w != sp.when]
        elif dim == "neg":
            out = [replace(sp, neg=not sp.neg)]
        elif dim == "time":
            out = [replace(sp, time="")] if sp.time else []
            for t, x in self.time.items():
                if t != sp.time:
                    fits = [w for w in x["fits"] if w in whens]
                    out += [replace(sp, time=t, when=sp.when if sp.when in fits else rng.choice(fits))] if fits else []
        elif dim == "ask":
            kinds = ["yesno"] + (["kiko", "unda", "pakiko", "ken"] if "questions" in met else [])
            if sp.ask == "yesno":  # back to a plain sentence is only the question mark
                kinds = kinds[1:]
            out = [replace(sp, ask="")] if sp.ask not in ("", "yesno") else [replace(sp, ask=a) for a in kinds if a != "unda" or (self._what(sp) or ["", "", ""])[2] != "person"]
        elif dim == "what":
            # Another thing would only be another word. What's worth practising is the thing turning into "it".
            glued = self.verbs[sp.verb].get("it") and "verb_e_contraction" in met
            out = [replace(sp, what="0" if sp.what == "it" else "it")] if glued else []
        else:
            out = [replace(sp, verb=v, what="0") for v in self.verbs if v != sp.verb]
        rng.shuffle(out)
        odd = lambda s: s.neg and s.ask in ("kiko", "unda", "kiora")  # "where won't you ...": right, but who says it
        return [s for s in out if not self.trouble(s) and not odd(s)]

    def _item(self, old: Spec, new: Spec, dim: str) -> str:
        """The pattern of the course that this step is about."""
        if self.who[new.who]["pap"] == "e" and self.when[new.when]["pap"].split()[0] == "a" and not new.neg and new.ask != "ken" and dim in ("who", "when", "time", "neg"):
            return "el_a"
        if dim == "neg":
            return "no_negation"
        if dim == "ask":
            return "questions"
        if dim == "what" and new.what == "it":
            return "verb_e_contraction"
        if dim == "who" and new.when != "will":
            return "pronouns"
        return self.when[new.when]["item"]

    # ------------------------------------------------------------------ for the screen
    def show(self, now: dict, before: dict | None = None) -> dict:
        """The sentence for the parts picked in the lab. What changed since `before` is flagged and explained."""
        new = self.spec(now)
        wrong = self.trouble(new)
        if wrong:
            return {"spec": new.json(), "trouble": wrong}
        old = self.spec(before) if before else new
        if self.trouble(old):
            old = new
        return {"spec": new.json(), **self.result({"from": old.json(), "to": new.json()})}

    def change(self, step: dict) -> dict:
        """One step of a chain: the sentence as it is, and in English what it should become, the new words marked."""
        old, new = self.spec(step["from"]), self.spec(step["to"])
        a, b = self.say(old), self.say(new)
        given = []
        if new.time and new.time != old.time:
            given.append({"pap": self.time[new.time]["pap"], "en": self.time[new.time]["en"]})
        if new.verb != old.verb:
            given.append({"pap": new.verb, "en": self.verbs[new.verb]["en"][0]})
        w = self._what(new)
        if w and (new.verb != old.verb or new.what != old.what):
            given.append({"pap": w[0], "en": w[1]})
        if new.who != old.who and self.who[new.who]["pap"] in ("mi mama", "e muchanan"):
            given.append({"pap": self.who[new.who]["pap"], "en": self.who[new.who]["en"]})
        return {"parts": a.parts, "pap": a.pap, "en": a.en, "to": marked_english(a.en, b.en), "given": given, "about": step["about"]}

    def result(self, step: dict) -> dict:
        """The new sentence, with the words that weren't in the old one flagged, and what there is to notice."""
        old, new = self.spec(step["from"]), self.spec(step["to"])
        a, b = self.say(old), self.say(new)
        before = [(p["role"], p["t"].lower()) for p in a.parts]
        parts = [{**p, **({"new": True} if (p["role"], p["t"].lower()) not in before else {})} for p in b.parts]
        moved = {k for k in PARTS if getattr(old, k) != getattr(new, k)}
        note = next((n["text"] for n in b.notes if moved & set(n["about"])), "")
        return {"parts": parts, "pap": b.pap, "en": b.en, "note": note}


def marked_english(old: str, new: str) -> list[dict]:
    """The new English sentence in words, the ones that aren't in the old one flagged."""
    a, b = re.findall(r"[\w']+|[.?]", old), re.findall(r"[\w']+|[.?]", new)
    plain = lambda w: re.sub(r"'(m|s|re|ll|ve)$", "", w.lower())  # we're is still we; can't is not can
    keep = set()
    for m in SequenceMatcher(None, [plain(x) for x in a], [plain(x) for x in b], autojunk=False).get_matching_blocks():
        keep.update(range(m.b, m.b + m.size))
    return [{"t": w, **({} if i in keep or w == "." else {"new": True})} for i, w in enumerate(b)]


def _words(text: str) -> list[str]:
    return [w.replace("’", "'") for w in re.findall(r"[^\W\d_]+(?:['’][^\W\d_]*)?", text.lower())]


def _key(text: str) -> list[str]:
    """The words without accents or tildes: what has to match for a sentence to be the right one."""
    return [_bare(w).replace("ñ", "n") for w in _words(text)]


def _names(text: str) -> set[str]:
    return {w for w in text.lower().split() if w not in ("mi", "e")}


def _not(helper: str) -> str:
    return {"will": "won't", "can": "can't", "am": "am not"}.get(helper, helper + "n't")


def _or(words: list[str]) -> str:
    return words[0] if len(words) == 1 else ", ".join(words[:-1]) + " or " + words[-1]

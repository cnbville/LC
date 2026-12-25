"""Language pack loader and the deterministic spelling gate.

The design had a cheap model (Haiku) check the live model's Papiamentu. A smaller model
is unlikely to know Curaçao spelling better than the one it is checking, so the gate uses
the pack's own data instead: the official Curaçao word list, words that Curaçao writers use
often, a list of Aruban forms, and a few patterns. The live model self-reports its Papiamentu
lines so the gate knows what to check.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from functools import cached_property, lru_cache
from pathlib import Path

import yaml

from .number_words import COMPOUND

PACKS_DIR = Path(__file__).resolve().parent / "language_packs"


def read_yaml(path: Path) -> dict:
    """A file of the pack, or nothing if the pack doesn't have it. The C reader takes a tenth of the time, and the
    app reads some 600 KB of this before its first page."""
    return yaml.load(path.read_text(encoding="utf-8"), Loader=getattr(yaml, "CSafeLoader", yaml.SafeLoader)) or {} if path.exists() else {}


@dataclass
class Item:
    id: str
    form: str
    kind: str
    gloss: str
    difficulty: int
    requires: list[str] = field(default_factory=list)
    evidence: str = ""  # how the form was checked; see the pack's SOURCES.md
    example: str = ""  # one real sentence that uses it, when there is one

    @cached_property
    def senses(self) -> dict[str, str]:
        """Words that are taught together, each with its own meaning: "un, dos, tres" is "one, two, three", so dos
        is two. Empty for everything else."""
        forms = [f.strip().lower() for f in re.split(r"[/,]", self.form)]
        said, _, note = self.gloss.partition(" (")
        glosses = [g.strip() for g in re.split(r"[/,]", said)]
        if self.kind != "word" or len(forms) < 2 or len(forms) != len(glosses):
            return {}
        return {f: f"{g} ({note}" if note else g for f, g in zip(forms, glosses)}

    def sense(self, form: str) -> str:
        """What this written form of the item means."""
        return self.senses.get(form.lower(), self.gloss)


@dataclass
class LanguagePack:
    code: str
    name: str
    support_languages: dict[str, str]
    characters: list[dict]
    hint_ladder: list[dict]
    items: dict[str, Item]
    aruban_to_curacao: dict[str, str]
    suspicious_patterns: list[dict]
    cognate_hint: str = ""
    needs_native_check: bool = True
    words: frozenset[str] = frozenset()  # every accepted word, lower case; empty = no word check
    accent_fixes: dict[str, str] = field(default_factory=dict)  # "prome" -> "promé"
    learner_slips: dict[str, str] = field(default_factory=dict)  # "familia" -> "famia": exists, but not what a learner means
    first_names: frozenset[str] = frozenset()  # "anna", "john": with a capital letter no mistake, wherever they stand

    def item(self, item_id: str) -> Item:
        return self.items[item_id]

    def items_by_difficulty(self) -> list[Item]:
        """Easiest first. Inside a level the pack's own order is kept: it is the teaching order."""
        return sorted(self.items.values(), key=lambda i: i.difficulty)

    def unknown_words(self, text: str) -> list[str]:
        """Words in Papiamentu text that are neither official nor in common use on Curaçao.
        Capitalised words are skipped (names), and so are contractions (dun'é, p'e)."""
        if not self.words:
            return []
        out: list[str] = []
        for w in _WORD.findall(text):
            if w != w.lower() or "'" in w or "’" in w or len(w) < 2 or w in out:
                continue
            if not self._accepted(w):
                out.append(w)
        return out

    def _accepted(self, w: str) -> bool:
        if w in self.words or (w.endswith("nan") and w[:-3] in self.words) or w in COMPOUND:
            return True
        # e (it, him, her) glued onto a verb in -i: hasi -> hasié, skirbi -> skirbié.
        if w.endswith("ié") and w[:-1] in self.words:
            return True
        # Past participles move the stress to the last vowel (paga -> pagá) or, in a verb in -e, end in í
        # (bende -> bendí, so not bendé); the list omits many.
        if w[-1] == "é" and w[:-1] + "í" in self.words:
            return False
        return w[-1] in "áéí" and w[:-1] + _bare(w[-1]) in self.words or w[-1] == "í" and w[:-1] + "e" in self.words

    def spelling_flags(self, text: str) -> list[dict]:
        """Return Aruban or otherwise non-Curaçao spellings found in text."""
        flags: list[dict] = []
        for wrong, right in self.aruban_to_curacao.items():
            if re.search(rf"\b{re.escape(wrong)}\b", text, flags=re.IGNORECASE):
                flags.append({"found": wrong, "suggest": right, "note": "Aruban spelling"})
        for p in self.suspicious_patterns:
            for m in re.finditer(p["pattern"], text, flags=re.IGNORECASE):
                word = _word_at(text, m.start())
                if any(f["found"].lower() == word.lower() for f in flags):
                    continue
                flags.append({"found": word, "suggest": None, "note": p["note"]})
        for w in self.unknown_words(text):
            if any(f["found"].lower() == w for f in flags):
                continue
            fix = self.accent_fixes.get(_bare(w))
            note = "Accents differ from the official spelling" if fix else "Not in the official word list or in common use"
            flags.append({"found": w, "suggest": fix, "note": note})
        return flags

    def autocorrect(self, text: str) -> str:
        """Replace Aruban forms and missing accents with the Curaçao form, keeping capitalisation.
        Only for text that is Papiamentu: "con" and "amigo" are also ordinary Spanish words."""

        def fix(m: re.Match, right: str) -> str:
            w = m.group(0)
            return right[0].upper() + right[1:] if w[0].isupper() else right

        for wrong, right in self.aruban_to_curacao.items():
            text = re.sub(
                rf"\b{re.escape(wrong)}\b", lambda m, r=right: fix(m, r), text, flags=re.IGNORECASE
            )

        def accents(m: re.Match) -> str:
            w = m.group(0)
            if not self.words or w != w.lower() or self._accepted(w):
                return w
            return self.accent_fixes.get(_bare(w), w)

        return _WORD.sub(accents, text)

    def autocorrect_lines(self, message: str, lines: list[str]) -> str:
        """Correct only the Papiamentu lines inside a message that also has other languages in it."""
        for line in lines:
            if line and line in message:
                message = message.replace(line, self.autocorrect(line))
        return message


_WORD = re.compile(r"[^\W\d_]+(?:['’][^\W\d_]+)*")


def _bare(w: str) -> str:
    """Without accents, but ñ stays ñ."""
    return "".join(
        c for c in unicodedata.normalize("NFD", w) if not unicodedata.combining(c) or c == "\u0303"
    ).replace("n\u0303", "ñ")


def _read_words(path: Path) -> set[str]:
    if not path.exists():
        return set()
    lines = path.read_text(encoding="utf-8").splitlines()
    return {ln.strip().lower() for ln in lines if ln.strip() and not ln.startswith("#")}


def _names(path: Path) -> list[str]:
    lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    return [w for line in lines if not line.startswith("#") for w in line.split()]


def _accent_fixes(official: set[str]) -> dict[str, str]:
    """Spelling without accents -> the one official word it can stand for. Ambiguous ones are left out."""
    by_bare: dict[str, set[str]] = {}
    for w in official:
        by_bare.setdefault(_bare(w), set()).add(w)
    return {b: next(iter(ws)) for b, ws in by_bare.items() if len(ws) == 1}


def _word_at(text: str, pos: int) -> str:
    start = pos
    while start > 0 and (text[start - 1].isalnum() or text[start - 1] in "'’"):
        start -= 1
    end = pos
    while end < len(text) and (text[end].isalnum() or text[end] in "'’"):
        end += 1
    return text[start:end]


@lru_cache(maxsize=8)
def load_pack(name: str) -> LanguagePack:
    base = PACKS_DIR / name
    meta = read_yaml(base / "pack.yaml")
    raw_items = read_yaml(base / "items.yaml")["items"]
    examples = read_yaml(base / "examples.yaml").get("examples", {})
    aruban = read_yaml(base / "aruban_forms.yaml")
    official = _read_words(base / "official_words.txt")
    words = official | _read_words(base / "attested_words.txt") if official else set()
    items = {}
    for r in raw_items:
        items[r["id"]] = Item(
            id=r["id"],
            form=r["form"],
            kind=r["kind"],
            gloss=r["gloss"],
            difficulty=int(r["difficulty"]),
            requires=list(r.get("requires", [])),
            evidence=r.get("evidence", ""),
            example=(examples.get(r["id"]) or {}).get("text", ""),
        )
    for it in items.values():
        missing = [r for r in it.requires if r not in items]
        if missing:
            raise ValueError(f"item {it.id} requires unknown items {missing}")
    return LanguagePack(
        code=meta["code"],
        name=meta["name"],
        support_languages=meta["support_languages"],
        characters=meta["characters"],
        hint_ladder=meta["hint_ladder"],
        items=items,
        aruban_to_curacao={**aruban, **meta.get("aruban_to_curacao", {})},
        suspicious_patterns=meta.get("suspicious_patterns", []),
        cognate_hint=meta.get("cognate_hint", ""),
        needs_native_check=bool(meta.get("needs_native_check", True)),
        words=frozenset(words),
        accent_fixes=_accent_fixes(official),
        learner_slips=meta.get("learner_slips", {}),
        first_names=frozenset(w.lower() for w in _names(base / "first_names.txt")),
    )

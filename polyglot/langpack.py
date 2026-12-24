"""Language pack loader and the deterministic spelling gate.

The design had a cheap model (Haiku) check the live model's Papiamentu. A smaller model
is unlikely to know Curaçao spelling better than the one it is checking, so the gate is
now a rule list in the pack (Aruban form -> Curaçao form, plus patterns) that natives can
extend, and the live model self-reports its Papiamentu lines so the gate knows what to check.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

import yaml

PACKS_DIR = Path(__file__).resolve().parent / "language_packs"


@dataclass
class Item:
    id: str
    form: str
    kind: str
    gloss: str
    difficulty: int
    requires: list[str] = field(default_factory=list)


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

    def item(self, item_id: str) -> Item:
        return self.items[item_id]

    def items_by_difficulty(self) -> list[Item]:
        return sorted(self.items.values(), key=lambda i: (i.difficulty, i.id))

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
        return flags

    def autocorrect(self, text: str) -> str:
        """Replace known Aruban forms with Curaçao forms, keeping capitalisation."""

        def fix(m: re.Match, right: str) -> str:
            w = m.group(0)
            return right[0].upper() + right[1:] if w[0].isupper() else right

        for wrong, right in self.aruban_to_curacao.items():
            text = re.sub(
                rf"\b{re.escape(wrong)}\b", lambda m, r=right: fix(m, r), text, flags=re.IGNORECASE
            )
        return text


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
    meta = yaml.safe_load((base / "pack.yaml").read_text(encoding="utf-8"))
    raw_items = yaml.safe_load((base / "items.yaml").read_text(encoding="utf-8"))["items"]
    items = {}
    for r in raw_items:
        items[r["id"]] = Item(
            id=r["id"],
            form=r["form"],
            kind=r["kind"],
            gloss=r["gloss"],
            difficulty=int(r["difficulty"]),
            requires=list(r.get("requires", [])),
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
        aruban_to_curacao=meta.get("aruban_to_curacao", {}),
        suspicious_patterns=meta.get("suspicious_patterns", []),
        cognate_hint=meta.get("cognate_hint", ""),
        needs_native_check=bool(meta.get("needs_native_check", True)),
    )

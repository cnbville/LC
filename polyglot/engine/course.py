"""The course path: sections -> units -> lessons, read from the pack's path.yaml.

Each unit's items are split into short lessons of a few new items each, in teaching order. After
its lessons a unit has a review (everything in the unit, weakest first) and a unit check (every
item once, no second chances). Items that have no sentence to work from offline stay with the
tutor; the unit lists them so the path can say so.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from functools import lru_cache

import yaml

from ..dictionary import load_dictionary
from ..langpack import PACKS_DIR, LanguagePack, load_pack
from .patterns import load_patterns

LESSON_SIZE = 4  # new items per lesson


@dataclass
class Node:
    id: str  # "s1u2.l3", "s1u2.review", "s1u2.check"
    kind: str  # lesson | review | check
    unit: str
    n: int  # lesson number in the unit (0 for review/check)
    items: list[str]
    title: str = ""


@dataclass
class Unit:
    id: str
    section: int
    index: int  # 1-based inside the section
    title: str
    goal: str
    items: list[str]
    teachable: list[str]
    tutor_items: list[str]
    nodes: list[Node] = field(default_factory=list)


@dataclass
class Section:
    n: int
    title: str
    goal: str
    units: list[Unit]


@dataclass
class Course:
    sections: list[Section]
    units: dict[str, Unit]
    nodes: dict[str, Node]
    order: list[str]  # node ids in path order
    item_unit: dict[str, str]

    def unit_of(self, node_id: str) -> Unit:
        return self.units[self.nodes[node_id].unit]

    def units_in_order(self) -> list[Unit]:
        return [u for s in self.sections for u in s.units]


def teachable(pack: LanguagePack, item_id: str, pack_name: str) -> bool:
    """The item can be taught offline: a word with a sentence to find it in, or a pattern that shows up somewhere."""
    from .offline import OfflinePractice

    d = load_dictionary(pack_name)
    it = pack.items[item_id]
    if it.kind == "pattern":
        return load_patterns(d, pack_name).has(item_id)
    op = OfflinePractice.__new__(OfflinePractice)
    op.pack, op.d = pack, d
    return op._practisable(it)


@lru_cache(maxsize=4)
def load_course(pack_name: str) -> Course:
    pack = load_pack(pack_name)
    raw = yaml.safe_load((PACKS_DIR / pack_name / "path.yaml").read_text(encoding="utf-8"))["sections"]
    placed: set[str] = set()
    sections: list[Section] = []
    units: dict[str, Unit] = {}
    for rs in raw:
        su = []
        for i, ru in enumerate(rs["units"], 1):
            ids = [x for x in ru["items"] if x in pack.items and x not in placed]
            placed.update(ids)
            u = Unit(ru["id"], rs["n"], i, ru["title"], ru.get("goal", ""), ids, [], [])
            su.append(u)
            units[u.id] = u
        sections.append(Section(rs["n"], rs["title"], rs.get("goal", ""), su))
    # Items added to items.yaml after the path was written go to the last unit of their level.
    for it in pack.items_by_difficulty():
        if it.id not in placed:
            sec = next((s for s in sections if s.n == it.difficulty), sections[-1])
            sec.units[-1].items.append(it.id)
    nodes: dict[str, Node] = {}
    order: list[str] = []
    item_unit: dict[str, str] = {}
    for u in units.values():
        for x in u.items:
            item_unit[x] = u.id
            (u.teachable if teachable(pack, x, pack_name) else u.tutor_items).append(x)
        chunks = [u.teachable[i:i + LESSON_SIZE] for i in range(0, len(u.teachable), LESSON_SIZE)]
        if len(chunks) > 1 and len(chunks[-1]) < 2:
            chunks[-2] += chunks.pop()
        for n, ch in enumerate(chunks, 1):
            u.nodes.append(Node(f"{u.id}.l{n}", "lesson", u.id, n, ch, f"Lesson {n}"))
        if u.teachable:
            u.nodes.append(Node(f"{u.id}.review", "review", u.id, 0, list(u.teachable), "Review"))
            u.nodes.append(Node(f"{u.id}.check", "check", u.id, 0, list(u.teachable), "Unit check"))
    for s in sections:
        for u in s.units:
            for nd in u.nodes:
                nodes[nd.id] = nd
                order.append(nd.id)
    return Course(sections, units, nodes, order, item_unit)

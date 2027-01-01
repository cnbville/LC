"""The course path: sections -> units -> lessons, read from the pack's path.yaml.

Each unit's items are split into short lessons of a few new items each, in teaching order. After
its lessons a unit has a scene of the story (story.py) and a unit check (up to ten questions on the unit, no
second chances). There is no review step: the check came right after it with the same words, so reviews stand in
the lessons of later days instead. Items that have no sentence to work from offline stay with the
tutor; the unit lists them so the path can say so.

Units are numbered through the whole course ("unit 9"), so a number says where you are without its section.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from functools import lru_cache

from ..dictionary import load_dictionary
from ..langpack import PACKS_DIR, LanguagePack, load_pack, read_yaml
from .patterns import load_patterns
from .pool import load_pool
from .story import load_story

LESSON_SIZE = 4  # new items per lesson


@dataclass
class Node:
    id: str  # "s1u2.l3", "s1u2.g1", "s1u2.story", "s1u2.check"
    kind: str  # lesson | grammar | story | check
    unit: str
    n: int  # lesson number in the unit (0 for story/check)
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
    no: int = 0  # 1-based through the whole course: what the learner sees as its number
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
    grammar_node: dict[str, str]  # pattern -> the step that teaches it

    def unit_of(self, node_id: str) -> Unit:
        return self.units[self.nodes[node_id].unit]

    def units_in_order(self) -> list[Unit]:
        return [u for s in self.sections for u in s.units]


def teachable(pack: LanguagePack, item_id: str, pack_name: str) -> bool:
    """The item can be taught offline: a word with a sentence to find it in, or a pattern that shows up somewhere."""
    d = load_dictionary(pack_name)
    it = pack.items[item_id]
    if it.kind == "pattern":
        return load_patterns(d, pack_name).has(item_id)
    return bool(load_pool(pack, d, pack_name).uses(item_id))


@lru_cache(maxsize=4)
def load_course(pack_name: str) -> Course:
    pack = load_pack(pack_name)
    raw = read_yaml(PACKS_DIR / pack_name / "path.yaml")["sections"]
    placed: set[str] = set()
    sections: list[Section] = []
    units: dict[str, Unit] = {}
    for rs in raw:
        su = []
        for i, ru in enumerate(rs["units"], 1):
            ids = [x for x in ru["items"] if x in pack.items and x not in placed]
            placed.update(ids)
            u = Unit(ru["id"], rs["n"], i, ru["title"], ru.get("goal", ""), ids, [], [], no=len(units) + 1)
            su.append(u)
            units[u.id] = u
        sections.append(Section(rs["n"], rs["title"], rs.get("goal", ""), su))
    # Items added to items.yaml after the path was written go to the last unit of their level.
    for it in pack.items_by_difficulty():
        if it.id not in placed:
            sec = next((s for s in sections if s.n == it.difficulty), sections[-1])
            sec.units[-1].items.append(it.id)
    scenes = {s.unit: s for s in load_story(pack_name).scenes}
    nodes: dict[str, Node] = {}
    order: list[str] = []
    item_unit: dict[str, str] = {}
    for u in units.values():
        for x in u.items:
            item_unit[x] = u.id
            (u.teachable if teachable(pack, x, pack_name) else u.tutor_items).append(x)
        # Grammar patterns get a "How it works" node of their own, placed just before the lesson
        # where the pattern would have come; the ordinary lessons then teach words and practise structure.
        words = [x for x in u.teachable if pack.items[x].kind != "pattern"]
        chunks = [words[i:i + LESSON_SIZE] for i in range(0, len(words), LESSON_SIZE)]
        if len(chunks) > 1 and len(chunks[-1]) < 2:
            last = chunks.pop()
            chunks[-1] = chunks[-1] + last
        before: dict[int, list[str]] = {}
        seen_words, last = 0, -1
        for x in u.teachable:
            if pack.items[x].kind == "pattern":
                # One "How it works" between two lessons at most, so new rules don't pile up.
                # A pattern that comes after the unit's last word goes after its last lesson.
                at = len(chunks) if seen_words == len(words) else min(len(chunks), max(seen_words // LESSON_SIZE, last + 1))
                before.setdefault(at, []).append(x)
                last = at
            else:
                seen_words += 1
        g = 0
        for n in range(len(chunks) + 1):
            for p in before.get(n, []):
                g += 1
                u.nodes.append(Node(f"{u.id}.g{g}", "grammar", u.id, g, [p], "How it works: " + pack.items[p].form))
            if n < len(chunks):
                u.nodes.append(Node(f"{u.id}.l{n + 1}", "lesson", u.id, n + 1, chunks[n], f"Lesson {n + 1}"))
        if u.id in scenes:
            u.nodes.append(Node(f"{u.id}.story", "story", u.id, 0, [], ("Chat: " if scenes[u.id].chat else "Story: ") + scenes[u.id].title_en))
        if u.teachable:
            u.nodes.append(Node(f"{u.id}.check", "check", u.id, 0, list(u.teachable), "Unit check"))
    for s in sections:
        for u in s.units:
            for nd in u.nodes:
                nodes[nd.id] = nd
                order.append(nd.id)
    return Course(sections, units, nodes, order, item_unit, {p: n.id for n in nodes.values() if n.kind == "grammar" for p in n.items})

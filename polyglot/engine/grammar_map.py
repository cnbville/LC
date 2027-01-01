"""The grammar on one page: every sentence pattern of the course, in ten groups, and how well each one sits.

The lessons bring the patterns one at a time, spread over the course. Here they stand together, so the learner
sees how the language is put together and where they are in it. A pattern that hasn't been met yet shows its
question first (a few sentences side by side: what changes?), and the rule only after a go at that.
"""

from __future__ import annotations

from ..db import Learner, LearnerItem, utcnow
from ..dictionary import Sentence, words_of
from ..everyday import ways
from .grammar import load_find, load_groups
from .lesson import Path

SOLID = 0.7  # mastery from which a pattern counts as solid
EXAMPLES = 6


class GrammarMap:
    def __init__(self, path: Path, pack_name: str = "papiamentu_cw"):
        self.path = path
        self.ex = path.ex
        self.pack = path.pack
        self.pack_name = pack_name
        self.groups = load_groups(pack_name)
        self.find = load_find(pack_name)
        self.node_of = path.course.grammar_node  # where the course teaches each pattern: its "How it works" lesson
        self.in_order = sorted(self.ex.grammar, key=lambda p: path.course.order.index(self.node_of[p]) if p in self.node_of else 10**6)

    def _state(self, li: LearnerItem | None) -> str:
        if li is None:
            return "new"
        return "solid" if li.mastery >= SOLID else "learning"

    def overview(self, learner: Learner) -> dict:
        lis = {li.item_id: li for li in self.path.profile.all(learner)}
        now = utcnow()
        due = {p for p, li in lis.items() if p in self.ex.grammar and li.next_due and li.next_due <= now}
        groups = []
        for gid, title in self.groups.items():
            rows = []
            for p in self.in_order:
                g = self.ex.grammar[p]
                if g["group"] != gid:
                    continue
                pap, en = self.ex.shows(p)
                rows.append({"id": p, "title": g["title"], "example": pap, "en": en, "find": self.find.get(p, ""), "state": self._state(lis.get(p)), "due": p in due,
                             "mastery": round(lis[p].mastery, 2) if p in lis else 0, "level": self.pack.items[p].difficulty})
            groups.append({"id": gid, "title": title, "patterns": rows, "solid": sum(r["state"] == "solid" for r in rows)})
        met = [p for p in self.ex.grammar if p in lis]
        return {"groups": groups, "total": len(self.ex.grammar), "met": len(met), "solid": sum(g["solid"] for g in groups), "due": len(due),
                "next": self._next(learner, lis), "everyday": self._everyday()}

    def _everyday(self) -> list[dict]:
        """How people really say it: each way with the unit that practises it."""
        c, out = self.path.course, []
        for w in ways(self.pack_name):
            learn = w.pop("learn")
            at = c.units.get(c.nodes[self.node_of[learn]].unit if learn in self.node_of else learn)
            out.append({**w, "pattern": learn if learn in self.ex.grammar else "", "unit": {"id": at.id, "no": at.no, "title": at.title} if at else None})
        return out

    def _next(self, learner: Learner, lis: dict) -> str | None:
        """The first pattern of the course that hasn't been met."""
        return next((p for n in self.path.course.order for p in self.path.course.nodes[n].items
                     if self.path.course.nodes[n].kind == "grammar" and p not in lis), None)

    def card(self, learner: Learner, pattern: str) -> dict:
        """Everything about one pattern. Until it was met the rule comes along marked as something to work out first."""
        g = self.ex.grammar[pattern]
        it = self.pack.items[pattern]
        li = next((x for x in self.path.profile.all(learner) if x.item_id == pattern), None)
        met = self.path._met(learner)
        options = [g["right"], *g["wrong"]]
        self.path.rng.shuffle(options)
        return {
            "id": pattern, "title": g["title"], "form": it.form, "gloss": it.gloss, "group": self.groups[g["group"]], "level": it.difficulty,
            "state": self._state(li), "mastery": round(li.mastery, 2) if li else 0, "node": self.node_of.get(pattern),
            "look": self.ex._look_rows({"look": g["look"]}),
            "ask": g["ask"], "options": options, "right": g["right"],
            "rule": g["rule"], "table": g.get("table") or [], "mistake": g.get("mistake", ""),
            "examples": self._examples(pattern, met), "story": self._story(learner, pattern, met),
        }

    def _examples(self, pattern: str, met: set[str]) -> list[dict]:
        """Sentences from the course that use the pattern, those with the fewest untaught words first."""
        hits = [(s, m) for s, m in self.ex.patterns.sentences_for(pattern) if s.en and s.authored]
        hits.sort(key=lambda h: (sum(w not in met for w in set(h[0].words)), len(h[0].words)))
        # Different key words first (kuminsá, sigui, stòp), then different openings, then whatever is left.
        picks, seen = [], set()
        for same in (lambda s, m: tuple(s.words[k] for k in m.keys), lambda s, m: s.words[0], lambda s, m: s.id):
            for s, m in hits:
                if len(picks) < EXAMPLES and same(s, m) not in seen and all(s is not p for p, _ in picks):
                    seen.add(same(s, m))
                    picks.append((s, m))
        return [{"tokens": self.ex._marked({"pap": s.pap, "keys": m.keys, "span": [m.start, m.end]}), "en": s.en} for s, m in picks]

    def _story(self, learner: Learner, pattern: str, met: set[str]) -> list[dict]:
        """Lines from the story where somebody says it, from scenes the learner has read."""
        play, out = self.path.play, []
        read = {r.node_id.split(".")[0] for r in self.path._runs(learner) if r.kind == "story" and r.finished_at}
        for sc in play.story.scenes:
            if sc.unit not in read:
                continue
            for n, st in enumerate(sc.steps):
                if st.kind not in ("line", "tell") or len(out) >= 3:
                    continue
                s = Sentence(id=f"story:{sc.unit}:{n}", pap=st.pap, en=st.en, source="story", words=words_of(st.pap), authored=True)
                m = self.ex.patterns.find(pattern, s)
                if m:
                    out.append({"who": st.who, "tokens": self.ex._marked({"pap": st.pap, "keys": m.keys, "span": [m.start, m.end]}), "en": st.en,
                                "scene": sc.title, "label": play.story.label(sc.unit)})
        return out

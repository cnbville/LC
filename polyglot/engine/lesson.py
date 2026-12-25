"""The course path as the learner walks it: what is done, what is next, and the lessons themselves.

A lesson is a short queue of exercises (about a dozen): each new item is met once in a sentence
(intro), then used again a few exercises later (use), with a few older items mixed in (review).
An item that goes wrong comes back at the end of the lesson in a different sentence (retry), once.
A unit check asks every item of the unit once with no second chances; 80% passes it.
A jump-ahead test does the same with a sample of everything before a unit; passing it opens the
path up to there, as performance alone sets the level.
Near the end of a unit comes a scene of the story (story.py, scene_play.py). A scene never holds the
path up: whoever skips it, or tested out of the unit, can read it later.

Three runs stand beside the path, on the Grammar page: a drill on one sentence pattern ("drill:a_past"),
a mix of the patterns that are due or shaky ("patterns"), and "change one thing" (lab.py): a chain of
sentences, each the one before with one part changed. A fourth starts from the Practice page: whole sentences to
type from the English ("sentences"), made of words that already sit well enough.
"""

from __future__ import annotations

import random
from datetime import date, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import Settings
from ..db import Episode, Learner, LearnerText, LessonRun, StudySession, utcnow
from ..dictionary import Dictionary, words_of
from ..langpack import LanguagePack
from .course import Course, Node
from .exercises import Exercises
from .lab import Lab
from .profile import USABLE, Profile
from .scene_play import ScenePlay
from .story import load_story

PASS = 0.8
JUMP_ITEMS = 15
REVIEWS_PER_LESSON = 3  # more when a lot is due, up to MAX_REVIEWS
MAX_REVIEWS = 6
STRUCTURE_PER_LESSON = 2  # grammar patterns practised (changed, judged, built) in every ordinary lesson
LATE_PER_LESSON = 2  # words that joined an earlier lesson after it was finished
REFRESH_SIZE = 12
DAILY_XP = 30
PATTERN_MIX = 10
SENTENCES = 8  # whole sentences to type in one run, up to SENTENCE_RULES of them about a pattern
SENTENCE_RULES = 3
SENTENCE_FROM = 0.4  # how well a word sits before a sentence with it is asked for
SENTENCES_MIN = 4  # with fewer words that have a sentence to ask for, it is too early for this
CHAIN_STEPS = 8
CHAIN_TRIES = 3  # goes at one step of a chain; after that the sentence is shown
CHAIN_CREDIT = (0.85, 0.6, 0.4)  # by how many goes it took


def today() -> str:
    """The learner's own date: the app runs on their computer, so local time is theirs."""
    return datetime.now().date().isoformat()


def _from_memory(run: LessonRun) -> bool:
    """A scene played again, with the learner saying the lines."""
    return run.kind == "story" and bool(run.queue) and run.queue[0].get("mode") == "memory"


class Path:
    def __init__(self, db: Session, pack: LanguagePack, d: Dictionary, course: Course, settings: Settings,
                 rng: random.Random | None = None, pack_name: str = "papiamentu_cw"):
        self.db = db
        self.pack = pack
        self.course = course
        self.s = settings
        self.rng = rng or random.Random()
        self.ex = Exercises(db, pack, d, settings, self.rng, pack_name)
        self._words_of: dict[str, set[str]] = {}
        self.profile = Profile(db, settings)
        self.play = ScenePlay(self.ex, load_story(pack_name))
        self.lab = Lab(self.ex.proof, pack_name)

    # ------------------------------------------------------------------ where the learner is
    def _runs(self, learner: Learner) -> list[LessonRun]:
        return list(self.db.scalars(select(LessonRun).where(LessonRun.learner_id == learner.id).order_by(LessonRun.id)))

    def _done(self, learner: Learner) -> tuple[set[str], set[str], dict[str, int]]:
        """Nodes finished, units tested out, and how often each node was finished."""
        runs = self._runs(learner)
        finished: dict[str, int] = {}
        for r in runs:
            if r.finished_at and (r.kind in ("lesson", "review", "grammar", "story") or r.passed):
                n = self.node_of_run(r)
                finished[n] = finished.get(n, 0) + 1
        tested = set((learner.preferences or {}).get("tested_out", []))
        usable = {li.item_id for li in self.profile.usable(learner)}
        done = set(finished)
        for u in self.course.units_in_order():
            for nd in u.nodes:
                if nd.kind != "story" and (u.id in tested or (nd.kind == "lesson" and nd.items and all(i in usable for i in nd.items))):
                    done.add(nd.id)
        return done, tested, finished

    def node_of_run(self, run: LessonRun) -> str:
        """The step a run belongs to today. Grammar can move to another unit when the course is rearranged, and
        its step goes by a number (s4u1.g2), so a finished grammar lesson is found by the pattern it taught."""
        if run.kind == "grammar" and run.queue:
            return self.course.grammar_node.get(run.queue[0]["item"], run.node_id)
        return run.node_id

    def _far(self, done: set[str], tested: set[str], finished: dict[str, int]) -> int:
        """Where on the path the learner has come: the last step done in a unit they have worked in or tested out of.
        With words from the tutor a lesson much further on can count as done, but they haven't been there."""
        nodes = self.course.nodes
        been = tested | {nodes[n].unit for n in finished if n in nodes}
        return max((i for i, n in enumerate(self.course.order) if n in done and nodes[n].unit in been), default=-1)

    def _next_node(self, done: set[str], far: int) -> str | None:
        """The first step still to do. A scene the learner has already gone past doesn't call them back."""
        return next((n for i, n in enumerate(self.course.order)
                     if n not in done and not (i < far and self.course.nodes[n].kind == "story")), None)

    def _added_behind(self, done: set[str], far: int, cur: str | None) -> dict | None:
        """Steps that came into units the learner has already been through, when the course was extended:
        how many are left, and where the learner goes on after them."""
        order = self.course.order
        left = [n for i, n in enumerate(order) if n not in done and self.course.nodes[n].kind != "story" and i < far]
        if not cur or cur not in left:
            return None
        then = next((n for n in order[far:] if n not in done and self.course.nodes[n].kind != "story"), None)
        return {"steps": len(left), "then": then}

    def current(self, learner: Learner) -> str | None:
        done, tested, finished = self._done(learner)
        return self._next_node(done, self._far(done, tested, finished))

    def place(self, learner: Learner) -> dict | None:
        """The unit they are in, for the list of learners. None before the first lesson; no unit after the last one."""
        done, tested, finished = self._done(learner)
        far = self._far(done, tested, finished)
        cur = self._next_node(done, far)
        return self._place(done, cur, self._added_behind(done, far, cur))

    def _place(self, done: set[str], cur: str | None, added: dict | None) -> dict | None:
        node = added["then"] if added else cur
        u = self.course.units[self.course.nodes[node].unit] if node else None
        return None if not done else {"section": u.section, "unit": u.index, "title": u.title} if u else {}

    def status(self, learner: Learner) -> dict:
        done, tested, finished = self._done(learner)
        far = self._far(done, tested, finished)
        cur = self._next_node(done, far)
        cur_idx = self.course.order.index(cur) if cur else len(self.course.order)
        lis = {li.item_id: li for li in self.profile.all(learner)}
        due = {li.item_id for li in self.profile.due(learner)}
        sections = []
        for s in self.course.sections:
            units = []
            for u in s.units:
                nodes = []
                for nd in u.nodes:
                    idx = self.course.order.index(nd.id)
                    state = "done" if nd.id in done else "current" if nd.id == cur else "open" if idx < cur_idx else "locked"
                    # "lo + verb" to start with; "lo: it will happen" once they have worked that out.
                    title = "How it works: " + self.ex.grammar[nd.items[0]]["title"] if nd.kind == "grammar" and state == "done" else nd.title
                    nodes.append({"id": nd.id, "kind": nd.kind, "title": title, "state": state, "times": finished.get(nd.id, 0),
                                  "items": [self._item_brief(i, lis) for i in nd.items] if nd.kind in ("lesson", "grammar") else [],
                                  "size": len(nd.items)})
                learned = sum(1 for i in u.items if i in lis and lis[i].mastery >= USABLE)
                units.append({
                    "id": u.id, "index": u.index, "title": u.title, "goal": u.goal, "nodes": nodes,
                    "items": len(u.items), "learned": learned, "due": sum(1 for i in u.items if i in due),
                    "tested_out": u.id in tested, "checked": finished.get(f"{u.id}.check", 0) > 0,
                    "tutor_items": [self._item_brief(i, lis) for i in u.tutor_items],
                    "state": "done" if all(n["state"] == "done" for n in nodes if n["kind"] != "story" or n["state"] != "open") else
                             "current" if any(n["state"] == "current" for n in nodes) else
                             "locked" if all(n["state"] == "locked" for n in nodes) else "open",
                })
            n_items = sum(len(u.items) for u in s.units)
            sections.append({"n": s.n, "title": s.title, "goal": s.goal, "units": units, "items": n_items,
                             "learned": sum(u["learned"] for u in units),
                             "state": "done" if all(u["state"] == "done" for u in units) else
                                      "locked" if all(u["state"] == "locked" for u in units) else "current"})
        added = self._added_behind(done, far, cur)
        return {"current": cur, "sections": sections, "stats": self.stats(learner), "due": len(self.due_in_path(learner)),
                "story": self._story_so_far(learner, finished, cur_idx), "added": added, "place": self._place(done, cur, added),
                "totals": {"sections": len(sections), "units": len(self.course.units), "lessons": sum(1 for n in self.course.nodes.values() if n.kind in ("lesson", "grammar")),
                           "grammar": sum(1 for n in self.course.nodes.values() if n.kind == "grammar"),
                           "items": sum(len(u.items) for u in self.course.units.values()),
                           "done_lessons": sum(1 for n in done if n in self.course.nodes and self.course.nodes[n].kind in ("lesson", "grammar"))}}

    def _story_so_far(self, learner: Learner, finished: dict[str, int], cur_idx: int) -> dict | None:
        """How much of the story has been read, the next scene that is open, and one from another day to say from memory."""
        story = self.play.story
        if not story.scenes:
            return None
        at = {n: i for i, n in enumerate(self.course.order)}
        nodes = [(f"{s.unit}.story", s) for s in story.scenes if f"{s.unit}.story" in at]
        nxt = next(((n, s) for n, s in nodes if n not in finished), None)
        played = [r for r in self._runs(learner) if r.kind == "story" and r.finished_at]
        said = {r.node_id for r in played if _from_memory(r)}
        old = {r.node_id for r in played if r.day < today()} - said
        say = next(((n, s) for n, s in nodes if n in old), None)
        return {"title": story.title, "title_en": story.title_en, "total": len(nodes), "read": sum(1 for n, _ in nodes if n in finished),
                "next": {"node": nxt[0], "chapter": story.number(nxt[1].unit), "title": nxt[1].title, "title_en": nxt[1].title_en,
                         "open": at[nxt[0]] <= cur_idx} if nxt else None,
                "said": len(said), "say": {"node": f"say:{say[0]}", "chapter": story.number(say[1].unit), "title_en": say[1].title_en} if say else None}

    def _item_brief(self, item_id: str, lis: dict) -> dict:
        it = self.pack.items[item_id]
        li = lis.get(item_id)
        return {"id": it.id, "form": it.form, "kind": it.kind, "mastery": round(li.mastery, 2) if li else None,
                "mastered": bool(li and li.mastered)}

    def stats(self, learner: Learner) -> dict:
        runs = [r for r in self._runs(learner) if r.finished_at]
        by_day: dict[str, int] = {}
        for r in [*runs, *self.db.scalars(select(LearnerText).where(LearnerText.learner_id == learner.id))]:
            by_day[r.day] = by_day.get(r.day, 0) + (r.xp or 0)
        goal = int((learner.preferences or {}).get("daily_xp", DAILY_XP))
        d = date.fromisoformat(today())
        streak = 0
        if by_day.get(d.isoformat()):
            streak = 1
        day = d - timedelta(days=1)
        while by_day.get(day.isoformat()):
            streak += 1
            day -= timedelta(days=1)
        week = [{"day": (d - timedelta(days=i)).isoformat(), "xp": by_day.get((d - timedelta(days=i)).isoformat(), 0)} for i in range(6, -1, -1)]
        return {"xp_today": by_day.get(d.isoformat(), 0), "goal": goal, "streak": streak, "xp_total": sum(by_day.values()),
                "lessons": sum(1 for r in runs if r.kind in ("lesson", "grammar")), "week": week,
                "streak_alive": bool(by_day.get(d.isoformat())), "best_streak": _best_streak(by_day)}

    # ------------------------------------------------------------------ starting
    def start(self, learner: Learner, node_id: str, queue: list[dict] | None = None) -> LessonRun:
        if node_id == "refresh":
            return self._new_run(learner, "refresh", "review", self._refresh_queue(learner))
        if node_id == "again":  # what slipped this week (week.py); nothing slipped: whatever is due or weakest
            return self._new_run(learner, "again", "review", queue or self._refresh_queue(learner))
        if node_id.startswith("jump:"):
            return self._start_jump(learner, node_id.split(":", 1)[1])
        if node_id == "chain":
            met = {li.item_id for li in self.profile.all(learner)}
            return self._new_run(learner, node_id, "chain", [{**s, "mode": "chain", "tries": 0} for s in self.lab.chain(self.rng, met, CHAIN_STEPS)])
        if node_id == "patterns":
            return self._new_run(learner, node_id, "patterns", [{"item": p, "mode": "review"} for p in self.shaky_patterns(learner, PATTERN_MIX)])
        if node_id == "sentences":
            return self._new_run(learner, node_id, "sentences", [{"item": i, "mode": "review", "kind": "say"} for i in self.sentence_items(learner)])
        if node_id.startswith("drill:"):
            return self._new_run(learner, node_id, "drill", self._drill_queue(learner, node_id.split(":", 1)[1]))
        if node_id.startswith("say:"):  # a scene that has been read, once more: now the learner says the lines
            run = self._new_run(learner, node_id[4:], "story", [])
            run.queue = [{"step": i, "mode": "memory", "tries": 0} for i in self.play.from_memory(self._scene(run), self._met(learner, run.node_id))]
            return run
        nd = self.course.nodes[node_id]
        if nd.kind == "story":
            queue = [{"step": i, "mode": "story", "tries": 0} for i in self.play.acts(self.play.story.scene(nd.unit))]
        elif nd.kind == "lesson":
            queue = self._lesson_queue(learner, nd)
        elif nd.kind == "grammar":
            queue = self._grammar_queue(learner, nd)
        elif nd.kind == "review":
            queue = self._review_queue(learner, nd)
        else:
            queue = [{"item": i, "mode": "check"} for i in self.rng.sample(nd.items, len(nd.items))]
        return self._new_run(learner, node_id, nd.kind, queue)

    def _new_run(self, learner: Learner, node_id: str, kind: str, queue: list[dict]) -> LessonRun:
        ss = StudySession(learner_id=learner.id, mode="path", started_at=utcnow(), ended_at=utcnow())
        self.db.add(ss)
        self.db.flush()
        run = LessonRun(learner_id=learner.id, session_id=ss.id, node_id=node_id, kind=kind, queue=queue, pos=0,
                        episode_ids=[], results=[])
        self.db.add(run)
        self.db.flush()
        return run

    def due_in_path(self, learner: Learner) -> list[str]:
        return [li.item_id for li in self.profile.due(learner) if li.item_id in self.course.item_unit
                and li.item_id in self.course.units[self.course.item_unit[li.item_id]].teachable]

    def _refresh_queue(self, learner: Learner) -> list[dict]:
        """Words due for a check, oldest first: the way to keep reviews from piling up."""
        due = self.due_in_path(learner)[:REFRESH_SIZE]
        if len(due) < REFRESH_SIZE:
            weak = sorted((li for li in self.profile.all(learner) if li.item_id not in due and li.item_id in self.course.item_unit
                           and li.item_id in self.course.units[self.course.item_unit[li.item_id]].teachable),
                          key=lambda li: li.mastery)
            due += [li.item_id for li in weak][: REFRESH_SIZE - len(due)]
        self.rng.shuffle(due)
        return [{"item": i, "mode": "review"} for i in due]

    def _joined_later(self, learner: Learner, nd: Node) -> list[str]:
        """Words that came into an earlier lesson after the learner had finished it, because the course grew."""
        finished = {r.node_id for r in self._runs(learner) if r.finished_at and r.kind == "lesson"}
        met = {li.item_id for li in self.profile.all(learner)}
        before = self.course.order[:self.course.order.index(nd.id)]
        return [i for n in before if n in finished for i in self.course.nodes[n].items if i not in met]

    def _lesson_queue(self, learner: Learner, nd: Node) -> list[dict]:
        new = list(nd.items) + self._joined_later(learner, nd)[:LATE_PER_LESSON]
        n_due = len(self.due_in_path(learner))
        reviews = self._review_items(learner, nd, min(MAX_REVIEWS, REVIEWS_PER_LESSON + n_due // 15))
        q: list[dict] = []
        for i, x in enumerate(new):
            q.append({"item": x, "mode": "intro"})
            if i >= 1:
                q.append({"item": new[i - 1], "mode": "use"})
            if reviews and i >= 1:
                q.append({"item": reviews.pop(0), "mode": "review"})
                if len(reviews) > len(new) - i:
                    q.append({"item": reviews.pop(0), "mode": "review"})
        q.append({"item": new[-1], "mode": "use"})
        q += [{"item": r, "mode": "review"} for r in reviews]
        # Every lesson also works with sentence structure: two patterns already taught, changed or built.
        for i, p in enumerate(self._structure_items(learner, nd, STRUCTURE_PER_LESSON)):
            q.insert(min(len(q), 3 + i * 4), {"item": p, "mode": "use"})
        return q

    def _grammar_queue(self, learner: Learner, nd: Node) -> list[dict]:
        """How it works: work it out from an example, then the rule, then use it in more and more of your own words."""
        q: list[dict] = []
        for p in nd.items:
            q += [{"item": p, "mode": "intro", "kind": "notice"},
                  {"item": p, "mode": "intro", "kind": "rule"},
                  {"item": p, "mode": "use", "kind": "judge"},
                  {"item": p, "mode": "use", "kind": "transform"},
                  {"item": p, "mode": "use", "kind": "pfill"},
                  {"item": p, "mode": "use", "kind": "build"},
                  {"item": p, "mode": "use", "kind": "transform"},
                  {"item": p, "mode": "use", "kind": "write"}]
        # One or two earlier patterns, so the rules keep building on each other.
        q += [{"item": r, "mode": "review"} for r in self._structure_items(learner, nd, 2)]
        return q

    def _drill_queue(self, learner: Learner, pattern: str) -> list[dict]:
        """One pattern on its own. Somebody who hasn't met it yet works it out first, as in its lesson."""
        met = any(li.item_id == pattern for li in self.profile.all(learner))
        first = [] if met else [{"item": pattern, "mode": "intro", "kind": "notice"}, {"item": pattern, "mode": "intro", "kind": "rule"}]
        kinds = ["judge", "transform", "pfill", "build", "transform", "say", "write"]
        return first + [{"item": pattern, "mode": "use" if k else "review", "kind": kind} for k, kind in enumerate(kinds)]

    def shaky_patterns(self, learner: Learner, n: int) -> list[str]:
        """Patterns met so far: the ones due for a check first, then the weakest. A short list comes round again."""
        now = utcnow()
        met = [li for li in self.profile.all(learner) if li.item_id in self.ex.grammar]
        met.sort(key=lambda li: (not (li.next_due and li.next_due <= now), li.mastery, self.rng.random()))
        ids = [li.item_id for li in met][:n]
        return (ids * 3)[:n]

    def sentence_items(self, learner: Learner) -> list[str]:
        """What to ask a whole sentence about: words and patterns that sit well enough, the ones due first, each with a
        sentence made only of words the learner has met. Nothing as long as there are too few of them."""
        known, now = self._met(learner), utcnow()
        sure = [li for li in self.profile.known(learner, SENTENCE_FROM) if li.item_id in self.pack.items]
        self.rng.shuffle(sure)
        sure.sort(key=lambda li: not (li.next_due and li.next_due <= now))
        rules = [li.item_id for li in sure if li.item_id in self.ex.grammar][:SENTENCE_RULES]
        words: list[str] = []
        for li in sure:
            if len(words) < SENTENCES - len(rules) and self.pack.items[li.item_id].kind != "pattern" \
                    and any(u.s.en and self.ex._sayable(u.s, known) for u in self.ex.pool.uses(li.item_id)):
                words.append(li.item_id)
        out = [*rules, *words] if len(words) >= SENTENCES_MIN else []
        self.rng.shuffle(out)
        return out

    def _structure_items(self, learner: Learner, nd: Node, n: int) -> list[str]:
        """Grammar patterns taught before this node: due first, then the weakest."""
        before: list[str] = []
        for nid in self.course.order:
            if nid == nd.id:
                break
            node = self.course.nodes[nid]
            if node.kind == "grammar":
                before += [p for p in node.items if p not in nd.items]
        if not before:
            return []
        lis = {li.item_id: li for li in self.profile.all(learner)}
        now = utcnow()
        key = lambda p: (not (p in lis and lis[p].next_due and lis[p].next_due <= now), lis[p].mastery if p in lis else 0.0, self.rng.random())
        return sorted(dict.fromkeys(before), key=key)[:n]

    def _review_items(self, learner: Learner, nd: Node, n: int) -> list[str]:
        """Older items for a lesson: due ones first, then the weakest from earlier in the path."""
        before = set()
        for nid in self.course.order:
            if nid == nd.id:
                break
            node = self.course.nodes[nid]
            if node.kind == "lesson":
                before.update(node.items)
        lis = [li for li in self.profile.all(learner) if li.item_id in before and li.item_id not in nd.items]
        now = utcnow()
        due = sorted((li for li in lis if li.next_due and li.next_due <= now), key=lambda li: li.next_due)
        weak = sorted((li for li in lis if li not in due), key=lambda li: li.mastery)
        picks = [li.item_id for li in due[:n]]
        picks += [li.item_id for li in weak if li.item_id not in picks][: n - len(picks)]
        return picks

    def _review_queue(self, learner: Learner, nd: Node) -> list[dict]:
        lis = {li.item_id: li for li in self.profile.all(learner)}
        now = utcnow()
        is_due = lambda i: i in lis and lis[i].next_due is not None and lis[i].next_due <= now
        items = sorted(nd.items, key=lambda i: (not is_due(i), lis[i].mastery if i in lis else 0.0, self.rng.random()))[:12]
        self.rng.shuffle(items)
        return [{"item": i, "mode": "review"} for i in items]

    def _start_jump(self, learner: Learner, unit_id: str) -> LessonRun:
        done, tested, _ = self._done(learner)
        units = []
        for u in self.course.units_in_order():
            if u.id == unit_id:
                break
            if not all(n.id in done for n in u.nodes if n.kind != "story"):
                units.append(u)
        pool = [(u.id, i) for u in units for i in u.teachable]
        # Spread the sample over the units, the later (harder) ones a little more.
        self.rng.shuffle(pool)
        pool.sort(key=lambda p: -[u.id for u in units].index(p[0]) + self.rng.random() * 3)
        picks = [i for _, i in pool[:JUMP_ITEMS]]
        self.rng.shuffle(picks)
        run = self._new_run(learner, f"jump:{unit_id}", "jump", [{"item": i, "mode": "check"} for i in picks])
        run.results = []
        return run

    # ------------------------------------------------------------------ inside a run
    def _known(self, learner: Learner) -> set[str]:
        return self.ex._known(learner)

    def _met(self, learner: Learner, node_id: str = "") -> set[str]:
        """Every word the learner has come across so far: taught in the path before this step, or met anywhere."""
        out = set(self.ex.pool.names)
        if node_id in self.course.nodes:
            for nid in self.course.order:
                if nid == node_id:
                    break
                for i in self.course.nodes[nid].items:
                    out.update(self._item_words(i))
        for li in self.profile.all(learner):
            if li.item_id in self.pack.items:
                out.update(self._item_words(li.item_id))
        return out

    def _item_words(self, item_id: str) -> set[str]:
        got = self._words_of.get(item_id)
        if got is None:
            it = self.pack.items[item_id]
            ws = {w for f in self.ex.pool.forms(it) for w in words_of(f)}
            if it.kind == "pattern":
                ws |= self.ex.patterns.key_words(item_id)
            got = self._words_of[item_id] = ws
        return got

    def exercise(self, learner: Learner, run: LessonRun) -> dict:
        """The exercise at the run's position, built when first asked for."""
        if run.kind == "story" and not run.finished_at:
            memory = frozenset(q["step"] for q in run.queue) if _from_memory(run) else None
            return {"run": self._run_json(run), "scene": {**self.play.screen(self._scene(run), self._met(learner, run.node_id), run.id, memory), "results": run.results}}
        if run.kind == "chain" and not run.finished_at and run.pos < len(run.queue):
            return {"run": self._run_json(run), "chain": self._link(run)}
        if run.finished_at or run.pos >= len(run.queue):
            return self.finish(learner, run)
        self.ex.session_id = run.session_id
        ids = list(run.episode_ids)
        while len(ids) <= run.pos:
            entry = run.queue[len(ids)]
            used = self._used_sentences(ids)
            mates = [q["item"] for q in run.queue if q["item"] != entry["item"]]
            met = self._met(learner, run.node_id)
            ep = self.ex.make(learner, entry["item"], entry["mode"], met, used,
                              {"mode": entry["mode"], "mates": mates, "kind": entry.get("kind"), "met": met})
            if ep is None:  # nothing to build it from: drop it from this run
                q = list(run.queue)
                q.pop(len(ids))
                run.queue = q
                if len(ids) >= len(run.queue):
                    run.episode_ids = ids
                    return self.finish(learner, run)
                continue
            ids.append(ep.id)
        run.episode_ids = ids
        self.db.flush()
        ep = self.db.get(Episode, ids[run.pos])
        return {"run": self._run_json(run), "exercise": self.ex.public(ep)}

    def _used_sentences(self, ids: list[int]) -> set[str]:
        if not ids:
            return set()
        eps = self.db.scalars(select(Episode).where(Episode.id.in_(ids))).all()
        return {sid for e in eps for sid in [e.scene.get("sentence"), *(e.scene.get("also") or [])]}

    def _episode(self, run: LessonRun) -> Episode | None:
        if run.pos < len(run.episode_ids):
            return self.db.get(Episode, run.episode_ids[run.pos])
        return None

    # ------------------------------------------------------------------ change one thing at a time
    def _link(self, run: LessonRun) -> dict:
        """The step to do now, and the sentences made on the way here."""
        return {**self.lab.change(run.queue[run.pos]), "tries": run.queue[run.pos]["tries"],
                "made": [{"parts": r["said"]["parts"], "en": r["said"]["en"], "success": r["success"]} for r in run.results]}

    def _turn(self, learner: Learner, run: LessonRun, answer: str = "", give_up: bool = False) -> dict:
        if run.finished_at or run.pos >= len(run.queue) or len(run.results) > run.pos:
            return {"done": True, "already": True, "run": self._run_json(run)}
        step = run.queue[run.pos]
        spec, tries = self.lab.spec(step["to"]), step["tries"]
        got = {"ok": False, "text": ""} if give_up else self.lab.check(spec, answer)
        if got.get("why") == "empty":
            return {"done": False, "text": got["text"], "run": self._run_json(run)}
        if not got["ok"] and not give_up and tries + 1 < CHAIN_TRIES:
            q = list(run.queue)
            q[run.pos] = {**step, "tries": tries + 1}
            run.queue = q
            self.db.flush()
            return {"done": False, "text": got["text"], "tokens": got.get("tokens"), "run": self._run_json(run)}
        said = self.lab.result(step)
        success = got["ok"]
        run.results = [*run.results, {"item": step["item"], "type": "chain", "mode": "chain", "success": success and not tries, "rungs": tries, "said": said}]
        # What the course has already introduced counts as practised; the rest was only a try.
        known = {li.item_id for li in self.profile.all(learner)}
        if step["item"] in known:
            first = sum(1 for r in run.results if r["item"] == step["item"]) == 1
            self.profile.record(learner, step["item"], credit=CHAIN_CREDIT[min(tries, 2)] if success else 0.0, context="lab", rungs=tries,
                                spacing="short", success=success, advance=first)
        self.profile.update_skill(learner, "writing", {"used_target_correctly": success, "verdict": "correct" if success else "wrong"})
        self.db.flush()
        return {"done": True, "ok": success, "first": success and not tries, "note": got.get("note", "") or got.get("text", ""), "said": said, "run": self._run_json(run)}

    def _nudge(self, learner: Learner, run: LessonRun) -> dict:
        """First what doesn't change, then the whole sentence."""
        if run.pos >= len(run.queue) or len(run.results) > run.pos:
            return {"done": True, "already": True, "run": self._run_json(run)}
        step = run.queue[run.pos]
        if step.get("nudged"):
            return self._turn(learner, run, give_up=True)
        q = list(run.queue)
        q[run.pos] = {**step, "nudged": True, "tries": max(1, step["tries"])}
        run.queue = q
        self.db.flush()
        said = self.lab.result(step)
        gaps = any(p.get("new") for p in said["parts"])
        text = said["note"] if gaps or step["to"]["ask"] == "yesno" else "Nothing new goes in this time. Something comes out: what?"
        return {"done": False, "hint": True, "parts": [{"role": p["role"], "t": "" if p.get("new") else p["t"]} for p in said["parts"]] if gaps else None,
                "text": text, "run": self._run_json(run)}

    # ------------------------------------------------------------------ a scene of the story
    def _scene(self, run: LessonRun):
        return self.play.story.scene(self.course.nodes[run.node_id].unit)

    def _act(self, learner: Learner, run: LessonRun, **kw) -> dict:
        """One go at the scene's next question, reply or line of the learner's own."""
        if run.finished_at or run.pos >= len(run.queue):
            return {"done": True, "already": True, "run": self._run_json(run)}
        act = run.queue[run.pos]
        scene = self._scene(run)
        out = self.play.check(scene, act["step"], act.get("tries", 0), self._met(learner, run.node_id), names=self.ex.names_for(learner),
                              memory=_from_memory(run), **kw)
        q = list(run.queue)
        q[run.pos] = {**act, "text": kw.get("answer"), "tries": act.get("tries", 0) + (0 if out["done"] or out.get("free") else 1)}
        run.queue = q
        if out["done"]:
            kind = scene.steps[act["step"]].kind
            if _from_memory(run) and kind != "own":
                kind = "say"
            run.results = [*run.results, {"step": act["step"], "type": kind, "mode": "story", "success": bool(out["ok"]),
                                          "rungs": act.get("tries", 0), "said": out["said"], "missed": bool(out.get("missed"))}]
            run.pos += 1
            skill = "writing" if kind in ("build", "own", "say") else "reading"
            self.profile.update_skill(learner, skill, {"used_target_correctly": out["ok"], "verdict": "correct" if out["ok"] else "wrong"})
        self.db.flush()
        return {**out, "step": act["step"], "run": self._run_json(run)}

    def _credit_scene(self, learner: Learner, run: LessonRun) -> None:
        """Following a scene is a sign that its words are known in one more place. It is no check: nothing
        is scheduled by it, and mastery moves only a little, and only when most of the scene went right."""
        right = sum(1 for r in run.results if r["success"])
        if not run.results or right < 0.7 * len(run.results):
            return
        said = {w for s in self._scene(run).steps if s.kind in ("line", "tell") for w in words_of(s.pap)}
        for li in self.profile.all(learner):
            it = self.pack.items.get(li.item_id)
            if it is None or it.kind == "pattern" or li.mastery < USABLE:
                continue
            if any(set(words_of(f)) <= said for f in self.ex.pool.forms(it)):
                li.contexts = sorted({*li.contexts, "story"})
                li.mastery = round(max(li.mastery, min(0.6, li.mastery + 0.05)), 4)

    def answer(self, learner: Learner, run: LessonRun, **kw) -> dict:
        if run.kind == "story":
            return self._act(learner, run, option=kw.get("option"), order=kw.get("order"), answer=kw.get("answer"))
        if run.kind == "chain":
            return self._turn(learner, run, kw.get("answer") or "")
        ep = self._episode(run)
        if ep is None:
            return {"error": "no exercise"}
        out = self.ex.answer(learner, ep, **kw)
        if out.get("done") and not out.get("already") and not out.get("rule"):
            self._note(run, ep, out)
        return {**out, "run": self._run_json(run)}

    def hint(self, learner: Learner, run: LessonRun) -> dict:
        if run.kind == "story":  # "Show me": the line that fits, and on with the story
            return self._act(learner, run, give_up=True)
        if run.kind == "chain":
            return self._nudge(learner, run)
        ep = self._episode(run)
        if ep is None:
            return {"hint": None}
        out = self.ex.hint(learner, ep)
        h = out.get("hint") or {}
        if h.get("done"):
            self._note(run, ep, h)
        return {**out, "run": self._run_json(run)}

    def _note(self, run: LessonRun, ep: Episode, out: dict) -> None:
        entry = run.queue[run.pos]
        res = list(run.results)
        res.append({"item": ep.item_id, "type": ep.scene["type"], "mode": entry["mode"], "success": bool(out.get("success")),
                    "rungs": ep.max_rung})
        run.results = res
        retried = {q["item"] for q in run.queue if q["mode"] == "retry"}
        if not out.get("success") and run.kind in ("lesson", "review", "grammar", "drill", "patterns", "sentences") and entry["mode"] != "retry" and ep.item_id not in retried:
            run.queue = list(run.queue) + [{"item": ep.item_id, "mode": "retry"}]
        self.db.flush()

    def claim(self, learner: Learner, run: LessonRun) -> dict:
        """"That's what I meant" after a typed meaning was shown: counts, but less than a match."""
        if run.kind == "story":  # "Mine is right too", about the line just typed
            typed = run.queue[run.pos].get("text") if not run.finished_at and run.pos < len(run.queue) else None
            return self._act(learner, run, answer=typed, claim=True) if typed else {"ok": False, "run": self._run_json(run)}
        ep = self._episode(run)
        if ep is None:
            return {"ok": False}
        out = self.ex.claim(learner, ep)
        if out.get("ok") and run.results:
            res = list(run.results)
            if res[-1]["item"] == ep.item_id:
                res[-1] = {**res[-1], "success": True, "claimed": True}
                run.results = res
                # The retry added for the miss is no longer needed.
                q = list(run.queue)
                for i in range(len(q) - 1, run.pos, -1):
                    if q[i]["item"] == ep.item_id and q[i]["mode"] == "retry":
                        q.pop(i)
                        break
                run.queue = q
        self.db.flush()
        return {**out, "run": self._run_json(run)}

    def guide(self, learner: Learner, unit_id: str) -> dict:
        """The unit's guidebook: how its sentences work, a sentence for each word, and the words already met.
        Nothing is explained before the learner has had a go at working it out: until then a pattern comes
        without its rule, and a sentence says that its word is new, so the page can keep the English back."""
        u = self.course.units[unit_id]
        lis = {li.item_id: li for li in self.profile.all(learner)}
        rules = []
        for p in (i for nd in u.nodes if nd.kind == "grammar" for i in nd.items):
            pap, en = self.ex.shows(p)
            rules.append({"id": p, "title": self.ex.grammar[p]["title"] if p in lis else self.pack.items[p].form, "example": pap, "en": en, "met": p in lis,
                          "rule": self.ex.grammar[p]["rule"] if p in lis else ""})
        phrases, met, seen = [], [], set()
        words = [i for i in u.items if self.pack.items[i].kind != "pattern"]
        for item_id in words:
            it, li = self.pack.items[item_id], lis.get(item_id)
            sents = sorted((x.s for x in self.ex.pool.uses(item_id) if x.s.authored and x.s.en and x.s.id not in seen), key=lambda x: len(x.words))
            if sents:
                # Three words or more say something about the word; "Bon." doesn't.
                best = next((x for x in sents if len(x.words) >= 3), sents[-1])
                seen.add(best.id)
                phrases.append({"pap": best.pap, "en": best.en, "item": item_id, "met": li is not None})
            if li:
                met.append({"id": it.id, "form": it.form, "gloss": it.gloss, "mastery": round(li.mastery, 2)})
        return {"id": u.id, "section": u.section, "index": u.index, "title": u.title, "goal": u.goal, "rules": rules, "phrases": phrases, "met": met,
                "coming": len(words) - len(met),
                "tutor_items": [{"id": i, "form": self.pack.items[i].form} for i in u.tutor_items]}

    def advance(self, learner: Learner, run: LessonRun) -> dict:
        if run.kind == "story":
            return self.finish(learner, run) if run.pos >= len(run.queue) else self.exercise(learner, run)
        if run.kind == "chain":
            if len(run.results) <= run.pos < len(run.queue):
                self._turn(learner, run, give_up=True)
            run.pos += 1
            self.db.flush()
            return self.finish(learner, run) if run.pos >= len(run.queue) else self.exercise(learner, run)
        ep = self._episode(run)
        if ep is not None and not ep.finished and ep.scene.get("type") == "rule":
            self.ex.seen_rule(ep)
        elif ep is not None and not ep.finished:
            # Skipping counts as not knowing it this time.
            out = self.ex._reveal(learner, ep, dict(ep.scene), credit=0.0, success=False, verdict="skipped")
            self._note(run, ep, out)
        run.pos += 1
        self.db.flush()
        return self.exercise(learner, run)

    def finish(self, learner: Learner, run: LessonRun) -> dict:
        if not run.finished_at:
            res = run.results
            firsts = [r for r in res if r["mode"] != "retry"]
            right = sum(1 for r in firsts if r["success"])
            share = right / len(firsts) if firsts else 0.0
            if run.kind in ("check", "jump"):
                run.passed = share >= PASS
            xp = {"lesson": 10, "grammar": 12, "story": 12, "review": 10, "check": 15, "jump": 10, "chain": 8, "drill": 8, "patterns": 10, "sentences": 10}[run.kind]
            xp += min(5, right // 2)
            if firsts and right == len(firsts):
                xp += 5
            if run.passed:
                xp += 10
            run.xp = xp
            run.finished_at = utcnow()
            run.day = today()
            ss = self.db.get(StudySession, run.session_id) if run.session_id else None
            if ss:
                ss.ended_at = utcnow()
            if run.kind == "story":
                self._credit_scene(learner, run)
            if run.kind == "jump" and run.passed:
                self._open_up_to(learner, run.node_id.split(":", 1)[1])
            self.db.flush()
        return {"run": self._run_json(run), "summary": self._summary(learner, run)}

    def _open_up_to(self, learner: Learner, unit_id: str) -> None:
        done, tested, _ = self._done(learner)
        prefs = dict(learner.preferences or {})
        t = set(prefs.get("tested_out", []))
        for u in self.course.units_in_order():
            if u.id == unit_id:
                break
            if all(n.id in done for n in u.nodes if n.kind != "story"):
                continue
            t.add(u.id)
            for item_id in u.teachable:
                li = self.profile.get(learner, item_id)
                if li.mastery < 0.6:
                    li.mastery = 0.6
                    li.assumed_from_placement = True
                    li.next_due = utcnow() + timedelta(days=1)  # checked soon in reviews, not trusted blindly
        prefs["tested_out"] = sorted(t)
        learner.preferences = prefs
        self.profile.update_level(learner, self.pack)

    def _summary(self, learner: Learner, run: LessonRun) -> dict:
        firsts = [r for r in run.results if r["mode"] != "retry"]
        right = sum(1 for r in firsts if r["success"])
        took = (run.finished_at or utcnow()) - run.started_at
        items = list(dict.fromkeys(r["item"] for r in run.results if "item" in r))
        lis = {li.item_id: li for li in self.profile.all(learner)}
        more = {}
        if run.kind == "story":
            scene, met = self._scene(run), self._met(learner, run.node_id)
            story = self.play.story
            more = {"title": scene.title, "title_en": scene.title_en, "story": story.title, "chapter": story.number(scene.unit),
                    "chapters": len(story.scenes), "memory": _from_memory(run), "transcript": self.play.transcript(scene, met, run.results),
                    "words": self.play.fresh_words(scene, met)}
        if run.kind == "chain":
            start = self.lab.say(self.lab.spec(run.queue[0]["from"])) if run.queue else None
            more = {"chain": [{"parts": start.parts, "en": start.en, "success": True}] if start else []}
            more["chain"] += [{"parts": r["said"]["parts"], "en": r["said"]["en"], "success": r["success"]} for r in run.results]
        return {
            **more,
            "kind": run.kind, "node": run.node_id, "xp": run.xp, "right": right, "total": len(firsts),
            "accuracy": round(right / len(firsts), 2) if firsts else None, "passed": run.passed,
            "seconds": int(took.total_seconds()), "hints": sum(r["rungs"] for r in run.results),
            "items": [{"id": i, "form": self.pack.items[i].form, "gloss": self.pack.items[i].gloss,
                       "mastery": round(lis[i].mastery, 2) if i in lis else 0,
                       "new": any(r["item"] == i and r["mode"] == "intro" for r in run.results)} for i in items],
            "stats": self.stats(learner), "next": self.current(learner),
        }

    def _run_json(self, run: LessonRun) -> dict:
        title = ""
        if run.node_id == "refresh":
            title = "Refresh: words due for a check"
        elif run.node_id == "again":
            title = "Once more: what slipped this week"
        elif run.node_id.startswith("jump:"):
            u = self.course.units.get(run.node_id.split(":", 1)[1])
            title = f"Jump ahead to {u.title}" if u else "Jump ahead"
        elif run.node_id == "chain":
            title = "Change one thing"
        elif run.node_id == "patterns":
            title = "Grammar: what's due or shaky"
        elif run.node_id == "sentences":
            title = "Whole sentences"
        elif run.node_id.startswith("drill:"):
            title = "Grammar: " + self.ex.grammar.get(run.node_id[6:], {}).get("title", "")
        elif run.node_id in self.course.nodes:
            nd = self.course.nodes[run.node_id]
            u = self.course.units[nd.unit]
            title = f"{u.title} · {nd.title}"
        return {"id": run.id, "node": run.node_id, "kind": run.kind, "title": title, "pos": run.pos, "total": len(run.queue),
                "done": sum(1 for _ in run.results), "right": sum(1 for r in run.results if r["success"]),
                "finished": bool(run.finished_at)}


def _best_streak(by_day: dict[str, int]) -> int:
    days = sorted(date.fromisoformat(d) for d, xp in by_day.items() if xp and d)
    best = run = 0
    prev = None
    for d in days:
        run = run + 1 if prev and (d - prev).days == 1 else 1
        best = max(best, run)
        prev = d
    return best

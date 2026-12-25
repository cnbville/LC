"""Seven days looked back on: what was done, what is new, what stuck and what slipped.

Everything is counted from the learner's own answers. No model is asked, so it works offline.
Two words have a fixed meaning here:

  stuck    it came back two days or more after it was last practised, and was right with no hint.
           An answer given minutes after the lesson says little about memory; this one does.
  slipped  the last try at it was wrong, or half of the tries were. Getting it right in the second
           go at the end of the same lesson doesn't put it right: that was still in the ear.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone

from sqlalchemy import select

from ..db import Episode, Learner, LearnerText, LessonRun, StudySession
from .lesson import Path, today
from .readings import Reading

DAYS = 7
AWAY = 2  # days since the last practice before a right answer counts as remembered
AGAIN = 10  # how many slipped items one round of "go over them again" takes
TWICE = 7  # up to this many are each met in two sentences
ANSWER_TIME = timedelta(minutes=2)  # a lesson left open over lunch doesn't count as an hour of study
SCENE_TIME = timedelta(minutes=12)
MADE = ("build", "transform", "say")  # exercises where the learner puts a whole sentence together
NO_LESSON = ("story", "read")  # a scene, or a text from the library


@dataclass(slots=True)
class Go:
    """One answer to one task, in a lesson, in Practice or with the tutor."""

    id: int
    session: int
    item: str
    day: date
    right: bool
    hints: int
    mode: str  # intro, use, review, check, retry; "" outside the course path
    type: str


@dataclass(slots=True)
class Slip:
    item: str
    missed: int
    seen: int
    last: int  # the answer it last went wrong in


def local_day(t: datetime) -> date:
    """The database keeps UTC; the learner's days are the ones on their own calendar."""
    return t.replace(tzinfo=timezone.utc).astimezone().date()


class Week:
    def __init__(self, path: Path, readings: list[Reading] | None = None):
        self.path = path
        self.db = path.db
        self.pack = path.pack
        self.readings = readings or []

    # ------------------------------------------------------------------ reading the answers
    def _goes(self, learner: Learner, until: date) -> list[Go]:
        """Every answer up to a day, oldest first."""
        rows = self.db.execute(
            select(Episode.id, Episode.session_id, Episode.item_id, Episode.finished_at, Episode.outcome, Episode.max_rung,
                   Episode.scene["mode"].as_string())
            .where(Episode.learner_id == learner.id, Episode.finished.is_(True), Episode.finished_at.is_not(None))
            .order_by(Episode.finished_at, Episode.id)).all()
        out = []
        for id_, session, item, at, outcome, rung, mode in rows:
            kind = outcome.get("type", "")
            if "success" not in outcome or kind == "rule" or item not in self.pack.items:
                continue
            day = local_day(at)
            if day <= until:
                out.append(Go(id_, session, item, day, bool(outcome["success"]), rung or 0, mode or "", kind))
        return out

    def _span(self, goes: list[Go], runs: list[LessonRun], texts: list[LearnerText], start: date, end: date) -> dict:
        """The numbers of one stretch of days."""
        firsts: dict[str, date] = {}
        last: dict[str, date] = {}
        back: list[tuple[Go, int]] = []  # what came back after a break, and how long the break was
        for g in goes:
            firsts.setdefault(g.item, g.day)
            away = (g.day - last[g.item]).days if g.item in last else 0
            if away >= AWAY and start <= g.day <= end:
                back.append((g, away))
            last[g.item] = g.day
        here = [g for g in goes if start <= g.day <= end]
        tries = [g for g in here if g.mode != "retry"]
        new = [i for i, d in firsts.items() if start <= d <= end]
        a, z = start.isoformat(), end.isoformat()
        runs = [r for r in runs if a <= r.day <= z]
        texts = [t for t in texts if a <= t.day <= z]
        return {"goes": here, "tries": tries, "back": back, "new": new, "runs": runs, "texts": texts, "firsts": firsts}

    def _totals(self, learner: Learner, s: dict) -> dict:
        days = {g.day.isoformat() for g in s["goes"]} | {r.day for r in s["runs"]} | {t.day for t in s["texts"]}
        kept = sum(1 for g, _ in s["back"] if g.right and not g.hints)
        return {
            "days": len(days),
            "lessons": sum(1 for r in s["runs"] if r.kind not in NO_LESSON),
            "scenes": sum(1 for r in s["runs"] if r.kind == "story"),
            "reads": sum(1 for r in s["runs"] if r.kind == "read"),
            "words": sum(1 for i in s["new"] if self.pack.items[i].kind != "pattern"),
            "patterns": sum(1 for i in s["new"] if self.pack.items[i].kind == "pattern"),
            "right": sum(1 for g in s["tries"] if g.right), "tries": len(s["tries"]),
            "back": len(s["back"]), "kept": kept,
            "minutes": self._minutes(learner, s),
            "texts": len(s["texts"]), "written": sum(t.sentences for t in s["texts"]),
            "xp": sum(r.xp or 0 for r in s["runs"]) + sum(t.xp or 0 for t in s["texts"]),
        }

    def _minutes(self, learner: Learner, s: dict) -> int:
        """About how long it took: a session's own length, but no more than two minutes for each answer in it."""
        answers = Counter(g.session for g in s["goes"])
        scenes = {r.session_id for r in s["runs"] if r.kind in NO_LESSON}
        ids = set(answers) | scenes | {r.session_id for r in s["runs"] if r.session_id}
        if not ids:
            return 0
        total = timedelta()
        for id_, began, ended in self.db.execute(select(StudySession.id, StudySession.started_at, StudySession.ended_at)
                                                 .where(StudySession.learner_id == learner.id)):
            if id_ in ids and ended:
                total += min(ended - began, SCENE_TIME if id_ in scenes else ANSWER_TIME * max(1, answers[id_]))
        return round(total.total_seconds() / 60)

    # ------------------------------------------------------------------ what the page shows
    def report(self, learner: Learner, back: int = 0) -> dict:
        """The seven days ending today, or the seven that ended `back` weeks earlier."""
        end = date.fromisoformat(today()) - timedelta(days=DAYS * back)
        start = end - timedelta(days=DAYS - 1)
        goes = self._goes(learner, end)
        runs = [r for r in self.path._runs(learner) if r.finished_at and r.day]
        texts = list(self.db.scalars(select(LearnerText).where(LearnerText.learner_id == learner.id).order_by(LearnerText.id)))
        now = self._span(goes, runs, texts, start, end)
        before = self._span(goes, runs, texts, start - timedelta(days=DAYS), start - timedelta(days=1))
        first = min([g.day.isoformat() for g in goes[:1]] + [r.day for r in runs[:1]] + [t.day for t in texts[:1]], default=None)
        kept = sorted({g.item: (away, g) for g, away in now["back"] if g.right and not g.hints}.values(), key=lambda x: -x[0])
        slipped = self._slipped(now)
        lost = {x.item for x in slipped}
        return {
            "back": back, "from": start.isoformat(), "to": end.isoformat(),
            "earlier": bool(first and first < start.isoformat()),
            "total": self._totals(learner, now),
            "before": self._totals(learner, before) if first and first < start.isoformat() else None,
            "goal": self.path.stats(learner)["goal"],
            "days": self._days(now, start),
            "units": self._units(learner, runs, now, end, back == 0),
            "scenes": self._scenes(now), "reads": self._reads(now),
            "patterns": [self._pattern(i) for i in now["new"] if self.pack.items[i].kind == "pattern"],
            "words": [self._brief(i) for i in now["new"] if self.pack.items[i].kind != "pattern"],
            "stuck": [{**self._brief(g.item), "away": away} for away, g in kept if g.item not in lost],
            "slipped": self._missed(slipped),
            "again": len(self._again(now)) if back == 0 else 0,
            "made": self._made(now), "yours": self._yours(now),
            "so_far": self._so_far(learner, runs, texts, {g.day.isoformat() for g in goes}) if back == 0 else None,
        }

    def _so_far(self, learner: Learner, runs: list[LessonRun], texts: list[LearnerText], days: set[str]) -> dict:
        """Everything since the start, for the strip under the week."""
        course, pack = self.path.course, self.pack
        done, _, finished = self.path._done(learner)
        cur = self.path.current(learner)
        usable = [li for li in self.path.profile.usable(learner) if li.item_id in pack.items]
        lessons = [n.id for n in course.nodes.values() if n.kind in ("lesson", "grammar")]
        scenes = [n.id for n in course.nodes.values() if n.kind == "story"]
        u = course.unit_of(cur) if cur else None
        return {
            "at": {"section": u.section, "unit": u.index, "title": u.title} if u else None,
            "lessons": [sum(1 for n in lessons if n in done), len(lessons)],
            "words": [sum(1 for li in usable if pack.items[li.item_id].kind != "pattern"), sum(1 for i in pack.items.values() if i.kind != "pattern")],
            "patterns": [sum(1 for li in usable if li.item_id in self.path.ex.grammar), len(self.path.ex.grammar)],
            "scenes": [sum(1 for n in scenes if n in finished), len(scenes)],
            "written": sum(t.sentences for t in texts),
            "days": len(days | {r.day for r in runs} | {t.day for t in texts}),
            "best_streak": self.path.stats(learner)["best_streak"],
        }

    def _days(self, s: dict, start: date) -> list[dict]:
        out = []
        for k in range(DAYS):
            d = start + timedelta(days=k)
            iso = d.isoformat()
            runs, tries = [r for r in s["runs"] if r.day == iso], [g for g in s["tries"] if g.day == d]
            texts = [t for t in s["texts"] if t.day == iso]
            out.append({"day": iso, "xp": sum(r.xp or 0 for r in runs) + sum(t.xp or 0 for t in texts),
                        "lessons": sum(1 for r in runs if r.kind not in NO_LESSON), "scenes": sum(1 for r in runs if r.kind == "story"),
                        "reads": sum(1 for r in runs if r.kind == "read"),
                        "right": sum(1 for g in tries if g.right), "tries": len(tries),
                        "new": sum(1 for i in s["new"] if s["firsts"][i] == d), "written": sum(t.sentences for t in texts)})
        return out

    def _units(self, learner: Learner, runs: list[LessonRun], s: dict, end: date, current: bool) -> list[dict]:
        """The units worked on, and how far each one was by the end of the week."""
        done = {self.path.node_of_run(r) for r in runs if r.day <= end.isoformat() and (r.kind != "check" or r.passed)}
        if current:
            done |= self.path._done(learner)[0]
        steps_done = {self.path.node_of_run(r) for r in s["runs"]}
        touched = {self.path.course.nodes[n].unit for n in steps_done if n in self.path.course.nodes}
        out = []
        for u in self.path.course.units_in_order():
            if u.id not in touched:
                continue
            steps = [n.id for n in u.nodes if n.kind != "story"]
            out.append({"id": u.id, "section": u.section, "index": u.index, "title": u.title, "goal": u.goal,
                        "done": sum(1 for n in steps if n in done), "steps": len(steps)})
        for r in s["runs"]:
            if r.kind == "jump" and r.passed and r.node_id[5:] in self.path.course.units:
                out.append({"id": r.node_id[5:], "jumped": True, "title": self.path.course.units[r.node_id[5:]].title})
        return out

    def _scenes(self, s: dict) -> list[dict]:
        story = self.path.play.story
        out = {}
        for r in s["runs"]:
            if r.kind == "story" and r.node_id in self.path.course.nodes:
                sc = story.scene(self.path.course.nodes[r.node_id].unit)
                out[r.node_id] = {"node": r.node_id, "chapter": story.number(sc.unit), "title": sc.title, "title_en": sc.title_en}
        return list(out.values())

    def _reads(self, s: dict) -> list[dict]:
        read = {r.node_id.split(":", 1)[1] for r in s["runs"] if r.kind == "read"}
        return [{"id": r.id, "title": r.title, "title_en": r.title_en} for r in self.readings if r.id in read]

    def _brief(self, item_id: str) -> dict:
        it = self.pack.items[item_id]
        pattern = it.kind == "pattern"
        return {"id": it.id, "form": self.path.ex.grammar.get(item_id, {}).get("title", it.form) if pattern else it.form,
                "gloss": it.gloss, "pattern": pattern}

    def _pattern(self, item_id: str) -> dict:
        g = self.path.ex.grammar.get(item_id, {})
        return {"id": item_id, "title": g.get("title", self.pack.items[item_id].form), "rule": g.get("rule", "")}

    # ------------------------------------------------------------------ what slipped
    def _slipped(self, s: dict) -> list[Slip]:
        """What was missed most comes first."""
        by: dict[str, list[Go]] = defaultdict(list)
        for g in s["tries"]:
            by[g.item].append(g)
        out = []
        for item, gs in by.items():
            missed = [g for g in gs if not g.right]
            if missed and (not gs[-1].right or len(missed) >= 2 and 2 * len(missed) >= len(gs)):
                out.append(Slip(item, len(missed), len(gs), missed[-1].id))
        return sorted(out, key=lambda x: (-x.missed, x.seen, -x.last))

    def _missed(self, slipped: list[Slip]) -> list[dict]:
        """Each with the sentence it last went wrong in."""
        eps = {e.id: e.scene for e in self.db.scalars(select(Episode).where(Episode.id.in_([x.last for x in slipped])))} if slipped else {}
        return [{**self._brief(x.item), "missed": x.missed, "seen": x.seen, "pap": eps[x.last].get("pap", ""), "en": eps[x.last].get("en") or ""}
                for x in slipped]

    def _again(self, s: dict) -> list[str]:
        units = self.path.course.item_unit
        return [x.item for x in self._slipped(s) if x.item in units and x.item in self.path.course.units[units[x.item]].teachable][:AGAIN]

    def again(self, learner: Learner) -> list[dict]:
        """A round on what slipped in the last seven days, as far as it can be practised offline, the worst first.
        A few items are each met in two different sentences; more of them once."""
        end = date.fromisoformat(today())
        ids = self._again(self._span(self._goes(learner, end), [], [], end - timedelta(days=DAYS - 1), end))
        first = [{"item": i, "mode": "review"} for i in ids]
        return first + ([{"item": i, "mode": "use"} for i in ids] if len(ids) <= TWICE else [])

    # ------------------------------------------------------------------ sentences of the learner's own
    def _made(self, s: dict) -> list[dict]:
        """The longest sentences put together at the first go, without help."""
        ids = [g.id for g in s["tries"] if g.type in MADE and g.right and not g.hints]
        eps = self.db.scalars(select(Episode).where(Episode.id.in_(ids))).all() if ids else []
        rows = {ep.scene["pap"]: ep.scene.get("en") or "" for ep in eps if ep.scene.get("tries", 1) <= 1}
        best = sorted(((p, e) for p, e in rows.items() if e), key=lambda r: -len(r[0].split()))
        return [{"pap": p, "en": e} for p, e in best[:3]]

    def _yours(self, s: dict) -> list[dict]:
        """Sentences typed in the learner's own words in the grammar lessons, newest first."""
        ids = [g.id for g in s["goes"] if g.type == "write" and g.right]
        eps = self.db.scalars(select(Episode).where(Episode.id.in_(ids)).order_by(Episode.id.desc())).all() if ids else []
        out = {}
        for ep in eps:
            if ep.scene.get("yours"):
                out.setdefault(ep.scene["yours"], {"pap": ep.scene["yours"], "about": ep.scene.get("title", "")})
        return list(out.values())[:4]

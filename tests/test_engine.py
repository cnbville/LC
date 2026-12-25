import random
from datetime import timedelta

import pytest

from polyglot.adapters.llm import ScriptedLLM, estimate_cost
from polyglot.config import Settings
from polyglot.db import DialArm, Episode, Learner, LearnerItem, StudySession, make_session_factory, utcnow
from polyglot.engine.loop import HINT_TOKEN, Tutor
from polyglot.engine.placement import Placement
from polyglot.engine.strategy import StrategyLearner
from polyglot.langpack import load_pack

PACK = load_pack("papiamentu_cw")


def scene(**kw):
    base = {
        "message": "Tante Mira: Ayera mi a bai Punda. Where did she go?",
        "scene_lines": ["Ayera mi a bai Punda."],
        "scene_translation": "Yesterday I went to Punda.",
        "expected_gist": "Punda",
        "puzzle_question": "What does 'a' do?",
        "expected_target_meaning": "past",
        "transfer_line": "Mi a kome.",
        "transfer_question": "Is he hungry?",
        "expected_transfer": "no, he ate",
        "use_prompt": "Kiko bo a hasi ayera?",
        "unknown_words_besides_target": [],
        "papiamentu_lines": ["Ayera mi a bai Punda."],
    }
    base.update(kw)
    return base


def turn(verdict="correct", reasoning=True, used=False, msg="ok", **kw):
    d = {
        "verdict": verdict,
        "reasoning_shown": reasoning,
        "used_target_correctly": used,
        "error_tag": "",
        "learner_request": "",
        "message": msg,
        "papiamentu_lines": [],
    }
    d.update(kw)
    return d


class Queue:
    """Returns scripted turn responses in order; scenes whenever the scene schema is asked."""

    def __init__(self, turns, scenes=None):
        self.turns = list(turns)
        self.scenes = list(scenes or [])

    def __call__(self, system, messages, schema):
        if "scene_lines" in schema["properties"]:
            return self.scenes.pop(0) if self.scenes else scene()
        return self.turns.pop(0)


@pytest.fixture
def db():
    Session = make_session_factory("sqlite://")
    with Session() as s:
        yield s


def placed_learner(db, level=3.0, known=("mi", "bai", "ayera", "traha", "awe", "manan", "kome", "bon_dia")):
    lr = Learner(name="Cain", placed=True, level=level)
    db.add(lr)
    db.flush()
    for k in known:
        db.add(LearnerItem(learner_id=lr.id, item_id=k, mastery=0.8))
    db.commit()
    return lr


def test_pack_loads_and_spelling_gate():
    assert len(PACK.items) > 800
    flags = PACK.spelling_flags("Mi ta bai na cas cu mi mama. Papiamento ta dushi.")
    found = {f["found"].lower() for f in flags}
    assert {"cas", "cu", "papiamento"} <= found
    assert PACK.autocorrect("Mi ta bai cas cu bo") == "Mi ta bai kas ku bo"
    assert PACK.spelling_flags("Ayera mi a bai Punda. Mañan lo mi bai playa.") == []


def test_every_course_item_passes_the_word_check():
    for item in PACK.items.values():
        if item.kind != "pattern":  # pattern forms contain English labels such as "verb"
            assert PACK.spelling_flags(item.form) == [], item.form
        assert PACK.spelling_flags(item.example) == [], item.example
        for r in item.requires:
            assert PACK.item(r).difficulty <= item.difficulty, (item.id, r)


def test_word_check_flags_invented_words_and_fixes_accents():
    flags = {f["found"]: f["suggest"] for f in PACK.spelling_flags("Mi ta blorfa prome cu bo.")}
    assert flags == {"cu": "ku", "blorfa": None, "prome": "promé"}
    # Names, contractions and participles are not mistakes.
    assert PACK.spelling_flags("Djuna a dun'é e buki pagá na Punda.") == []


def test_autocorrect_leaves_the_support_language_alone():
    msg = 'Mi amigo dice: "Mi amigo ta biba cas." ¿Con quién?'
    assert PACK.autocorrect_lines(msg, ["Mi amigo ta biba cas."]) == 'Mi amigo dice: "Mi amigu ta biba kas." ¿Con quién?'


def test_scene_with_an_invented_word_is_rewritten_once(db):
    lr = placed_learner(db)
    bad = scene(papiamentu_lines=["Ayera mi a blorfa."])
    llm = ScriptedLLM(Queue([], scenes=[bad, scene()]))
    Tutor(db, llm, PACK, Settings(), rng=random.Random(1)).start_session(lr)
    assert len(llm.calls) == 2
    assert "blorfa" in llm.calls[1]["messages"][-1]["content"]


def test_the_tutor_sees_a_real_example(db):
    lr = placed_learner(db)
    llm = ScriptedLLM(Queue([]))
    Tutor(db, llm, PACK, Settings(), rng=random.Random(1)).start_session(lr)
    ep = db.query(Episode).one()
    example = PACK.item(ep.item_id).example
    if example:
        assert example in llm.calls[0]["messages"][-1]["content"]


def test_level_rises_as_items_become_known(db):
    lr = placed_learner(db, level=0.0, known=())
    prof = Tutor(db, ScriptedLLM(Queue([])), PACK, Settings()).profile
    prof.update_level(lr, PACK)
    assert lr.level == 0.0
    first = [i for i in PACK.items.values() if i.difficulty == 1]
    for i in first[: len(first) // 2]:
        db.add(LearnerItem(learner_id=lr.id, item_id=i.id, mastery=0.8))
    db.flush()
    prof.update_level(lr, PACK)
    assert 0.4 <= lr.level <= 0.6
    for i in first[len(first) // 2 :]:
        db.add(LearnerItem(learner_id=lr.id, item_id=i.id, mastery=0.8))
    db.flush()
    prof.update_level(lr, PACK)
    assert lr.level == 1.0
    lr.level = 6.0  # placed higher than the item record shows: never pulled down
    prof.update_level(lr, PACK)
    assert lr.level == 6.0


def finish_new_item(db, t, r, sess, lr):
    """Answer one new item right at every step."""
    for step in ("gist", "puzzle", "transfer", "use"):
        assert r.step == step
        r = t.respond(lr, sess, "x")
    return t.next_scene(lr, sess) if r.more else r


def test_words_from_the_first_day_can_be_used_at_once(db):
    lr = placed_learner(db, level=0.0, known=())
    llm = ScriptedLLM(lambda s, m, sc: scene() if "scene_lines" in sc["properties"] else turn(used=True))
    t = Tutor(db, llm, PACK, Settings(), rng=random.Random(1))
    r = t.start_session(lr, {"items_per_session": "10"})
    sess = db.get(StudySession, r.session_id)
    order = [p["item"] for p in sess.planned_items]
    assert order.index("mi") < order.index("mi_ta_bon")  # built on a word from the same session
    r = finish_new_item(db, t, r, sess, lr)
    assert "Learned earlier in this session, so also on the known list now: bon dia." in llm.calls[-1]["messages"][-1]["content"]
    t.end_session(sess, None, None)
    r = t.start_session(lr)
    assert "Already knows (use freely, anything else counts as unknown): bon dia" in llm.calls[-1]["system"]
    assert lr.level == 0.0  # usable is not yet known: that takes a check on a later day


def test_item_waits_when_what_it_builds_on_did_not_land(db):
    lr = placed_learner(db, level=0.0, known=())
    t = Tutor(db, ScriptedLLM(Queue([])), PACK, Settings(), rng=random.Random(1))
    sess = StudySession(learner_id=lr.id, planned_items=[{"item": "mi_ta_bon", "kind": "new"}, {"item": "bo", "kind": "new"}])
    db.add(sess)
    db.flush()
    assert t._next_episode(lr, sess).item_id == "bo"


@pytest.mark.parametrize("n_due, n_checks, n_new", [(0, 0, 10), (4, 4, 10), (16, 16, 8), (200, 31, 3)])
def test_new_items_make_room_when_checks_pile_up(db, n_due, n_checks, n_new):
    lr = placed_learner(db, level=5.0, known=())
    for i in PACK.items_by_difficulty()[:n_due]:
        db.add(LearnerItem(learner_id=lr.id, item_id=i.id, mastery=0.6, next_due=utcnow() - timedelta(hours=1)))
    db.flush()
    t = Tutor(db, ScriptedLLM(Queue([])), PACK, Settings(), rng=random.Random(1))
    plan = t._plan(lr, StudySession(learner_id=lr.id, dial_settings={"items_per_session": "10"}))
    kinds = [p["kind"] for p in plan]
    assert (kinds.count("check"), kinds.count("new")) == (n_checks, n_new)
    assert len({p["item"] for p in plan}) == len(plan)
    if n_due:
        assert kinds[0] == "check"


def test_a_beginner_meets_the_tenses_in_the_first_60_items():
    first = [i.id for i in PACK.items_by_difficulty()[:60]]
    assert {"ta_present", "a_past", "lo_future", "no_negation"} <= set(first)


def test_placement_from_zero_settles_fast():
    s = Settings()
    p = Placement(PACK, s)
    lr = Learner(name="x")
    p.start(lr)
    done = False
    for _ in range(3):
        done = p.update(lr, p.probe_item(lr), success=False)
    assert done and lr.placed and lr.level == 0.0


def test_placement_climbs_for_strong_learner():
    s = Settings()
    p = Placement(PACK, s)
    lr = Learner(name="x")
    p.start(lr)
    true_level = 7
    for _ in range(s.placement_max_probes):
        item = p.probe_item(lr)
        if p.update(lr, item, success=PACK.item(item).difficulty <= true_level):
            break
    assert lr.placed
    assert 5 <= lr.level <= 9
    assert lr.placement_state["probes"] <= s.placement_max_probes


def test_full_six_step_loop_with_hints(db):
    lr = placed_learner(db)
    llm = ScriptedLLM(
        Queue(
            [
                turn("correct"),  # gist
                turn("stuck"),  # puzzle -> rung 1
                turn("incorrect"),  # puzzle -> rung 2
                turn("correct", reasoning=True),  # puzzle solved after 2 rungs
                turn("correct"),  # transfer
                turn("incorrect", used=False, error_tag="ta_for_past"),  # use: character misunderstands
                turn("correct", used=True),  # use: self-corrected
            ]
        )
    )
    t = Tutor(db, llm, PACK, Settings(), rng=random.Random(1))
    r = t.start_session(lr)
    assert r.step == "gist" and r.messages
    sess = db.get(StudySession, r.session_id)
    ep = db.get(Episode, r.episode_id)
    steps = []
    for text in ["Punda", HINT_TOKEN, "now?", "a = past, because ayera", "no, he ate", "Ayera mi ta bai playa", "Ayera mi a bai playa"]:
        out = t.respond(lr, sess, text)
        steps.append(db.get(Episode, ep.id).step)
    ep = db.get(Episode, ep.id)
    assert ep.finished and ep.outcome["success"] and ep.outcome["self_corrected"]
    assert ep.max_rung == 2
    li = t.profile.get(lr, ep.item_id)
    assert li.mastery > 0 and li.next_due is not None and li.hint_history[0] == 2
    assert li.error_counts == {"ta_for_past": 1}
    assert lr.skills["reading"] > 0 and lr.skills["writing"] > 0
    assert out.more and len(out.messages) == 1  # the closing line; the next scene is asked for apart
    scene2 = t.next_scene(lr, sess)
    assert scene2.episode_id != ep.id and scene2.messages and not scene2.more
    # the engine told the model which rung to use
    prompts_sent = [c["messages"][-1]["content"] for c in llm.calls]
    assert any("Point at where the problem is" in p for p in prompts_sent)


def test_unsolvable_scene_is_rewritten(db):
    lr = placed_learner(db)
    llm = ScriptedLLM(Queue([], scenes=[scene(unknown_words_besides_target=["Punda"]), scene()]))
    t = Tutor(db, llm, PACK, Settings())
    t.start_session(lr)
    assert len(llm.calls) == 2
    assert "Rewrite the whole scene" in llm.calls[1]["messages"][-1]["content"]


def test_song_never_faked_without_material(db):
    lr = placed_learner(db)
    lr.preferences = {"overrides": {"presentation": "song"}}
    db.commit()
    t = Tutor(db, ScriptedLLM(Queue([])), PACK, Settings())
    r = t.start_session(lr)
    ep = db.get(Episode, r.episode_id)
    assert ep.dial_settings["presentation"] == "character_chat"
    assert ep.dial_settings["presentation_wanted"] == "song"


def test_delayed_check_rewards_how_it_was_taught(db):
    lr = placed_learner(db)
    old = StudySession(learner_id=lr.id, rating_difficulty="about_right", rating_fun=True, dial_settings={"spacing": "long"})
    db.add(old)
    db.flush()
    origin = Episode(
        session_id=old.id, learner_id=lr.id, item_id="a_past", kind="new", step="done", finished=True,
        dial_settings={"presentation": "story", "support": "medium"}, outcome={"success": True},
    )
    db.add(origin)
    db.add(LearnerItem(learner_id=lr.id, item_id="a_past", mastery=0.6, next_due=utcnow() - timedelta(hours=1), spacing_stage=1))
    db.commit()
    t = Tutor(db, ScriptedLLM(Queue([turn("correct")])), PACK, Settings(), rng=random.Random(0))
    r = t.start_session(lr)
    check = db.get(Episode, r.episode_id)
    assert check.kind == "check" and check.origin_episode_id == origin.id
    t.respond(lr, db.get(StudySession, r.session_id), "he went yesterday, it already happened")
    db.refresh(origin)
    assert origin.reward is not None and origin.reward > 0.8
    story = db.query(DialArm).filter_by(learner_id=lr.id, dial="presentation", arm="story").one()
    assert story.alpha > 1.5


def test_no_experiments_before_two_weeks_then_explores(db):
    s = Settings(explore_rate=1.0)
    lr = placed_learner(db)
    db.add(StudySession(learner_id=lr.id, started_at=utcnow()))
    db.commit()
    strat = StrategyLearner(db, s, random.Random(3))
    assert strat.active_dials(lr) == []
    assert strat.choose(lr, "episode")["presentation"] == "character_chat"
    first = db.query(StudySession).filter_by(learner_id=lr.id).first()
    first.started_at = utcnow() - timedelta(days=15)
    db.commit()
    assert len(strat.active_dials(lr)) == 2
    seen = {tuple(sorted(strat.choose(lr, "episode").items())) for _ in range(30)}
    assert len(seen) > 1


def test_reward_weights():
    s = Settings()
    strat = StrategyLearner(None, s)
    assert strat.reward(1, 1, 1) == pytest.approx(1.0)
    assert strat.reward(1, 0, None) == pytest.approx(0.6 / 0.85)


def test_cost_estimate():
    usage = {"input_tokens": 2000, "cache_read_input_tokens": 6000, "output_tokens": 500}
    assert estimate_cost("claude-sonnet-5-6", usage) == pytest.approx(0.0096)
    assert estimate_cost("claude-opus-5-6", usage) == pytest.approx(0.0192)

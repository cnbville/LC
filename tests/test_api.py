from fastapi.testclient import TestClient

from polyglot.adapters.demo import demo_responder
from polyglot.adapters.llm import ScriptedLLM
from polyglot.api import create_app
from polyglot.config import Settings
from polyglot.db import Episode, LearnerItem, make_session_factory
from polyglot.langpack import load_pack


def client(tmp_path, **kw):
    cfg = Settings(database_url=f"sqlite:///{tmp_path / 't.db'}", llm_provider="scripted", **kw)
    return TestClient(create_app(cfg, llm=ScriptedLLM(demo_responder)))


def test_placement_then_lesson(tmp_path):
    c = client(tmp_path)
    assert c.get("/").status_code == 200
    lid = c.post("/api/learners", json={"name": "Sam", "support_language": "en", "interests": ["music"]}).json()["id"]
    r = c.post(f"/api/learners/{lid}/sessions").json()
    assert r["step"] == "probe" and r["messages"]
    sid = r["session_id"]
    for _ in range(20):  # a total beginner: "no idea" three times places them at zero
        r = c.post(f"/api/sessions/{sid}/messages", json={"text": "no idea"}).json()
        if r["session_over"]:
            break
    assert r["session_over"]
    assert c.post(f"/api/sessions/{sid}/end", json={"difficulty": "about_right", "fun": True}).json()["ok"]
    p = c.get(f"/api/learners/{lid}/profile").json()
    assert p["placed"] and p["level"] == 0.0

    r = c.post(f"/api/learners/{lid}/sessions").json()
    assert r["step"] == "gist"
    sid = r["session_id"]
    r = c.post(f"/api/sessions/{sid}/hint").json()
    assert r["messages"]
    first_episode = r["episode_id"]
    for text in ["she greets me", "it means bye, because she is leaving", "ok", "hm", "again", "last try"]:
        r = c.post(f"/api/sessions/{sid}/messages", json={"text": text}).json()
        if r["more"]:
            break
    assert r["more"] and len(r["messages"]) == 1
    r = c.post(f"/api/sessions/{sid}/continue").json()
    assert r["episode_id"] != first_episode and r["step"] == "gist" and r["messages"]
    p = c.get(f"/api/learners/{lid}/profile").json()
    assert any(i["mastery"] > 0 for i in p["items"])
    assert "presentation" in p["strategy"]


def test_the_course_tells_the_tutor_the_level(tmp_path):
    c = client(tmp_path)
    lid = c.post("/api/learners", json={"name": "Sam"}).json()["id"]
    assert not c.get(f"/api/learners/{lid}/profile").json()["placed"]
    ids = [i.id for i in load_pack("papiamentu_cw").items_by_difficulty() if not i.requires][:20]
    with make_session_factory(f"sqlite:///{tmp_path / 't.db'}")() as s:
        s.add_all([LearnerItem(learner_id=lid, item_id=i, mastery=0.7) for i in ids])
        s.commit()
    assert c.get(f"/api/learners/{lid}/profile").json()["placed"]  # no first session to find what the lessons have shown
    r = c.post(f"/api/learners/{lid}/sessions").json()
    assert r["step"] == "gist" and r["kind"] == "new"
    with make_session_factory(f"sqlite:///{tmp_path / 't.db'}")() as s:
        s.add_all([Episode(session_id=r["session_id"], learner_id=lid, item_id=i, kind="lesson", step="gap") for i in (ids[4], ids[2], ids[4], ids[9])])
        s.commit()
    assert c.get(f"/api/learners/{lid}/profile").json()["recent"][:3] == [ids[9], ids[4], ids[2]]


def test_the_app_goes_on_where_it_was_closed(tmp_path):
    """The window of the Mac app keeps nothing of a page: who was learning and what they were writing come from here."""
    c = client(tmp_path)
    ann, ben = (c.post("/api/learners", json={"name": n}).json()["id"] for n in ("Ann", "Ben"))
    last = lambda: [r["name"] for r in c.get("/api/learners").json() if r["last"]]
    assert last() == []  # two learners, and nobody has opened anything yet
    for lid, name in ((ann, "Ann"), (ben, "Ben"), (ann, "Ann")):
        c.get(f"/api/learners/{lid}/path")
        assert last() == [name]
    drafts = {"qwho": "Mi ta", "last": "qwho"}
    assert c.get(f"/api/learners/{ann}/texts").json()["drafts"] == {}
    assert c.put(f"/api/learners/{ann}/texts/drafts", json=drafts).json()["ok"]
    assert c.get(f"/api/learners/{ann}/texts").json()["drafts"] == drafts and c.get(f"/api/learners/{ben}/texts").json()["drafts"] == {}
    assert c.put(f"/api/learners/{ann}/texts/drafts", json={"q": "x" * 9000}).status_code == 422


def test_notes_and_content(tmp_path):
    c = client(tmp_path)
    lid = c.post("/api/learners", json={"name": "A"}).json()["id"]
    assert c.patch(f"/api/learners/{lid}", json={"pinned_notes": "Loves tumba", "teaching_notes": "x"}).json()["ok"]
    assert c.get(f"/api/learners/{lid}/profile").json()["pinned_notes"] == "Loves tumba"
    assert c.post("/api/content", json={"title": "Song", "kind": "song", "text": "mi ta stima bo"}).status_code == 200
    assert len(c.get("/api/content").json()) == 1


def test_access_token(tmp_path):
    c = client(tmp_path, access_token="s3cret")
    assert c.get("/api/learners").status_code == 401
    assert c.get("/api/learners", headers={"X-Access-Token": "s3cret"}).status_code == 200


def test_old_database_gets_new_columns(tmp_path):
    import sqlite3

    from polyglot.db import make_session_factory

    path = tmp_path / "old.db"
    con = sqlite3.connect(path)
    con.execute("CREATE TABLE learners (id INTEGER PRIMARY KEY, name VARCHAR(80))")
    con.execute("INSERT INTO learners (name) VALUES ('Sam')")
    con.commit()
    con.close()
    make_session_factory(f"sqlite:///{path}")
    cols = {r[1] for r in sqlite3.connect(path).execute("PRAGMA table_info(learners)")}
    assert {"preferences", "skills", "teaching_notes", "level"} <= cols

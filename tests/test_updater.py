"""The Mac app's self-update (polyglot/updater.py), with GitHub and the disk image stood in for."""

import json
import subprocess
import sys

import pytest

from polyglot import updater as up


@pytest.fixture
def mac(monkeypatch):
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.delenv("POLYGLOT_NO_UPDATE", raising=False)


def make_app(tmp_path, name="Interactive Polyglot.app", text="old"):
    app = tmp_path / "Applications" / name
    (app / "Contents").mkdir(parents=True)
    (app / "Contents" / "which").write_text(text)
    return app


def feed(tmp_path, build):
    f = tmp_path / "latest.json"
    f.write_text(json.dumps({"build": build, "dmg": "unused", "sha256": ""}))
    return f.as_uri()


def test_a_terminal_run_never_updates(tmp_path):
    u = up.Updater(tmp_path, app=None, current=None)
    assert u.status()["state"] == "off"
    u.check()
    assert u.state == "off"


def test_the_same_build_is_left_alone(tmp_path, mac):
    u = up.Updater(tmp_path, app=make_app(tmp_path), current={"build": 9}, latest_url=feed(tmp_path, 9))
    u.check()
    assert u.state == "idle" and u.latest is None


def test_a_newer_build_is_fetched_and_waits_for_quit(tmp_path, mac, monkeypatch):
    app = make_app(tmp_path)
    staged = make_app(tmp_path / "staged", text="new")
    monkeypatch.setattr(up.Updater, "_fetch", lambda self, latest: staged)
    u = up.Updater(tmp_path, app=app, current={"build": 9}, latest_url=feed(tmp_path, 10))
    u.check()
    assert u.status() | {"page": None} == {"state": "ready", "current": 9, "latest": 10, "page": None, "error": ""}


def test_no_connection_is_tried_again_later(tmp_path, mac):
    u = up.Updater(tmp_path, app=make_app(tmp_path), current={"build": 9}, latest_url=(tmp_path / "nothing.json").as_uri())
    u.check()
    assert u.state == "failed" and u.error
    u.latest_url = feed(tmp_path, 9)
    u.check()
    assert u.state == "idle"


def test_an_app_that_stays_open_finds_a_new_build_within_the_hour(tmp_path, mac, monkeypatch):
    slept = []

    def sleep(seconds):
        slept.append(seconds)
        if len(slept) == 2:  # it has looked once and found nothing; then a new build comes out
            feed(tmp_path, 10)

    class Now:  # the thread's work, done at once
        def __init__(self, target, **_):
            self.start = target

    monkeypatch.setattr(up.time, "sleep", sleep)
    monkeypatch.setattr(up.threading, "Thread", Now)
    monkeypatch.setattr(up.Updater, "_fetch", lambda self, latest: tmp_path)
    u = up.Updater(tmp_path, app=make_app(tmp_path), current={"build": 9}, latest_url=feed(tmp_path, 9))
    u.start()
    assert u.state == "ready" and slept[1] <= 3600


def test_an_app_opened_from_the_disk_image_says_download(tmp_path, mac, monkeypatch):
    monkeypatch.setattr(up.Updater, "_can_replace", lambda self: False)
    u = up.Updater(tmp_path, app=make_app(tmp_path), current={"build": 9}, latest_url=feed(tmp_path, 10))
    u.check()
    assert u.state == "manual" and u.status()["page"].startswith("https://github.com/")


def ended_pid():
    p = subprocess.Popen(["true"])
    p.wait()
    return p.pid


def test_the_swap_puts_the_new_app_in_place(tmp_path, mac):
    app = make_app(tmp_path)
    u = up.Updater(tmp_path, app=app, current={"build": 9})
    u.work.mkdir(parents=True)
    u.staged = make_app(tmp_path / "staged", text="new")
    script = u.swap_script(relaunch=False, pid=ended_pid())
    subprocess.run(["sh", "-c", script], check=True)
    assert (app / "Contents" / "which").read_text() == "new"
    assert not u.staged.exists() and not (u.work / "old.app").exists()


def test_a_failed_swap_keeps_the_old_app(tmp_path, mac):
    app = make_app(tmp_path)
    u = up.Updater(tmp_path, app=app, current={"build": 9})
    u.work.mkdir(parents=True)
    u.staged = tmp_path / "gone.app"  # the new copy vanished: the old app must come back
    script = u.swap_script(relaunch=False, pid=ended_pid())
    subprocess.run(["sh", "-c", script], check=True)
    assert (app / "Contents" / "which").read_text() == "old"


def test_nothing_is_swapped_unless_a_new_copy_is_ready(tmp_path, mac):
    u = up.Updater(tmp_path, app=make_app(tmp_path), current={"build": 9})
    assert u.apply(relaunch=True) is False


def test_the_packed_app_knows_its_build(tmp_path, monkeypatch):
    (tmp_path / "polyglot").mkdir()
    (tmp_path / "polyglot" / "build.json").write_text('{"build": 12, "sha": "abc"}')
    monkeypatch.setattr(sys, "_MEIPASS", str(tmp_path), raising=False)
    assert up.build_info() == {"build": 12, "sha": "abc"}

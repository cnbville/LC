"""The Mac app's own window, opened with a stand-in for the window library."""

import json
import os
import subprocess
import sys
from pathlib import Path

WINDOW = '''
import json, urllib.request
opened = {}
def create_window(title, url, **kw): opened.update(kw, title=title, url=url)
def start():
    ask = urllib.request.Request(opened["url"].split("?")[0] + "api/learners", headers={"X-Access-Token": opened["url"].split("token=")[1].split("&")[0]})
    print(json.dumps({**opened, "page": urllib.request.urlopen(opened["url"]).read().decode(), "learners": json.load(urllib.request.urlopen(ask))}))
'''


def start(tmp_path, *args):
    (tmp_path / "webview.py").write_text(WINDOW, encoding="utf-8")
    env = {k: v for k, v in os.environ.items() if not k.startswith("POLYGLOT_")}
    env |= {"PYTHONPATH": os.pathsep.join([str(tmp_path), str(Path(__file__).parent.parent)]), "HOME": str(tmp_path), "XDG_DATA_HOME": str(tmp_path / "data")}
    return subprocess.run([sys.executable, "-m", "polyglot.desktop", *args], env=env, cwd=tmp_path, capture_output=True, text=True, timeout=60)


def test_the_build_checks_that_everything_came_along(tmp_path):
    run = start(tmp_path, "--selftest")
    assert run.returncode == 0 and run.stdout.startswith("selftest ok"), run.stdout + run.stderr


def test_the_window_opens_on_the_running_app(tmp_path):
    run = start(tmp_path)
    assert run.returncode == 0, run.stderr
    seen = json.loads(run.stdout.splitlines()[-1])
    assert "Polyglot" in seen["page"] and seen["learners"] == []
    assert "&window=1" in seen["url"] and seen["text_select"] is True
    assert list(tmp_path.rglob("polyglot.db"))


UPDATE_WINDOW = '''
import json, urllib.request
opened = {}
windows = []
def create_window(title, url, **kw): opened.update(url=url)
def start():
    base, token = opened["url"].split("?")[0], opened["url"].split("token=")[1].split("&")[0]
    ask = lambda p, m="GET": json.load(urllib.request.urlopen(urllib.request.Request(base + p, method=m, headers={"X-Access-Token": token})))
    print(json.dumps({"status": ask("api/app-update"), "restart": ask("api/app-update/restart", "POST")}))
'''


def test_the_page_can_ask_about_updates(tmp_path):
    (tmp_path / "webview.py").write_text(UPDATE_WINDOW, encoding="utf-8")
    env = {k: v for k, v in os.environ.items() if not k.startswith("POLYGLOT_")}
    env |= {"PYTHONPATH": os.pathsep.join([str(tmp_path), str(Path(__file__).parent.parent)]), "HOME": str(tmp_path), "XDG_DATA_HOME": str(tmp_path / "data")}
    run = subprocess.run([sys.executable, "-m", "polyglot.desktop"], env=env, cwd=tmp_path, capture_output=True, text=True, timeout=60, check=False)
    assert run.returncode == 0, run.stderr
    seen = json.loads(run.stdout.splitlines()[-1])
    assert seen["status"]["state"] == "off"  # run from the code, not the packed app: it never updates
    assert seen["restart"] == {"restarting": False}

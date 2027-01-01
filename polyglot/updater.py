"""Keeps the Mac app up to date by itself.

Every build that GitHub publishes as the "mac-latest" release also publishes latest.json:

    {"build": 9, "sha": "abc1234", "dmg": "<download address>", "sha256": "<of the .dmg>"}

The app knows its own build number (build.json, written into the app when it is built). In the
background it reads latest.json; when there is a newer build it downloads the .dmg, checks it,
copies the new app out of it and starts that copy once with --selftest. Only a copy that passes
is kept. It replaces the installed app when the window closes, or at once when the learner clicks
"Restart now". Learner data is not in the app (see desktop.data_dir), so it is never touched.

Nothing here runs outside the packed Mac app: a Terminal run has no build.json.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from pathlib import Path

LATEST_URL = "https://github.com/cnbville/lc/releases/download/mac-latest/latest.json"
RELEASE_PAGE = "https://github.com/cnbville/lc/releases/tag/mac-latest"
CHECK_EVERY = 30 * 60  # seconds, while the app stays open: some people never close it, and would stay on an old version
FIRST_CHECK_AFTER = 8  # seconds after launch, so starting up stays quick


def build_info() -> dict | None:
    here = Path(getattr(sys, "_MEIPASS", Path(__file__).parent))
    for p in (here / "polyglot" / "build.json", Path(__file__).parent / "build.json"):
        if p.is_file():
            try:
                return json.loads(p.read_text(encoding="utf-8"))
            except ValueError:
                return None
    return None


def installed_app() -> Path | None:
    """The .app this process runs from, or None when it isn't one (a Terminal run)."""
    exe = Path(sys.executable).resolve()
    if len(exe.parents) > 2 and exe.parents[2].suffix == ".app":
        return exe.parents[2]
    return None


def _get(url: str, timeout: float = 30) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "InteractivePolyglot-updater"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def _run(*cmd: str, **kw) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, capture_output=True, text=True, check=True, timeout=kw.pop("timeout", 300), **kw)


class Updater:
    """state: off | idle | checking | downloading | ready | manual | failed"""

    def __init__(self, work_dir: Path, app: Path | None = None, current: dict | None = None, latest_url: str | None = None):
        self.work = work_dir / "update"
        self.app = app if app is not None else installed_app()
        self.current = current if current is not None else build_info()
        self.latest_url = latest_url or os.environ.get("POLYGLOT_UPDATE_URL", LATEST_URL)
        self.state = "off" if not (self.current and self.app and sys.platform == "darwin") else "idle"
        if os.environ.get("POLYGLOT_NO_UPDATE"):
            self.state = "off"
        self.latest: dict | None = None
        self.staged: Path | None = None
        self.error = ""
        self.checked_at = 0.0
        self._lock = threading.Lock()

    # --------------------------------------------------------------- what the page shows
    def status(self) -> dict:
        return {
            "state": self.state,
            "current": (self.current or {}).get("build"),
            "latest": (self.latest or {}).get("build"),
            "page": RELEASE_PAGE,
            "error": self.error,
        }

    # --------------------------------------------------------------- checking and fetching
    def start(self) -> None:
        if self.state == "off":
            return

        def loop() -> None:
            time.sleep(FIRST_CHECK_AFTER)
            while self.state not in ("ready", "manual"):
                self.check()
                time.sleep(CHECK_EVERY)

        threading.Thread(target=loop, daemon=True, name="updater").start()

    def check(self) -> None:
        if self.state in ("off", "ready") or not self._lock.acquire(blocking=False):
            return
        try:
            self.state, self.error = "checking", ""
            self.checked_at = time.time()
            latest = json.loads(_get(self.latest_url, timeout=15))
            if int(latest.get("build", 0)) <= int(self.current.get("build", 0)):
                self.state = "idle"
                return
            self.latest = latest
            if not self._can_replace():
                self.state = "manual"  # e.g. opened straight from the disk image: download by hand
                return
            self.state = "downloading"
            self.staged = self._fetch(latest)
            self.state = "ready"
        except Exception as e:  # noqa: BLE001 - offline, GitHub busy, a bad download: try again later
            self.state, self.error = "failed", str(e)[:200]
        finally:
            self._lock.release()

    def _can_replace(self) -> bool:
        parent = self.app.parent
        if "AppTranslocation" in str(self.app) or str(self.app).startswith("/Volumes/"):
            return False
        return os.access(parent, os.W_OK) and os.access(self.app, os.W_OK)

    def _fetch(self, latest: dict) -> Path:
        shutil.rmtree(self.work, ignore_errors=True)
        self.work.mkdir(parents=True)
        dmg = self.work / "new.dmg"
        data = _get(latest["dmg"], timeout=600)
        if latest.get("sha256") and hashlib.sha256(data).hexdigest() != latest["sha256"]:
            raise RuntimeError("the download doesn't match its checksum")
        dmg.write_bytes(data)
        mnt = self.work / "mnt"
        mnt.mkdir()
        _run("hdiutil", "attach", "-nobrowse", "-readonly", "-noautoopen", "-mountpoint", str(mnt), str(dmg))
        try:
            found = next(mnt.glob("*.app"))
            staged = self.work / self.app.name
            _run("ditto", str(found), str(staged))
        finally:
            subprocess.run(["hdiutil", "detach", str(mnt), "-force"], capture_output=True, timeout=60, check=False)
        dmg.unlink(missing_ok=True)
        subprocess.run(["xattr", "-dr", "com.apple.quarantine", str(staged)], capture_output=True, check=False)
        # The new copy must start and find everything it needs before it may replace this one.
        exe = staged / "Contents" / "MacOS" / self.app.stem
        home = tempfile.mkdtemp(prefix="polyglot-selftest-")
        env = {k: v for k, v in os.environ.items() if not k.startswith("POLYGLOT_")} | {"HOME": home}
        run = subprocess.run([str(exe), "--selftest"], env=env, capture_output=True, text=True, timeout=180, check=False)
        shutil.rmtree(home, ignore_errors=True)
        if run.returncode != 0 or "selftest ok" not in run.stdout:
            raise RuntimeError("the new version failed its self-test: " + (run.stdout + run.stderr)[-200:])
        return staged

    # --------------------------------------------------------------- putting it in place
    def swap_script(self, relaunch: bool, pid: int | None = None) -> str:
        """A shell script that waits for this app to quit, then puts the new copy in its place.
        If the move fails halfway, the old app goes back, so there is always a working app."""
        q = lambda p: "'" + str(p).replace("'", "'\\''") + "'"
        old = self.work / "old.app"
        lines = [
            "#!/bin/sh",
            f"while kill -0 {pid or os.getpid()} 2>/dev/null; do sleep 0.3; done",
            f"rm -rf {q(old)}",
            f"if mv {q(self.app)} {q(old)}; then",
            f"  if mv {q(self.staged)} {q(self.app)}; then rm -rf {q(old)}; else mv {q(old)} {q(self.app)}; fi",
            "fi",
        ]
        if relaunch:
            lines.append(f"open {q(self.app)}")
        return "\n".join(lines) + "\n"

    def apply(self, relaunch: bool) -> bool:
        """Call while quitting. Returns True when the swap has been handed to the helper script."""
        if self.state != "ready" or not self.staged or not self.staged.exists():
            return False
        script = self.work / "swap.sh"
        script.write_text(self.swap_script(relaunch), encoding="utf-8")
        subprocess.Popen(["/bin/sh", str(script)], start_new_session=True, stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.state = "applying"
        return True

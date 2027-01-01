"""CI only, on a Mac: installs the just-built app in a scratch folder, then lets the updater
(polyglot/updater.py) update it from the just-built .dmg as if that were a newer release: download,
checksum, open the disk image, copy, self-test, and the swap when the app quits.

    python packaging/update_test.py Interactive-Polyglot.dmg "dist/Interactive Polyglot.app"
"""

import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from polyglot.updater import Updater

dmg, built = Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve()
root = Path(tempfile.mkdtemp(prefix="update-test-"))
app = root / "Applications" / built.name
app.parent.mkdir()
subprocess.run(["ditto", str(built), str(app)], check=True)
(app / "Contents" / "old-copy").write_text("the swap must remove this")

feed = root / "latest.json"
feed.write_text(json.dumps({"build": 10**6, "dmg": dmg.as_uri(), "sha256": hashlib.sha256(dmg.read_bytes()).hexdigest()}))
u = Updater(root / "data", app=app, current={"build": 1}, latest_url=feed.as_uri())
u.check()
assert u.state == "ready", u.status()

# The swap waits for the app to quit; here the "app" is a process that has already ended.
ended = subprocess.Popen(["true"]); ended.wait()
script = u.swap_script(relaunch=False, pid=ended.pid)
subprocess.run(["/bin/sh", "-c", script], check=True)
time.sleep(1)
assert not (app / "Contents" / "old-copy").exists(), "the old app is still there"
assert not u.staged.exists(), "the new copy was not moved in"
exe = app / "Contents" / "MacOS" / app.stem
(root / "home").mkdir()
run = subprocess.run([str(exe), "--selftest"], capture_output=True, text=True, env={"HOME": str(root / "home"), "PATH": "/usr/bin:/bin"}, check=False)
assert "selftest ok" in run.stdout, run.stdout + run.stderr
print("update test ok:", u.status())
shutil.rmtree(root, ignore_errors=True)

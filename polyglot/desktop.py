"""Mac app entry point: runs the tutor's server on a private local port and shows it in a
native window. Learner data lives in ~/Library/Application Support/Interactive Polyglot.

    python -m polyglot.desktop            # open the app window
    python -m polyglot.desktop --selftest # start, check the server answers, exit (used by CI)
"""

from __future__ import annotations

import argparse
import glob
import os
import secrets
import shutil
import socket
import sys
import threading
import time
import urllib.request
from pathlib import Path

APP_NAME = "Interactive Polyglot"


def data_dir() -> Path:
    if sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support" / APP_NAME
    else:
        base = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share")) / APP_NAME
    base.mkdir(parents=True, exist_ok=True)
    return base


def find_existing_db() -> Path | None:
    """Learner data from a Terminal install (the repo folder's polyglot.db), so nothing is lost."""
    if os.environ.get("POLYGLOT_IMPORT_DB"):
        p = Path(os.environ["POLYGLOT_IMPORT_DB"]).expanduser()
        return p if p.is_file() else None
    home = Path.home()
    patterns = [
        "lc/polyglot.db", "LC/polyglot.db", "polyglot/polyglot.db",
        "*/lc/polyglot.db", "*/LC/polyglot.db", "*/polyglot/polyglot.db",
        "*/*/lc/polyglot.db", "*/*/LC/polyglot.db",
    ]
    found: list[Path] = []
    for pat in patterns:
        for hit in glob.glob(str(home / pat)):
            p = Path(hit)
            if p.is_file() and "Library" not in p.parts and ".Trash" not in p.parts:
                found.append(p)
    if not found:
        return None
    return max(found, key=lambda p: p.stat().st_mtime)  # the most recently used one


def prepare_database() -> tuple[Path, Path | None]:
    target = data_dir() / "polyglot.db"
    imported = None
    if not target.exists():
        src = find_existing_db()
        if src:
            shutil.copy2(src, target)  # copy, never move: the Terminal install keeps working
            imported = src
    return target, imported


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def start_server(port: int) -> threading.Thread:
    import uvicorn

    from polyglot.api import create_app  # imported after the environment is set

    config = uvicorn.Config(create_app(), host="127.0.0.1", port=port, log_level="warning")
    server = uvicorn.Server(config)
    t = threading.Thread(target=server.run, daemon=True)
    t.start()
    return t


def wait_until_up(url: str, token: str, timeout: float = 20.0) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            req = urllib.request.Request(url + "/api/health", headers={"X-Access-Token": token})
            with urllib.request.urlopen(req, timeout=1) as r:
                if r.status == 200:
                    return True
        except OSError:
            time.sleep(0.15)
    return False


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog=APP_NAME)
    ap.add_argument("--selftest", action="store_true")
    args, _unknown = ap.parse_known_args(argv)  # macOS can pass extra launch arguments

    db_path, imported = prepare_database()
    token = secrets.token_urlsafe(16)  # only this window can talk to the local server
    os.environ.setdefault("POLYGLOT_DATABASE_URL", f"sqlite:///{db_path}")
    os.environ["POLYGLOT_ACCESS_TOKEN"] = token
    if args.selftest:
        os.environ.setdefault("POLYGLOT_LLM_PROVIDER", "scripted")

    port = free_port()
    url = f"http://127.0.0.1:{port}"
    start_server(port)
    if not wait_until_up(url, token):
        print("server did not start", file=sys.stderr)
        return 1
    if imported:
        print(f"Imported learner data from {imported}")
    if args.selftest:
        with urllib.request.urlopen(f"{url}/?token={token}") as r:
            ok = r.status == 200 and b"Polyglot" in r.read()
        with urllib.request.urlopen(f"{url}/static/vendor/showtime.css?token={token}") as r:
            ok = ok and r.status == 200
        print("selftest ok" if ok else "selftest FAILED", "| data:", db_path)
        return 0 if ok else 1

    try:
        import webview
    except ImportError:  # no native window available: fall back to the browser
        import webbrowser

        webbrowser.open(f"{url}/?token={token}")
        print(f"Running at {url} (close this window to quit)")
        threading.Event().wait()
        return 0

    webview.create_window(
        # window=1: the page goes on with the last learner. A web view keeps nothing of a page that it could remember them by.
        APP_NAME, f"{url}/?token={token}&window=1", width=1360, height=880, min_size=(980, 640), background_color="#07080b",
        text_select=True,  # otherwise no sentence can be copied
    )
    webview.start()
    return 0


if __name__ == "__main__":
    sys.exit(main())

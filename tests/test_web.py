"""The front end has no build step: every file shares one page, so names and ids have to fit together."""

import re
from collections import defaultdict

from polyglot.api import WEB

SCRIPTS = re.findall(r'<script src="/static/([\w.-]+\.js)"', (WEB / "index.html").read_text(encoding="utf-8"))


def source(name):
    return (WEB / name).read_text(encoding="utf-8")


def test_no_two_files_define_the_same_name():
    """A function in one file silently replaces one of the same name in another."""
    where = defaultdict(set)
    for f in SCRIPTS:
        for m in re.finditer(r"^(?:async )?(?:function\*? |const |let |var )(?:\{([^}]*)\}|([A-Za-z_$][\w$]*))", source(f), re.M):
            for name in m.group(1).split(",") if m.group(1) else [m.group(2)]:
                where[name.strip()].add(f)
    assert {n: fs for n, fs in where.items() if len(fs) > 1} == {}


def test_every_id_the_scripts_look_for_exists():
    page = source("index.html")
    made = {m for f in SCRIPTS for m in re.findall(r"""\.id = ["'`]([\w-]+)["'`]""", source(f)) + re.findall(r'id="([\w-]+)"', source(f))}
    ids = set(re.findall(r'\bid="([\w-]+)"', page)) | made
    missing = {(f, i) for f in SCRIPTS for i in re.findall(r"""\$\$?\(["'`]#([\w-]+)["'`]\)""", source(f)) if i not in ids}
    assert missing == set()


def test_the_offline_shell_has_every_file():
    shell = source("sw.js")
    assert all(f'"/static/{f}"' in shell for f in SCRIPTS)


def test_the_styles_work_in_the_window_of_the_mac_app():
    """Its engine is Safari's: that one skips a text-decoration with more than one value, and wants its own prefix for these."""
    css = re.sub(r"/\*.*?\*/", "", source("app.css"), flags=re.S)
    assert [m for m in re.findall(r"text-decoration:\s*([^;}]+)", css) if " " in m.strip()] == []
    for name in ("user-select", "backdrop-filter", "appearance"):
        plain, prefixed = (len(re.findall(rf"(?<![\w-]){p}{name}:", css)) for p in ("", "-webkit-"))
        assert prefixed >= plain, name

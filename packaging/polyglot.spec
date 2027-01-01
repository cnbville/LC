# PyInstaller spec for the Mac app. Built by .github/workflows/mac-app.yml on Apple silicon.
import os

from PyInstaller.utils.hooks import collect_all, collect_submodules

ROOT = os.path.abspath(os.path.join(SPECPATH, ".."))
VERSION = os.environ.get("APP_VERSION", "0.2.0")

datas = [
    (os.path.join(ROOT, "polyglot", "web"), "polyglot/web"),
    (os.path.join(ROOT, "polyglot", "language_packs"), "polyglot/language_packs"),
]
if os.path.exists(os.path.join(SPECPATH, "build.json")):  # written by the workflow; the updater reads it
    datas.append((os.path.join(SPECPATH, "build.json"), "polyglot"))
binaries = []
hiddenimports = collect_submodules("uvicorn") + collect_submodules("polyglot") + ["webview"]
for pkg in ("anthropic",):
    d, b, h = collect_all(pkg)
    datas += d
    binaries += b
    hiddenimports += h

a = Analysis(
    [os.path.join(SPECPATH, "launch.py")],
    pathex=[ROOT],
    datas=datas,
    binaries=binaries,
    hiddenimports=hiddenimports,
    excludes=["tkinter", "pytest", "playwright"],
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="Interactive Polyglot",
    console=False,
    target_arch="arm64",
)
coll = COLLECT(exe, a.binaries, a.datas, name="Interactive Polyglot")
app = BUNDLE(
    coll,
    name="Interactive Polyglot.app",
    icon=os.path.join(SPECPATH, "icon.icns"),
    bundle_identifier="com.cnbville.interactive-polyglot",
    version=VERSION,
    info_plist={
        "CFBundleDisplayName": "Interactive Polyglot",
        "CFBundleShortVersionString": VERSION,
        "LSMinimumSystemVersion": "12.0",
        "NSHighResolutionCapable": True,
        "LSApplicationCategoryType": "public.app-category.education",
        "NSRequiresAquaSystemAppearance": False,
    },
)

#!/bin/sh
# Build Interactive Polyglot as a Mac app on this Mac (Apple silicon) and put it in Applications.
# Fallback for when GitHub can't build it. It always builds the newest code on main.
#
#   curl -fsSL https://raw.githubusercontent.com/cnbville/lc/local-mac-build/packaging/build-mac.sh | sh
#
# It works in a temporary folder and deletes it afterwards. Your learner data is not touched.
set -eu

REPO="cnbville/lc"
BRANCH="${POLYGLOT_BRANCH:-main}"
NEED_MB=2000
APP="Interactive Polyglot.app"

say() { printf '\n==> %s\n' "$1"; }
fail() { printf '\nStopped: %s\n' "$1" >&2; exit 1; }

[ "$(uname -s)" = "Darwin" ] || fail "this script is for macOS."
[ "$(uname -m)" = "arm64" ] || printf 'Note: this Mac is not Apple silicon; the build may still work.\n'

say "Checking free space (needs about 2 GB while building)"
free_mb=$(df -m "${TMPDIR:-/tmp}" | awk 'NR==2 {print $4}')
[ "$free_mb" -ge "$NEED_MB" ] || fail "only ${free_mb} MB free. Free up about 2 GB and run this again."
echo "${free_mb} MB free"

say "Finding Python 3.11 or newer"
PY=""
for c in python3.13 python3.12 python3.11 python3 /opt/homebrew/bin/python3 /Library/Frameworks/Python.framework/Versions/Current/bin/python3; do
  if command -v "$c" >/dev/null 2>&1 && "$c" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)' 2>/dev/null; then
    PY="$c"; break
  fi
done
[ -n "$PY" ] || fail "no Python 3.11+ found. Install it from https://www.python.org/downloads/ and run this again."
"$PY" --version

WORK=$(mktemp -d "${TMPDIR:-/tmp}/polyglot-build.XXXXXX")
cleanup() { rm -rf "$WORK"; }
trap cleanup EXIT INT TERM

say "Downloading the newest code ($REPO, $BRANCH)"
curl -fsSL "https://codeload.github.com/$REPO/tar.gz/refs/heads/$BRANCH" | tar -xz -C "$WORK"
SRC=$(find "$WORK" -mindepth 1 -maxdepth 1 -type d | head -n 1)
[ -f "$SRC/packaging/polyglot.spec" ] || fail "the downloaded code has no packaging/polyglot.spec."

say "Installing build tools in a throwaway environment"
"$PY" -m venv "$WORK/venv"
. "$WORK/venv/bin/activate"
pip install -q --upgrade pip
pip install -q "$SRC" pywebview pyinstaller

say "Making the app icon"
mkdir -p "$WORK/icon.iconset"
for s in 16 32 128 256 512; do
  sips -z $s $s "$SRC/packaging/icon-1024.png" --out "$WORK/icon.iconset/icon_${s}x${s}.png" >/dev/null
  d=$((s * 2)); sips -z $d $d "$SRC/packaging/icon-1024.png" --out "$WORK/icon.iconset/icon_${s}x${s}@2x.png" >/dev/null
done
iconutil -c icns "$WORK/icon.iconset" -o "$SRC/packaging/icon.icns"

say "Building the app (a few minutes)"
(cd "$SRC" && pyinstaller packaging/polyglot.spec --noconfirm --clean --distpath "$WORK/dist" --workpath "$WORK/build" >"$WORK/build.log" 2>&1) \
  || { tail -n 40 "$WORK/build.log"; fail "the build failed (last lines above)."; }

say "Checking the app starts"
HOME_FOR_TEST=$(mktemp -d "$WORK/home.XXXXXX")
HOME="$HOME_FOR_TEST" "$WORK/dist/$APP/Contents/MacOS/Interactive Polyglot" --selftest \
  || fail "the built app did not start."

say "Installing into Applications"
codesign --force --deep --sign - "$WORK/dist/$APP"
DEST="/Applications"
[ -w "$DEST" ] || DEST="$HOME/Applications"
mkdir -p "$DEST"
rm -rf "$DEST/$APP"
ditto "$WORK/dist/$APP" "$DEST/$APP"

say "Done: $DEST/$APP"
echo "Open it from Applications or Spotlight. The temporary build folder has been removed."

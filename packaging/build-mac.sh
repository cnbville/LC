#!/bin/sh
# Fallback: build the Mac app on your own Mac (Apple silicon) if GitHub cannot.
# Run from the repo folder:  sh packaging/build-mac.sh
set -e
cd "$(dirname "$0")/.."
python3 -m venv .build-venv
. .build-venv/bin/activate
pip install -q --upgrade pip
pip install -q . pywebview pyinstaller
mkdir -p icon.iconset
for s in 16 32 128 256 512; do
  sips -z $s $s packaging/icon-1024.png --out icon.iconset/icon_${s}x${s}.png >/dev/null
  d=$((s*2)); sips -z $d $d packaging/icon-1024.png --out icon.iconset/icon_${s}x${s}@2x.png >/dev/null
done
iconutil -c icns icon.iconset -o packaging/icon.icns
pyinstaller packaging/polyglot.spec --noconfirm --clean
codesign --force --deep --sign - "dist/Interactive Polyglot.app"
rm -rf "/Applications/Interactive Polyglot.app"
cp -R "dist/Interactive Polyglot.app" /Applications/
echo "Installed: /Applications/Interactive Polyglot.app"

#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."

venv/bin/python -m compileall -q main.py start.py jarvis tests
venv/bin/python -m unittest discover -s tests -v
bash ui/build.sh
codesign --verify ui/build/Jarvis.app
build_dir=$(mktemp -d)
trap 'rm -rf "$build_dir"' EXIT
xcrun clang -O2 -arch arm64 -mmacosx-version-min=14.0 \
  -framework ApplicationServices -framework CoreGraphics -framework CoreFoundation \
  pack/launcher.c -o "$build_dir/Jarvis"

#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."

venv/bin/python -m compileall -q main.py start.py jarvis tests
venv/bin/python -m unittest discover -s tests -v
build_dir=$(mktemp -d)
trap 'rm -rf "$build_dir"' EXIT
xcrun swiftc -swift-version 5 ui/Sources/Model.swift tests/swift/TimerRegression.swift \
  -o "$build_dir/TimerRegression"
"$build_dir/TimerRegression"
bash ui/build.sh "$build_dir/Jarvis.app"
codesign --verify "$build_dir/Jarvis.app"
xcrun clang -O2 -arch arm64 -mmacosx-version-min=14.0 \
  -framework ApplicationServices -framework CoreGraphics -framework CoreFoundation \
  pack/launcher.c -o "$build_dir/Jarvis"

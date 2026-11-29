#!/bin/bash
# One-time setup for the Kokoro neural voice.
# The main venv is Python 3.9 (mlx-whisper etc). Kokoro needs 3.10+, so this
# builds a tiny self-contained Python 3.12 just for the voice engine.
set -euo pipefail
cd "$(dirname "$0")"
ROOT="$(pwd)"
TOOLS="$ROOT/tools"
MODELS="$ROOT/models"
mkdir -p "$TOOLS" "$MODELS"

export UV_PYTHON_INSTALL_DIR="$TOOLS/python"
export UV_CACHE_DIR="$TOOLS/uv-cache"

if [ ! -x "$TOOLS/uv" ]; then
  echo "==> Downloading uv"
  curl -fL --retry 6 --retry-delay 3 --retry-all-errors -o "$TOOLS/uv.tgz" \
    "https://github.com/astral-sh/uv/releases/latest/download/uv-aarch64-apple-darwin.tar.gz"
  tar -xzf "$TOOLS/uv.tgz" -C "$TOOLS" --strip-components=1
  rm -f "$TOOLS/uv.tgz"
  chmod +x "$TOOLS/uv"
fi

if [ ! -x "$ROOT/venv-tts/bin/python" ]; then
  echo "==> Installing Python 3.12 for the voice engine"
  "$TOOLS/uv" python install 3.12
  "$TOOLS/uv" venv "$ROOT/venv-tts" --python 3.12
fi

echo "==> Installing kokoro-onnx"
"$TOOLS/uv" pip install --python "$ROOT/venv-tts/bin/python" \
  "kokoro-onnx>=0.4" sounddevice numpy

# Same two files, two hosts (GitHub release assets 504 now and then).
SOURCES=(
  "https://huggingface.co/mikkoph/kokoro-onnx/resolve/main"
  "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0"
)
expected_size() {  # bash 3.2 on macOS: no associative arrays
  case "$1" in
    kokoro-v1.0.onnx) echo 325532387 ;;
    voices-v1.0.bin)  echo 28214398 ;;
  esac
}
for f in kokoro-v1.0.onnx voices-v1.0.bin; do
  want="$(expected_size "$f")"
  if [ -s "$MODELS/$f" ] && [ "$(stat -f%z "$MODELS/$f")" = "$want" ]; then continue; fi
  rm -f "$MODELS/$f" "$MODELS/$f.part"
  ok=0
  for base in "${SOURCES[@]}"; do
    echo "==> Downloading $f from $base"
    if curl -fL --retry 4 --retry-delay 3 --retry-all-errors --progress-bar \
         -o "$MODELS/$f.part" "$base/$f" \
       && [ "$(stat -f%z "$MODELS/$f.part")" = "$want" ]; then
      mv "$MODELS/$f.part" "$MODELS/$f"; ok=1; break
    fi
    rm -f "$MODELS/$f.part"
  done
  [ "$ok" = 1 ] || { echo "Could not download $f"; exit 1; }
done

echo "==> Smoke test"
"$ROOT/venv-tts/bin/python" - <<'PY'
import time
from kokoro_onnx import Kokoro
t = time.time()
k = Kokoro("models/kokoro-v1.0.onnx", "models/voices-v1.0.bin")
print(f"model loaded in {time.time()-t:.1f}s")
t = time.time()
samples, sr = k.create("Good afternoon, sir. All systems are online.", voice="bm_fable", speed=1.0, lang="en-gb")
print(f"synthesised {len(samples)/sr:.1f}s of audio in {time.time()-t:.2f}s")
PY
echo "Voice ready."

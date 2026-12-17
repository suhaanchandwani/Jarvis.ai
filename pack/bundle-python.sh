#!/bin/bash
# Build the engine and voice into a single relocatable Apple Silicon environment.
set -euo pipefail
project="$(cd "$(dirname "$0")/.." && pwd)"
destination="${1:?Pass the Resources/App directory}"
uv="$project/tools/uv"
if [[ ! -x "$uv" ]]; then
    echo "Run setup_voice.sh to install the Apple Silicon Python runtime." >&2
    exit 1
fi
runtime_executable=$(UV_PYTHON_INSTALL_DIR="$project/tools/python" "$uv" python find --managed-python 3.12)
python="$(cd "$(dirname "$runtime_executable")/.." && pwd -P)"

mkdir -p "$destination/runtime/bin"
ditto "$python/lib" "$destination/runtime/lib"
for worker in "Jarvis Engine" "Jarvis Voice" "Jarvis Controls"; do
    install -m 755 "$python/bin/python3.12" "$destination/runtime/bin/$worker"
done
ln -s "Jarvis Engine" "$destination/runtime/bin/python3.12"
"$uv" venv --python "$destination/runtime/bin/python3.12" "$destination/runtime-venv"
"$uv" pip install --link-mode copy --python "$destination/runtime-venv/bin/python" \
    -r "$project/requirements.txt" 'kokoro-onnx>=0.4'

# Resolve the interpreter from the relative link when the app is moved.
sed -i '' '/^home = /d' "$destination/runtime-venv/pyvenv.cfg"
for worker in "Jarvis Engine" "Jarvis Voice" "Jarvis Controls"; do
    ln -s "../../runtime/bin/$worker" "$destination/runtime-venv/bin/$worker"
done
ln -sfn "Jarvis Engine" "$destination/runtime-venv/bin/python"
models="$destination/runtime-venv/lib/python3.12/site-packages/openwakeword/resources/models"
local_models="$project/venv/lib/python3.9/site-packages/openwakeword/resources/models"
mkdir -p "$models"
if [[ -s "$local_models/hey_jarvis_v0.1.onnx" && -s "$local_models/embedding_model.onnx" && -s "$local_models/melspectrogram.onnx" ]]; then
    cp "$local_models/"{hey_jarvis_v0.1,embedding_model,melspectrogram}.onnx "$models/"
else
    "$destination/runtime-venv/bin/python" -c 'from openwakeword.utils import download_models; download_models(["hey_jarvis"])'
fi

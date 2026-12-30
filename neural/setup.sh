#!/bin/bash
# One-time setup for the neural pilot voices (about 420 MB, all kept in this folder and out of git).
# Needs uv (https://docs.astral.sh/uv/). Run from anywhere:  bash neural/setup.sh
set -e
cd "$(dirname "$0")/.."
uv venv --python 3.12 .venv
uv pip install --python .venv/bin/python kokoro-onnx==0.7.0
mkdir -p neural/models
BASE=https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0
[ -f neural/models/voices-v1.0.bin ] || curl -L --fail -o neural/models/voices-v1.0.bin "$BASE/voices-v1.0.bin"
[ -f neural/models/kokoro-v1.0.onnx ] || curl -L --fail -o neural/models/kokoro-v1.0.onnx "$BASE/kokoro-v1.0.onnx"
echo "7d5df8ecf7d4b1878015a32686053fd0eebe2bc377234608764cc0ef3636a6c5  neural/models/kokoro-v1.0.onnx" | shasum -a 256 -c -
echo "bca610b8308e8d99f32e6fe4197e7ec01679264efed0cac9140fe9c29f1fbf7d  neural/models/voices-v1.0.bin" | shasum -a 256 -c -
echo "Done. Start the test version with:  Play YYZ ATC.command"

#!/usr/bin/env bash
set -euo pipefail
model_dir="$HOME/.cache/morning-qwen"
mkdir -p "$model_dir"
model="$model_dir/Qwen3-4B-Instruct-2507-Q4_K_M.gguf"
if [[ ! -f "$model" ]]; then
  curl --fail --location --silent --show-error --retry 3 --output "$model.part" "https://huggingface.co/unsloth/Qwen3-4B-Instruct-2507-GGUF/resolve/a06e946bb6b655725eafa393f4a9745d460374c9/Qwen3-4B-Instruct-2507-Q4_K_M.gguf?download=true"
  echo "3605803b982cb64aead44f6c1b2ae36e3acdb41d8e46c8a94c6533bc4c67e597  $model.part" | sha256sum --check
  mv "$model.part" "$model"
else
  echo "3605803b982cb64aead44f6c1b2ae36e3acdb41d8e46c8a94c6533bc4c67e597  $model" | sha256sum --check
fi
base="$RUNNER_TEMP/morning-editor"
mkdir -p "$base"
curl --fail --location --silent --show-error --retry 3 -o "$base/llama.zip" https://github.com/ggml-org/llama.cpp/releases/download/b6789/llama-b6789-bin-ubuntu-x64.zip
echo "8d0096e6575298bd9048d0f4a14f34626356180fd6af1b7349738a9f56069918  $base/llama.zip" | sha256sum --check
unzip -q "$base/llama.zip" -d "$base"
server=$(find "$base" -name llama-server -type f -print -quit)
export LD_LIBRARY_PATH="$(dirname "$server")"
"$server" --model "$model" --host 127.0.0.1 --port 8187 --ctx-size 4096 --parallel 1 --threads 3 --jinja >"$base/engine.log" 2>&1 &
server_pid=$!
trap 'kill "$server_pid" 2>/dev/null || true' EXIT
for _ in {1..90}; do
  if curl -fsS http://127.0.0.1:8187/health >/dev/null 2>&1; then break; fi
  if ! kill -0 "$server_pid" 2>/dev/null; then tail -20 "$base/engine.log"; exit 1; fi
  sleep 1
done
curl -fsS http://127.0.0.1:8187/health >/dev/null
python3 morning/publish.py

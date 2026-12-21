#!/usr/bin/env bash
# Reusable Linux container admission harness for v0.3.1 Plan B Overlay capacity check.
# Target production container limits (docs/project/SERVER-CAPACITY.md):
#   - Memory hard limit: 1200 MiB  (--memory=1200m)
#   - Memory + Swap:     2048 MiB  (--memory-swap=2048m  => 848 MiB swap)
#   - CPUs:              2 vCPU    (--cpus=2)
#
# Usage on a Linux host (or Docker Desktop / WSL2 Linux host with Docker):
#   # --onnx-dir contains unchanged runtime-manifest.json, model.onnx, tokenizer.json
#   bash scripts/verify_linux_capacity.sh \
#     --image eldenring-rag:local \
#     --overlay-release artifacts/rag/v031-overlay-r2/release-ov1 \
#     --legacy-release artifacts/rag/v031-tht/release-v1c \
#     --out artifacts/rag/v031-performance/linux-capacity
#
# Never point this script at production hosts or live containers.

set -euo pipefail

IMAGE="eldenring-rag:local"
OVERLAY_RELEASE="artifacts/rag/v031-overlay-r2/release-ov1"
LEGACY_RELEASE="artifacts/rag/v031-tht/release-v1c"
OUT_DIR="artifacts/rag/v031-performance/linux-capacity"
ONNX_DIR="artifacts/rag/linux-onnx"
ROUNDS=4
WORKER_TIMEOUT=240

while [[ $# -gt 0 ]]; do
  case "$1" in
    --onnx-dir) ONNX_DIR="$2"; shift 2 ;;
    --image) IMAGE="$2"; shift 2 ;;
    --overlay-release) OVERLAY_RELEASE="$2"; shift 2 ;;
    --legacy-release) LEGACY_RELEASE="$2"; shift 2 ;;
    --out) OUT_DIR="$2"; shift 2 ;;
    --rounds) ROUNDS="$2"; shift 2 ;;
    --worker-timeout) WORKER_TIMEOUT="$2"; shift 2 ;;
    *) echo "Unknown argument: $1" >&2; exit 2 ;;
  esac
done

if ! command -v docker >/dev/null 2>&1; then
  echo "ERROR: docker CLI not found. Run this script on an isolated Linux host with Docker." >&2
  exit 1
fi

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

cd "$REPO_ROOT"
ONNX_DIR="$(cd "$ONNX_DIR" && pwd)"
mkdir -p "${OUT_DIR}"
echo "[linux-capacity] image=${IMAGE} limits=(memory=1200m, swap=848m, cpus=2)"
echo "[linux-capacity] overlay=${OVERLAY_RELEASE} legacy=${LEGACY_RELEASE} rounds=${ROUNDS}"

docker run --rm -i \
  --name "elden-v031-capacity-check-$$" \
  --memory=1200m \
  --memory-swap=2048m \
  --cpus=2 \
  -e OMP_NUM_THREADS=1 \
  -e OPENBLAS_NUM_THREADS=1 \
  -e MKL_NUM_THREADS=1 \
  -e ELDEN_RAG_DATA_ROOT=/workspace/data \
  -e UV_PROJECT_ENVIRONMENT=/tmp/bench-venv \
  -e GIT_CONFIG_COUNT=1 -e GIT_CONFIG_KEY_0=safe.directory -e GIT_CONFIG_VALUE_0=/workspace \
  -v "${REPO_ROOT}:/workspace" -v "${ONNX_DIR}:/onnx:ro" \
  -w /workspace --entrypoint bash "${IMAGE}" \
  -s -- "$OUT_DIR" "$OVERLAY_RELEASE" "$LEGACY_RELEASE" "$ROUNDS" "$WORKER_TIMEOUT" <<'CONTAINER'
set -euo pipefail
OUT_DIR=$1
OVERLAY_RELEASE=$2
LEGACY_RELEASE=$3
CGROUP_DIR=/sys/fs/cgroup
[[ $(cat "$CGROUP_DIR/memory.max") == 1258291200 ]]
[[ $(cat "$CGROUP_DIR/memory.swap.max") == 889192448 ]]
[[ -r "$CGROUP_DIR/memory.events" && -r "$CGROUP_DIR/memory.peak" ]]
snapshot_cgroup() {
  echo "=== cgroup_snapshot:$1 ts=$(date -Iseconds) ==="
  for f in memory.current memory.peak memory.swap.current memory.swap.peak memory.events; do
    if [[ -r "$CGROUP_DIR/$f" ]]; then
      echo "[$f]"
      cat "$CGROUP_DIR/$f"
    fi
  done
  grep -E '^(anon|file|kernel|slab|pgmajfault) ' "$CGROUP_DIR/memory.stat"
}
trap 'snapshot_cgroup after_benchmark | tee "$OUT_DIR/cgroup-after.txt"' EXIT
uv sync --locked --group onnx
export ELDEN_RAG_BENCHMARK_ONNX=/tmp/bench-onnx/runtime-manifest.json
windows_root=$(/tmp/bench-venv/bin/python - "$OVERLAY_RELEASE" <<'PY'
import json
import os
import shutil
import sys
from pathlib import Path, PureWindowsPath

runtime = Path(os.environ["ELDEN_RAG_BENCHMARK_ONNX"])
runtime.parent.mkdir()
shutil.copyfile("/onnx/runtime-manifest.json", runtime)
config = json.loads(runtime.read_bytes())
for key, filename in (("model_file", "model.onnx"), ("tokenizer_file", "tokenizer.json")):
    name = config[key]
    if not name or Path(name).name != name or name in (".", ".."):
        raise ValueError(f"Unsupported runtime binding: {key}")
    (runtime.parent / name).symlink_to((Path("/onnx") / filename).resolve(strict=True))
manifest = json.loads((Path(sys.argv[1]) / "rag/current-manifest.json").read_bytes())
db = PureWindowsPath(manifest["overlay_base"]["database_path"])
if db.is_absolute():
    print(next(p for p in db.parents if p.parts[-2:] == ("artifacts", "rag")))
PY
)
export ELDEN_RAG_BENCHMARK_WINDOWS_ARTIFACTS="$windows_root"
snapshot_cgroup before_benchmark | tee "$OUT_DIR/cgroup-before.txt"
/tmp/bench-venv/bin/python scripts/benchmark_overlay_compare.py \
  --out "$OUT_DIR/bench-compare-4r" --legacy-release "$LEGACY_RELEASE" \
  --overlay-release "$OVERLAY_RELEASE" --rounds "$4" --worker-timeout "$5"
awk '$1=="oom" || $1=="oom_kill" {print; n++; total+=$2} END {exit (n!=2 || total!=0)}' "$CGROUP_DIR/memory.events"
CONTAINER

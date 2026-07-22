#!/usr/bin/env bash
# 对固定 trace 回放到指定服务，采集 TTFT/延迟等指标。
# tool_call arguments 的修复已在 build_trace 阶段完成，本脚本不再重复处理。
#
# 用法：
#   ./scripts/run_replay.sh
#   ./scripts/run_replay.sh /path/to/trace_fixed.jsonl
#   ROUTER_URL=... MODEL_NAME=glm-5.1 CONCURRENCY=80 ./scripts/run_replay.sh
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
PROJECT_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
export PYTHONPATH="${PROJECT_ROOT}${PYTHONPATH:+:$PYTHONPATH}"

DEFAULT_TRACE="${PROJECT_ROOT}/data/workmate_100_task/trace_fixed.jsonl"
TRACE_INPUT="${1:-$DEFAULT_TRACE}"

if [ ! -f "$TRACE_INPUT" ]; then
    echo "[ERROR] trace 文件不存在: $TRACE_INPUT" >&2
    echo "        先执行 build_trace 生成，或传入正确路径。" >&2
    exit 1
fi

ROUTER_URL="${ROUTER_URL:-http://1.1.1.1:8000}"
MODEL_NAME="${MODEL_NAME:-glm-5}"
CONCURRENCY="${CONCURRENCY:-50}"
DELAY_SCALE="${DELAY_SCALE:-1}"

TIMESTAMP="$(date +%Y%m%d_%H%M%S)"
OUTPUT_DIR="${PROJECT_ROOT}/results"
OUTPUT_FILE="${OUTPUT_DIR}/replay_${TIMESTAMP}.jsonl"
REMAPPED_TRACE="${OUTPUT_DIR}/trace_${TIMESTAMP}.jsonl"

mkdir -p "$OUTPUT_DIR"

python3 - "$TRACE_INPUT" "$REMAPPED_TRACE" "$MODEL_NAME" <<'PY'
import json, sys
src, dst, target_model = sys.argv[1], sys.argv[2], sys.argv[3]
n = 0
with open(src) as f, open(dst, 'w') as out:
    for line in f:
        rec = json.loads(line)
        rec.setdefault('body', {})['model'] = target_model
        out.write(json.dumps(rec, ensure_ascii=False) + '\n')
        n += 1
print(f"[remap] {n} records, model -> {target_model}")
print(f"[remap] written: {dst}")
PY

echo ""
echo "=== Replaying trace ==="
echo "  router_url   = $ROUTER_URL"
echo "  model        = $MODEL_NAME"
echo "  concurrency  = $CONCURRENCY"
echo "  delay_scale  = $DELAY_SCALE"
echo "  trace        = $REMAPPED_TRACE"
echo "  output       = $OUTPUT_FILE"
echo ""

python3 -m trace_replay.replay_trace \
    --trace "$REMAPPED_TRACE" \
    --router-url "$ROUTER_URL" \
    --concurrency "$CONCURRENCY" \
    --delay-scale "$DELAY_SCALE" \
    --output "$OUTPUT_FILE"

echo ""
echo "=== Quick stats ==="
python3 - "$OUTPUT_FILE" <<'PY'
import json, sys
path = sys.argv[1]
rows = [json.loads(l) for l in open(path)]
total = len(rows)
ok = sum(1 for r in rows if r.get('success'))
ttft = sorted(r['ttft_ms'] for r in rows if r.get('success') and r['ttft_ms'] > 0)
lat  = sorted(r['latency_ms'] for r in rows if r.get('success') and r['latency_ms'] > 0)
def pct(lst, p):
    return lst[min(len(lst)-1, int(len(lst)*p))] if lst else 0
print(f"total={total}  success={ok} ({100*ok/total:.1f}%)  fail={total-ok}")
if ttft:
    print(f"TTFT  P50={pct(ttft,0.5):.1f}  P90={pct(ttft,0.9):.1f}  P99={pct(ttft,0.99):.1f} ms")
if lat:
    print(f"E2E   P50={pct(lat,0.5):.1f}  P90={pct(lat,0.9):.1f}  P99={pct(lat,0.99):.1f} ms")
PY

echo ""
echo "Results file: $OUTPUT_FILE"

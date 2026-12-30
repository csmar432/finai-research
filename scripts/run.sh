#!/usr/bin/env bash
# scripts/run.sh — One-step end-to-end reproducibility for 论文-研报工作流
#
# Usage:
#   ./scripts/run.sh --topic "碳排放权交易与企业绿色创新" --venue "经济研究"
#   ./scripts/run.sh --topic "Carbon trading and green innovation" --novelty-check
#   ./scripts/run.sh --test
#
# Environment:
#   DEEPSEEK_API_KEY     — DeepSeek API key (recommended)
#   RELAY_API_KEY        — Relay key for GPT/Claude (optional)
#   TUSHARE_TOKEN        — Tushare Pro token for A-share data (optional)
#   BRAVE_SEARCH_API_KEY — Brave Search for literature (optional)
#
# Output:
#   output/              — Generated papers, figures, tables
#   output/checkpoints/  — Pipeline checkpoints
#   output/provenance/   — Data lineage reports

set -euo pipefail

# ─── Configuration ────────────────────────────────────────────────────────────
PROJECT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
cd "$PROJECT_DIR"

LOG_DIR="$PROJECT_DIR/logs"
mkdir -p "$LOG_DIR"
LOG_FILE="$LOG_DIR/run_$(date +%Y%m%d_%H%M%S).log"

# ─── Parse Arguments ──────────────────────────────────────────────────────────
RUN_TESTS=false
TOPIC=""
VENUE=""
OUTPUT_DIR=""
USE_HITL=false
NOVELTY_CHECK=false

while [[ $# -gt 0 ]]; do
    case "$1" in
        --test) RUN_TESTS=true; shift ;;
        --topic) TOPIC="$2"; shift 2 ;;
        --venue|--journal) VENUE="$2"; shift 2 ;;
        --output-dir|-o) OUTPUT_DIR="$2"; shift 2 ;;
        --use-hitl) USE_HITL=true; shift ;;
        --novelty-check) NOVELTY_CHECK=true; shift ;;
        --help|-h)
            echo "Usage: $0 [--topic TOPIC] [--venue VENUE] [--output-dir DIR] [--use-hitl] [--novelty-check] [--test]"
            exit 0
            ;;
        *)
            echo "Unknown option: $1"
            echo "Usage: $0 [--topic TOPIC] [--venue VENUE] [--output-dir DIR] [--use-hitl] [--novelty-check] [--test]"
            exit 1
            ;;
    esac
done

# ─── Environment Check ────────────────────────────────────────────────────────
echo "[INFO] Checking environment..."
python scripts/health_check.py --json 2>/dev/null | python -c "
import sys, json
try:
    data = json.load(sys.stdin)
    issues = data.get('api_key_issues', [])
    if issues:
        print('[WARN] API Key issues:', ', '.join(issues))
    else:
        print('[OK] All required API keys present')
except Exception:
    pass
" 2>/dev/null || true

# ─── Random Seed for Reproducibility ─────────────────────────────────────────
REPRODUCIBLE_SEED="${REPRODUCIBLE_SEED:-42}"
echo "[INFO] Using random seed: $REPRODUCIBLE_SEED"
export PYTHONHASHSEED="$REPRODUCIBLE_SEED"

# ─── Run Tests ────────────────────────────────────────────────────────────────
if $RUN_TESTS; then
    echo "[INFO] Running test suite..."
    python -m pytest tests/ -x -q --tb=short | tee "$LOG_DIR/tests.log"
    echo "[OK] Tests complete. Log: $LOG_DIR/tests.log"
    exit 0
fi

# ─── Pipeline Execution (safe bash array — preserves spaces in --topic) ───────
PIPELINE_ARGS=()

if [[ -n "$TOPIC" ]]; then
    PIPELINE_ARGS+=("--topic" "$TOPIC")
fi

if [[ -n "$VENUE" ]]; then
    PIPELINE_ARGS+=("--venue" "$VENUE")
fi

if [[ -n "$OUTPUT_DIR" ]]; then
    PIPELINE_ARGS+=("--output-dir" "$OUTPUT_DIR")
fi

if $USE_HITL; then
    PIPELINE_ARGS+=("--use-hitl")
fi

if $NOVELTY_CHECK; then
    PIPELINE_ARGS+=("--novelty-check")
fi

echo "[INFO] Starting pipeline at $(date)"
echo "[INFO] Log file: $LOG_FILE"
echo "[INFO] Pipeline args: ${PIPELINE_ARGS[*]:-(default)}"

set +e
python scripts/agent_pipeline.py "${PIPELINE_ARGS[@]}" 2>&1 | tee "$LOG_FILE"
PIPELINE_EXIT=${PIPESTATUS[0]}
set -e

if [[ $PIPELINE_EXIT -eq 0 ]]; then
    echo "[OK] Pipeline completed successfully at $(date)"
    echo "[INFO] Output: $PROJECT_DIR/output/"
    echo "[INFO] Provenance: $PROJECT_DIR/output/provenance/"
    echo "[INFO] Checkpoints: $PROJECT_DIR/output/checkpoints/"
    echo "[INFO] Telemetry: $PROJECT_DIR/data/pipeline_telemetry.jsonl"
else
    echo "[ERROR] Pipeline failed with exit code $PIPELINE_EXIT"
    echo "[INFO] Check log: $LOG_FILE"
    exit $PIPELINE_EXIT
fi

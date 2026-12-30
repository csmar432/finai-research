#!/usr/bin/env bash
# scripts/check_latex.sh
# 用法:
#   bash scripts/check_latex.sh                     # 校验/编译 templates/latex/ 与 papers/ 下所有独立主文档
#   bash scripts/check_latex.sh path/to/paper.tex   # 校验/编译指定文件
# 退出码: 0=全部成功, 1=有失败
#
# 规则:
#   1. 独立文档（含 \documentclass）在临时隔离目录中编译，绝不污染工作区源码目录；
#   2. CJK 文档（ctexart / xeCJK）优先使用 xelatex 编译；若运行环境无 xelatex，执行静态语法校验并提示跳过二进制编译；
#   3. 英文文档（如 templates/latex/aer.tex、papers/**）使用 pdflatex 编译；
#   4. 片段文件（\input{} 目标，无 \documentclass）自动跳过不报错。

set -uo pipefail

SCRIPT_DIR="$( cd "$( dirname "${BASH_SOURCE[0]}" )" && pwd )"
PROJECT_ROOT="$( cd "$SCRIPT_DIR/.." && pwd )"
cd "$PROJECT_ROOT"

RED=$'\033[0;31m'
GREEN=$'\033[0;32m'
YELLOW=$'\033[1;33m'
NC=$'\033[0m'

log()   { echo "[$(date +%H:%M:%S)] $*"; }
ok()    { echo "${GREEN}✓${NC} $*"; }
warn()  { echo "${YELLOW}⚠${NC} $*"; }
err()   { echo "${RED}✗${NC} $*"; }

OUT_ARTIFACT_ROOT="${LATEX_BUILD_OUT_DIR:-}"
TMP_ROOT="$(mktemp -d "${TMPDIR:-/tmp}/finai-latex-check.XXXXXX")"
cleanup() {
    rm -rf "$TMP_ROOT"
}
trap cleanup EXIT

# 判断一个 .tex 文件是否为独立文档（有 \documentclass）
is_standalone_doc() {
    grep -q '^\s*\\documentclass' "$1" 2>/dev/null
}

# 判断是否为 CJK / XeLaTeX 文档
is_cjk_doc() {
    grep -qE '^\s*\\documentclass(\[[^]]*\])?\{ctex|\\usepackage(\[[^]]*\])?\{(xeCJK|ctex)\}|TS-program\s*=\s*xelatex' "$1" 2>/dev/null
}

# 判断文件是否应被排除（表/图/演示片段）
is_excluded_fragment() {
    case "$1" in
        */tables/*|*/figures/*|*/charts/*|*/results/table_*|*/results/fig_*)
            return 0 ;;
        */event_runs/*|*/demo_*.tex)
            return 0 ;;
    esac
    return 1
}

# 静态语法保底校验（无二进制编译器或 CJK 缺 xelatex 时依然严格把关）
run_static_tex_validate() {
    local tex_file="$1"
    python3 - "$tex_file" <<'PY'
import re
import sys
from pathlib import Path

p = Path(sys.argv[1])
raw = p.read_bytes()
bad_ctrl = [b for b in raw if b < 32 and b not in (9, 10, 13)]
if bad_ctrl:
    print(f"ASCII control characters found: {bad_ctrl}", file=sys.stderr)
    sys.exit(1)

text = raw.decode("utf-8")
lines = []
for line in text.splitlines():
    # Strip unescaped % comments
    cleaned = re.sub(r"(?<!\\)%.*$", "", line)
    lines.append(cleaned)
body = "\n".join(lines)

if r"\begin{document}" not in body or r"\end{document}" not in body:
    print("Missing \\begin{document} or \\end{document}", file=sys.stderr)
    sys.exit(1)

# TeX stops parsing at \end{document}; validate balanced unescaped braces up to \end{document}
active_tex = body.split(r"\end{document}", 1)[0] + r"\end{document}"
cleaned_braces = re.sub(r"\\[{}]", "", active_tex)
depth = 0
for idx, ch in enumerate(cleaned_braces):
    if ch == "{":
        depth += 1
    elif ch == "}":
        depth -= 1
        if depth < 0:
            print(f"Unmatched closing brace near offset {idx}", file=sys.stderr)
            sys.exit(1)
if depth != 0:
    print(f"Unbalanced braces: net depth={depth}", file=sys.stderr)
    sys.exit(1)
PY
}

# 收集待检查文件
TEX_FILES=""
if [ $# -gt 0 ]; then
    for f in "$@"; do
        TEX_FILES="${TEX_FILES}${f}"$'\n'
    done
else
    for search_dir in templates/latex papers; do
        if [ -d "$search_dir" ]; then
            while IFS= read -r f; do
                TEX_FILES="${TEX_FILES}${f}"$'\n'
            done < <(find "$search_dir" -name "*.tex" -type f 2>/dev/null | sort)
        fi
    done
fi

if [ -z "$TEX_FILES" ]; then
    warn "No LaTeX files to check"
    exit 0
fi

TOTAL=$(echo "$TEX_FILES" | grep -c .)
log "Found ${TOTAL} LaTeX file(s) in scope (before filtering)"
echo ""

PASS=0
STATIC_ONLY=0
FAIL=0
SKIP_FRAGMENT=0
SKIP_EXCLUDED=0
FAILED_FILES=""

JOB_INDEX=0
while IFS= read -r TEX; do
    [ -z "$TEX" ] && continue
    [ ! -f "$TEX" ] && continue

    DIR=$(dirname "$TEX")
    BASENAME=$(basename "$TEX" .tex)

    case "$BASENAME" in
        preamble|settings|macros) warn "  $TEX: skipped (auxiliary)"; continue ;;
    esac

    if is_excluded_fragment "$TEX"; then
        SKIP_EXCLUDED=$((SKIP_EXCLUDED+1))
        continue
    fi

    if ! is_standalone_doc "$TEX"; then
        warn "  $TEX: skipped (fragment — lacks \\documentclass)"
        SKIP_FRAGMENT=$((SKIP_FRAGMENT+1))
        continue
    fi

    log "Checking: $TEX"

    if ! run_static_tex_validate "$PROJECT_ROOT/$TEX"; then
        err "  Static syntax validation FAILED for $TEX"
        FAIL=$((FAIL+1))
        FAILED_FILES="${FAILED_FILES}  - ${TEX} (static syntax)"$'\n'
        continue
    fi

    ENGINE="pdflatex"
    if is_cjk_doc "$PROJECT_ROOT/$TEX"; then
        if command -v xelatex >/dev/null 2>&1; then
            ENGINE="xelatex"
        else
            warn "  $TEX: static syntax OK (xelatex not installed; skipping CJK binary compile)"
            STATIC_ONLY=$((STATIC_ONLY+1))
            continue
        fi
    else
        if ! command -v pdflatex >/dev/null 2>&1; then
            warn "  $TEX: static syntax OK (pdflatex not installed; skipping binary compile)"
            STATIC_ONLY=$((STATIC_ONLY+1))
            continue
        fi
    fi

    JOB_INDEX=$((JOB_INDEX+1))
    WORK_DIR="$TMP_ROOT/job_${JOB_INDEX}"
    mkdir -p "$WORK_DIR"
    cp -R "$PROJECT_ROOT/$DIR/." "$WORK_DIR/"

    pushd "$WORK_DIR" >/dev/null || continue

    "$ENGINE" -interaction=nonstopmode -halt-on-error "$BASENAME.tex" > "${BASENAME}.stdout.log" 2>&1
    FIRST_RC=$?

    if [ $FIRST_RC -eq 0 ] && [ -f "${BASENAME}.aux" ] && grep -qE '\\citation|\\bibdata' "${BASENAME}.aux" 2>/dev/null; then
        if command -v bibtex >/dev/null 2>&1; then
            bibtex "$BASENAME" > "${BASENAME}.blg" 2>&1 || true
        fi
    fi

    if [ $FIRST_RC -eq 0 ]; then
        "$ENGINE" -interaction=nonstopmode -halt-on-error "$BASENAME.tex" >> "${BASENAME}.stdout.log" 2>&1 && \
        "$ENGINE" -interaction=nonstopmode -halt-on-error "$BASENAME.tex" >> "${BASENAME}.stdout.log" 2>&1
        FINAL_RC=$?
    else
        FINAL_RC=$FIRST_RC
    fi

    if [ -n "$OUT_ARTIFACT_ROOT" ]; then
        DEST_DIR="$OUT_ARTIFACT_ROOT/$DIR"
        mkdir -p "$DEST_DIR"
        [ -f "${BASENAME}.pdf" ] && cp "${BASENAME}.pdf" "$DEST_DIR/"
        [ -f "${BASENAME}.log" ] && cp "${BASENAME}.log" "$DEST_DIR/"
    fi

    if [ $FINAL_RC -eq 0 ] && [ -f "${BASENAME}.pdf" ] && [ -s "${BASENAME}.pdf" ]; then
        SIZE=$(wc -c < "${BASENAME}.pdf" 2>/dev/null | tr -d ' ')
        ok "  $BASENAME.pdf compiled with $ENGINE ($SIZE bytes)"
        PASS=$((PASS+1))
    else
        err "  Compile FAILED for $TEX ($ENGINE)"
        if [ -f "${BASENAME}.log" ]; then
            grep -E "^!" "${BASENAME}.log" 2>/dev/null | head -5 | sed 's/^/    /'
        fi
        FAIL=$((FAIL+1))
        FAILED_FILES="${FAILED_FILES}  - ${TEX}"$'\n'
    fi

    popd >/dev/null || cd "$PROJECT_ROOT"
done <<EOF
$(echo "$TEX_FILES")
EOF

echo ""
echo "================================================"
log "Result: $PASS compiled, $STATIC_ONLY static-validated, $FAIL failed, $SKIP_FRAGMENT skipped, $SKIP_EXCLUDED excluded"

if [ $FAIL -gt 0 ]; then
    err "Failed files:"
    echo "$FAILED_FILES"
    exit 1
fi

ok "All standalone LaTeX documents validated successfully"
exit 0

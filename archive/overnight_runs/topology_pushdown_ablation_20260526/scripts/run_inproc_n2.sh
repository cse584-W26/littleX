#!/usr/bin/env bash
# In-process N2 ablation: same workload run twice, once with VolatileMemory
# declaring no caps (ablation-base) and once with the N2 capability set on.
set -euo pipefail

BASE=/home/savini98/repos/jaseci/worktrees
JAC=${ABLATION_JAC:-$HOME/miniconda3/envs/ablation/bin/jac}
BENCH=ablation-bench/bench_inproc.jac

# Make sure both worktrees have the bench script (N2 worktree authored it;
# we copy it into ablation-base so the same script runs against both runtimes).
if [ ! -f "$BASE/ablation-base/$BENCH" ]; then
    cp "$BASE/ablation-N2-inmem-field/$BENCH" "$BASE/ablation-base/$BENCH"
fi

export JAC_PHASE_TIMING=1
export JAC_TOPOLOGY_INDEX=1

run_one() {
    local WTREE=$1
    local TAG=$2
    echo ""
    echo "============================================================"
    echo "[inproc-master] $TAG  (worktree=$WTREE)"
    echo "============================================================"
    cd "$WTREE"
    rm -rf .jac/data .jac/cache 2>/dev/null || true  # fresh server.db per run
    N2_TAG="$TAG" $JAC run "$BENCH"
}

START=$(date +%s)
run_one "$BASE/ablation-base"             ablation-N2-OFF
run_one "$BASE/ablation-N2-inmem-field"   ablation-N2-ON

echo ""
echo "[inproc-master] done in $(( $(date +%s) - START ))s"
find "$BASE" -name 'ablation-N2-*.csv' -printf "  %p\n"

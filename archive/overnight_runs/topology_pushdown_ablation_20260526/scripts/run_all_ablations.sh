#!/usr/bin/env bash
# Run ablations 00..05 sequentially. Each writes its CSV into the per-worktree
# ablation-bench/results/<branch>.csv; we aggregate them afterwards.
set -euo pipefail

BASE=/home/savini98/repos/jaseci/worktrees

# (worktree-dir, branch-label, extra-env)
ABLATIONS=(
    "$BASE/ablation-base         ablation-00-baseline  JAC_TOPOLOGY_INDEX=1"
    "$BASE/ablation-01-no-slice  ablation-01-no-slice  JAC_TOPOLOGY_INDEX=1"
    "$BASE/ablation-02-no-field  ablation-02-no-field  JAC_TOPOLOGY_INDEX=1"
    "$BASE/ablation-03-no-idin   ablation-03-no-idin   JAC_TOPOLOGY_INDEX=1"
    "$BASE/ablation-base         ablation-04-no-topo   JAC_TOPOLOGY_INDEX=0"
    "$BASE/ablation-05-all-off   ablation-05-all-off   JAC_TOPOLOGY_INDEX=0"
)

START=$(date +%s)
for spec in "${ABLATIONS[@]}"; do
    read -r WTREE LABEL ENVS <<<"$spec"
    AGO=$(( $(date +%s) - START ))
    echo ""
    echo "============================================================"
    echo "[master] +${AGO}s :: $LABEL  ($ENVS)"
    echo "============================================================"
    env $ENVS bash "$WTREE/ablation-bench/run_one_ablation.sh" "$WTREE" "$LABEL" \
        || echo "[master] WARNING: $LABEL failed (continuing)"
    sleep 3
done

echo ""
echo "[master] all ablations complete in $(( $(date +%s) - START ))s; CSVs:"
find "$BASE" -path '*/ablation-bench/results/*.csv' -printf "  %p\n"

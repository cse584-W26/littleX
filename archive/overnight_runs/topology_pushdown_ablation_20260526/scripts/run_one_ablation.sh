#!/usr/bin/env bash
# Spin up the bench server for one ablation branch, run the bench harness,
# tear it down. Each branch is its own worktree under jaseci/worktrees/.
#
# Usage:
#   ./run_one_ablation.sh <worktree-path> <branch-label> [extra args to run_bench.py]
#
# Env knobs (set before invoking):
#   ABLATION_PORT   default 8765
#   ABLATION_PY     default $HOME/miniconda3/envs/ablation/bin/python
#   ABLATION_JAC    default $HOME/miniconda3/envs/ablation/bin/jac
#   MONGO_URI       default mongodb://localhost:27017
#   MONGO_DB        default jaclang  (jac-scale's default db name; we drop it before each run)
#   JAC_TOPOLOGY_INDEX  default 1 (override per-ablation when topology is the variable)
#   JAC_PHASE_TIMING    default 1 (always on for the ablation; off in true prod runs)
set -euo pipefail

WORKTREE=${1:?worktree path required}
BRANCH=${2:?branch label required}
shift 2 || true

PORT=${ABLATION_PORT:-8765}
PY=${ABLATION_PY:-$HOME/miniconda3/envs/ablation/bin/python}
JAC=${ABLATION_JAC:-$HOME/miniconda3/envs/ablation/bin/jac}
MONGO_URI=${MONGO_URI:-mongodb://localhost:27017}
MONGO_DB=${MONGO_DB:-jaclang}

export JAC_TOPOLOGY_INDEX=${JAC_TOPOLOGY_INDEX:-1}
export JAC_PHASE_TIMING=${JAC_PHASE_TIMING:-1}

cd "$WORKTREE/ablation-bench"

echo "[ablation] branch=$BRANCH topology=$JAC_TOPOLOGY_INDEX phase_timing=$JAC_PHASE_TIMING"
echo "[ablation] dropping Mongo db '$MONGO_DB' for a clean baseline"
$PY -c "from pymongo import MongoClient; MongoClient('$MONGO_URI').drop_database('$MONGO_DB')"

# Make sure the port is free
if ss -ltn 2>/dev/null | awk '{print $4}' | grep -qE ":${PORT}\$"; then
    echo "[ablation] port $PORT busy; killing existing jac start"
    pkill -f "jac start bench_app" || true
    sleep 2
fi

LOG=/tmp/ablation_${BRANCH}.log
echo "[ablation] starting jac server (log: $LOG)"
nohup $JAC start bench_app.jac --port $PORT > "$LOG" 2>&1 &
SERVER_PID=$!
echo "[ablation] server pid=$SERVER_PID"
trap 'echo "[ablation] killing server $SERVER_PID"; kill $SERVER_PID 2>/dev/null; sleep 2; pkill -f "jac start bench_app" 2>/dev/null; true' EXIT

# Wait for "Server ready" in the log (more reliable than a port poll for jac-scale,
# which opens the port slightly before the walkers are mounted)
for _ in $(seq 1 120); do
    if grep -q "Server ready" "$LOG" 2>/dev/null; then
        break
    fi
    if ! kill -0 $SERVER_PID 2>/dev/null; then
        echo "[ablation] server died; last 40 lines:"
        tail -40 "$LOG"
        exit 1
    fi
    sleep 0.5
done
echo "[ablation] server ready"

# Run the bench harness
$PY run_bench.py --branch "$BRANCH" --port "$PORT" "$@"

echo "[ablation] done"

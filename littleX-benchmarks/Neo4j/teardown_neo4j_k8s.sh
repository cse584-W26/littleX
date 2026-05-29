#!/usr/bin/env bash
#
# Tear down the Neo4j benchmark deployment created by deploy_neo4j_k8s.sh
# and stop the local port-forward. Idempotent.
#
# Style mirrors littleX_FULLSTACK/teardown.sh, but scoped to the Neo4j
# resources only — we do NOT nuke the whole namespace because jac-scale
# may still be running there.
#
# Usage:
#   ./teardown_neo4j_k8s.sh

set -euo pipefail

NAMESPACE="default"
APP_LABEL="app=neo4j-bench"
LOCAL_BOLT_PORT=7687
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
MANIFEST="$SCRIPT_DIR/k8s/neo4j.yaml"

echo "Tearing down Neo4j benchmark deployment..."

if [ -f "$MANIFEST" ]; then
    kubectl delete -n "$NAMESPACE" -f "$MANIFEST" --ignore-not-found 2>/dev/null \
        && echo "  Deleted Neo4j Deployment + Service" \
        || echo "  Nothing to delete"
else
    kubectl delete deployment,svc -n "$NAMESPACE" -l "$APP_LABEL" --ignore-not-found 2>/dev/null \
        && echo "  Deleted resources by label" \
        || echo "  Nothing to delete"
fi

# Kill any active port-forward on the bolt port (matches FULLSTACK/teardown.sh style).
if lsof -ti:${LOCAL_BOLT_PORT} &>/dev/null; then
    kill $(lsof -ti:${LOCAL_BOLT_PORT}) 2>/dev/null \
        && echo "  Killed port-forward on :${LOCAL_BOLT_PORT}"
fi

echo ""
echo "Teardown complete."

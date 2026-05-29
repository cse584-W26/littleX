#!/usr/bin/env bash
#
# Deploy a single-instance Neo4j into the same Kubernetes namespace as
# jac-scale and start a port-forward on localhost:7687 so the Python bench
# scripts in this folder can talk to it through the same network shape that
# the existing jac-scale benchmarks take.
#
# This is the "Option 1" fairness fix: both backends now travel
#   benchmark host -> kubectl port-forward -> ClusterIP service -> pod
# so latency differences reflect the backend, not the deployment topology.
#
# Style mirrors littleX_FULLSTACK/deploy.sh — same NAMESPACE convention,
# same wait-for-pod pattern, same port-forward-in-background pattern.
#
# Usage:
#   ./deploy_neo4j_k8s.sh

set -euo pipefail

NAMESPACE="default"
APP_LABEL="app=neo4j-bench"
TIMEOUT=240  # Neo4j 5 cold start can take ~30-60s
LOCAL_BOLT_PORT=7687
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
MANIFEST="$SCRIPT_DIR/k8s/neo4j.yaml"

echo "Checking for existing Neo4j deployment..."
EXISTING=$(kubectl get pods -n "$NAMESPACE" -l "$APP_LABEL" --no-headers 2>/dev/null | wc -l)
if [ "$EXISTING" -gt 0 ]; then
    echo "Neo4j benchmark deployment already running:"
    kubectl get pods -n "$NAMESPACE" -l "$APP_LABEL"
    echo "Run ./teardown_neo4j_k8s.sh first if you want a fresh deployment."
    exit 1
fi

echo "Applying $MANIFEST to namespace '$NAMESPACE'..."
kubectl apply -n "$NAMESPACE" -f "$MANIFEST"

echo "Waiting for neo4j pod to appear..."
ELAPSED=0
until kubectl get pods -n "$NAMESPACE" -l "$APP_LABEL" --no-headers 2>/dev/null | grep -q .; do
    sleep 3
    ELAPSED=$((ELAPSED + 3))
    if [ "$ELAPSED" -ge "$TIMEOUT" ]; then
        echo "Timed out waiting for pod to appear."
        exit 1
    fi
done

echo "Pod found. Waiting for it to become Ready..."
if kubectl wait pod -n "$NAMESPACE" -l "$APP_LABEL" \
    --for=condition=Ready --timeout="${TIMEOUT}s" 2>/dev/null; then
    echo ""
    echo "Deployment ready!"
    kubectl get pods -n "$NAMESPACE" -l "$APP_LABEL"
    echo ""
    echo "Setting up port-forward on localhost:${LOCAL_BOLT_PORT}..."

    # Free the port if something stale is on it.
    if lsof -ti:${LOCAL_BOLT_PORT} &>/dev/null; then
        echo "  Killing stale process on :${LOCAL_BOLT_PORT}"
        kill $(lsof -ti:${LOCAL_BOLT_PORT}) 2>/dev/null || true
        sleep 1
    fi

    kubectl port-forward svc/neo4j ${LOCAL_BOLT_PORT}:7687 -n "$NAMESPACE" &
    sleep 2

    if lsof -ti:${LOCAL_BOLT_PORT} &>/dev/null; then
        echo "Neo4j is reachable at bolt://localhost:${LOCAL_BOLT_PORT}"
        echo ""
        echo "Network path (matches jac-scale):"
        echo "  bench host -> kubectl port-forward -> svc/neo4j -> neo4j pod"
        echo ""
        echo "Next steps (in another terminal, with the neo4j-bench conda env active):"
        echo "  cd $SCRIPT_DIR"
        echo "  python neo4j_init_littlex.py    --uri bolt://localhost:${LOCAL_BOLT_PORT} --password ''"
        echo "  python neo4j_filter_pushdown.py --uri bolt://localhost:${LOCAL_BOLT_PORT} --password '' -r 10"
        echo "  python neo4j_evaluation.py      --uri bolt://localhost:${LOCAL_BOLT_PORT} --password '' -r 10"
    else
        echo "Port-forward up but :${LOCAL_BOLT_PORT} not yet bound — give it a few more seconds."
    fi
else
    echo "Pod did not become Ready within ${TIMEOUT}s. Check logs:"
    echo "  kubectl logs -n $NAMESPACE -l $APP_LABEL"
    exit 1
fi

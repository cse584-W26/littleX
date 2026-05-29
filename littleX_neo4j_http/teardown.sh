#!/usr/bin/env bash
set -euo pipefail
NAMESPACE="default"
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
MANIFEST="$SCRIPT_DIR/k8s/manifest.yaml"
if lsof -ti:8080 &>/dev/null; then kill $(lsof -ti:8080) 2>/dev/null || true; fi
kubectl delete -f "$MANIFEST" --ignore-not-found --grace-period=5 2>/dev/null || true
kubectl delete configmap littlex-neo4j-http-src -n "$NAMESPACE" --ignore-not-found 2>/dev/null || true
echo "neo4j-http wrapper torn down"

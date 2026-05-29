#!/usr/bin/env bash
# Deploy the FastAPI Neo4j HTTP wrapper alongside the existing Neo4j pod.
# Assumes deploy_neo4j_k8s.sh has already brought up the `neo4j` service.
set -euo pipefail

NAMESPACE="default"
CONFIGMAP_NAME="littlex-neo4j-http-src"
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
MANIFEST="$SCRIPT_DIR/k8s/manifest.yaml"

echo "Creating source ConfigMap '$CONFIGMAP_NAME'..."
kubectl delete configmap "$CONFIGMAP_NAME" -n "$NAMESPACE" --ignore-not-found >/dev/null 2>&1
kubectl create configmap "$CONFIGMAP_NAME" -n "$NAMESPACE" \
    --from-file=requirements.txt="$SCRIPT_DIR/requirements.txt" \
    --from-file=src_main.py="$SCRIPT_DIR/src/main.py" \
    --from-file=src_init.py="$SCRIPT_DIR/src/__init__.py"

echo "Applying $MANIFEST..."
kubectl apply -n "$NAMESPACE" -f "$MANIFEST"

echo "Waiting for FastAPI pod to become Ready..."
kubectl wait pod -n "$NAMESPACE" -l app=littlex-neo4j-http,component=fastapi \
    --for=condition=Ready --timeout=300s

echo "FastAPI pod ready."
kubectl get pods -n "$NAMESPACE" -l app=littlex-neo4j-http

if lsof -ti:8080 &>/dev/null; then kill $(lsof -ti:8080) 2>/dev/null || true; fi
sleep 1
kubectl port-forward svc/littlex-neo4j-http 8080:8000 -n "$NAMESPACE" &
sleep 2
echo "FastAPI reachable at http://localhost:8080"

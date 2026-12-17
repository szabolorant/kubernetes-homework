#!/usr/bin/env bash
# Installs or upgrades the complete application with Helm.
# Extra arguments are passed to Helm, e.g.: ./deploy.sh -f experiments/high.yaml
set -euo pipefail

RELEASE="webapp"
NAMESPACE="r5czwz"

cd "$(dirname "$0")"
CHART="./helm/webapp"

if ! command -v helm >/dev/null 2>&1; then
  echo "ERROR: helm is not installed: https://helm.sh/docs/intro/install/" >&2
  exit 1
fi

# Helm can only read files inside the chart, so copy the Nginx sources there.
mkdir -p "$CHART/files"
cp nginx/nginx.conf nginx/index.html "$CHART/files/"

# Installs the release if it does not exist, upgrades it otherwise.
helm upgrade --install "$RELEASE" "$CHART" \
  --namespace "$NAMESPACE" \
  --create-namespace \
  --wait --timeout 5m \
  "$@"

helm status "$RELEASE" --namespace "$NAMESPACE"

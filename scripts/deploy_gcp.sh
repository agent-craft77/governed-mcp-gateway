#!/usr/bin/env bash
# Turnkey $0 Always-Free GCP deployment script for the Governed Enterprise MCP Gateway.
#
# Prerequisites:
#   gcloud auth login
#   gcloud config set project <YOUR_PROJECT_ID>
#
# Usage:
#   MCP_JWT_SECRET="$(openssl rand -hex 32)" MCP_MASK_SALT="$(openssl rand -hex 32)" \
#     bash scripts/deploy_gcp.sh <YOUR_PROJECT_ID> [REGION]

set -euo pipefail

PROJECT_ID="${1:-$(gcloud config get-value project 2>/dev/null || true)}"
REGION="${2:-us-central1}"
BQ_DATASET="${MCP_BQ_DATASET:-governed_mcp}"
SERVICE_NAME="${CLOUD_RUN_SERVICE:-governed-mcp-gateway}"
SA_NAME="${MCP_SA_NAME:-mcp-gateway-sa}"
SA_EMAIL="${SA_NAME}@${PROJECT_ID}.iam.gserviceaccount.com"

if [[ -z "${PROJECT_ID}" ]]; then
  echo "ERROR: Pass your GCP project ID as arg 1 or run: gcloud config set project <ID>"
  exit 1
fi

if [[ -z "${MCP_JWT_SECRET:-}" && -z "${MCP_JWT_PUBLIC_KEY:-}" ]]; then
  echo "ERROR: Set MCP_JWT_PUBLIC_KEY (preferred) or MCP_JWT_SECRET before deploying."
  exit 1
fi

if [[ -z "${MCP_MASK_SALT:-}" ]]; then
  echo "ERROR: Set MCP_MASK_SALT before deploying (e.g. openssl rand -hex 32)."
  exit 1
fi

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
APP_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
cd "${APP_ROOT}"

echo "==> 1. Enabling minimal GCP APIs on ${PROJECT_ID}"
gcloud services enable \
  bigquery.googleapis.com \
  run.googleapis.com \
  artifactregistry.googleapis.com \
  cloudbuild.googleapis.com \
  --project="${PROJECT_ID}"

echo "==> 2. Creating Always-Free BigQuery dataset '${BQ_DATASET}' (US multi-region)"
bq --project_id="${PROJECT_ID}" mk --dataset --location=US "${PROJECT_ID}:${BQ_DATASET}" 2>/dev/null || true

echo "==> 3. Loading synthetic credit_profiles JSONL into BigQuery"
TMP_JSONL="$(mktemp /tmp/credit_profiles.XXXXXX.jsonl)"
trap 'rm -f "${TMP_JSONL}"' EXIT
python3 -c "
import json
data = json.load(open('server/sample_data/credit_profiles_synthetic.json'))
with open('${TMP_JSONL}', 'w') as out:
    for row in data:
        out.write(json.dumps(row) + '\n')
"
bq --project_id="${PROJECT_ID}" load \
  --source_format=NEWLINE_DELIMITED_JSON \
  --autodetect \
  --replace \
  "${PROJECT_ID}:${BQ_DATASET}.credit_profiles" \
  "${TMP_JSONL}"

echo "==> 4. Creating least-privilege service account ${SA_EMAIL}"
gcloud iam service-accounts create "${SA_NAME}" \
  --display-name="Governed MCP Gateway (least privilege)" \
  --project="${PROJECT_ID}" 2>/dev/null || true

# Job user on project (to run parameterized SELECT jobs within cost cap)
gcloud projects add-iam-policy-binding "${PROJECT_ID}" \
  --member="serviceAccount:${SA_EMAIL}" \
  --role="roles/bigquery.jobUser" \
  --condition=None >/dev/null

# Read-only Data Viewer ONLY on the synthetic dataset (never project-wide Owner/Editor!)
bq --project_id="${PROJECT_ID}" add-iam-policy-binding \
  --member="serviceAccount:${SA_EMAIL}" \
  --role="roles/bigquery.dataViewer" \
  "${PROJECT_ID}:${BQ_DATASET}" >/dev/null 2>&1 || true

echo "==> 5. Deploying Cloud Run service '${SERVICE_NAME}' (Always-Free scale-to-zero)"
ENV_VARS="MCP_AUTH_MODE=jwt,MCP_BACKEND=bigquery,MCP_BQ_PROJECT=${PROJECT_ID},MCP_BQ_DATASET=${BQ_DATASET},MCP_MASK_SALT=${MCP_MASK_SALT}"
if [[ -n "${MCP_JWT_PUBLIC_KEY:-}" ]]; then
  ENV_VARS="${ENV_VARS},MCP_JWT_PUBLIC_KEY=${MCP_JWT_PUBLIC_KEY}"
else
  ENV_VARS="${ENV_VARS},MCP_JWT_SECRET=${MCP_JWT_SECRET}"
fi
if [[ -n "${MCP_JWT_ISSUER:-}" ]]; then
  ENV_VARS="${ENV_VARS},MCP_JWT_ISSUER=${MCP_JWT_ISSUER}"
fi
if [[ -n "${MCP_JWT_AUDIENCE:-}" ]]; then
  ENV_VARS="${ENV_VARS},MCP_JWT_AUDIENCE=${MCP_JWT_AUDIENCE}"
fi

gcloud run deploy "${SERVICE_NAME}" \
  --source="." \
  --region="${REGION}" \
  --project="${PROJECT_ID}" \
  --service-account="${SA_EMAIL}" \
  --min-instances=0 \
  --max-instances=2 \
  --memory=512Mi \
  --cpu=1 \
  --concurrency=40 \
  --timeout=60 \
  --no-allow-unauthenticated \
  --set-env-vars="${ENV_VARS}"

SERVICE_URL="$(gcloud run services describe "${SERVICE_NAME}" --region="${REGION}" --project="${PROJECT_ID}" --format='value(status.url)')"
echo ""
echo "Deployed: ${SERVICE_URL}"
echo "Health:   ${SERVICE_URL}/healthz"
echo "MCP HTTP: ${SERVICE_URL}/mcp"

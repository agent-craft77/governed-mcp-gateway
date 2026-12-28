# Governed Enterprise MCP Gateway on GCP

An interactive **MCP App** and **zero-trust MCP Gateway** demonstrating regulated data governance (RBAC, FCRA-style permissible purpose, row-level security, deterministic PII masking, and PII-free OpenTelemetry audit logging) across both local `stdio` (Antigravity Desktop) and remote **Streamable HTTP** (Cloud Run + BigQuery Always-Free).

> **100% synthetic data** — zero real PII. Safe to run on $0 free tiers (BigQuery Always-Free, Cloud Run scale-to-zero, Google AI Studio free tier for evals).

See **[ARCHITECTURE.md](ARCHITECTURE.md)** for the full design diagram, threat model, and enterprise production comparison (Cloud Run → GKE/Istio + VPC-SC + CMEK + Vertex AI).

## Key Features

- **Deterministic Governance Middleware** (`server/governance/`):
  - Fail-closed OAuth2/OIDC JWT auth (`PyJWT` + `ContextVar` per HTTP request)
  - Policy-as-code (`server/policies/default_policy.json`): 4 roles (`support_agent`, `analyst`, `compliance_auditor`, `admin`), purpose-of-use enforcement, row-level security (`tenant_id`), row/byte caps
  - PII masking (`drop`, `last4`, `last4_email`, salted HMAC-SHA256 `hash`, `bucket_score`, `bucket_income`) — even `admin` gets `last4` SSN
  - Side-channel protection: masked/dropped columns excluded from free-text search and blocked on `filter`/`sort`/`group_by`
  - PII-free structured JSON audit trail + OpenTelemetry spans
- **Dual Transport & Dual Backend**:
  - Local `stdio` (`server/main.py`) + Antigravity React MCP App (`dist/index.html`)
  - Remote `Streamable HTTP` (`server/http_app.py`) ready for Cloud Run (`Dockerfile`)
  - `LocalBackend` (offline/CI) and `BigQueryBackend` (parameterized SQL + `maximum_bytes_billed`)
- **Interactive React MCP App** (`web/`):
  - Built-in datasets (`credit_profiles` 2,000 synthetic rows, `cloud_spend`, `api_metrics`, `product_catalog`)
  - **GOVERNED** status strip, masked column badges, local-only Demo Role/Tenant switcher (disabled in JWT mode), and live **Audit Log** tab
  - Bar / Horizontal Bar / Line / Donut SVG charts, search/filters, sortable table, JSON inspector, and import modal
- **Evaluation Harness** (`evals/`):
  - 30 deterministic security/RBAC/RLS/side-channel cases + 8 Gemini API tool-calling & adversarial cases (`evals/reports/latest.md`)

## Quick Start

```bash
# Run security unit tests, HTTP JWT tests, eval suite, and stdio smoke test
.venv/bin/python scripts/test_governance.py
.venv/bin/python scripts/test_http_auth.py
.venv/bin/python evals/run_evals.py --mode deterministic
.venv/bin/python scripts/test_server.py

# Rebuild single-file React MCP App UI
PATH="/opt/homebrew/bin:$PATH" npm --prefix web run build
```

## Run Live Gemini Agent Evals (Free AI Studio Tier)

```bash
.venv/bin/pip install ".[evals]"
GEMINI_API_KEY="your-free-ai-studio-key" .venv/bin/python evals/run_evals.py --mode all
```

## Deploy to GCP ($0 Always-Free)

```bash
gcloud auth login
gcloud config set project <YOUR_PROJECT_ID>
MCP_JWT_SECRET="$(openssl rand -hex 32)" \
MCP_MASK_SALT="$(openssl rand -hex 32)" \
bash scripts/deploy_gcp.sh <YOUR_PROJECT_ID> us-central1
```

## Standalone Browser Demo (Cloud Run Proxy)

The server serves the single-file React UI at `GET /ui` (with `/` redirecting to `/ui`) while keeping `/mcp/` behind strict JWT authentication. When opened directly in a browser, the UI automatically switches to standalone mode and prompts for a Bearer JWT.

1. Start a local authenticated proxy to Cloud Run (`--no-allow-unauthenticated`):

```bash
gcloud run services proxy governed-mcp-gateway \
  --region us-central1 \
  --project project-e426b7d2-7010-4fd4-b23 \
  --port 8080
```

2. Mint a short-lived HS256 demo JWT using the `MCP_JWT_SECRET` configured on your service (never hardcode secrets or bypass auth):

```bash
export MCP_JWT_SECRET="<your-configured-hs256-secret>"
.venv/bin/python -c '
import os, time, jwt
print(jwt.encode(
    {
        "sub": "reviewer@example.com",
        "role": "analyst",
        "tenant_id": "west",
        "iss": os.environ.get("MCP_JWT_ISSUER", "https://issuer.test"),
        "aud": os.environ.get("MCP_JWT_AUDIENCE", "governed-mcp"),
        "exp": int(time.time()) + 900,
    },
    os.environ["MCP_JWT_SECRET"],
    algorithm="HS256",
))
'
```

3. Open `http://localhost:8080/ui`, paste the minted JWT into the **BROWSER MODE** input bar, and click **Connect**. The token is stored only in `sessionStorage` for the current tab.

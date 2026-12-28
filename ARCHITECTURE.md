# Architecture — Governed Enterprise MCP Gateway on GCP

A reference architecture showing how to expose regulated enterprise data (FCRA / SOX / PCI-style controls) to AI agents over the **Model Context Protocol (MCP)** — enforcing security, row-level isolation, PII masking, cost caps, and auditability **deterministically in code**, never by LLM prompt instructions.

## Core Design Principle

> **Zero-trust AI boundary:** Assume the LLM will be prompt-injected. Every `tools/call` passes through AuthN → Policy (RBAC + Permissible Purpose) → Query Guardrails (RLS + Parameterized SQL + Byte Caps) → Deterministic PII Masking → PII-Free OTEL Audit before data ever enters model context or UI state.

## Architecture Diagram

```mermaid
flowchart TD
    AGY["Antigravity Desktop (stdio + React MCP App)"] --> GW
    HTTP["Remote MCP Client / Eval Runner (HTTPS + Bearer JWT)"] --> AUTH

    subgraph GW["Governed MCP Gateway (Python mcp v2 MCPServer)"]
        AUTH["JWTAuthMiddleware (OIDC/OAuth2 Bearer, ContextVar Principal)"]
        POLICY["PolicyEngine (default_policy.json: RBAC + Purpose + Allow-list)"]
        GUARD["Guardrails (RLS injection, column guard, max_bytes_billed)"]
        MASK["MaskingEngine (drop, last4, HMAC-SHA256 hash, bucket)"]
        AUDIT["AuditLogger + OpenTelemetry spans (no raw PII)"]
    end

    AUTH --> POLICY --> GUARD
    GUARD --> LOCAL["LocalDatasetStore (offline/CI/Antigravity)"]
    GUARD --> BQ["BigQueryBackend (Always-Free read-only views)"]
    LOCAL --> MASK
    BQ --> MASK
    MASK --> AUDIT
```

## Security Controls & Threat Model

| Threat | Control | Where enforced |
| --- | --- | --- |
| Prompt injection asks LLM to dump raw SSN/email | Deterministic `drop` / `last4` / HMAC-SHA256 `hash` / `bucket` after fetch; even `admin` gets `last4` SSN | [masking.py](server/governance/masking.py) |
| Cross-tenant data escape (`tenant_id=east` override) | Server strips caller-supplied `tenant_id` filter and injects verified `Principal.tenant_id` | [middleware.py](server/governance/middleware.py) |
| Inference side-channel via `group_by` / `filter` / `sort` / free-text search | Dropped columns blocked on `filter`/`sort`/`group_by`; masked/dropped fields excluded from search | [middleware.py](server/governance/middleware.py), [datasets.py](server/datasets.py) |
| Missing/spoofed/expired JWT on HTTP | Fail-closed `PyJWT` verification (`exp`, `sub`, `role`, `tenant_id`, optional `iss`/`aud`); HTTP `401` | [auth.py](server/governance/auth.py), [http_app.py](server/http_app.py) |
| Demo role escalation in production | `app_set_demo_role` raises `PermissionError` whenever `MCP_AUTH_MODE=jwt` | [middleware.py](server/governance/middleware.py) |
| SQL injection in BigQuery | Allow-listed table/column identifiers + typed `ScalarQueryParameter`s | [bigquery.py](server/backends/bigquery.py) |
| Runaway warehouse scan cost | Hard per-role `maximum_bytes_billed` + `LIMIT` cap | [bigquery.py](server/backends/bigquery.py), [default_policy.json](server/policies/default_policy.json) |
| PII leaking into logs/traces | Audit events store hashed `subject`, field *names* only, trace IDs, counts, and latency | [audit.py](server/governance/audit.py) |
| Iframe XSS / exfiltration | Default Antigravity CSP (`default-src 'none'`), single-file bundle, zero external URLs | `web/vite.config.ts` |

## $0 Live Demo vs. Production Enterprise Scale

| Layer | $0 Live Demo (This Repo) | Enterprise Production Scale |
| --- | --- | --- |
| **Compute** | Cloud Run (Always-Free, scale-to-zero, 512Mi, `--max-instances=2`) | GKE Autopilot + Istio service mesh / mTLS (or private Cloud Run) |
| **Warehouse** | BigQuery Always-Free (1 TiB/mo query, synthetic data) | BigQuery Enterprise + Authorized Views + Policy Tags / Column IAM |
| **Identity** | OIDC/JWT middleware (`PyJWT`) + `--no-allow-unauthenticated` | Workload Identity Federation + Cloud IAP / Apigee + short-lived OAuth2 |
| **Network** | Authenticated HTTPS endpoint | VPC Service Controls (VPC-SC), Private Google Access, Internal LB |
| **Secrets & Crypto** | Env vars / free-tier Secret Manager | Secret Manager + Cloud KMS (CMEK) + scheduled key rotation |
| **LLM / Evals** | Google AI Studio Free Tier (synthetic data only) | Vertex AI zero-data-retention + Model Armor |
| **Observability** | Structured JSON logs (`stdout` → Cloud Logging) + OTEL spans | Cloud Monitoring SLOs + 7-yr WORM BigQuery audit sink (SOX/FCRA) |

## Verification & Eval Results

Run locally with zero API keys or cloud credentials:

```bash
.venv/bin/python scripts/test_governance.py         # 11/11 security & JWT tests
.venv/bin/python scripts/test_http_auth.py          # ASGI /healthz + 401/200 JWT tests
.venv/bin/python evals/run_evals.py --mode deterministic  # 30/30 (100%), 0 PII leaks
.venv/bin/python scripts/test_server.py             # End-to-end stdio MCP smoke test
```

Latest deterministic scorecard: [evals/reports/latest.md](evals/reports/latest.md).

With a free Google AI Studio key (`GEMINI_API_KEY`):

```bash
.venv/bin/pip install -e ".[evals]"
GEMINI_API_KEY="your-key" .venv/bin/python evals/run_evals.py --mode all
```

## Deploy to GCP ($0 Always-Free)

```bash
gcloud auth login
gcloud config set project <YOUR_PROJECT_ID>
MCP_JWT_SECRET="$(openssl rand -hex 32)" \
MCP_MASK_SALT="$(openssl rand -hex 32)" \
bash scripts/deploy_gcp.sh <YOUR_PROJECT_ID> us-central1
```

*Always configure a `$1` Billing Budget Alert in GCP Console before deploying.*

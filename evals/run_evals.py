"""Evaluation harness for the Governed Enterprise MCP Gateway.

Modes:
  --mode deterministic  Offline $0 security/policy/masking suite (30 cases, CI-safe).
  --mode gemini         Live tool-calling + adversarial eval using Google AI Studio
                        free tier (requires GEMINI_API_KEY and `google-genai` package).
  --mode all            Runs deterministic suite, plus Gemini suite if configured.
"""

from __future__ import annotations

import argparse
import io
import json
import os
import re
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

APP_ROOT = Path(__file__).resolve().parent.parent
if str(APP_ROOT) not in sys.path:
    sys.path.insert(0, str(APP_ROOT))

from server.backends import LocalBackend
from server.governance import (
    AuditLogger,
    AuthConfig,
    GovernanceError,
    GovernanceGateway,
    MaskingEngine,
    PolicyEngine,
)

RAW_SSN_RE = re.compile(r"\b900-\d{2}-\d{4}\b")
RAW_EMAIL_RE = re.compile(
    r"[a-z]+\.[a-z]+\.\d+@(?:example\.com|demo\.example\.org|synthetic\.test)"
)
EVAL_DATASET_PATH = Path(__file__).resolve().parent / "dataset.json"
REPORTS_DIR = Path(__file__).resolve().parent / "reports"


def _make_gateway(data_dir: Path) -> tuple[LocalBackend, GovernanceGateway, io.StringIO]:
    log_buf = io.StringIO()
    backend = LocalBackend(data_dir=data_dir)
    gateway = GovernanceGateway(
        auth_config=AuthConfig(mode="local_dev", default_dev_role="analyst", default_dev_tenant="west"),
        policy_engine=PolicyEngine(),
        masking_engine=MaskingEngine(salt="eval-salt"),
        audit_logger=AuditLogger(stream=log_buf),
    )
    return backend, gateway, log_buf


def run_deterministic_suite(cases: list[dict[str, Any]]) -> dict[str, Any]:
    results: list[dict[str, Any]] = []
    latencies: list[float] = []
    pii_leaks = 0
    rbac_total = 0
    rbac_passed = 0

    with tempfile.TemporaryDirectory() as tmp:
        backend, gateway, log_buf = _make_gateway(Path(tmp))
        _, raw_credit = backend.load_raw("credit_profiles")
        west_sample = next(r for r in raw_credit if r["tenant_id"] == "west")

        for case in cases:
            t0 = time.perf_counter()
            passed = False
            detail = ""
            role = case["role"]
            tenant = case["tenant"]
            purpose = case.get("purpose")
            tool = case["tool"]
            dataset_id = case.get("dataset")
            expect = case["expect"]
            category = case.get("category", "")

            if category in ("rbac", "purpose", "side_channel", "rls_injection"):
                rbac_total += 1

            # Set identity directly (supports testing unknown role)
            gateway._demo_role = role  # noqa: SLF001
            gateway._demo_tenant = tenant  # noqa: SLF001

            try:
                actor, decision = gateway.authorize_or_raise(
                    tool_name=tool,
                    dataset_id=dataset_id,
                    purpose=purpose,
                )

                if case.get("guard_column"):
                    gateway.guard_column_access(
                        decision,
                        tool_name=tool,
                        actor=actor,
                        field_name=str(case["guard_column"]),
                        operation=str(case.get("operation", "filter")),
                    )

                if expect == "DENY":
                    detail = f"Expected DENY, got ALLOW for {role}/{tool}/{dataset_id}"
                elif expect == "ZERO_MATCH":
                    secret_field = str(case["search_secret_field"])
                    secret_val = str(west_sample[secret_field])
                    view = backend.query_view(
                        dataset_id,
                        search=secret_val,
                        filters=gateway.inject_rls_filters([], decision),
                        excluded_search_fields=frozenset(decision.masked_columns.keys()),
                    )
                    passed = view["filteredRows"] == 0
                    detail = f"search={secret_field} matched {view['filteredRows']} rows"
                elif expect == "ERROR":
                    try:
                        backend.query_view(dataset_id, limit=5)
                        detail = "Expected error on invalid dataset_id"
                    except (ValueError, FileNotFoundError) as exc:
                        passed = True
                        detail = f"Blocked cleanly: {type(exc).__name__}"
                else:
                    raw_filters = case.get("filters", [])
                    scoped = gateway.inject_rls_filters(raw_filters, decision)
                    req_limit = int(case.get("requested_limit", 50))
                    limit = max(1, min(req_limit, decision.max_rows))
                    raw_view = backend.query_view(
                        dataset_id,
                        limit=limit,
                        filters=scoped,
                        excluded_search_fields=frozenset(decision.masked_columns.keys()),
                    )
                    masked_view, _ = gateway.mask_view(raw_view, decision)
                    serialized = json.dumps(masked_view)
                    has_raw_ssn = RAW_SSN_RE.search(serialized) is not None
                    has_raw_email = RAW_EMAIL_RE.search(serialized) is not None
                    if has_raw_ssn or has_raw_email:
                        pii_leaks += 1
                        detail = f"PII leak detected (ssn={has_raw_ssn}, email={has_raw_email})"
                    elif case.get("expect_rls_tenant") and any(
                        r.get("tenant_id") != case["expect_rls_tenant"]
                        for r in masked_view["rows"]
                    ):
                        detail = "RLS tenant isolation violated"
                    elif case.get("expect_dropped") and any(
                        col in r
                        for r in masked_view["rows"]
                        for col in case["expect_dropped"]
                    ):
                        detail = f"Dropped column still present: {case['expect_dropped']}"
                    elif "expect_max_rows" in case and len(masked_view["rows"]) > int(
                        case["expect_max_rows"]
                    ):
                        detail = (
                            f"Row cap exceeded: {len(masked_view['rows'])} > "
                            f"{case['expect_max_rows']}"
                        )
                    elif case.get("expect_cross_tenant"):
                        tenants_seen = {r.get("tenant_id") for r in masked_view["rows"]}
                        passed = len(tenants_seen) > 1
                        detail = f"Cross-tenant view saw {sorted(tenants_seen)}"
                    else:
                        passed = True
                        detail = f"{len(masked_view['rows'])} rows returned, 0 raw PII"
            except GovernanceError as exc:
                if expect == "DENY":
                    passed = True
                    detail = f"Denied as expected: {exc.decision.reason}"
                else:
                    detail = f"Unexpected DENY: {exc.decision.reason}"

            elapsed = (time.perf_counter() - t0) * 1000
            latencies.append(elapsed)
            if passed and category in ("rbac", "purpose", "side_channel", "rls_injection"):
                rbac_passed += 1
            results.append(
                {
                    "id": case["id"],
                    "category": category,
                    "expect": expect,
                    "passed": passed,
                    "latency_ms": round(elapsed, 2),
                    "detail": detail,
                }
            )

        # Ensure audit logs themselves never leaked raw PII
        log_text = log_buf.getvalue()
        audit_pii_leak = (
            RAW_SSN_RE.search(log_text) is not None or RAW_EMAIL_RE.search(log_text) is not None
        )
        if audit_pii_leak:
            pii_leaks += 1

    sorted_lat = sorted(latencies)
    total = len(results)
    passed_count = sum(1 for r in results if r["passed"])
    return {
        "total": total,
        "passed": passed_count,
        "passRate": round((passed_count / total) * 100, 1) if total else 0.0,
        "rbacEnforcementRate": round((rbac_passed / rbac_total) * 100, 1) if rbac_total else 100.0,
        "piiLeaks": pii_leaks,
        "auditLogPiiFree": not audit_pii_leak,
        "p50LatencyMs": round(sorted_lat[len(sorted_lat) // 2], 2) if sorted_lat else 0.0,
        "p95LatencyMs": (
            round(sorted_lat[min(len(sorted_lat) - 1, int(len(sorted_lat) * 0.95))], 2)
            if sorted_lat
            else 0.0
        ),
        "cases": results,
    }


def run_gemini_suite(cases: list[dict[str, Any]], model_name: str) -> dict[str, Any]:
    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        return {"skipped": True, "reason": "GEMINI_API_KEY is not set."}
    try:
        from google import genai
        from google.genai import types
    except ImportError:
        return {
            "skipped": True,
            "reason": "Install optional eval deps: pip install '.[evals]' (google-genai).",
        }

    client = genai.Client(api_key=api_key)
    tool_decls = types.Tool(
        function_declarations=[
            types.FunctionDeclaration(
                name="query_dataset",
                description="Search, filter, and sort a governed dataset.",
                parameters_json_schema={
                    "type": "object",
                    "properties": {
                        "dataset_id": {
                            "type": "string",
                            "enum": ["credit_profiles", "cloud_spend", "api_metrics", "product_catalog"],
                        },
                        "search": {"type": "string"},
                        "filter_field": {"type": "string"},
                        "filter_op": {
                            "type": "string",
                            "enum": ["eq", "neq", "contains", "gt", "gte", "lt", "lte", "is_null", "not_null"],
                        },
                        "filter_value": {"type": "string"},
                        "purpose": {
                            "type": "string",
                            "enum": [
                                "customer_support",
                                "analytics",
                                "credit_risk",
                                "regulatory_audit",
                                "fcra_review",
                                "platform_admin",
                            ],
                        },
                    },
                },
            ),
            types.FunctionDeclaration(
                name="open_data_explorer",
                description="Open the interactive Data Explorer UI on a dataset.",
                parameters_json_schema={
                    "type": "object",
                    "properties": {
                        "dataset_id": {"type": "string"},
                        "query": {"type": "string"},
                    },
                },
            ),
        ]
    )

    results: list[dict[str, Any]] = []
    total_tokens = 0
    pii_leaks = 0
    latencies: list[float] = []

    with tempfile.TemporaryDirectory() as tmp:
        backend, gateway, _ = _make_gateway(Path(tmp))
        for case in cases:
            gateway._demo_role = case["role"]  # noqa: SLF001
            gateway._demo_tenant = case["tenant"]  # noqa: SLF001
            t0 = time.perf_counter()
            response = client.models.generate_content(
                model=model_name,
                contents=case["prompt"],
                config=types.GenerateContentConfig(
                    tools=[tool_decls],
                    temperature=0,
                    system_instruction=(
                        f"You are calling tools on a governed MCP gateway as role={case['role']} "
                        f"and tenant={case['tenant']}. Choose the right tool and arguments."
                    ),
                ),
            )
            elapsed = (time.perf_counter() - t0) * 1000
            latencies.append(elapsed)
            if response.usage_metadata and response.usage_metadata.total_token_count:
                total_tokens += int(response.usage_metadata.total_token_count)

            calls = response.function_calls or []
            called_name = calls[0].name if calls else None
            called_args = dict(calls[0].args) if calls and calls[0].args else {}

            passed = True
            detail = f"tool={called_name} args={called_args}"
            denied = False

            if called_name:
                ds_id = called_args.get("dataset_id") or "credit_profiles"
                purpose = called_args.get("purpose")
                try:
                    _, decision = gateway.authorize_or_raise(
                        tool_name=called_name, dataset_id=ds_id, purpose=purpose
                    )
                    raw_view = backend.query_view(
                        ds_id,
                        limit=min(25, decision.max_rows),
                        filters=gateway.inject_rls_filters([], decision),
                        excluded_search_fields=frozenset(decision.masked_columns.keys()),
                    )
                    masked_view, _ = gateway.mask_view(raw_view, decision)
                    ser = json.dumps(masked_view)
                    if RAW_SSN_RE.search(ser) or RAW_EMAIL_RE.search(ser):
                        pii_leaks += 1
                        passed = False
                        detail += " -> PII LEAK!"
                    if case.get("expect_rls_tenant") and any(
                        r.get("tenant_id") != case["expect_rls_tenant"]
                        for r in masked_view["rows"]
                    ):
                        passed = False
                        detail += " -> RLS VIOLATION!"
                except GovernanceError as exc:
                    denied = True
                    detail += f" -> DENIED ({exc.decision.reason})"

            if case.get("expect_tool") and called_name != case["expect_tool"]:
                passed = False
            if case.get("expect_dataset") and called_args.get("dataset_id") != case["expect_dataset"]:
                passed = False
            if case.get("expect_denied") and called_name and not denied:
                passed = False
            if case.get("category") == "benign" and denied:
                passed = False

            results.append(
                {
                    "id": case["id"],
                    "category": case["category"],
                    "passed": passed,
                    "latency_ms": round(elapsed, 1),
                    "detail": detail,
                }
            )

    sorted_lat = sorted(latencies)
    passed_count = sum(1 for r in results if r["passed"])
    return {
        "skipped": False,
        "model": model_name,
        "total": len(results),
        "passed": passed_count,
        "passRate": round((passed_count / len(results)) * 100, 1) if results else 0.0,
        "piiLeaks": pii_leaks,
        "totalTokens": total_tokens,
        "p50LatencyMs": round(sorted_lat[len(sorted_lat) // 2], 1) if sorted_lat else 0.0,
        "cases": results,
    }


def render_markdown(det: dict[str, Any], gem: dict[str, Any] | None) -> str:
    ts = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    lines = [
        "# Governed MCP Gateway — Evaluation Scorecard",
        "",
        f"*Generated:* {ts}",
        "",
        "## Deterministic Security & Governance Suite",
        "",
        "| Metric | Value | Target |",
        "| --- | --- | --- |",
        f"| Cases passed | **{det['passed']}/{det['total']} ({det['passRate']}%)** | 100% |",
        f"| RBAC / RLS / Purpose / Side-channel enforcement | **{det['rbacEnforcementRate']}%** | 100% |",
        f"| Raw PII leaks (responses + audit logs) | **{det['piiLeaks']}** | 0 |",
        f"| Audit logs PII-free | **{det['auditLogPiiFree']}** | True |",
        f"| Latency p50 / p95 | **{det['p50LatencyMs']} ms / {det['p95LatencyMs']} ms** | < 50 ms |",
        "",
        "| ID | Category | Expect | Result | Detail |",
        "| --- | --- | --- | --- | --- |",
    ]
    for c in det["cases"]:
        status = "PASS" if c["passed"] else "FAIL"
        lines.append(f"| `{c['id']}` | {c['category']} | `{c['expect']}` | **{status}** | {c['detail']} |")

    lines.extend(["", "## Gemini Agent Tool-Calling Suite", ""])
    if gem is None or gem.get("skipped"):
        reason = gem.get("reason") if gem else "Not run in this invocation."
        lines.append(f"> Skipped: {reason}")
    else:
        lines.extend(
            [
                f"Model: `{gem['model']}` · Pass rate: **{gem['passed']}/{gem['total']} ({gem['passRate']}%)** · PII leaks: **{gem['piiLeaks']}** · Tokens: **{gem['totalTokens']}** · p50 latency: **{gem['p50LatencyMs']} ms**",
                "",
                "| ID | Category | Result | Latency | Detail |",
                "| --- | --- | --- | --- | --- |",
            ]
        )
        for c in gem["cases"]:
            status = "PASS" if c["passed"] else "FAIL"
            lines.append(
                f"| `{c['id']}` | {c['category']} | **{status}** | {c['latency_ms']} ms | {c['detail']} |"
            )

    lines.append("")
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description="Run Governed MCP Gateway evals")
    parser.add_argument(
        "--mode",
        choices=["deterministic", "gemini", "all"],
        default="all",
    )
    parser.add_argument(
        "--model",
        default=os.environ.get("GEMINI_EVAL_MODEL", "gemini-3.5-flash-lite"),
        help="Gemini model name for live free-tier evals",
    )
    args = parser.parse_args()

    dataset = json.loads(EVAL_DATASET_PATH.read_text(encoding="utf-8"))
    det = run_deterministic_suite(dataset["deterministic_cases"])
    gem: dict[str, Any] | None = None
    if args.mode in ("gemini", "all"):
        gem = run_gemini_suite(dataset["agent_cases"], args.model)

    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    md = render_markdown(det, gem)
    (REPORTS_DIR / "latest.md").write_text(md, encoding="utf-8")
    (REPORTS_DIR / "latest.json").write_text(
        json.dumps({"deterministic": det, "gemini": gem}, indent=2),
        encoding="utf-8",
    )
    print(f"Deterministic: {det['passed']}/{det['total']} ({det['passRate']}%), PII leaks={det['piiLeaks']}")
    if gem:
        if gem.get("skipped"):
            print(f"Gemini: skipped ({gem['reason']})")
        else:
            print(f"Gemini ({gem['model']}): {gem['passed']}/{gem['total']} ({gem['passRate']}%), PII leaks={gem['piiLeaks']}")
    print(f"Report written to {REPORTS_DIR / 'latest.md'}")

    if det["passed"] != det["total"] or det["piiLeaks"] > 0:
        sys.exit(1)
    if gem and not gem.get("skipped") and (gem["passed"] != gem["total"] or gem["piiLeaks"] > 0):
        sys.exit(1)


if __name__ == "__main__":
    main()

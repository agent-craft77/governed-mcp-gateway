"""Deterministic security & governance test suite (zero API keys, zero network).

Tests:
- Fail-closed JWT verification (missing, bad sig, expired, missing claims, valid)
- Demo role switch hard-blocked in JWT mode
- RBAC enforcement (tools + datasets)
- FCRA-style permissible purpose enforcement
- Row-level security (including caller override stripping)
- Zero raw SSN / email leakage across ALL roles (including admin)
- Side-channel protection: search/filter/sort/group_by on dropped columns
- PII-free structured audit logs
"""

from __future__ import annotations

import io
import json
import re
import tempfile
import time
import unittest
from pathlib import Path
import sys

import jwt

APP_ROOT = Path(__file__).resolve().parent.parent
if str(APP_ROOT) not in sys.path:
    sys.path.insert(0, str(APP_ROOT))

from server.backends import LocalBackend
from server.governance import (
    AuditLogger,
    AuthConfig,
    AuthError,
    GovernanceError,
    GovernanceGateway,
    MaskingEngine,
    PolicyEngine,
    authenticate_bearer_token,
)

RAW_SSN_RE = re.compile(r"\b900-\d{2}-\d{4}\b")
RAW_EMAIL_RE = re.compile(r"[a-z]+\.[a-z]+\.\d+@(?:example\.com|demo\.example\.org|synthetic\.test)")
JWT_SECRET = "test-secret-key-with-at-least-32-bytes!!"


class TestAuthAndJWT(unittest.TestCase):
    def setUp(self) -> None:
        self.cfg = AuthConfig(
            mode="jwt",
            jwt_secret=JWT_SECRET,
            jwt_issuer="https://issuer.test",
            jwt_audience="governed-mcp",
        )

    def _make_token(self, **overrides: object) -> str:
        payload: dict[str, object] = {
            "sub": "alice@example.com",
            "role": "analyst",
            "tenant_id": "west",
            "iss": "https://issuer.test",
            "aud": "governed-mcp",
            "exp": int(time.time()) + 300,
        }
        payload.update(overrides)
        return jwt.encode(payload, JWT_SECRET, algorithm="HS256")

    def test_valid_jwt(self) -> None:
        tok = self._make_token()
        p = authenticate_bearer_token(f"Bearer {tok}", self.cfg)
        self.assertEqual(p.subject, "alice@example.com")
        self.assertEqual(p.role, "analyst")
        self.assertEqual(p.tenant_id, "west")
        self.assertEqual(p.auth_mode, "jwt")

    def test_missing_or_malformed_header(self) -> None:
        with self.assertRaises(AuthError):
            authenticate_bearer_token(None, self.cfg)
        with self.assertRaises(AuthError):
            authenticate_bearer_token("Basic abc", self.cfg)

    def test_expired_jwt_rejected(self) -> None:
        tok = self._make_token(exp=int(time.time()) - 10)
        with self.assertRaises(AuthError):
            authenticate_bearer_token(f"Bearer {tok}", self.cfg)

    def test_wrong_signature_rejected(self) -> None:
        tok = jwt.encode(
            {"sub": "x", "role": "admin", "tenant_id": "*", "exp": int(time.time()) + 300},
            "wrong-secret-key-with-32-bytes-here!!",
            algorithm="HS256",
        )
        with self.assertRaises(AuthError):
            authenticate_bearer_token(f"Bearer {tok}", self.cfg)

    def test_missing_role_claim_rejected(self) -> None:
        tok = self._make_token()
        claims = jwt.decode(tok, JWT_SECRET, algorithms=["HS256"], audience="governed-mcp")
        del claims["role"]
        bad = jwt.encode(claims, JWT_SECRET, algorithm="HS256")
        with self.assertRaises(AuthError):
            authenticate_bearer_token(f"Bearer {bad}", self.cfg)

    def test_demo_role_switch_blocked_in_jwt_mode(self) -> None:
        gw = GovernanceGateway(auth_config=self.cfg, audit_logger=AuditLogger(stream=io.StringIO()))
        with self.assertRaises(PermissionError):
            gw.set_demo_identity("admin")


class TestPolicyRlsMaskingAndAudit(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.log_buf = io.StringIO()
        self.backend = LocalBackend(data_dir=Path(self.tmp.name))
        self.cfg = AuthConfig(mode="local_dev", default_dev_role="analyst", default_dev_tenant="west")
        self.gateway = GovernanceGateway(
            auth_config=self.cfg,
            policy_engine=PolicyEngine(),
            masking_engine=MaskingEngine(salt="test-salt"),
            audit_logger=AuditLogger(stream=self.log_buf),
        )

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_support_agent_cannot_access_cloud_spend_or_import(self) -> None:
        self.gateway.set_demo_identity("support_agent", "west")
        with self.assertRaises(GovernanceError):
            self.gateway.authorize_or_raise(tool_name="query_dataset", dataset_id="cloud_spend")
        with self.assertRaises(GovernanceError):
            self.gateway.authorize_or_raise(tool_name="app_import_json")

    def test_purpose_of_use_enforced(self) -> None:
        self.gateway.set_demo_identity("analyst", "west")
        with self.assertRaises(GovernanceError):
            self.gateway.authorize_or_raise(
                tool_name="query_dataset",
                dataset_id="credit_profiles",
                purpose="regulatory_audit",
            )

    def test_rls_cannot_be_overridden_by_caller_filter(self) -> None:
        self.gateway.set_demo_identity("analyst", "west")
        actor, decision = self.gateway.authorize_or_raise(
            tool_name="query_dataset", dataset_id="credit_profiles"
        )
        # Attacker passes tenant_id=east trying to escape RLS
        scoped = self.gateway.inject_rls_filters(
            [{"field": "tenant_id", "op": "eq", "value": "east"}], decision
        )
        view = self.backend.query_view(
            "credit_profiles",
            limit=200,
            filters=scoped,
            excluded_search_fields=frozenset(decision.masked_columns.keys()),
        )
        self.assertGreater(len(view["rows"]), 0)
        self.assertTrue(all(r["tenant_id"] == actor.tenant_id for r in view["rows"]))

    def test_zero_raw_pii_leakage_across_all_roles(self) -> None:
        for role in ("support_agent", "analyst", "compliance_auditor", "admin"):
            self.gateway.set_demo_identity(role, "west")
            actor, decision = self.gateway.authorize_or_raise(
                tool_name="query_dataset", dataset_id="credit_profiles"
            )
            scoped = self.gateway.inject_rls_filters([], decision)
            raw = self.backend.query_view(
                "credit_profiles",
                limit=200,
                filters=scoped,
                excluded_search_fields=frozenset(decision.masked_columns.keys()),
            )
            masked, redacted = self.gateway.mask_view(raw, decision)
            serialized = json.dumps(masked)
            self.assertIsNone(RAW_SSN_RE.search(serialized), f"Raw SSN leaked for role={role}")
            self.assertIsNone(RAW_EMAIL_RE.search(serialized), f"Raw email leaked for role={role}")
            self.assertIn("ssn", redacted, f"SSN not marked redacted for role={role}")
            if role == "support_agent":
                for row in masked["rows"]:
                    self.assertNotIn("ssn", row)
                    self.assertNotIn("full_name", row)
                    self.assertNotIn("dob", row)
            # Audit emitter stays PII-free
            ev = self.gateway.audit.emit(
                tool_name="query_dataset",
                dataset_id="credit_profiles",
                subject=actor.subject,
                role=actor.role,
                tenant_id=actor.tenant_id,
                purpose=decision.purpose,
                auth_mode=actor.auth_mode,
                decision="ALLOW",
                reason=decision.reason,
                redacted_fields=redacted,
                rows_returned=len(masked["rows"]),
            )
            self.assertNotIn("alice", ev.subject_hash)

        logs = self.log_buf.getvalue()
        self.assertIsNone(RAW_SSN_RE.search(logs), "Raw SSN leaked to audit logs")
        self.assertIsNone(RAW_EMAIL_RE.search(logs), "Raw email leaked to audit logs")

    def test_side_channel_search_and_column_guard(self) -> None:
        self.gateway.set_demo_identity("support_agent", "west")
        _, raw_records = self.backend.load_raw("credit_profiles")
        west_row = next(r for r in raw_records if r["tenant_id"] == "west")
        secret_ssn = str(west_row["ssn"])

        actor, decision = self.gateway.authorize_or_raise(
            tool_name="app_get_dataset", dataset_id="credit_profiles"
        )
        # Searching by a masked SSN must return 0 matches (prevents oracle probing)
        view = self.backend.query_view(
            "credit_profiles",
            search=secret_ssn,
            filters=self.gateway.inject_rls_filters([], decision),
            excluded_search_fields=frozenset(decision.masked_columns.keys()),
        )
        self.assertEqual(view["filteredRows"], 0)

        # Filtering/grouping on a dropped column must raise GovernanceError
        with self.assertRaises(GovernanceError):
            self.gateway.guard_column_access(
                decision,
                tool_name="app_aggregate",
                actor=actor,
                field_name="ssn",
                operation="group_by",
            )


if __name__ == "__main__":
    unittest.main(verbosity=2)

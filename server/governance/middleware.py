"""Single enforcement gateway: Auth -> Policy -> Guardrails -> Masking -> Audit."""

from __future__ import annotations

import time
from typing import Any

from .audit import AuditEvent, AuditLogger
from .auth import AuthConfig, Principal, get_local_dev_principal, get_request_principal
from .masking import MaskingEngine
from .policy import PolicyDecision, PolicyEngine


class GovernanceError(PermissionError):
    """Raised when policy denies a tool or dataset request."""

    def __init__(self, decision: PolicyDecision, audit_event: AuditEvent | None = None) -> None:
        super().__init__(decision.reason)
        self.decision = decision
        self.audit_event = audit_event


class GovernanceGateway:
    """Centralizes RBAC, purpose-of-use, RLS, PII masking, and audit logging."""

    def __init__(
        self,
        auth_config: AuthConfig | None = None,
        policy_engine: PolicyEngine | None = None,
        masking_engine: MaskingEngine | None = None,
        audit_logger: AuditLogger | None = None,
        transport: str = "stdio",
    ) -> None:
        self.auth_config = auth_config or AuthConfig.from_env()
        self.policy = policy_engine or PolicyEngine()
        self.masking = masking_engine or MaskingEngine()
        self.audit = audit_logger or AuditLogger(transport=transport)
        self._demo_role: str = self.auth_config.default_dev_role
        self._demo_tenant: str = self.auth_config.default_dev_tenant

    @property
    def can_switch_demo_role(self) -> bool:
        # Strictly disabled in JWT mode so production clients can never escalate roles!
        return self.auth_config.mode == "local_dev"

    def current_principal(self, override: Principal | None = None) -> Principal:
        if override is not None:
            return override
        ctx_principal = get_request_principal()
        if ctx_principal is not None:
            return ctx_principal
        if self.auth_config.mode == "jwt":
            raise PermissionError("JWT mode requires an authenticated Principal per request.")
        return get_local_dev_principal(
            self.auth_config,
            override_role=self._demo_role,
            override_tenant=self._demo_tenant,
        )

    def set_demo_identity(self, role: str, tenant_id: str | None = None) -> Principal:
        if not self.can_switch_demo_role:
            raise PermissionError("Demo role switching is disabled when MCP_AUTH_MODE=jwt.")
        if role not in self.policy.roles:
            raise ValueError(
                f"Unknown role '{role}'. Available: {', '.join(self.policy.roles.keys())}"
            )
        self._demo_role = role
        if tenant_id:
            self._demo_tenant = tenant_id.strip()
        return self.current_principal()

    def authorize_or_raise(
        self,
        *,
        tool_name: str,
        dataset_id: str | None = None,
        purpose: str | None = None,
        principal: Principal | None = None,
    ) -> tuple[Principal, PolicyDecision]:
        started = time.perf_counter()
        actor = self.current_principal(principal)
        decision = self.policy.authorize(
            principal=actor,
            tool_name=tool_name,
            dataset_id=dataset_id,
            purpose=purpose,
        )
        if not decision.allowed:
            event = self.audit.emit(
                tool_name=tool_name,
                dataset_id=dataset_id,
                subject=actor.subject,
                role=actor.role,
                tenant_id=actor.tenant_id,
                purpose=decision.purpose,
                auth_mode=actor.auth_mode,
                decision="DENY",
                reason=decision.reason,
                redacted_fields=[],
                rows_returned=0,
                bytes_billed=0,
                latency_ms=(time.perf_counter() - started) * 1000,
                error_type="PolicyDenied",
            )
            raise GovernanceError(decision, event)
        return actor, decision

    def guard_column_access(
        self,
        decision: PolicyDecision,
        *,
        tool_name: str,
        actor: Principal,
        field_name: str,
        operation: str,
    ) -> None:
        """Prevent side-channel inference by blocking filter/sort/group_by on dropped or hashed PII."""
        if not field_name:
            return
        rule = decision.column_rules.get(field_name, "full")
        if rule == "drop":
            reason = (
                f"Cannot {operation} on restricted column '{field_name}' "
                f"for role '{actor.role}'."
            )
            event = self.audit.emit(
                tool_name=tool_name,
                dataset_id=decision.dataset_id,
                subject=actor.subject,
                role=actor.role,
                tenant_id=actor.tenant_id,
                purpose=decision.purpose,
                auth_mode=actor.auth_mode,
                decision="DENY",
                reason=reason,
                redacted_fields=[field_name],
                latency_ms=0.0,
                error_type="RestrictedColumnAccess",
            )
            denied = PolicyDecision(
                allowed=False,
                reason=reason,
                role=decision.role,
                purpose=decision.purpose,
                dataset_id=decision.dataset_id,
            )
            raise GovernanceError(denied, event)

    def inject_rls_filters(
        self,
        filters: list[dict[str, Any]],
        decision: PolicyDecision,
    ) -> list[dict[str, Any]]:
        """Append server-enforced row-level security filter (cannot be removed by caller)."""
        combined = [f for f in filters if isinstance(f, dict)]
        if decision.rls_field and decision.rls_value:
            # Strip any client-supplied attempt to override the RLS field!
            combined = [f for f in combined if str(f.get("field")) != decision.rls_field]
            combined.append({"field": decision.rls_field, "op": "eq", "value": decision.rls_value})
        return combined

    def mask_view(
        self,
        view: dict[str, Any],
        decision: PolicyDecision,
    ) -> tuple[dict[str, Any], list[str]]:
        masked_rows, redacted = self.masking.mask_rows(view["rows"], decision.column_rules)
        masked_cols = self.masking.filter_and_annotate_columns(
            view["columns"], decision.column_rules
        )
        out = dict(view)
        out["rows"] = masked_rows
        out["columns"] = masked_cols
        out["governance"] = {
            **decision.to_public_dict(),
            "redactedFields": redacted,
        }
        return out, redacted

    def status_payload(self) -> dict[str, Any]:
        actor = self.current_principal()
        return {
            "authMode": self.auth_config.mode,
            "canSwitchDemoRole": self.can_switch_demo_role,
            "policyVersion": self.policy.version,
            "principal": actor.to_public_dict(),
            "roles": self.policy.available_roles(),
            "recentAuditEvents": self.audit.recent_events(25),
        }

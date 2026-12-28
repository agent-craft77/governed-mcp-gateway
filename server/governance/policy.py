"""RBAC + FCRA-style purpose-of-use policy engine."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .auth import Principal

DEFAULT_POLICY_PATH = Path(__file__).resolve().parent.parent / "policies" / "default_policy.json"


@dataclass(frozen=True)
class PolicyDecision:
    allowed: bool
    reason: str
    role: str
    purpose: str
    dataset_id: str | None = None
    rls_field: str | None = None
    rls_value: str | None = None
    column_rules: dict[str, str] = field(default_factory=dict)
    max_rows: int = 100
    max_bytes_billed: int = 104_857_600

    @property
    def dropped_columns(self) -> frozenset[str]:
        return frozenset(col for col, rule in self.column_rules.items() if rule == "drop")

    @property
    def masked_columns(self) -> dict[str, str]:
        return {col: rule for col, rule in self.column_rules.items() if rule != "full"}

    def to_public_dict(self) -> dict[str, Any]:
        return {
            "allowed": self.allowed,
            "reason": self.reason,
            "role": self.role,
            "purpose": self.purpose,
            "rls": (
                {"field": self.rls_field, "value": self.rls_value}
                if self.rls_field and self.rls_value
                else None
            ),
            "columnRules": self.masked_columns,
            "droppedColumns": sorted(self.dropped_columns),
            "maxRows": self.max_rows,
            "maxBytesBilled": self.max_bytes_billed,
        }


class PolicyEngine:
    """Evaluates least-privilege RBAC, permissible purpose, RLS, and masking rules."""

    def __init__(self, policy_path: Path | None = None) -> None:
        self.policy_path = Path(policy_path or DEFAULT_POLICY_PATH)
        self._policy = json.loads(self.policy_path.read_text(encoding="utf-8"))
        self.version = str(self._policy.get("version", "1.0"))
        self.roles: dict[str, dict[str, Any]] = self._policy.get("roles", {})
        self.datasets: dict[str, dict[str, Any]] = self._policy.get("datasets", {})
        self.default_purpose_by_role: dict[str, str] = self._policy.get(
            "default_purpose_by_role", {}
        )

    def available_roles(self) -> list[dict[str, Any]]:
        return [
            {
                "id": role_id,
                "description": cfg.get("description", ""),
                "defaultPurpose": self.default_purpose_by_role.get(role_id, ""),
                "allowedPurposes": cfg.get("allowed_purposes", []),
                "allowedDatasets": cfg.get("allowed_datasets", []),
                "tenantScope": cfg.get("tenant_scope", "own"),
                "maxRows": cfg.get("max_rows", 100),
            }
            for role_id, cfg in self.roles.items()
        ]

    def default_purpose(self, role: str) -> str:
        return self.default_purpose_by_role.get(role, "")

    def authorize(
        self,
        principal: Principal,
        tool_name: str,
        dataset_id: str | None = None,
        purpose: str | None = None,
    ) -> PolicyDecision:
        role_cfg = self.roles.get(principal.role)
        if not role_cfg:
            return PolicyDecision(
                allowed=False,
                reason=f"Unknown role '{principal.role}'.",
                role=principal.role,
                purpose=purpose or "",
                dataset_id=dataset_id,
            )

        effective_purpose = (
            (purpose or "").strip()
            or principal.purpose_claim
            or self.default_purpose(principal.role)
        )

        # 1. Tool RBAC check
        allowed_tools: list[str] = role_cfg.get("allowed_tools", [])
        if "*" not in allowed_tools and tool_name not in allowed_tools:
            return PolicyDecision(
                allowed=False,
                reason=f"Role '{principal.role}' is not permitted to invoke tool '{tool_name}'.",
                role=principal.role,
                purpose=effective_purpose,
                dataset_id=dataset_id,
            )

        # 2. Permissible purpose check (FCRA-style)
        allowed_purposes: list[str] = role_cfg.get("allowed_purposes", [])
        if allowed_purposes and effective_purpose not in allowed_purposes:
            return PolicyDecision(
                allowed=False,
                reason=(
                    f"Purpose '{effective_purpose or '(missing)'}' is not permitted for "
                    f"role '{principal.role}'. Allowed: {', '.join(allowed_purposes)}."
                ),
                role=principal.role,
                purpose=effective_purpose,
                dataset_id=dataset_id,
            )

        # 3. Dataset allow-list check
        if dataset_id:
            allowed_datasets: list[str] = role_cfg.get("allowed_datasets", [])
            if "*" not in allowed_datasets and dataset_id not in allowed_datasets:
                return PolicyDecision(
                    allowed=False,
                    reason=(
                        f"Role '{principal.role}' cannot access dataset '{dataset_id}'. "
                        f"Allowed: {', '.join(allowed_datasets)}."
                    ),
                    role=principal.role,
                    purpose=effective_purpose,
                    dataset_id=dataset_id,
                )

        # 4. Row-Level Security (RLS)
        ds_cfg = self.datasets.get(dataset_id or "", {})
        rls_field = ds_cfg.get("rls_field")
        tenant_scope = role_cfg.get("tenant_scope", "own")
        rls_value: str | None = None
        if rls_field and tenant_scope != "all" and principal.tenant_id != "*":
            rls_value = principal.tenant_id

        # 5. Column-level masking rules
        col_rules_map: dict[str, dict[str, str]] = role_cfg.get("column_rules", {})
        column_rules = dict(col_rules_map.get(dataset_id or "", {}))

        return PolicyDecision(
            allowed=True,
            reason="Allowed by policy",
            role=principal.role,
            purpose=effective_purpose,
            dataset_id=dataset_id,
            rls_field=rls_field if rls_value else None,
            rls_value=rls_value,
            column_rules=column_rules,
            max_rows=int(role_cfg.get("max_rows", 100)),
            max_bytes_billed=int(role_cfg.get("max_bytes_billed", 104_857_600)),
        )

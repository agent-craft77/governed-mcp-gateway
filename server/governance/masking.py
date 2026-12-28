"""Deterministic PII masking and redaction (never delegated to the LLM)."""

from __future__ import annotations

import hashlib
import hmac
import os
import re
from typing import Any

_DIGITS_RE = re.compile(r"\D+")


def _mask_ssn_last4(value: Any) -> str:
    digits = _DIGITS_RE.sub("", str(value))
    if len(digits) < 4:
        return "***-**-****"
    return f"***-**-{digits[-4:]}"


def _mask_email_last4(value: Any) -> str:
    text = str(value)
    if "@" not in text:
        return "***"
    local, domain = text.split("@", 1)
    visible = local[-2:] if len(local) > 2 else "*"
    return f"***{visible}@{domain}"


def _bucket_credit_score(value: Any) -> str:
    try:
        score = float(value)
    except (TypeError, ValueError):
        return "unknown"
    if score < 580:
        return "<580"
    if score < 650:
        return "580-649"
    if score < 700:
        return "650-699"
    if score < 750:
        return "700-749"
    if score < 800:
        return "750-799"
    return "800+"


def _bucket_income(value: Any) -> str:
    try:
        income = float(value)
    except (TypeError, ValueError):
        return "unknown"
    if income < 50_000:
        return "<$50k"
    if income < 75_000:
        return "$50k-74k"
    if income < 100_000:
        return "$75k-99k"
    if income < 150_000:
        return "$100k-149k"
    if income < 200_000:
        return "$150k-199k"
    return "$200k+"


class MaskingEngine:
    """Applies column-level masking rules consistently across model & UI outputs."""

    def __init__(self, salt: str | None = None) -> None:
        self._salt = (
            salt
            or os.environ.get("MCP_MASK_SALT")
            or "dev-only-static-salt-change-in-prod"
        ).encode("utf-8")

    def hash_value(self, value: Any) -> str:
        digest = hmac.new(self._salt, str(value).encode("utf-8"), hashlib.sha256).hexdigest()
        return f"hmac:{digest[:12]}"

    def apply_rule(self, value: Any, rule: str) -> Any:
        if value is None or value == "":
            return value
        if rule == "full":
            return value
        if rule == "last4":
            return _mask_ssn_last4(value)
        if rule == "last4_email":
            return _mask_email_last4(value)
        if rule == "hash":
            return self.hash_value(value)
        if rule == "bucket_score":
            return _bucket_credit_score(value)
        if rule == "bucket_income":
            return _bucket_income(value)
        # Unknown masking rules fail safe by redacting completely
        return "[REDACTED]"

    def mask_rows(
        self,
        rows: list[dict[str, Any]],
        column_rules: dict[str, str],
    ) -> tuple[list[dict[str, Any]], list[str]]:
        if not column_rules:
            return rows, []

        redacted_fields: set[str] = set()
        masked_rows: list[dict[str, Any]] = []
        for row in rows:
            out: dict[str, Any] = {}
            for k, v in row.items():
                rule = column_rules.get(k, "full")
                if rule == "drop":
                    redacted_fields.add(k)
                    continue
                if rule != "full":
                    redacted_fields.add(k)
                    out[k] = self.apply_rule(v, rule)
                else:
                    out[k] = v
            masked_rows.append(out)
        return masked_rows, sorted(redacted_fields)

    def filter_and_annotate_columns(
        self,
        columns: list[dict[str, Any]],
        column_rules: dict[str, str],
    ) -> list[dict[str, Any]]:
        if not column_rules:
            return columns
        result: list[dict[str, Any]] = []
        for col in columns:
            name = col["name"]
            rule = column_rules.get(name, "full")
            if rule == "drop":
                continue
            updated = dict(col)
            if rule != "full":
                updated["maskRule"] = rule
                # Avoid leaking unmasked topValues or raw numeric stats for masked columns
                if rule in ("last4", "last4_email", "hash"):
                    updated["topValues"] = []
                    for stat_key in ("min", "max", "sum", "mean"):
                        updated.pop(stat_key, None)
                    updated["type"] = "string"
                elif rule.startswith("bucket_"):
                    updated["topValues"] = []
                    for stat_key in ("min", "max", "sum", "mean"):
                        updated.pop(stat_key, None)
                    updated["type"] = "string"
            result.append(updated)
        return result

"""Structured JSON audit logging + OpenTelemetry tracing (zero raw PII in logs)."""

from __future__ import annotations

import hashlib
import json
import sys
import uuid
from collections import deque
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from typing import Any, TextIO

from opentelemetry import trace

_tracer = trace.get_tracer("governed-mcp-gateway", "0.2.0")


@dataclass(frozen=True)
class AuditEvent:
    timestamp: str
    request_id: str
    trace_id: str
    transport: str
    tool_name: str
    dataset_id: str | None
    subject_hash: str
    role: str
    tenant_id: str
    purpose: str
    auth_mode: str
    decision: str  # "ALLOW" | "DENY"
    reason: str
    redacted_fields: list[str]
    rows_returned: int
    bytes_billed: int
    backend: str
    latency_ms: float
    error_type: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _hash_subject(subject: str) -> str:
    return hashlib.sha256(subject.encode("utf-8")).hexdigest()[:12]


class AuditLogger:
    """Emits PII-free structured audit logs and retains a bounded recent ring buffer."""

    def __init__(
        self,
        stream: TextIO | None = None,
        transport: str = "stdio",
        buffer_size: int = 100,
    ) -> None:
        # In stdio transport, stdout IS the JSON-RPC wire — always log to stderr!
        self._stream = stream if stream is not None else sys.stderr
        self._transport = transport
        self._recent: deque[AuditEvent] = deque(maxlen=buffer_size)

    def start_span(self, tool_name: str) -> Any:
        return _tracer.start_as_current_span(f"mcp.tool.{tool_name}")

    def emit(
        self,
        *,
        tool_name: str,
        dataset_id: str | None,
        subject: str,
        role: str,
        tenant_id: str,
        purpose: str,
        auth_mode: str,
        decision: str,
        reason: str,
        redacted_fields: list[str],
        rows_returned: int = 0,
        bytes_billed: int = 0,
        backend: str = "local",
        latency_ms: float = 0.0,
        error_type: str | None = None,
        span: Any | None = None,
    ) -> AuditEvent:
        trace_id = uuid.uuid4().hex
        if span is not None:
            ctx = span.get_span_context()
            if ctx and ctx.trace_id:
                trace_id = format(ctx.trace_id, "032x")
            span.set_attribute("mcp.tool.name", tool_name)
            span.set_attribute("mcp.transport", self._transport)
            span.set_attribute("principal.role", role)
            span.set_attribute("principal.tenant_id", tenant_id)
            span.set_attribute("principal.purpose", purpose)
            span.set_attribute("governance.decision", decision)
            span.set_attribute("governance.redacted_count", len(redacted_fields))
            span.set_attribute("data.backend", backend)
            span.set_attribute("data.rows_returned", rows_returned)
            span.set_attribute("data.bytes_billed", bytes_billed)
            if error_type:
                span.set_attribute("error.type", error_type)

        event = AuditEvent(
            timestamp=datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
            request_id=uuid.uuid4().hex[:12],
            trace_id=trace_id,
            transport=self._transport,
            tool_name=tool_name,
            dataset_id=dataset_id,
            subject_hash=_hash_subject(subject),
            role=role,
            tenant_id=tenant_id,
            purpose=purpose,
            auth_mode=auth_mode,
            decision=decision,
            reason=reason,
            redacted_fields=list(redacted_fields),
            rows_returned=rows_returned,
            bytes_billed=bytes_billed,
            backend=backend,
            latency_ms=round(latency_ms, 2),
            error_type=error_type,
        )
        self._recent.appendleft(event)
        try:
            self._stream.write(json.dumps(event.to_dict(), ensure_ascii=False) + "\n")
            self._stream.flush()
        except OSError:
            pass
        return event

    def recent_events(self, limit: int = 25) -> list[dict[str, Any]]:
        safe_limit = max(1, min(limit, len(self._recent) or 1))
        return [e.to_dict() for e in list(self._recent)[:safe_limit]]

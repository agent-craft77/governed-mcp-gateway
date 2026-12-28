"""Governance stack: authentication, RBAC/purpose policy, PII masking, and OTEL audit logging."""

from .audit import AuditEvent, AuditLogger
from .auth import AuthConfig, AuthError, Principal, authenticate_bearer_token, get_local_dev_principal
from .masking import MaskingEngine
from .middleware import GovernanceError, GovernanceGateway
from .policy import PolicyDecision, PolicyEngine

__all__ = [
    "AuditEvent",
    "AuditLogger",
    "AuthConfig",
    "AuthError",
    "GovernanceError",
    "GovernanceGateway",
    "MaskingEngine",
    "PolicyDecision",
    "PolicyEngine",
    "Principal",
    "authenticate_bearer_token",
    "get_local_dev_principal",
]

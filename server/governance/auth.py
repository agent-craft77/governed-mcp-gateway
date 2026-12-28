"""Authentication: OIDC/OAuth2 JWT verifier and explicit local_dev principal."""

from __future__ import annotations

import os
from contextvars import ContextVar, Token
from dataclasses import dataclass
from typing import Any

import jwt

_REQUEST_PRINCIPAL: ContextVar[Principal | None] = ContextVar("mcp_request_principal", default=None)


def set_request_principal(principal: Principal | None) -> Token[Principal | None]:
    return _REQUEST_PRINCIPAL.set(principal)


def reset_request_principal(token: Token[Principal | None]) -> None:
    _REQUEST_PRINCIPAL.reset(token)


def get_request_principal() -> Principal | None:
    return _REQUEST_PRINCIPAL.get()


class AuthError(PermissionError):
    """Raised when authentication fails (fail-closed)."""


@dataclass(frozen=True)
class Principal:
    subject: str
    tenant_id: str
    role: str
    scopes: frozenset[str] = frozenset()
    auth_mode: str = "local_dev"
    purpose_claim: str | None = None

    def to_public_dict(self) -> dict[str, Any]:
        return {
            "subject": self.subject,
            "tenantId": self.tenant_id,
            "role": self.role,
            "authMode": self.auth_mode,
        }


@dataclass(frozen=True)
class AuthConfig:
    mode: str = "local_dev"  # "local_dev" | "jwt"
    jwt_issuer: str | None = None
    jwt_audience: str | None = None
    jwt_secret: str | None = None  # HS256 for local/CI tests
    jwt_public_key: str | None = None  # RS256/ES256 PEM or public key
    jwt_algorithms: tuple[str, ...] = ("RS256", "ES256", "HS256")
    default_dev_role: str = "analyst"
    default_dev_tenant: str = "west"

    @classmethod
    def from_env(cls) -> AuthConfig:
        mode = os.environ.get("MCP_AUTH_MODE", "local_dev").strip().lower()
        if mode not in ("local_dev", "jwt"):
            raise ValueError(f"Unsupported MCP_AUTH_MODE: {mode!r} (expected 'local_dev' or 'jwt')")
        algos_raw = os.environ.get("MCP_JWT_ALGORITHMS", "RS256,ES256,HS256")
        algos = tuple(a.strip() for a in algos_raw.split(",") if a.strip())
        return cls(
            mode=mode,
            jwt_issuer=os.environ.get("MCP_JWT_ISSUER") or None,
            jwt_audience=os.environ.get("MCP_JWT_AUDIENCE") or None,
            jwt_secret=os.environ.get("MCP_JWT_SECRET") or None,
            jwt_public_key=os.environ.get("MCP_JWT_PUBLIC_KEY") or None,
            jwt_algorithms=algos or ("RS256",),
            default_dev_role=os.environ.get("MCP_DEV_ROLE", "analyst").strip() or "analyst",
            default_dev_tenant=os.environ.get("MCP_DEV_TENANT", "west").strip() or "west",
        )


def get_local_dev_principal(
    config: AuthConfig,
    override_role: str | None = None,
    override_tenant: str | None = None,
) -> Principal:
    """Return an explicit least-privilege local development identity."""
    role = (override_role or config.default_dev_role).strip()
    tenant = (override_tenant or config.default_dev_tenant).strip()
    return Principal(
        subject="local-dev@antigravity.local",
        tenant_id=tenant,
        role=role,
        scopes=frozenset({"mcp:local"}),
        auth_mode="local_dev",
    )


def authenticate_bearer_token(auth_header: str | None, config: AuthConfig) -> Principal:
    """Strictly verify an OAuth2/OIDC Bearer JWT. Always fails closed."""
    if not auth_header or not auth_header.startswith("Bearer "):
        raise AuthError("Missing or malformed Authorization Bearer token.")
    token = auth_header[len("Bearer ") :].strip()
    if not token:
        raise AuthError("Empty Bearer token.")

    key: str | None = config.jwt_public_key or config.jwt_secret
    if not key:
        raise AuthError("JWT verification key is not configured.")

    algorithms = (
        ["HS256"]
        if config.jwt_secret and not config.jwt_public_key
        else list(config.jwt_algorithms)
    )
    options = {
        "require": ["exp", "sub"],
        "verify_aud": bool(config.jwt_audience),
        "verify_iss": bool(config.jwt_issuer),
    }
    try:
        claims = jwt.decode(
            token,
            key=key,
            algorithms=algorithms,
            audience=config.jwt_audience,
            issuer=config.jwt_issuer,
            options=options,
        )
    except jwt.PyJWTError as exc:
        raise AuthError(f"Invalid JWT: {exc}") from exc

    role = str(claims.get("role", "")).strip()
    tenant_id = str(claims.get("tenant_id", "")).strip()
    subject = str(claims.get("sub", "")).strip()
    if not role or not tenant_id or not subject:
        raise AuthError("JWT missing required claims: sub, role, tenant_id.")

    raw_scope = claims.get("scope", "")
    scopes = frozenset(raw_scope.split()) if isinstance(raw_scope, str) else frozenset()
    purpose = claims.get("purpose")
    return Principal(
        subject=subject,
        tenant_id=tenant_id,
        role=role,
        scopes=scopes,
        auth_mode="jwt",
        purpose_claim=str(purpose) if purpose else None,
    )

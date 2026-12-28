"""Cloud Run Streamable HTTP entrypoint for the Governed Enterprise MCP Gateway.

Environment variables:
  MCP_AUTH_MODE       "jwt" (default for HTTP) or "local_dev"
  MCP_BACKEND         "bigquery" or "local" (default: "local")
  MCP_BQ_PROJECT      GCP project ID (required when MCP_BACKEND=bigquery)
  MCP_BQ_DATASET      BigQuery dataset name (default: "governed_mcp")
  MCP_JWT_ISSUER      Expected OIDC issuer
  MCP_JWT_AUDIENCE    Expected JWT audience
  MCP_JWT_PUBLIC_KEY  PEM public key for RS256/ES256 verification
  MCP_JWT_SECRET      HS256 secret (for local/CI tests only)
  MCP_MASK_SALT       Secret salt for deterministic HMAC PII hashing
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from mcp.server.transport_security import TransportSecuritySettings
from starlette.applications import Starlette
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from starlette.routing import Mount, Route

from .backends import BigQueryBackend, DataBackend, LocalBackend
from .governance import (
    AuditLogger,
    AuthConfig,
    AuthError,
    GovernanceGateway,
    MaskingEngine,
    PolicyEngine,
    authenticate_bearer_token,
)
from .governance.auth import reset_request_principal, set_request_principal
from .main import create_server


DIST_INDEX = Path(__file__).resolve().parent.parent / "dist" / "index.html"
PUBLIC_PATHS = frozenset({"/healthz", "/", "/ui"})


class JWTAuthMiddleware(BaseHTTPMiddleware):
    """Fail-closed OAuth2/OIDC Bearer JWT verification on all MCP endpoints."""

    def __init__(self, app: Any, auth_config: AuthConfig, audit_logger: AuditLogger) -> None:
        super().__init__(app)
        self._auth_config = auth_config
        self._audit = audit_logger

    async def dispatch(self, request: Request, call_next: Any) -> Response:
        if request.url.path in PUBLIC_PATHS:
            return await call_next(request)

        if self._auth_config.mode == "jwt":
            auth_header = request.headers.get("authorization")
            try:
                principal = authenticate_bearer_token(auth_header, self._auth_config)
            except AuthError as exc:
                self._audit.emit(
                    tool_name="http_auth",
                    dataset_id=None,
                    subject="anonymous",
                    role="none",
                    tenant_id="none",
                    purpose="none",
                    auth_mode="jwt",
                    decision="DENY",
                    reason=str(exc),
                    redacted_fields=[],
                    error_type="AuthError",
                )
                return JSONResponse(
                    {"error": "unauthorized", "detail": str(exc)},
                    status_code=401,
                    headers={"WWW-Authenticate": 'Bearer realm="governed-mcp"'},
                )
            token = set_request_principal(principal)
            try:
                return await call_next(request)
            finally:
                reset_request_principal(token)

        return await call_next(request)


def build_http_app(
    *,
    auth_config: AuthConfig | None = None,
    backend_name: str | None = None,
    data_dir: Path | None = None,
) -> Starlette:
    # Default HTTP transport to strict JWT mode unless explicitly overridden.
    if auth_config is None:
        os.environ.setdefault("MCP_AUTH_MODE", "jwt")
        auth_config = AuthConfig.from_env()

    selected_backend = (backend_name or os.environ.get("MCP_BACKEND", "local")).strip().lower()
    store: DataBackend
    if selected_backend == "bigquery":
        store = BigQueryBackend()
    elif selected_backend == "local":
        store = LocalBackend(data_dir=data_dir)
    else:
        raise ValueError(f"Unsupported MCP_BACKEND: {selected_backend!r}")

    import sys

    # On Cloud Run, write structured JSON logs to stdout so Cloud Logging parses them automatically.
    audit = AuditLogger(stream=sys.stdout, transport="streamable_http")
    gateway = GovernanceGateway(
        auth_config=auth_config,
        policy_engine=PolicyEngine(),
        masking_engine=MaskingEngine(),
        audit_logger=audit,
        transport="streamable_http",
    )
    raw_hosts = os.environ.get(
        "MCP_ALLOWED_HOSTS",
        "localhost,localhost:*,127.0.0.1,127.0.0.1:*,*.a.run.app,*.run.app",
    )
    allowed_hosts = [h.strip() for h in raw_hosts.split(",") if h.strip()]
    transport_security = TransportSecuritySettings(
        enable_dns_rebinding_protection=("*" not in allowed_hosts),
        allowed_hosts=[] if "*" in allowed_hosts else allowed_hosts,
    )

    mcp = create_server(backend=store, gateway=gateway, transport="streamable_http")
    mcp_http_app = mcp.streamable_http_app(
        streamable_http_path="/",
        stateless_http=True,
        json_response=True,
        transport_security=transport_security,
    )

    async def healthz(_request: Request) -> JSONResponse:
        return JSONResponse(
            {
                "status": "ok",
                "service": "governed-mcp-gateway",
                "version": "0.2.0",
                "authMode": auth_config.mode,
                "backend": store.name,
            }
        )

    async def root_redirect(_request: Request) -> RedirectResponse:
        return RedirectResponse(url="/ui", status_code=307)

    async def serve_ui(_request: Request) -> Response:
        if not DIST_INDEX.exists():
            return JSONResponse(
                {"error": "ui_not_built", "detail": "dist/index.html not found"},
                status_code=404,
            )
        return HTMLResponse(DIST_INDEX.read_text(encoding="utf-8"))

    app = Starlette(
        routes=[
            Route("/", root_redirect, methods=["GET"]),
            Route("/ui", serve_ui, methods=["GET"]),
            Route("/healthz", healthz, methods=["GET"]),
            Mount("/mcp", app=mcp_http_app),
        ],
        lifespan=mcp_http_app.router.lifespan_context,
    )
    app.add_middleware(JWTAuthMiddleware, auth_config=auth_config, audit_logger=audit)
    return app


def get_app() -> Starlette:
    return build_http_app()


app = get_app() if os.environ.get("MCP_DISABLE_AUTO_APP") != "1" else None

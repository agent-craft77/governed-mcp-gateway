"""Deterministic ASGI tests for the Streamable HTTP JWT auth middleware."""

from __future__ import annotations

import asyncio
import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from typing import Any

import jwt

APP_ROOT = Path(__file__).resolve().parent.parent
if str(APP_ROOT) not in sys.path:
    sys.path.insert(0, str(APP_ROOT))

os.environ["MCP_DISABLE_AUTO_APP"] = "1"

from server.governance import AuthConfig
from server.http_app import build_http_app

JWT_SECRET = "http-test-secret-with-at-least-32-bytes!!"


async def _asgi_request(
    app: Any,
    method: str,
    path: str,
    headers: dict[str, str] | None = None,
    body: bytes = b"",
) -> tuple[int, dict[str, str], bytes]:
    raw_headers = [
        (k.lower().encode("latin-1"), v.encode("latin-1"))
        for k, v in (headers or {}).items()
    ]
    raw_headers.append((b"host", b"localhost"))
    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": method,
        "scheme": "http",
        "path": path,
        "raw_path": path.encode("latin-1"),
        "query_string": b"",
        "headers": raw_headers,
        "client": ("127.0.0.1", 50000),
        "server": ("localhost", 8080),
    }
    sent = False

    async def receive() -> dict[str, Any]:
        nonlocal sent
        if not sent:
            sent = True
            return {"type": "http.request", "body": body, "more_body": False}
        return {"type": "http.disconnect"}

    status_code = 0
    resp_headers: dict[str, str] = {}
    chunks: list[bytes] = []

    async def send(message: dict[str, Any]) -> None:
        nonlocal status_code
        if message["type"] == "http.response.start":
            status_code = int(message["status"])
            for k, v in message.get("headers", []):
                resp_headers[k.decode("latin-1").lower()] = v.decode("latin-1")
        elif message["type"] == "http.response.body":
            chunks.append(message.get("body", b""))

    await app(scope, receive, send)
    return status_code, resp_headers, b"".join(chunks)


class TestHttpAuthMiddleware(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.cfg = AuthConfig(
            mode="jwt",
            jwt_secret=JWT_SECRET,
            jwt_issuer="https://issuer.test",
            jwt_audience="governed-mcp",
        )
        self.app = build_http_app(
            auth_config=self.cfg,
            backend_name="local",
            data_dir=Path(self.tmp.name),
        )

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def _token(self, **overrides: object) -> str:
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

    def test_healthz_open(self) -> None:
        status, _, body = asyncio.run(_asgi_request(self.app, "GET", "/healthz"))
        self.assertEqual(status, 200)
        data = json.loads(body.decode("utf-8"))
        self.assertEqual(data["status"], "ok")
        self.assertEqual(data["authMode"], "jwt")

    def test_root_redirects_to_ui(self) -> None:
        status, headers, _ = asyncio.run(_asgi_request(self.app, "GET", "/"))
        self.assertIn(status, (302, 307))
        self.assertEqual(headers.get("location"), "/ui")

    def test_ui_returns_200_html(self) -> None:
        status, headers, body = asyncio.run(_asgi_request(self.app, "GET", "/ui"))
        self.assertEqual(status, 200)
        self.assertIn("text/html", headers.get("content-type", ""))
        self.assertIn(b"<html", body.lower())

    def test_mcp_missing_token_returns_401(self) -> None:
        status, headers, _ = asyncio.run(_asgi_request(self.app, "POST", "/mcp/"))
        self.assertEqual(status, 401)
        self.assertIn("www-authenticate", headers)

    def test_mcp_expired_token_returns_401(self) -> None:
        tok = self._token(exp=int(time.time()) - 60)
        status, _, _ = asyncio.run(
            _asgi_request(self.app, "POST", "/mcp/", headers={"Authorization": f"Bearer {tok}"})
        )
        self.assertEqual(status, 401)

    def test_mcp_valid_token_passes_auth_layer(self) -> None:
        tok = self._token()
        init_body = json.dumps(
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {
                    "protocolVersion": "2025-03-26",
                    "capabilities": {},
                    "clientInfo": {"name": "test", "version": "1.0"},
                },
            }
        ).encode("utf-8")
        # Lifespan required by Streamable HTTP session manager
        async def run_with_lifespan() -> tuple[int, dict[str, str], bytes]:
            async with self.app.router.lifespan_context(self.app):
                return await _asgi_request(
                    self.app,
                    "POST",
                    "/mcp/",
                    headers={
                        "Authorization": f"Bearer {tok}",
                        "Content-Type": "application/json",
                        "Accept": "application/json, text/event-stream",
                    },
                    body=init_body,
                )

        status, _, body = asyncio.run(run_with_lifespan())
        self.assertEqual(status, 200, f"Unexpected status {status}: {body!r}")
        payload = json.loads(body.decode("utf-8"))
        self.assertEqual(payload["result"]["serverInfo"]["name"], "data-explorer")


if __name__ == "__main__":
    unittest.main(verbosity=2)

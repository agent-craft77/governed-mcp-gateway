"""End-to-end stdio smoke test for the Governed MCP Gateway server."""

from __future__ import annotations

import asyncio
import json
import re
import tempfile
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

APP_ROOT = Path(__file__).resolve().parent.parent
RAW_SSN_RE = re.compile(r"\b900-\d{2}-\d{4}\b")


async def run_test() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        params = StdioServerParameters(
            command="bash",
            args=[str(APP_ROOT / "scripts" / "run-server.sh"), f"--data_dir={tmp}"],
            cwd="/tmp",
        )
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as session:
                init = await session.initialize()
                print("Server:", init.server_info.name, init.server_info.version)

                tools_resp = await session.list_tools()
                tool_names = [t.name for t in tools_resp.tools]
                print("Tools:", tool_names)
                assert "open_data_explorer" in tool_names
                assert "app_get_governance_status" in tool_names
                assert "app_set_demo_role" in tool_names

                open_tool = next(t for t in tools_resp.tools if t.name == "open_data_explorer")
                assert open_tool.meta["ui"]["resourceUri"] == "ui://data-explorer/app.html"
                entrypoints = open_tool.meta["com.google.antigravity/ui"]["entrypoints"]
                assert any(ep["type"] == "global" for ep in entrypoints)

                app_only_tool = next(t for t in tools_resp.tools if t.name == "app_import_json")
                assert app_only_tool.meta["ui"]["visibility"] == ["app"]

                res_read = await session.read_resource("ui://data-explorer/app.html")
                html = res_read.contents[0].text
                mime = res_read.contents[0].mime_type
                print(f"Resource MIME: {mime}, HTML size: {len(html):,} bytes")
                assert mime == "text/html;profile=mcp-app"
                assert 1000 < len(html) < 10 * 1024 * 1024

                # Empty entrypoint call opens default credit_profiles as least-privilege analyst
                opened = await session.call_tool("open_data_explorer", {})
                assert not opened.is_error
                sc = opened.structured_content
                assert len(sc["datasets"]) == 4
                assert sc["activeDatasetId"] == "credit_profiles"
                assert sc["view"]["governance"]["role"] == "analyst"
                assert sc["view"]["governance"]["rls"] == {"field": "tenant_id", "value": "west"}
                assert RAW_SSN_RE.search(json.dumps(sc)) is None
                print(
                    "Default view:",
                    sc["activeDatasetId"],
                    "rows:",
                    sc["view"]["filteredRows"],
                    "redacted:",
                    sc["view"]["governance"]["redactedFields"],
                )

                # Switch demo role to support_agent -> cloud_spend should be DENIED
                sw = await session.call_tool("app_set_demo_role", {"role": "support_agent"})
                assert not sw.is_error
                denied = await session.call_tool("query_dataset", {"dataset_id": "cloud_spend"})
                assert denied.is_error
                assert "ACCESS DENIED" in denied.content[0].text

                # Grouping by dropped ssn column must be DENIED
                denied_col = await session.call_tool(
                    "app_aggregate",
                    {"dataset_id": "credit_profiles", "group_by": "ssn", "metric": "count"},
                )
                assert denied_col.is_error

                # Switch back to analyst for import/delete check
                sw_back = await session.call_tool("app_set_demo_role", {"role": "analyst"})
                assert not sw_back.is_error
                imp = await session.call_tool(
                    "app_import_json",
                    {
                        "name": "Smoke Test",
                        "json_text": json.dumps([
                            {"city": "Austin", "temp": 72},
                            {"city": "Seattle", "temp": 55},
                        ]),
                    },
                )
                assert not imp.is_error
                new_id = imp.structured_content["dataset"]["id"]
                assert len(imp.structured_content["datasets"]) == 5

                # Analyst cannot delete datasets (least privilege!)
                del_denied = await session.call_tool("app_delete_dataset", {"dataset_id": new_id})
                assert del_denied.is_error

                # Admin can delete
                await session.call_tool("app_set_demo_role", {"role": "admin"})
                dele = await session.call_tool("app_delete_dataset", {"dataset_id": new_id})
                assert not dele.is_error
                assert dele.structured_content["deleted"] is True

                # Audit log should contain both ALLOW and DENY events
                gov_status = await session.call_tool("app_get_governance_status", {})
                decisions = {e["decision"] for e in gov_status.structured_content["recentAuditEvents"]}
                assert "ALLOW" in decisions and "DENY" in decisions
                print("Audit decisions seen:", sorted(decisions))

                print("ALL GOVERNED SMOKE TESTS PASSED")


if __name__ == "__main__":
    asyncio.run(run_test())

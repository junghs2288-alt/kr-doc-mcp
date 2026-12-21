"""MCP protocol tests: in-memory FastMCP client + real Streamable HTTP server."""

from __future__ import annotations

import base64
import json
import os
import socket
import subprocess
import sys
import time
from pathlib import Path

import httpx
import pytest
from fastmcp import Client

from kr_doc_mcp import __version__
from kr_doc_mcp.server import mcp
from tests.factory import build_hwpx

PROJECT_ROOT = Path(__file__).resolve().parent.parent
EXPECTED_TOOLS = {
    "parse_hwpx_to_markdown",
    "kr_business_days_calc",
    "kr_vat_and_withholding_calc",
}


@pytest.fixture
async def client():
    async with Client(mcp) as c:
        yield c


class TestInMemoryProtocol:
    async def test_lists_exactly_three_tools(self, client: Client):
        tools = await client.list_tools()
        assert {t.name for t in tools} == EXPECTED_TOOLS
        for tool in tools:
            assert tool.description and len(tool.description) > 80
            assert tool.input_schema["type"] == "object"

    async def test_server_identity(self, client: Client):
        assert client.server_info.name == "kr-doc-mcp"
        assert client.server_info.version == __version__
        assert "parse_hwpx_to_markdown" in (client.instructions or "")

    async def test_call_parse_hwpx(self, client: Client):
        payload = base64.b64encode(build_hwpx()).decode()
        result = await client.call_tool(
            "parse_hwpx_to_markdown", {"base64_data": payload, "filename": "sample.hwpx"}
        )
        data = result.data
        assert data["ok"] is True
        assert data["filename"] == "sample.hwpx"
        assert "# 2026년 4분기 정산 보고서" in data["markdown"]
        assert data["stats"]["tables"] == 1
        # the text content block mirrors the structured result
        assert result.content and "2026년 4분기 정산 보고서" in result.content[0].text

    async def test_call_business_days(self, client: Client):
        result = await client.call_tool(
            "kr_business_days_calc", {"mode": "add", "start_date": "2026-12-24", "days": 1}
        )
        data = result.data
        assert data["ok"] is True
        assert data["result_date"] == "2026-12-28"
        assert data["result_weekday_ko"] == "월"
        assert data["non_business_days_skipped"][0]["reason"] == "public_holiday"

    async def test_call_business_days_holidays_mode(self, client: Client):
        result = await client.call_tool("kr_business_days_calc", {"mode": "holidays", "year": 2026})
        data = result.data
        assert data["count"] == 22
        assert data["count_by_kind"]["substitute"] == 4

    async def test_call_tax(self, client: Client):
        result = await client.call_tool("kr_vat_and_withholding_calc", {"amount": 1000000})
        data = result.data
        assert data["ok"] is True
        assert data["invoice"]["invoice_total"] == "1100000"
        assert data["withholding"]["total_withholding"] == "33000"
        assert data["payout"]["amount_payable"] == "1067000"

    async def test_error_returned_as_structured_result(self, client: Client):
        result = await client.call_tool(
            "kr_vat_and_withholding_calc", {"amount": -1}
        )
        assert result.data["ok"] is False
        assert result.data["error"]["code"] == "INVALID_ARGUMENT"

    async def test_missing_required_argument_raises_tool_error(self, client: Client):
        from fastmcp.exceptions import ToolError

        with pytest.raises(ToolError):
            await client.call_tool("kr_vat_and_withholding_calc", {})


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture
def http_server():
    port = _free_port()
    env = dict(os.environ)
    env.update({
        "HOST": "127.0.0.1",
        "PORT": str(port),
        "LOG_LEVEL": "WARNING",
        "PYTHONPATH": str(PROJECT_ROOT / "src"),
        "FASTMCP_CHECK_FOR_UPDATES": "off",
    })
    proc = subprocess.Popen(
        [sys.executable, "-m", "kr_doc_mcp.server"],
        cwd=str(PROJECT_ROOT),
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    base = f"http://127.0.0.1:{port}"
    deadline = time.time() + 30
    last_err: Exception | None = None
    while time.time() < deadline:
        if proc.poll() is not None:
            out, err = proc.communicate()
            raise RuntimeError(f"Server exited early: {out!r} {err!r}")
        try:
            r = httpx.get(f"{base}/health", timeout=1.0)
            if r.status_code == 200:
                break
        except Exception as exc:  # noqa: BLE001
            last_err = exc
        time.sleep(0.25)
    else:
        proc.terminate()
        raise RuntimeError(f"Server did not become healthy: {last_err}")
    try:
        yield base
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()


class TestStreamableHttp:
    def test_health_endpoint(self, http_server):
        r = httpx.get(f"{http_server}/health", timeout=5.0)
        assert r.status_code == 200
        body = r.json()
        assert body["status"] == "healthy"
        assert body["service"] == "kr-doc-mcp"
        assert body["version"] == __version__
        assert set(body["tools"]) == EXPECTED_TOOLS

    async def test_mcp_roundtrip_over_http(self, http_server):
        base = http_server
        async with Client(f"{base}/mcp") as c:
            tools = await c.list_tools()
            assert {t.name for t in tools} == EXPECTED_TOOLS

            res = await c.call_tool(
                "kr_business_days_calc",
                {"mode": "add", "start_date": "2027-02-05", "days": 1},
            )
            # 2027-02-06..08 Seollal (Sat/Sun/Mon) + 02-09 substitute -> 02-10 Wed
            assert res.data["ok"] is True
            assert res.data["result_date"] == "2027-02-10"

            tax = await c.call_tool("kr_vat_and_withholding_calc", {"amount": "500000"})
            assert tax.data["invoice"]["vat_amount"] == "50000"
            assert tax.data["withholding"]["total_withholding"] == "16500"
            assert tax.data["payout"]["amount_payable"] == "533500"

            hwpx = await c.call_tool(
                "parse_hwpx_to_markdown",
                {"base64_data": base64.b64encode(build_hwpx()).decode()},
            )
            assert hwpx.data["ok"] is True
            assert "| 항목 | 금액 | 비고 |" in hwpx.data["markdown"]

    async def test_raw_jsonrpc_initialize_and_tools_list(self, http_server):
        """Exercise the raw Streamable HTTP JSON-RPC endpoint without the FastMCP client."""
        url = f"{http_server}/mcp"
        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
        }
        init_payload = {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {
                "protocolVersion": "2025-06-18",
                "capabilities": {},
                "clientInfo": {"name": "pytest-raw", "version": "1.0"},
            },
        }
        async with httpx.AsyncClient(timeout=10.0) as hc:
            r = await hc.post(url, headers=headers, json=init_payload)
            assert r.status_code == 200, r.text
            body = r.json()
            assert body["jsonrpc"] == "2.0"
            assert body["id"] == 1
            assert body["result"]["serverInfo"]["name"] == "kr-doc-mcp"
            assert body["result"]["serverInfo"]["version"] == __version__
            assert "tools" in body["result"]["capabilities"]

            # stateless_http=True -> no session id needed; send initialized notification
            note = {"jsonrpc": "2.0", "method": "notifications/initialized"}
            await hc.post(url, headers=headers, json=note)

            list_payload = {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}}
            r2 = await hc.post(url, headers=headers, json=list_payload)
            assert r2.status_code == 200, r2.text
            body2 = r2.json()
            names = {t["name"] for t in body2["result"]["tools"]}
            assert names == EXPECTED_TOOLS

            call_payload = {
                "jsonrpc": "2.0",
                "id": 3,
                "method": "tools/call",
                "params": {
                    "name": "kr_vat_and_withholding_calc",
                    "arguments": {"amount": 1000000, "amount_includes_vat": True},
                },
            }
            r3 = await hc.post(url, headers=headers, json=call_payload)
            assert r3.status_code == 200, r3.text
            body3 = r3.json()
            assert body3["id"] == 3
            text = body3["result"]["content"][0]["text"]
            data = json.loads(text)
            assert data["ok"] is True
            assert data["invoice"]["supply_amount"] == "909091"
            assert data["payout"]["amount_payable"] == "970000"

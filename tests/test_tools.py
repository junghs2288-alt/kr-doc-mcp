"""Tests for the MCP-facing tool wrappers (error dicts, argument defaults)."""

from __future__ import annotations

import base64

from kr_doc_mcp.tools import (
    kr_business_days_calc,
    kr_vat_and_withholding_calc,
    parse_hwpx_to_markdown,
)
from tests.factory import build_hwpx


def b64_sample() -> str:
    return base64.b64encode(build_hwpx()).decode()


class TestParseHwpxTool:
    def test_success(self):
        res = parse_hwpx_to_markdown(base64_data=b64_sample())
        assert res["ok"] is True
        assert res["format"] == "hwpx"
        assert set(res) >= {"ok", "format", "filename", "markdown", "metadata", "stats", "warnings", "truncated"}

    def test_error_dict_not_exception(self):
        res = parse_hwpx_to_markdown()
        assert res == {
            "ok": False,
            "error": {
                "code": "INVALID_ARGUMENT",
                "message": "Provide exactly one of file_path (local use) or base64_data (remote use).",
            },
        }


class TestBusinessDaysTool:
    def test_default_mode_add(self):
        res = kr_business_days_calc(start_date="2026-12-24", days=1)
        assert res["ok"] is True
        assert res["mode"] == "add"
        assert res["result_date"] == "2026-12-28"

    def test_error_dict(self):
        res = kr_business_days_calc(mode="add", start_date="nope", days=1)
        assert res["ok"] is False
        assert res["error"]["code"] == "INVALID_DATE"

    def test_step_cap(self):
        res = kr_business_days_calc(mode="add", start_date="2026-01-02", days=400)
        assert res["ok"] is True
        assert len(res["steps"]) == 250
        assert res.get("steps_truncated") is True

    def test_no_steps(self):
        res = kr_business_days_calc(mode="add", start_date="2026-12-24", days=1, include_steps=False)
        assert "steps" not in res


class TestTaxTool:
    def test_success(self):
        res = kr_vat_and_withholding_calc(amount=1_000_000)
        assert res["ok"] is True
        assert res["payout"]["amount_payable"] == "1067000"

    def test_error_dict(self):
        res = kr_vat_and_withholding_calc(amount=-5)
        assert res["ok"] is False
        assert res["error"]["code"] == "INVALID_ARGUMENT"
        assert "message" in res["error"]

    def test_float_and_int_inputs(self):
        a = kr_vat_and_withholding_calc(amount=1000000, vat_rate_percent=10)
        b = kr_vat_and_withholding_calc(amount=1000000.0, vat_rate_percent="10")
        assert a["invoice"] == b["invoice"]

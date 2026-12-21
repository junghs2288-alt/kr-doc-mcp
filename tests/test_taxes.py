"""Tests for the Korean VAT + withholding settlement calculator."""

from __future__ import annotations

import pytest

from kr_doc_mcp.taxes import TaxCalcError, calc_vat_and_withholding


class TestFreelancerDefault:
    def test_one_million_supply(self):
        res = calc_vat_and_withholding(1_000_000)
        assert res["ok"] is True
        assert res["invoice"]["supply_amount"] == "1000000"
        assert res["invoice"]["vat_amount"] == "100000"
        assert res["invoice"]["invoice_total"] == "1100000"
        assert res["withholding"]["income_tax"] == "30000"
        assert res["withholding"]["local_income_tax"] == "3000"
        assert res["withholding"]["total_withholding"] == "33000"
        assert res["withholding"]["rate_percent"] == "3.3"
        assert res["payout"]["amount_payable"] == "1067000"
        assert res["invoice"]["invoice_total_formatted"] == "1,100,000"
        assert res["payout"]["amount_payable_formatted"] == "1,067,000"

    def test_settlement_table(self):
        res = calc_vat_and_withholding(1_000_000)
        table = res["settlement_table"]
        items = {row["item"]: row["amount"] for row in table}
        assert items["공급가액"] == "1,000,000"
        assert items["부가가치세 (10%)"] == "100,000"
        assert items["청구 합계 (세금계산서·인보이스)"] == "1,100,000"
        assert items["원천징수 합계"] == "33,000"
        assert items["실지급액 (입금액)"] == "1,067,000"
        # Korean-style negative amounts are omitted; payout is the last row
        assert table[-1]["item"].startswith("실지급액")

    def test_string_with_commas(self):
        res = calc_vat_and_withholding("1,000,000")
        assert res["invoice"]["invoice_total"] == "1100000"

    def test_effective_percent(self):
        res = calc_vat_and_withholding(1_000_000)
        assert res["payout"]["effective_withholding_percent_of_invoice_total"] == "3"
        assert res["payout"]["total_tax_and_withholding"] == "133000"

    def test_notes_mention_law(self):
        notes = " ".join(calc_vat_and_withholding(1_000_000)["notes"])
        assert "부가가치세법 제30조" in notes
        assert "3.3%" in notes
        assert "다음 달 10일" in notes


class TestVatInclusive:
    def test_one_point_one_million(self):
        res = calc_vat_and_withholding(1_100_000, amount_includes_vat=True)
        assert res["invoice"]["supply_amount"] == "1000000"
        assert res["invoice"]["vat_amount"] == "100000"
        assert res["invoice"]["invoice_total"] == "1100000"
        assert res["withholding"]["total_withholding"] == "33000"
        assert res["payout"]["amount_payable"] == "1067000"

    def test_odd_inclusive_amount_rounds_supply(self):
        res = calc_vat_and_withholding(1_000_000, amount_includes_vat=True)
        assert res["invoice"]["supply_amount"] == "909091"
        assert res["invoice"]["vat_amount"] == "90909"
        assert res["withholding"]["income_tax"] == "27273"
        assert res["withholding"]["local_income_tax"] == "2727"
        assert res["withholding"]["total_withholding"] == "30000"
        assert res["payout"]["amount_payable"] == "970000"

    def test_zero_vat_rate(self):
        res = calc_vat_and_withholding(100_000, amount_includes_vat=True, vat_rate_percent=0)
        assert res["invoice"]["supply_amount"] == "100000"
        assert res["invoice"]["vat_amount"] == "0"
        assert res["invoice"]["invoice_total"] == "100000"


class TestWithholdingVariants:
    def test_other_income_8_8(self):
        res = calc_vat_and_withholding(1_000_000, withholding_type="other_income_8_8")
        assert res["withholding"]["income_tax"] == "80000"
        assert res["withholding"]["local_income_tax"] == "8000"
        assert res["withholding"]["total_withholding"] == "88000"
        assert res["payout"]["amount_payable"] == "1012000"
        assert res["withholding"]["rate_percent"] == "8.8"

    def test_none(self):
        res = calc_vat_and_withholding(1_000_000, withholding_type="none")
        assert res["withholding"]["total_withholding"] == "0"
        assert res["payout"]["amount_payable"] == "1100000"
        assert len([r for r in res["settlement_table"] if "원천징수" in r["item"]]) == 0

    def test_custom_rate(self):
        res = calc_vat_and_withholding(
            1_000_000, withholding_type="custom", withholding_rate_percent=20
        )
        assert res["withholding"]["total_withholding"] == "200000"
        assert res["withholding"]["income_tax"] == "181818"
        assert res["withholding"]["local_income_tax"] == "18182"
        assert res["payout"]["amount_payable"] == "900000"

    def test_withholding_basis_total(self):
        res = calc_vat_and_withholding(1_000_000, withholding_basis="total")
        assert res["withholding"]["basis_amount"] == "1100000"
        assert res["withholding"]["income_tax"] == "33000"
        assert res["withholding"]["local_income_tax"] == "3300"
        assert res["withholding"]["total_withholding"] == "36300"
        assert res["payout"]["amount_payable"] == "1063700"


class TestRounding:
    def test_half_up_floor_ceil(self):
        base = calc_vat_and_withholding(1_234_567)["invoice"]
        floor = calc_vat_and_withholding(1_234_567, rounding="floor")["invoice"]
        ceil = calc_vat_and_withholding(1_234_567, rounding="ceil")["invoice"]
        assert base["vat_amount"] == "123457"   # 123456.7 -> 123457
        assert floor["vat_amount"] == "123456"
        assert ceil["vat_amount"] == "123457"
        assert floor["invoice_total"] == "1358023"
        assert ceil["invoice_total"] == "1358024"

    def test_truncate_to_10_won(self):
        res = calc_vat_and_withholding(1_234_567, truncate_to_10_won=True)
        assert res["invoice"]["vat_amount"] == "123450"
        assert res["invoice"]["invoice_total"] == "1358017"
        assert res["withholding"]["income_tax"] == "37030"
        assert res["withholding"]["local_income_tax"] == "3700"
        assert res["withholding"]["total_withholding"] == "40730"
        assert res["payout"]["amount_payable"] == "1317287"

    def test_large_amount_precision(self):
        res = calc_vat_and_withholding("123456789012")
        # 123,456,789,012 * 10% = 12,345,678,901.2 -> 12,345,678,901
        assert res["invoice"]["vat_amount"] == "12345678901"
        assert res["invoice"]["invoice_total"] == "135802467913"
        assert res["withholding"]["income_tax"] == "3703703670"
        assert res["withholding"]["local_income_tax"] == "370370367"

    def test_zero_amount(self):
        res = calc_vat_and_withholding(0)
        assert res["invoice"]["invoice_total"] == "0"
        assert res["payout"]["amount_payable"] == "0"


class TestErrors:
    @pytest.mark.parametrize("bad", [-1, "-100", "abc", None, True, float("nan"), float("inf")])
    def test_invalid_amount(self, bad):
        with pytest.raises(TaxCalcError):
            calc_vat_and_withholding(bad)

    def test_amount_too_large(self):
        with pytest.raises(TaxCalcError):
            calc_vat_and_withholding("9999999999999999")

    def test_invalid_rates(self):
        with pytest.raises(TaxCalcError):
            calc_vat_and_withholding(1000, vat_rate_percent=40)
        with pytest.raises(TaxCalcError):
            calc_vat_and_withholding(1000, withholding_type="custom")
        with pytest.raises(TaxCalcError):
            calc_vat_and_withholding(
                1000, withholding_type="custom", withholding_rate_percent=60
            )

    def test_invalid_options(self):
        with pytest.raises(TaxCalcError):
            calc_vat_and_withholding(1000, rounding="bankers")
        with pytest.raises(TaxCalcError):
            calc_vat_and_withholding(1000, withholding_type="magic")
        with pytest.raises(TaxCalcError):
            calc_vat_and_withholding(1000, withholding_basis="vat")

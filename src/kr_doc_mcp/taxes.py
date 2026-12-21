"""Korean VAT (10%) and withholding-tax settlement calculators.

All arithmetic uses ``decimal.Decimal`` so amounts never suffer binary float drift.

Legal references
----------------
* 부가가치세법 제30조 — 부가가치세율 10% (공급가액 기준)
* 소득세법 제127조·제129조 — 인적용역 사업소득 원천징수 3% (지방소득세는 소득세액의 10% = 0.3%)
* 소득세법 제127조·제129조 — 기타소득 원천징수 8% + 지방소득세 0.8% = 8.8%는
  원고료·인세·일시적 강연료처럼 필요경비 60%가 인정되는 기타소득의 총지급액 기준
  실효세율이다(과세표준 40% × 원천징수세율 20% = 8%, 지방소득세 0.8%).
  필요경비가 인정되지 않는 일반 기타소득(소득세 20% + 지방소득세 2% = 22%)은
  withholding_type="custom", withholding_rate_percent=22 로 계산한다.
* 원천세 신고·납부기한: 지급월 다음 달 10일 (반기납부 승인 대상 제외)
"""

from __future__ import annotations

from decimal import ROUND_CEILING, ROUND_FLOOR, ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any

ROUNDING_MODES = {
    "half_up": ROUND_HALF_UP,
    "floor": ROUND_FLOOR,
    "ceil": ROUND_CEILING,
}

WITHHOLDING_TYPES = {
    "freelancer_3_3": {
        "label": "프리랜서 사업소득 원천징수 (3.3%)",
        "label_en": "Freelancer business income withholding (3.3%)",
        "income_rate": Decimal("3.0"),   # 사업소득세 3%
        "local_ratio": Decimal("0.10"),  # 지방소득세 = 소득세액의 10% (0.3%)
    },
    "other_income_8_8": {
        "label": "기타소득 원천징수 (8.8%)",
        "label_en": "Other income withholding (8.8% effective on gross)",
        "income_rate": Decimal("8.0"),
        "local_ratio": Decimal("0.10"),  # 지방소득세 0.8%
    },
    "none": {
        "label": "원천징수 없음",
        "label_en": "No withholding",
        "income_rate": Decimal("0"),
        "local_ratio": Decimal("0"),
    },
}

MAX_AMOUNT = Decimal("1000000000000000")  # 1조 원
ZERO = Decimal("0")


class TaxCalcError(ValueError):
    def __init__(self, message: str, code: str = "INVALID_ARGUMENT") -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def _to_decimal(value: Any, name: str) -> Decimal:
    if isinstance(value, bool):
        raise TaxCalcError(f"{name} must be a number, not a boolean.")
    if value is None:
        raise TaxCalcError(f"{name} is required.")
    try:
        d = Decimal(str(value).strip().replace(",", ""))
    except (InvalidOperation, AttributeError, ValueError) as exc:
        raise TaxCalcError(f"{name} must be a number; got {value!r}.") from exc
    if not d.is_finite():
        raise TaxCalcError(f"{name} must be a finite number; got {value!r}.")
    if d < 0:
        raise TaxCalcError(f"{name} must be zero or positive; got {value!r}.")
    if d > MAX_AMOUNT:
        raise TaxCalcError(f"{name} exceeds the supported maximum (1 trillion KRW).")
    return d


def _round_won(value: Decimal, rounding: str) -> Decimal:
    return value.quantize(Decimal("1"), rounding=ROUNDING_MODES[rounding])


def _floor10(value: Decimal) -> Decimal:
    return (value // Decimal("10")) * Decimal("10")


def _fmt_won(value: Decimal) -> str:
    """'1,234,567' (no currency suffix)."""
    q = value.quantize(Decimal("1")) if value == value.to_integral_value() else value
    sign = "-" if q < 0 else ""
    whole = format(abs(q).to_integral_value(), ",")
    return f"{sign}{whole}"


def _dec(value: Decimal) -> str:
    """Plain decimal string without exponent or trailing zeros."""
    text = format(value.normalize(), "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text or "0"


def calc_vat_and_withholding(
    amount: Any,
    *,
    amount_includes_vat: bool = False,
    vat_rate_percent: Any = "10",
    withholding_type: str = "freelancer_3_3",
    withholding_rate_percent: Any = None,
    withholding_basis: str = "supply",
    rounding: str = "half_up",
    truncate_to_10_won: bool = False,
) -> dict:
    """Compute a Korean VAT + withholding settlement table.

    Raises TaxCalcError on invalid input; returns a plain dict on success.
    """
    if rounding not in ROUNDING_MODES:
        raise TaxCalcError("rounding must be one of: half_up, floor, ceil.")
    if withholding_type not in ("freelancer_3_3", "other_income_8_8", "none", "custom"):
        raise TaxCalcError(
            "withholding_type must be one of: freelancer_3_3, other_income_8_8, none, custom."
        )
    if withholding_basis not in ("supply", "total"):
        raise TaxCalcError("withholding_basis must be 'supply' or 'total'.")

    vat_rate = _to_decimal(vat_rate_percent, "vat_rate_percent")
    if vat_rate > Decimal("30"):
        raise TaxCalcError("vat_rate_percent must be between 0 and 30.")
    amount_dec = _to_decimal(amount, "amount")

    # ---- VAT ---------------------------------------------------------------
    if amount_includes_vat and vat_rate > 0:
        total = _round_won(amount_dec, rounding)
        supply = _round_won(total * Decimal("100") / (Decimal("100") + vat_rate), rounding)
        vat = total - supply
    else:
        supply = _round_won(amount_dec, rounding)
        vat = _round_won(supply * vat_rate / Decimal("100"), rounding)
        total = supply + vat

    if truncate_to_10_won:
        vat = _floor10(vat)
        total = supply + vat

    # ---- Withholding -------------------------------------------------------
    basis = supply if withholding_basis == "supply" else total

    income_tax = ZERO
    local_tax = ZERO
    effective_rate = ZERO
    label_ko = WITHHOLDING_TYPES.get(withholding_type, {}).get("label", "원천징수")
    label_en = WITHHOLDING_TYPES.get(withholding_type, {}).get("label_en", "Withholding")

    if withholding_type in WITHHOLDING_TYPES:
        spec = WITHHOLDING_TYPES[withholding_type]
        income_rate = spec["income_rate"]
        if income_rate > 0:
            income_tax = _round_won(basis * income_rate / Decimal("100"), rounding)
            if truncate_to_10_won:
                income_tax = _floor10(income_tax)
            local_tax = _round_won(income_tax * spec["local_ratio"], rounding)
            if truncate_to_10_won:
                local_tax = _floor10(local_tax)
            effective_rate = income_rate * (Decimal("1") + spec["local_ratio"])
            label_ko = spec["label"]
            label_en = spec["label_en"]
    else:  # custom total rate
        if withholding_rate_percent is None:
            raise TaxCalcError(
                "withholding_rate_percent is required when withholding_type='custom'."
            )
        effective_rate = _to_decimal(withholding_rate_percent, "withholding_rate_percent")
        if effective_rate > Decimal("50"):
            raise TaxCalcError("withholding_rate_percent must be between 0 and 50.")
        if effective_rate > 0:
            combined = _round_won(basis * effective_rate / Decimal("100"), rounding)
            if truncate_to_10_won:
                combined = _floor10(combined)
            income_tax = _round_won(combined / Decimal("1.1"), rounding)
            if truncate_to_10_won:
                income_tax = _floor10(income_tax)
            local_tax = combined - income_tax
            if truncate_to_10_won and local_tax < 0:
                local_tax = ZERO
        label_ko = f"사용자 지정 원천징수 ({_dec(effective_rate)}%)"
        label_en = f"Custom withholding ({_dec(effective_rate)}%)"

    withholding_total = income_tax + local_tax
    if withholding_total > total:
        raise TaxCalcError(
            "Withholding exceeds the invoice total; check the amount and withholding rate."
        )
    payout = total - withholding_total
    effective_on_total = (
        (withholding_total / total * Decimal("100")).quantize(Decimal("0.0001"))
        if total > 0 else ZERO
    )
    total_tax = vat + withholding_total

    # ---- Settlement table (Korean invoice style) --------------------------
    table = [
        {"item": "공급가액", "item_en": "Supply amount", "amount": _fmt_won(supply),
         "note": "VAT 별도 기준" if not amount_includes_vat else "VAT 포함 금액에서 역산"},
        {"item": f"부가가치세 ({_dec(vat_rate)}%)", "item_en": "VAT",
         "amount": _fmt_won(vat), "note": "부가가치세법 제30조"},
        {"item": "청구 합계 (세금계산서·인보이스)", "item_en": "Invoice total",
         "amount": _fmt_won(total), "note": "공급가액 + 부가가치세"},
    ]
    if withholding_total > 0:
        table.extend([
            {"item": f"원천징수 {label_ko}", "item_en": label_en,
             "amount": _fmt_won(income_tax), "note": "지급자가 원천징수해 국세청에 납부"},
            {"item": "원천징수 지방소득세", "item_en": "Local income tax withheld",
             "amount": _fmt_won(local_tax), "note": "소득세액의 10%"},
            {"item": "원천징수 합계", "item_en": "Total withholding",
             "amount": _fmt_won(withholding_total), "note": f"적용 세율 {_dec(effective_rate)}%"},
        ])
    table.append(
        {"item": "실지급액 (입금액)", "item_en": "Net payout",
         "amount": _fmt_won(payout), "note": "청구 합계 − 원천징수 합계"}
    )

    notes = [
        "부가가치세율은 10%이며 공급가액 기준으로 계산합니다(부가가치세법 제30조).",
    ]
    if withholding_type == "freelancer_3_3":
        notes.append(
            "프리랜서 인적용역(사업소득) 원천징수는 사업소득세 3% + 지방소득세 0.3% = 3.3%입니다"
            "(소득세법 제127조·제129조). 부가가치세는 원천징수 대상이 아니므로 "
            "withholding_basis='supply'가 기본값입니다."
        )
        notes.append("원천세 신고·납부기한은 지급월 다음 달 10일입니다(반기납부 승인 대상 제외).")
    elif withholding_type == "other_income_8_8":
        notes.append(
            "기타소득 원천징수 8.8%는 원고료·인세·일시적 강연료처럼 필요경비 60%가 "
            "인정되는 기타소득의 총지급액 기준 실효세율입니다(과세표준 40% × 20% = 8% "
            "+ 지방소득세 0.8%). 필요경비가 인정되지 않는 일반 기타소득(소득세 20% + "
            "지방소득세 2% = 22%)은 withholding_type='custom', withholding_rate_percent=22로 "
            "계산하세요."
        )
    elif withholding_type == "none":
        notes.append("원천징수를 적용하지 않은 계산입니다(사업자등록 후 세금계산서 발행 등).")
    else:
        notes.append(
            "사용자 지정 세율은 합계세액 = 기준금액 × 세율로 계산하고, "
            "소득세와 지방소득세는 10:1 비율로 나눈 근사치입니다."
        )
    if truncate_to_10_won:
        notes.append("truncate_to_10_won=true: 부가세·원천징수 세액을 10원 미만 절사했습니다.")
    if rounding != "half_up":
        notes.append(f"원 단위 미만 처리는 '{rounding}' 모드를 적용했습니다.")
    if amount_includes_vat:
        notes.append("금액이 VAT 포함(total)으로 입력되어 공급가액을 역산했습니다.")
    notes.append(
        "이 계산은 일반적인 세무 정산 참고용이며 법적 효력이 없습니다. "
        "간이과세·면세·영세율·세액공제 등 특례는 반영하지 않았습니다."
    )

    return {
        "ok": True,
        "currency": "KRW",
        "input": {
            "amount": _fmt_won(amount_dec),
            "amount_includes_vat": amount_includes_vat,
            "vat_rate_percent": _dec(vat_rate),
            "withholding_type": withholding_type,
            "withholding_basis": withholding_basis,
            "rounding": rounding,
            "truncate_to_10_won": truncate_to_10_won,
        },
        "invoice": {
            "supply_amount": _dec(supply),
            "vat_amount": _dec(vat),
            "invoice_total": _dec(total),
            "vat_rate_percent": _dec(vat_rate),
            "supply_amount_formatted": _fmt_won(supply),
            "vat_amount_formatted": _fmt_won(vat),
            "invoice_total_formatted": _fmt_won(total),
        },
        "withholding": {
            "type": withholding_type,
            "label": label_ko,
            "label_en": label_en,
            "rate_percent": _dec(effective_rate),
            "basis": withholding_basis,
            "basis_amount": _dec(basis),
            "income_tax": _dec(income_tax),
            "local_income_tax": _dec(local_tax),
            "total_withholding": _dec(withholding_total),
            "total_withholding_formatted": _fmt_won(withholding_total),
        },
        "payout": {
            "amount_payable": _dec(payout),
            "amount_payable_formatted": _fmt_won(payout),
            "effective_withholding_percent_of_invoice_total": _dec(effective_on_total),
            "total_tax_and_withholding": _dec(total_tax),
            "total_tax_and_withholding_formatted": _fmt_won(total_tax),
        },
        "settlement_table": table,
        "notes": notes,
    }

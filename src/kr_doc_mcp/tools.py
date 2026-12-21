"""MCP tool definitions for kr-doc-mcp.

Each function is pure Python (no FastMCP import) so it can be unit-tested directly.
All tools return a JSON-serialisable dict. On invalid input they return
``{"ok": False, "error": {"code": "...", "message": "..."}}`` instead of raising.
"""

from __future__ import annotations

from typing import Any

from . import holidays as _holidays
from . import hwpx as _hwpx
from . import taxes as _taxes

__all__ = [
    "parse_hwpx_to_markdown",
    "kr_business_days_calc",
    "kr_vat_and_withholding_calc",
]


def parse_hwpx_to_markdown(
    file_path: str | None = None,
    base64_data: str | None = None,
    filename: str | None = None,
    include_metadata: bool = True,
    include_tables: bool = True,
    include_images: bool = True,
    max_chars: int = 100000,
) -> dict[str, Any]:
    """Parse a Korean HWPX (.hwpx, Hancom Office Hangul / OWPML) document into clean Markdown.

    HWPX is a ZIP-based OWPML package that generic PDF/Office converters and LLMs cannot
    read directly. This tool unpacks the XML body in memory and returns structured text,
    GitHub-flavoured Markdown tables (merged cells preserved as empty spanned cells),
    headings (from Hangul style / outline levels) and document metadata.

    Provide EXACTLY ONE of:
      * base64_data — base64 (or data: URL) of the .hwpx bytes. Use this on hosted/remote
        servers (recommended: MCPize hosting has no access to your local disk).
      * file_path   — a path readable by the server process. Disabled by default so a
        remote caller cannot read server files; enable it for local/stdio use by setting
        the environment variable KR_DOC_MCP_ALLOW_FILE_PATH=1.

    Args:
        file_path: Local path to a .hwpx file (local use only; opt-in via
            KR_DOC_MCP_ALLOW_FILE_PATH=1).
        base64_data: Base64-encoded .hwpx bytes, or a "data:...;base64,..." URL.
        filename: Optional original filename to echo in the result.
        include_metadata: Include title/creator/dates from Contents/content.hpf (default true).
        include_tables: Render tables as Markdown tables (false = plain text rows).
        include_images: Emit Markdown placeholders for embedded pictures (default true).
        max_chars: Maximum Markdown characters returned (default 100000; values above
            1000000, and 0, are capped at 1000000).

    Returns:
        Dictionary with ok=true, markdown, metadata, stats {sections, paragraphs,
        headings, tables, table_rows, images, characters, truncated} and warnings.
        On failure: {"ok": false, "error": {"code", "message"}} with codes such as
        INVALID_HWPX, ENCRYPTED_HWPX, INPUT_TOO_LARGE, ZIP_SAFETY, UNSAFE_XML,
        NOT_FOUND, INVALID_ARGUMENT.

    Example:
        parse_hwpx_to_markdown(base64_data="UEsDBBQ...", filename="contract.hwpx")
    """
    return _hwpx.parse_hwpx_to_markdown(
        file_path=file_path,
        base64_data=base64_data,
        filename=filename,
        include_metadata=bool(include_metadata),
        include_tables=bool(include_tables),
        include_images=bool(include_images),
        max_chars=max_chars,
    )


def kr_business_days_calc(
    mode: str = "add",
    start_date: str | None = None,
    days: int | None = None,
    end_date: str | None = None,
    year: int | None = None,
    include_saturday: bool = False,
    extra_holidays: list[str] | None = None,
    extra_working_days: list[str] | None = None,
    include_steps: bool = True,
) -> dict[str, Any]:
    """Korean business-day / deadline calculator with official public holidays 2024-2035.

    Uses the Korean public holiday law (관공서의 공휴일에 관한 규정, amended 2026-04-30):
    lunar holidays (Seollal / Buddha's Birthday / Chuseok), national days incl. 제헌절 and
    노동절 (from 2026), election days, temporary holidays, AND automatic substitute
    holidays (대체공휴일) with the exact legal rules (e.g. Chuseok/Seollal only get a
    substitute when overlapping a Sunday; 1/1 and 현충일 never do). An LLM cannot compute
    this reliably from memory — this tool does.

    Modes:
      * "add" (default): move `days` business days from `start_date`.
        start_date is day 0; days>0 moves forward, days<0 backward. Requires `days`.
      * "between": signed number of business days after `start_date` up to and including
        `end_date` (negative if end_date < start_date). Requires `end_date`.
      * "holidays": list the full official holiday calendar for `year` (or start_date's year).

    Dates must be "YYYY-MM-DD". Supported years: 2024-2035 (lunar dates for 2028+ are
    provisional until the yearly official notice; future election/temporary holidays are
    added when announced).

    Args:
        mode: "add" | "between" | "holidays" (default "add").
        start_date: Base date in YYYY-MM-DD (required for add/between).
        days: Number of business days to add (can be negative); required for mode="add".
        end_date: End date YYYY-MM-DD for mode="between".
        year: Calendar year for mode="holidays".
        include_saturday: Treat Saturdays as business days when true (default false).
        extra_holidays: Extra non-business dates (company holidays), list of YYYY-MM-DD.
        extra_working_days: Dates to force as business days (e.g. make-up workdays).
        include_steps: Include the day-by-day traversal (default true, capped at 250 steps).

    Returns:
        ok=true result with result_date (+ weekday), skipped non-business days with
        reasons (weekend/public_holiday/substitute_holiday/election_day/temporary_holiday/
        extra_holiday), conventions and data_as_of. On invalid input:
        {"ok": false, "error": {"code", "message"}} with codes such as INVALID_ARGUMENT,
        INVALID_DATE, YEAR_OUT_OF_RANGE, RANGE_TOO_LARGE.

    Examples:
        kr_business_days_calc(mode="add", start_date="2026-12-24", days=1) -> 2026-12-28 (Mon)
        kr_business_days_calc(mode="add", start_date="2027-04-28", days=3)
        kr_business_days_calc(mode="between", start_date="2026-01-01", end_date="2026-12-31")
        kr_business_days_calc(mode="holidays", year=2027)
    """
    try:
        return _holidays.business_days_calc(
            start_date or "",
            mode=mode,
            days=days,
            end_date=end_date,
            year=year,
            include_saturday=bool(include_saturday),
            extra_holidays=extra_holidays,
            extra_working_days=extra_working_days,
            include_steps=bool(include_steps),
        )
    except _holidays.HolidayDataError as exc:
        return {"ok": False, "error": {"code": exc.code, "message": exc.message}}


def kr_vat_and_withholding_calc(
    amount: str | float | int,
    amount_includes_vat: bool = False,
    vat_rate_percent: str | float | int = 10,
    withholding_type: str = "freelancer_3_3",
    withholding_rate_percent: str | float | int | None = None,
    withholding_basis: str = "supply",
    rounding: str = "half_up",
    truncate_to_10_won: bool = False,
) -> dict[str, Any]:
    """Korean VAT (10%) + withholding tax (3.3% freelancer) settlement calculator.

    Produces an exact Decimal-based settlement table (Korean invoice style):
    공급가액 → 부가가치세 10% → 청구 합계 → 원천징수 (사업소득세 3% + 지방소득세 0.3%,
    or 기타소득 8.8%, or custom) → 실지급액. Handles VAT-inclusive amounts by reverse
    calculation and lets you choose the withholding basis.

    Args:
        amount: Amount in KRW (number or numeric string; commas allowed).
        amount_includes_vat: False if `amount` is supply amount (VAT 별도, default);
            True if `amount` already includes 10% VAT (VAT 포함).
        vat_rate_percent: VAT rate, default 10.
        withholding_type: "freelancer_3_3" (default, 사업소득 3% + 지방세 0.3%),
            "other_income_8_8" (8.8% effective rate on gross for other income with 60%
            deemed expenses such as manuscripts or one-off lectures; general other
            income without deemed expenses is 20% + 2% = 22% — use "custom" with
            withholding_rate_percent=22), "none", or "custom".
        withholding_rate_percent: Total withholding rate (%) used when
            withholding_type="custom".
        withholding_basis: "supply" (withhold on 공급가액, default & standard for
            freelancers) or "total" (withhold on the VAT-inclusive invoice total).
        rounding: Won rounding: "half_up" (default), "floor", or "ceil".
        truncate_to_10_won: Floor computed tax amounts to 10-won units (common payroll
            practice; default false).

    Returns:
        ok=true with invoice {supply_amount, vat_amount, invoice_total},
        withholding {income_tax, local_income_tax, total_withholding, rate_percent},
        payout {amount_payable, effective_withholding_percent_of_invoice_total},
        a Korean settlement_table and notes (unrounded Decimal strings + formatted).
        On failure: {"ok": false, "error": {"code", "message"}}.

    Examples:
        kr_vat_and_withholding_calc(amount=1000000)
        kr_vat_and_withholding_calc(amount=1100000, amount_includes_vat=True)
        kr_vat_and_withholding_calc(amount=3300000, withholding_type="none")
        kr_vat_and_withholding_calc(amount=1000000, withholding_type="custom",
                                    withholding_rate_percent=4.4)
    """
    try:
        return _taxes.calc_vat_and_withholding(
            amount,
            amount_includes_vat=bool(amount_includes_vat),
            vat_rate_percent=vat_rate_percent,
            withholding_type=withholding_type,
            withholding_rate_percent=withholding_rate_percent,
            withholding_basis=withholding_basis,
            rounding=rounding,
            truncate_to_10_won=bool(truncate_to_10_won),
        )
    except _taxes.TaxCalcError as exc:
        return {"ok": False, "error": {"code": exc.code, "message": exc.message}}

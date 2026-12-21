"""Tests for the Korean public-holiday calendar and business-day calculator.

The expected substitute-holiday dates below were checked against the official
calendar (KASI 특일 정보 / 우주항공청 월력요항 / 「관공서의 공휴일에 관한 규정」).
"""

from __future__ import annotations

import pytest

from kr_doc_mcp.holidays import (
    DATA_AS_OF,
    MAX_YEAR,
    MIN_YEAR,
    HolidayDataError,
    business_days_calc,
    holidays_for_year,
)
from kr_doc_mcp.tools import kr_business_days_calc as tool_business_days_calc


def substitute_dates(year: int) -> list[str]:
    return [h.day.isoformat() for h in holidays_for_year(year) if h.kind == "substitute"]


def holiday_dates(year: int) -> dict[str, str]:
    return {h.day.isoformat(): h.name for h in holidays_for_year(year)}


class TestOfficialSubstituteHolidays:
    @pytest.mark.parametrize(
        ("year", "expected"),
        [
            (2024, ["2024-02-12", "2024-05-06"]),
            (2025, ["2025-03-03", "2025-05-06", "2025-10-08"]),
            (2026, ["2026-03-02", "2026-05-25", "2026-08-17", "2026-10-05"]),
            (
                2027,
                [
                    "2027-02-09", "2027-05-03", "2027-07-19", "2027-08-16",
                    "2027-10-04", "2027-10-11", "2027-12-27",
                ],
            ),
            (2028, ["2028-10-05"]),
        ],
    )
    def test_substitutes(self, year, expected):
        assert substitute_dates(year) == expected

    def test_2026_official_list(self):
        cal = holiday_dates(2026)
        for iso, name in {
            "2026-01-01": "1월 1일(신정)",
            "2026-02-16": "설날 전날",
            "2026-02-17": "설날",
            "2026-02-18": "설날 다음 날",
            "2026-03-01": "삼일절",
            "2026-03-02": "대체공휴일(삼일절)",
            "2026-05-01": "노동절",
            "2026-05-05": "어린이날",
            "2026-05-24": "부처님오신날",
            "2026-05-25": "대체공휴일(부처님오신날)",
            "2026-06-03": "제9회 전국동시지방선거 선거일",
            "2026-06-06": "현충일",
            "2026-07-17": "제헌절",
            "2026-08-15": "광복절",
            "2026-08-17": "대체공휴일(광복절)",
            "2026-09-24": "추석 전날",
            "2026-09-25": "추석",
            "2026-09-26": "추석 다음 날",
            "2026-10-03": "개천절",
            "2026-10-05": "대체공휴일(개천절)",
            "2026-10-09": "한글날",
            "2026-12-25": "기독탄신일(성탄절)",
        }.items():
            assert cal[iso] == name
        assert len(cal) == 22

    def test_2027_official_list(self):
        cal = holiday_dates(2027)
        assert cal["2027-02-09"] == "대체공휴일(설날 연휴)"
        assert cal["2027-05-03"] == "대체공휴일(노동절)"
        assert cal["2027-07-19"] == "대체공휴일(제헌절)"
        assert cal["2027-12-27"] == "대체공휴일(기독탄신일(성탄절))"
        assert len(cal) == 24

    def test_2028_chuseok_and_constitution_day_overlap(self):
        cal = holiday_dates(2028)
        assert cal["2028-10-03"] == "개천절 · 추석"
        assert cal["2028-10-05"] == "대체공휴일(개천절 · 추석 연휴)"
        assert cal["2028-04-12"] == "제23대 국회의원 선거일"
        assert len(substitute_dates(2028)) == 1

    def test_labor_day_and_constitution_day_only_from_2026(self):
        assert "2025-05-01" not in holiday_dates(2025)
        assert "2025-07-17" not in holiday_dates(2025)
        assert holiday_dates(2026)["2026-05-01"] == "노동절"
        assert holiday_dates(2026)["2026-07-17"] == "제헌절"


class TestSubstituteRules:
    def test_no_substitute_for_saturday_only_block(self):
        # 2026 Chuseok block: Thu/Fri/Sat -> Saturday overlap does NOT create a substitute
        cal = holiday_dates(2026)
        assert "2026-09-26" in cal
        assert "2026-09-28" not in cal

    def test_new_year_and_memorial_day_never_substituted(self):
        # 2028-01-01 is Saturday; 2027-06-06 is Sunday -> neither gets a substitute
        assert "2028-01-03" not in holiday_dates(2028)
        cal2027 = holiday_dates(2027)
        assert cal2027["2027-06-06"] == "현충일"
        assert "2027-06-07" not in cal2027

    def test_overlapping_holidays_yield_one_substitute(self):
        cal = holiday_dates(2025)
        assert cal["2025-05-05"] == "부처님오신날 · 어린이날"
        assert cal["2025-05-06"].startswith("대체공휴일(")
        assert "2025-05-07" not in cal

    def test_temporary_and_election_days(self):
        assert holiday_dates(2024)["2024-10-01"] == "임시공휴일(국군의 날)"
        assert holiday_dates(2024)["2024-04-10"] == "제22대 국회의원 선거일"
        assert holiday_dates(2025)["2025-01-27"] == "임시공휴일(설 연휴)"
        assert holiday_dates(2025)["2025-06-03"] == "제21대 대통령 선거일"
        # temporary/election days never generate substitutes themselves
        assert "2024-10-02" not in holiday_dates(2024)
        assert "2024-04-11" not in holiday_dates(2024)


class TestAddMode:
    def test_skips_christmas_and_weekend(self):
        res = business_days_calc("2026-12-24", mode="add", days=1)
        assert res["ok"] is True
        assert res["result_date"] == "2026-12-28"
        assert res["result_weekday_ko"] == "월"
        reasons = {s["date"]: s["reason"] for s in res["non_business_days_skipped"]}
        assert reasons == {
            "2026-12-25": "public_holiday",
            "2026-12-26": "weekend_saturday",
            "2026-12-27": "weekend_sunday",
        }

    def test_year_boundary(self):
        assert business_days_calc("2026-12-31", mode="add", days=1)["result_date"] == "2027-01-04"
        assert business_days_calc("2027-01-04", mode="add", days=-1)["result_date"] == "2026-12-31"

    def test_seollal_block(self):
        # 2026-02-13 Friday + 1 business day -> 2/16-18 are holidays, 2/19 Thursday
        res = business_days_calc("2026-02-13", mode="add", days=1)
        assert res["result_date"] == "2026-02-19"
        skipped = [s["date"] for s in res["non_business_days_skipped"]]
        assert skipped == ["2026-02-14", "2026-02-15", "2026-02-16", "2026-02-17", "2026-02-18"]

    def test_uses_substitute_holiday(self):
        # 2026-05-22 Friday + 1 -> 5/23 Sat, 5/24 Sun (Buddha), 5/25 substitute -> 5/26 Tue
        res = business_days_calc("2026-05-22", mode="add", days=1)
        assert res["result_date"] == "2026-05-26"
        sub = [s for s in res["non_business_days_skipped"] if s["reason"] == "substitute_holiday"]
        assert sub[0]["date"] == "2026-05-25"

    def test_election_day_skipped(self):
        # 2026-06-02 Tue + 1 -> 6/3 election day -> 6/4 Thu
        res = business_days_calc("2026-06-02", mode="add", days=1)
        assert res["result_date"] == "2026-06-04"
        assert res["non_business_days_skipped"][0]["reason"] == "election_day"

    def test_zero_days_returns_start(self):
        res = business_days_calc("2026-12-25", mode="add", days=0)
        assert res["result_date"] == "2026-12-25"
        assert res["steps"] == []

    def test_include_saturday(self):
        res = business_days_calc("2026-12-24", mode="add", days=1, include_saturday=True)
        assert res["result_date"] == "2026-12-26"

    def test_extra_holidays_and_working_days(self):
        res = business_days_calc(
            "2026-12-24", mode="add", days=1, extra_holidays=["2026-12-28"]
        )
        assert res["result_date"] == "2026-12-29"
        res = business_days_calc(
            "2026-12-24", mode="add", days=1, extra_working_days=["2026-12-26"]
        )
        assert res["result_date"] == "2026-12-26"
        assert res["steps"][-1]["reason"] == "extra_working_day"

    def test_long_add_and_traversal_cap(self):
        res = business_days_calc("2026-01-02", mode="add", days=250, include_steps=False)
        assert res["ok"] is True
        assert "steps" not in res
        assert res["result_date"] > "2026-12-31"


class TestBetweenMode:
    def test_2026_business_days_match_official_245(self):
        res = business_days_calc("2026-01-01", mode="between", end_date="2026-12-31")
        assert res["ok"] is True
        assert res["business_days"] == 245
        assert res["calendar_days"] == 364

    def test_2027_business_days(self):
        res = business_days_calc("2027-01-01", mode="between", end_date="2027-12-31")
        assert res["business_days"] == 246

    def test_negative_when_end_before_start(self):
        fwd = business_days_calc("2026-12-24", mode="between", end_date="2026-12-31")
        bwd = business_days_calc("2026-12-31", mode="between", end_date="2026-12-24")
        assert fwd["business_days"] == 4  # 12/28,29,30,31
        assert bwd["business_days"] == -4

    def test_same_day_is_zero(self):
        res = business_days_calc("2026-06-03", mode="between", end_date="2026-06-03")
        assert res["business_days"] == 0

    def test_include_saturday_between(self):
        res = business_days_calc(
            "2026-12-24", mode="between", end_date="2026-12-31", include_saturday=True
        )
        assert res["business_days"] == 5  # 12/26 Sat, 12/28, 29, 30, 31


class TestHolidaysMode:
    def test_holidays_mode_2027(self):
        res = business_days_calc("", mode="holidays", year=2027)
        assert res["ok"] is True
        assert res["count"] == 24
        assert res["count_by_kind"]["substitute"] == 7
        assert res["count_by_kind"]["public"] == 17
        first = res["holidays"][0]
        assert first["date"] == "2027-01-01"
        assert first["weekday_ko"] == "금"
        assert res["data_as_of"] == DATA_AS_OF

    def test_holidays_mode_uses_start_date_year(self):
        res = business_days_calc("2026-05-01", mode="holidays")
        assert res["year"] == 2026
        assert res["count"] == 22

    def test_supported_range(self):
        assert (MIN_YEAR, MAX_YEAR) == (2024, 2035)
        for year in range(MIN_YEAR, MAX_YEAR + 1):
            items = holidays_for_year(year)
            assert len(items) >= 17
            assert all(h.name for h in items)


class TestErrors:
    def test_year_out_of_range(self):
        res = tool_business_days_calc(mode="add", start_date="2023-12-29", days=1)
        assert res["ok"] is False
        assert res["error"]["code"] == "YEAR_OUT_OF_RANGE"

    def test_result_out_of_range(self):
        res = tool_business_days_calc(mode="add", start_date="2035-12-30", days=5)
        assert res["ok"] is False
        assert res["error"]["code"] == "YEAR_OUT_OF_RANGE"

    @pytest.mark.parametrize("bad", ["2026-2-3", "20261201", "2026-13-01", "2026-02-30", "abc", ""])
    def test_invalid_dates(self, bad):
        res = tool_business_days_calc(mode="add", start_date=bad, days=1)
        assert res["ok"] is False
        assert res["error"]["code"] == "INVALID_DATE"

    def test_missing_days(self):
        res = tool_business_days_calc(mode="add", start_date="2026-12-24")
        assert res["ok"] is False
        assert res["error"]["code"] == "INVALID_ARGUMENT"

    def test_missing_end_date(self):
        res = tool_business_days_calc(mode="between", start_date="2026-12-24")
        assert res["ok"] is False
        assert res["error"]["code"] == "INVALID_ARGUMENT"

    def test_days_too_large(self):
        res = tool_business_days_calc(mode="add", start_date="2026-12-24", days=5000)
        assert res["ok"] is False
        assert res["error"]["code"] == "INVALID_ARGUMENT"

    def test_bool_days_rejected(self):
        res = tool_business_days_calc(mode="add", start_date="2026-12-24", days=True)  # type: ignore[arg-type]
        assert res["ok"] is False

    def test_conflicting_extra_lists(self):
        res = tool_business_days_calc(
            mode="add",
            start_date="2026-12-24",
            days=1,
            extra_holidays=["2026-12-28"],
            extra_working_days=["2026-12-28"],
        )
        assert res["ok"] is False
        assert res["error"]["code"] == "INVALID_ARGUMENT"

    def test_invalid_mode(self):
        res = tool_business_days_calc(mode="subtract", start_date="2026-12-24", days=1)
        assert res["ok"] is False
        assert res["error"]["code"] == "INVALID_ARGUMENT"

    def test_core_raises(self):
        with pytest.raises(HolidayDataError):
            holidays_for_year(1999)
        with pytest.raises(HolidayDataError):
            business_days_calc("2023-12-29", mode="add", days=1)

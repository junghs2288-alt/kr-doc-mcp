"""Korean public-holiday calendar and business-day arithmetic.

Legal basis
-----------
* 「공휴일에 관한 법률」 제2조·제3조
* 「관공서의 공휴일에 관한 규정」 (대통령령 제36290호, 2026-04-30 일부개정,
  시행 2026-05-01 / 제2조 제2호 개정분 2026-05-11) 제2조(공휴일), 제3조(대체공휴일)

Rules implemented (as of 2026-12-21)
------------------------------------
Fixed / lunar public holidays (제2조):
  1.1 신정, 설날 연휴(음 12/30~1/2), 부처님오신날(음 4/8), 노동절(5/1, from 2026),
  어린이날(5/5), 현충일(6/6), 추석 연휴(음 8/14~8/16), 기독탄신일(12/25),
  국경일(3/1, 7/17 제헌절 from 2026, 8/15, 10/3, 10/9),
  임기만료 선거일, 임시공휴일.

Substitute holidays (제3조):
  * 국경일·부처님오신날·노동절·어린이날·기독탄신일: when on Sat/Sun or overlapping
    another holiday on a weekday.
  * 설날·추석 연휴: when overlapping a Sunday or another holiday on a weekday
    (overlapping only a Saturday does NOT create a substitute).
  * 1/1 and 현충일 never get a substitute.
  * The substitute is the first non-holiday weekday after the holiday; substitutes
    that collide are pushed to the next non-holiday (제3조 ②③).

Lunar anchors (solar dates) are taken from the Korean Astronomy and Space Science
Institute (KASI) lunar tables / monthly calendar notices (월력요항).  2028+ dates
are provisional until the official notice for the year is published.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from functools import cache

MIN_YEAR = 2024
MAX_YEAR = 2035
DATA_AS_OF = "2026-12-21"

WEEKDAY_KO = ("월", "화", "수", "목", "금", "토", "일")
WEEKDAY_EN = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")

# Solar date of the main lunar day (설날 = 음력 1/1, 부처님오신날 = 음력 4/8, 추석 = 음력 8/15)
LUNAR_ANCHORS: dict[int, dict[str, str]] = {
    2024: {"seollal": "2024-02-10", "buddha": "2024-05-15", "chuseok": "2024-09-17"},
    2025: {"seollal": "2025-01-29", "buddha": "2025-05-05", "chuseok": "2025-10-06"},
    2026: {"seollal": "2026-02-17", "buddha": "2026-05-24", "chuseok": "2026-09-25"},
    2027: {"seollal": "2027-02-07", "buddha": "2027-05-13", "chuseok": "2027-09-15"},
    2028: {"seollal": "2028-01-27", "buddha": "2028-05-02", "chuseok": "2028-10-03"},
    2029: {"seollal": "2029-02-13", "buddha": "2029-05-20", "chuseok": "2029-09-22"},
    2030: {"seollal": "2030-02-03", "buddha": "2030-05-09", "chuseok": "2030-09-12"},
    2031: {"seollal": "2031-01-23", "buddha": "2031-05-28", "chuseok": "2031-10-01"},
    2032: {"seollal": "2032-02-11", "buddha": "2032-05-16", "chuseok": "2032-09-19"},
    2033: {"seollal": "2033-01-31", "buddha": "2033-05-06", "chuseok": "2033-09-08"},
    2034: {"seollal": "2034-02-19", "buddha": "2034-05-25", "chuseok": "2034-09-27"},
    2035: {"seollal": "2035-02-08", "buddha": "2035-05-15", "chuseok": "2035-09-16"},
}

# 임기만료에 의한 선거일 (공직선거법 제34조) — known/announced elections
ELECTION_DAYS: dict[str, str] = {
    "2024-04-10": "제22대 국회의원 선거일",
    "2025-06-03": "제21대 대통령 선거일",
    "2026-06-03": "제9회 전국동시지방선거 선거일",
    "2028-04-12": "제23대 국회의원 선거일",
}

# 임시공휴일 (정부 지정, 관보 공고 기준)
TEMPORARY_HOLIDAYS: dict[str, str] = {
    "2024-10-01": "임시공휴일(국군의 날)",
    "2025-01-27": "임시공휴일(설 연휴)",
}

KIND_KO = {
    "public": "공휴일",
    "substitute": "대체공휴일",
    "election": "선거일",
    "temporary": "임시공휴일",
}


class HolidayDataError(ValueError):
    """Raised when a requested year is outside the embedded legal calendar."""

    def __init__(self, message: str, code: str = "YEAR_OUT_OF_RANGE") -> None:
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass(frozen=True)
class Holiday:
    day: date
    name: str
    kind: str  # public | substitute | election | temporary
    legal_ref: str

    def to_dict(self) -> dict[str, str]:
        return {
            "date": self.day.isoformat(),
            "weekday": WEEKDAY_EN[self.day.weekday()],
            "weekday_ko": WEEKDAY_KO[self.day.weekday()],
            "name": self.name,
            "kind": self.kind,
            "kind_ko": KIND_KO[self.kind],
            "legal_ref": self.legal_ref,
        }


# category used internally for substitute-holiday rules
#   national : 국경일 (3/1, 7/17, 8/15, 10/3, 10/9)     -> substitute on Sat/Sun/overlap
#   fixed    : 부처님오신날, 노동절, 어린이날, 성탄절     -> substitute on Sat/Sun/overlap
#   block    : 설날 연휴, 추석 연휴                       -> substitute on Sun/overlap only
#   none     : 신정, 현충일                               -> never substituted
#   election / temporary                                  -> not part of 제3조 substitution
_FIXED = "national"
_FIXED2 = "fixed"


@cache
def holidays_for_year(year: int) -> tuple[Holiday, ...]:
    """Return all Korean public holidays (incl. substitutes, elections, temporary) for a year."""
    if year < MIN_YEAR or year > MAX_YEAR:
        raise HolidayDataError(
            f"Supported years are {MIN_YEAR}-{MAX_YEAR}; got {year}.",
        )

    anchors = LUNAR_ANCHORS[year]
    seollal = date.fromisoformat(anchors["seollal"])
    buddha = date.fromisoformat(anchors["buddha"])
    chuseok = date.fromisoformat(anchors["chuseok"])

    # date -> list of (name, category, legal_ref)
    base: dict[date, list[tuple[str, str, str]]] = {}

    def add(d: date, name: str, category: str, ref: str) -> None:
        base.setdefault(d, []).append((name, category, ref))

    # 제2조 제2호 국경일
    add(date(year, 3, 1), "삼일절", _FIXED, "제2조 제2호")
    if year >= 2026:  # 제헌절 restored as a public holiday on 2026-05-11
        add(date(year, 7, 17), "제헌절", _FIXED, "제2조 제2호")
    add(date(year, 8, 15), "광복절", _FIXED, "제2조 제2호")
    add(date(year, 10, 3), "개천절", _FIXED, "제2조 제2호")
    add(date(year, 10, 9), "한글날", _FIXED, "제2조 제2호")

    # 제2조 제3호 신정
    add(date(year, 1, 1), "1월 1일(신정)", "none", "제2조 제3호")

    # 제2조 제4호 설날 연휴
    for offset, label in ((-1, "설날 전날"), (0, "설날"), (1, "설날 다음 날")):
        add(seollal + timedelta(days=offset), label, "block", "제2조 제4호")

    # 제2조 제5호 부처님오신날
    add(buddha, "부처님오신날", _FIXED2, "제2조 제5호")

    # 제2조 제6호 노동절 (2026-05-01 시행)
    if year >= 2026:
        add(date(year, 5, 1), "노동절", _FIXED2, "제2조 제6호")

    # 제2조 제7호 어린이날
    add(date(year, 5, 5), "어린이날", _FIXED2, "제2조 제7호")

    # 제2조 제8호 현충일
    add(date(year, 6, 6), "현충일", "none", "제2조 제8호")

    # 제2조 제9호 추석 연휴
    for offset, label in ((-1, "추석 전날"), (0, "추석"), (1, "추석 다음 날")):
        add(chuseok + timedelta(days=offset), label, "block", "제2조 제9호")

    # 제2조 제10호 기독탄신일
    add(date(year, 12, 25), "기독탄신일(성탄절)", _FIXED2, "제2조 제10호")

    # 제2조 제10호의2 선거일 / 제11호 임시공휴일
    for iso, name in ELECTION_DAYS.items():
        d = date.fromisoformat(iso)
        if d.year == year:
            add(d, name, "election", "제2조 제10호의2")
    for iso, name in TEMPORARY_HOLIDAYS.items():
        d = date.fromisoformat(iso)
        if d.year == year:
            add(d, name, "temporary", "제2조 제11호")

    # ---- 제3조 대체공휴일 ------------------------------------------------
    triggers: dict[date, str] = {}
    for d in sorted(base):
        items = base[d]
        if d.weekday() == 6:  # Sunday
            names = [_trigger_name(name, cat) for name, cat, _ in items if cat != "none"
                     and cat not in ("election", "temporary")]
            if names:
                triggers[d] = " · ".join(_dedupe(names))
        elif d.weekday() == 5:  # Saturday — only national/fixed holidays
            names = [_trigger_name(name, cat) for name, cat, _ in items
                     if cat in (_FIXED, _FIXED2)]
            if names:
                triggers[d] = " · ".join(_dedupe(names))
        else:  # weekday — overlapping statutory holidays (제2조 제2호~제10호)
            statutory = [(name, cat) for name, cat, _ in items
                         if cat not in ("election", "temporary")]
            if len(statutory) >= 2:
                names = [_trigger_name(name, cat) for name, cat in statutory if cat != "none"]
                if names:
                    triggers[d] = " · ".join(_dedupe(names))

    taken: set[date] = set(base.keys())
    substitutes: dict[date, Holiday] = {}
    for trigger_day in sorted(triggers):
        candidate = trigger_day + timedelta(days=1)
        # A substitute landing on Sat/Sun or another holiday is pushed forward (제3조 ②③)
        while candidate.weekday() >= 5 or candidate in taken:
            candidate += timedelta(days=1)
        taken.add(candidate)
        substitutes[candidate] = Holiday(
            day=candidate,
            name=f"대체공휴일({triggers[trigger_day]})",
            kind="substitute",
            legal_ref="제3조",
        )

    merged: dict[date, Holiday] = {}
    for d, items in base.items():
        kind = "public"
        for _, cat, _ in items:
            if cat == "temporary":
                kind = "temporary"
                break
            if cat == "election":
                kind = "election"
        refs = " / ".join(dict.fromkeys(ref for _, _, ref in items))
        merged[d] = Holiday(
            day=d,
            name=" · ".join(dict.fromkeys(name for name, _, _ in items)),
            kind=kind,
            legal_ref=refs,
        )
    merged.update(substitutes)

    return tuple(merged[d] for d in sorted(merged))


def _dedupe(names: list[str]) -> list[str]:
    return list(dict.fromkeys(names))


def _trigger_name(name: str, category: str) -> str:
    if category == "block":
        return "설날 연휴" if name.startswith("설날") else "추석 연휴"
    return name


def holiday_map(start_year: int, end_year: int) -> dict[date, Holiday]:
    """Holiday lookup map covering [start_year, end_year] inclusive."""
    out: dict[date, Holiday] = {}
    for y in range(start_year, end_year + 1):
        for h in holidays_for_year(y):
            out[h.day] = h
    return out


# ---------------------------------------------------------------------------
# Business-day calculation
# ---------------------------------------------------------------------------

def parse_iso_date(value: str) -> date:
    """Strictly parse YYYY-MM-DD (rejects 20261221, 2026-1-1, datetimes...)."""
    if not isinstance(value, str) or len(value) != 10 or value[4] != "-" or value[7] != "-":
        raise HolidayDataError(
            f"Dates must use YYYY-MM-DD format; got {value!r}.", code="INVALID_DATE"
        )
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise HolidayDataError(
            f"Invalid calendar date {value!r}: {exc}", code="INVALID_DATE"
        ) from exc


def day_kind(
    d: date,
    *,
    holiday_by_day: dict[date, Holiday],
    include_saturday: bool = False,
    extra_holidays: frozenset[date] = frozenset(),
    extra_working_days: frozenset[date] = frozenset(),
) -> tuple[bool, str, str | None]:
    """Return (is_business_day, reason_code, label)."""
    if d in extra_working_days:
        return True, "extra_working_day", "추가 영업일"
    if d in extra_holidays:
        return False, "extra_holiday", "지정 휴일"
    wd = d.weekday()
    if wd == 6:
        return False, "weekend_sunday", "일요일"
    hol = holiday_by_day.get(d)
    if hol is not None:
        reason = {
            "public": "public_holiday",
            "substitute": "substitute_holiday",
            "election": "election_day",
            "temporary": "temporary_holiday",
        }[hol.kind]
        return False, reason, hol.name
    if wd == 5 and not include_saturday:
        return False, "weekend_saturday", "토요일"
    return True, "business_day", None


def business_days_calc(
    start_date: str,
    *,
    mode: str = "add",
    days: int | None = None,
    end_date: str | None = None,
    year: int | None = None,
    include_saturday: bool = False,
    extra_holidays: list[str] | None = None,
    extra_working_days: list[str] | None = None,
    include_steps: bool = True,
) -> dict:
    """Core business-day calculator. Raises HolidayDataError on invalid input."""
    if mode not in ("add", "between", "holidays"):
        raise HolidayDataError(
            "mode must be 'add', 'between', or 'holidays'.", code="INVALID_ARGUMENT"
        )

    extra_off = frozenset(parse_iso_date(x) for x in (extra_holidays or []))
    extra_on = frozenset(parse_iso_date(x) for x in (extra_working_days or []))
    overlap = extra_off & extra_on
    if overlap:
        raise HolidayDataError(
            "Dates cannot be both extra_holidays and extra_working_days: "
            + ", ".join(sorted(d.isoformat() for d in overlap)),
            code="INVALID_ARGUMENT",
        )

    # ---- mode: holidays (yearly official calendar) ------------------------
    if mode == "holidays":
        target_year = year
        if target_year is None:
            target_year = parse_iso_date(start_date).year if start_date else date.today().year
        if not isinstance(target_year, int) or isinstance(target_year, bool):
            raise HolidayDataError("year must be an integer.", code="INVALID_ARGUMENT")
        cal = [h.to_dict() for h in holidays_for_year(target_year)]
        return {
            "ok": True,
            "mode": "holidays",
            "year": target_year,
            "holidays": cal,
            "count": len(cal),
            "count_by_kind": {
                k: sum(1 for h in cal if h["kind"] == k)
                for k in ("public", "substitute", "election", "temporary")
            },
            "data_as_of": DATA_AS_OF,
            "supported_years": [MIN_YEAR, MAX_YEAR],
            "notes": [
                "Sunday is a weekly public holiday and is not listed in the holiday array.",
                "2028+ dates and future election days are provisional until the official "
                "월력요항 (yearly calendar notice) is published.",
            ],
        }

    start = parse_iso_date(start_date)
    _check_year(start)

    # ---- mode: between ----------------------------------------------------
    if mode == "between":
        if not end_date:
            raise HolidayDataError(
                "end_date is required when mode='between'.", code="INVALID_ARGUMENT"
            )
        end = parse_iso_date(end_date)
        _check_year(end)
        span = abs((end - start).days)
        if span > 3660:
            raise HolidayDataError(
                "mode='between' supports at most 10 years (3660 days).", code="RANGE_TOO_LARGE"
            )
        sign = 1 if end >= start else -1
        hmap = holiday_map(min(start.year, end.year), max(start.year, end.year))
        steps: list[dict] = []
        skipped: list[dict] = []
        count = 0
        cur = start
        while cur != end:
            cur += timedelta(days=sign)
            ok, reason, label = day_kind(
                cur,
                holiday_by_day=hmap,
                include_saturday=include_saturday,
                extra_holidays=extra_off,
                extra_working_days=extra_on,
            )
            if ok:
                count += sign
            step = _step(cur, ok, reason, label)
            if include_steps and len(steps) < 250:
                steps.append(step)
            if not ok:
                skipped.append(step)
        result = {
            "ok": True,
            "mode": "between",
            "start_date": start.isoformat(),
            "end_date": end.isoformat(),
            "business_days": count,
            "calendar_days": (end - start).days,
            "include_saturday": include_saturday,
            "convention": (
                "Counts business days after start_date up to and including end_date "
                "(regardless of direction); negative when end_date < start_date."
            ),
            "non_business_days_skipped": skipped,
            "data_as_of": DATA_AS_OF,
            "supported_years": [MIN_YEAR, MAX_YEAR],
        }
        if include_steps:
            result["steps"] = steps
            if len(steps) == 250 and span > 250:
                result["steps_truncated"] = True
        return result

    # ---- mode: add --------------------------------------------------------
    if days is None or isinstance(days, bool) or not isinstance(days, int):
        raise HolidayDataError(
            "days (integer) is required when mode='add'.", code="INVALID_ARGUMENT"
        )
    if abs(days) > 2000:
        raise HolidayDataError(
            "days must be between -2000 and 2000.", code="INVALID_ARGUMENT"
        )

    sign = 1 if days >= 0 else -1
    remaining = abs(days)
    # pre-compute the necessary year window (with generous buffer)
    est_end = start + timedelta(days=sign * (abs(days) * 3 + 400 if days else 0))
    try:
        hmap = holiday_map(
            max(MIN_YEAR, min(start.year, est_end.year) - 1),
            min(MAX_YEAR, max(start.year, est_end.year) + 1),
        )
    except HolidayDataError:
        hmap = {}

    cur = start
    steps: list[dict] = []
    skipped: list[dict] = []
    traversed = 0
    max_traverse = 5000
    while remaining > 0:
        cur += timedelta(days=sign)
        traversed += 1
        if traversed > max_traverse:
            raise HolidayDataError(
                "Too many calendar days to traverse (>5000).", code="RANGE_TOO_LARGE"
            )
        if cur.year < MIN_YEAR or cur.year > MAX_YEAR:
            raise HolidayDataError(
                f"Result falls outside the supported calendar years ({MIN_YEAR}-{MAX_YEAR}).",
            )
        ok, reason, label = day_kind(
            cur,
            holiday_by_day=hmap,
            include_saturday=include_saturday,
            extra_holidays=extra_off,
            extra_working_days=extra_on,
        )
        if ok:
            remaining -= 1
        step = _step(cur, ok, reason, label)
        if include_steps and len(steps) < 250:
            steps.append(step)
        if not ok:
            skipped.append(step)

    offset = cur.weekday()
    result = {
        "ok": True,
        "mode": "add",
        "start_date": start.isoformat(),
        "business_days_to_add": days,
        "result_date": cur.isoformat(),
        "result_weekday": WEEKDAY_EN[offset],
        "result_weekday_ko": WEEKDAY_KO[offset],
        "include_saturday": include_saturday,
        "convention": (
            "start_date is day 0; the result is the Nth business day moving forward "
            "(days > 0) or backward (days < 0) from start_date. Weekends and Korean "
            "public holidays (incl. substitute holidays) are skipped."
        ),
        "non_business_days_skipped": skipped,
        "data_as_of": DATA_AS_OF,
        "supported_years": [MIN_YEAR, MAX_YEAR],
    }
    if include_steps:
        result["steps"] = steps
        if len(steps) == 250 and traversed > 250:
            result["steps_truncated"] = True
    return result


def _check_year(d: date) -> None:
    if d.year < MIN_YEAR or d.year > MAX_YEAR:
        raise HolidayDataError(
            f"Supported years are {MIN_YEAR}-{MAX_YEAR}; got {d.year}.",
        )


def _step(d: date, ok: bool, reason: str, label: str | None) -> dict:
    return {
        "date": d.isoformat(),
        "weekday": WEEKDAY_EN[d.weekday()],
        "weekday_ko": WEEKDAY_KO[d.weekday()],
        "business_day": ok,
        "reason": reason,
        "label": label,
    }

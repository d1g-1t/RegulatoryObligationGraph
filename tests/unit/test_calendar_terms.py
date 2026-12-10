from datetime import date, timedelta

import pytest
from hypothesis import given
from hypothesis import strategies as st

from obligation_graph.domain.calendar import has_decree, is_working_day, next_working_day, non_working_days
from obligation_graph.domain.terms import Term, Unit, add_months, raw_end, term_end

days = st.dates(min_value=date(2024, 1, 1), max_value=date(2028, 12, 31))


@pytest.mark.parametrize(
    ("day", "working"),
    [
        (date(2025, 11, 1), True),
        (date(2025, 11, 3), False),
        (date(2025, 5, 2), False),
        (date(2025, 5, 8), False),
        (date(2025, 6, 13), False),
        (date(2025, 2, 24), True),
        (date(2025, 3, 10), True),
        (date(2025, 12, 31), False),
        (date(2026, 1, 9), False),
        (date(2026, 1, 12), True),
        (date(2026, 3, 9), False),
        (date(2026, 5, 11), False),
        (date(2026, 12, 31), False),
        (date(2027, 2, 20), True),
        (date(2027, 2, 22), False),
        (date(2027, 2, 23), False),
        (date(2027, 3, 8), False),
        (date(2027, 5, 3), False),
        (date(2027, 5, 10), False),
        (date(2027, 6, 14), False),
        (date(2027, 11, 5), False),
        (date(2027, 12, 31), False),
        (date(2027, 1, 11), True),
    ],
)
def test_production_calendar(day: date, working: bool) -> None:
    assert is_working_day(day) is working


def test_years_without_decree_use_statutory_rules() -> None:
    assert not has_decree(2030)
    assert date(2030, 1, 7) in non_working_days(2030)
    assert date(2028, 1, 10) not in non_working_days(2028)


@given(days)
def test_next_working_day_is_minimal(day: date) -> None:
    result = next_working_day(day)
    assert result >= day
    assert is_working_day(result)
    probe = day
    while probe < result:
        assert not is_working_day(probe)
        probe += timedelta(days=1)


@given(days, st.integers(1, 400))
def test_calendar_days_term(day: date, n: int) -> None:
    term = Term(n, Unit.CALENDAR_DAYS)
    assert raw_end(day, term) - day == timedelta(days=n)
    end = term_end(day, term)
    assert end >= raw_end(day, term)
    assert is_working_day(end)


@given(days, st.integers(1, 60))
def test_working_days_term_counts_only_working_days(day: date, n: int) -> None:
    end = raw_end(day, Term(n, Unit.WORKING_DAYS))
    counted = sum(1 for i in range(1, (end - day).days + 1) if is_working_day(day + timedelta(days=i)))
    assert counted == n
    assert is_working_day(end)


@given(days, st.integers(1, 36))
def test_month_terms_follow_gk_192(day: date, months: int) -> None:
    end = add_months(day, months)
    assert (end.year - day.year) * 12 + end.month - day.month == months
    assert end.day <= day.day
    if end.day < day.day:
        assert (end + timedelta(days=1)).day == 1


def test_month_end_clamping() -> None:
    assert add_months(date(2026, 1, 31), 1) == date(2026, 2, 28)
    assert raw_end(date(2026, 1, 31), Term(1, Unit.QUARTERS)) == date(2026, 4, 30)
    assert raw_end(date(2024, 2, 29), Term(1, Unit.YEARS)) == date(2025, 2, 28)
    assert raw_end(date(2026, 1, 1), Term(2, Unit.WEEKS)) == date(2026, 1, 15)


def test_term_end_shifts_to_next_working_day() -> None:
    assert term_end(date(2026, 2, 27), Term(10, Unit.CALENDAR_DAYS)) == date(2026, 3, 10)


def test_term_must_be_positive() -> None:
    with pytest.raises(ValueError, match="положительным"):
        Term(0, Unit.CALENDAR_DAYS)

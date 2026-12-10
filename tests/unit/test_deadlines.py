from datetime import date

import pytest
from hypothesis import given
from hypothesis import strategies as st

from obligation_graph.domain.calendar import is_working_day
from obligation_graph.domain.deadlines import DueKind, DueRule, Period, next_due, occurrences
from obligation_graph.domain.terms import Term, Unit


def test_quarterly_report_by_30th_of_following_month() -> None:
    rule = DueRule(DueKind.PERIODIC, period=Period.QUARTER, day_of_following_month=30)
    found = occurrences(rule, date(2026, 1, 1), date(2026, 10, 16), count=3)
    assert [o.due for o in found] == [date(2026, 10, 30), date(2027, 2, 1), date(2027, 4, 30)]
    assert found[1].raw_due == date(2027, 1, 30)
    assert found[1].shifted
    assert found[0].period_start == date(2026, 7, 1)
    assert found[0].period_end == date(2026, 9, 30)


def test_periodic_respects_effective_date_and_month_end() -> None:
    rule = DueRule(DueKind.PERIODIC, period=Period.MONTH, day_of_following_month=31)
    found = occurrences(rule, date(2027, 1, 15), date(2026, 10, 1), count=2)
    assert found[0].period_start == date(2027, 1, 1)
    assert found[0].raw_due == date(2027, 2, 28)
    annual = DueRule(DueKind.PERIODIC, period=Period.YEAR, day_of_following_month=1, months_after_period=3)
    assert next_due(annual, None, date(2026, 10, 16)).raw_due == date(2027, 3, 1)
    half = DueRule(DueKind.PERIODIC, period=Period.HALF_YEAR, day_of_following_month=15)
    assert next_due(half, None, date(2026, 10, 16)).raw_due == date(2027, 1, 15)


def test_single_shot_rules() -> None:
    eff = date(2027, 3, 1)
    assert next_due(DueRule(DueKind.ON_EFFECTIVE), eff, date(2026, 10, 1)).due == eff
    assert next_due(DueRule(DueKind.ON_EFFECTIVE), None, date(2026, 10, 1)) is None
    after = DueRule(DueKind.AFTER_EFFECTIVE, term=Term(10, Unit.WORKING_DAYS))
    assert next_due(after, eff, date(2026, 10, 1)).due == date(2027, 3, 16)
    event = DueRule(DueKind.AFTER_EVENT, term=Term(1, Unit.MONTHS))
    assert next_due(event, eff, date(2026, 10, 1)) is None
    assert next_due(event, eff, date(2026, 10, 1), event=date(2027, 1, 31)).due == date(2027, 3, 1)
    fixed = DueRule(DueKind.FIXED_DATE, fixed_date=date(2027, 5, 9))
    assert next_due(fixed, None, date(2026, 1, 1)).due == date(2027, 5, 11)


def test_rule_validation_and_roundtrip() -> None:
    with pytest.raises(ValueError, match="неполное"):
        DueRule(DueKind.AFTER_EFFECTIVE)
    with pytest.raises(ValueError, match="день месяца"):
        DueRule(DueKind.PERIODIC, period=Period.MONTH, day_of_following_month=32)
    with pytest.raises(ValueError, match="отчётный"):
        DueRule(DueKind.PERIODIC, period=Period.MONTH, day_of_following_month=5, months_after_period=0)
    for rule in (
        DueRule(DueKind.PERIODIC, period=Period.QUARTER, day_of_following_month=28, months_after_period=2),
        DueRule(DueKind.AFTER_EVENT, term=Term(5, Unit.WORKING_DAYS)),
        DueRule(DueKind.FIXED_DATE, fixed_date=date(2027, 1, 1)),
        DueRule(DueKind.ON_EFFECTIVE),
    ):
        assert DueRule.from_dict(rule.to_dict()) == rule


@given(
    st.sampled_from(list(Period)),
    st.integers(1, 31),
    st.integers(1, 3),
    st.dates(min_value=date(2025, 1, 1), max_value=date(2027, 12, 31)),
    st.none() | st.dates(min_value=date(2024, 1, 1), max_value=date(2028, 6, 30)),
)
def test_periodic_occurrences_are_ordered_working_days(
    period: Period, dom: int, lag: int, after: date, effective: date | None
) -> None:
    rule = DueRule(DueKind.PERIODIC, period=period, day_of_following_month=dom, months_after_period=lag)
    found = occurrences(rule, effective, after, count=4)
    assert len(found) == 4
    dues = [o.due for o in found]
    assert dues == sorted(set(dues))
    for o in found:
        assert o.due >= after
        assert o.due >= o.raw_due
        assert is_working_day(o.due)
        assert o.period_end < o.raw_due
        if effective:
            assert o.period_end >= effective.replace(day=1) or o.period_start >= effective.replace(day=1)

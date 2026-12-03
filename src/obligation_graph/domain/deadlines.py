import calendar as _calendar
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date, timedelta
from enum import StrEnum
from itertools import islice

from obligation_graph.domain.calendar import next_working_day
from obligation_graph.domain.terms import Term, Unit, add_months, raw_end, term_end


class DueKind(StrEnum):
    FIXED_DATE = "FIXED_DATE"
    ON_EFFECTIVE = "ON_EFFECTIVE"
    AFTER_EFFECTIVE = "AFTER_EFFECTIVE"
    AFTER_EVENT = "AFTER_EVENT"
    PERIODIC = "PERIODIC"


class Period(StrEnum):
    MONTH = "MONTH"
    QUARTER = "QUARTER"
    HALF_YEAR = "HALF_YEAR"
    YEAR = "YEAR"


PERIOD_MONTHS: dict[Period, int] = {Period.MONTH: 1, Period.QUARTER: 3, Period.HALF_YEAR: 6, Period.YEAR: 12}


@dataclass(frozen=True, slots=True)
class DueRule:
    kind: DueKind
    fixed_date: date | None = None
    term: Term | None = None
    period: Period | None = None
    day_of_following_month: int | None = None
    months_after_period: int = 1

    def __post_init__(self) -> None:
        required = {
            DueKind.FIXED_DATE: self.fixed_date is not None,
            DueKind.ON_EFFECTIVE: True,
            DueKind.AFTER_EFFECTIVE: self.term is not None,
            DueKind.AFTER_EVENT: self.term is not None,
            DueKind.PERIODIC: self.period is not None and self.day_of_following_month is not None,
        }
        if not required[self.kind]:
            raise ValueError(f"неполное правило срока {self.kind}")
        if self.day_of_following_month is not None and not 1 <= self.day_of_following_month <= 31:
            raise ValueError("день месяца должен быть от 1 до 31")
        if self.months_after_period < 1:
            raise ValueError("отчётный срок наступает не раньше месяца, следующего за периодом")

    def to_dict(self) -> dict[str, object]:
        return {
            "kind": self.kind.value,
            "fixed_date": self.fixed_date.isoformat() if self.fixed_date else None,
            "term": {"amount": self.term.amount, "unit": self.term.unit.value} if self.term else None,
            "period": self.period.value if self.period else None,
            "day_of_following_month": self.day_of_following_month,
            "months_after_period": self.months_after_period,
        }

    @classmethod
    def from_dict(cls, data: dict[str, object]) -> "DueRule":
        term = data.get("term")
        return cls(
            kind=DueKind(str(data["kind"])),
            fixed_date=date.fromisoformat(str(data["fixed_date"])) if data.get("fixed_date") else None,
            term=Term(int(term["amount"]), Unit(term["unit"])) if isinstance(term, dict) else None,
            period=Period(str(data["period"])) if data.get("period") else None,
            day_of_following_month=int(str(data["day_of_following_month"]))
            if data.get("day_of_following_month") is not None
            else None,
            months_after_period=int(str(data.get("months_after_period") or 1)),
        )


def period_floor(period: Period, day: date) -> date:
    step = PERIOD_MONTHS[period]
    return date(day.year, ((day.month - 1) // step) * step + 1, 1)


def _periodic(rule: DueRule, start: date) -> Iterator[tuple[date, date, date]]:
    assert rule.period is not None
    assert rule.day_of_following_month is not None
    step = PERIOD_MONTHS[rule.period]
    period_start = period_floor(rule.period, start)
    while True:
        next_start = add_months(period_start, step)
        due_month = add_months(next_start, rule.months_after_period - 1)
        last = _calendar.monthrange(due_month.year, due_month.month)[1]
        raw = date(due_month.year, due_month.month, min(rule.day_of_following_month, last))
        yield period_start, next_start - timedelta(days=1), raw
        period_start = next_start


@dataclass(frozen=True, slots=True)
class Occurrence:
    raw_due: date
    due: date
    period_start: date | None = None
    period_end: date | None = None

    @property
    def shifted(self) -> bool:
        return self.raw_due != self.due


def occurrences(
    rule: DueRule, effective: date | None, after: date, count: int = 1, event: date | None = None
) -> list[Occurrence]:
    match rule.kind:
        case DueKind.FIXED_DATE:
            assert rule.fixed_date is not None
            return [Occurrence(rule.fixed_date, next_working_day(rule.fixed_date))]
        case DueKind.ON_EFFECTIVE:
            return [Occurrence(effective, effective)] if effective else []
        case DueKind.AFTER_EFFECTIVE | DueKind.AFTER_EVENT:
            anchor = effective if rule.kind is DueKind.AFTER_EFFECTIVE else event
            if anchor is None:
                return []
            assert rule.term is not None
            return [Occurrence(_raw(anchor, rule.term), term_end(anchor, rule.term))]
        case DueKind.PERIODIC:
            assert rule.period is not None
            start = add_months(after, -(rule.months_after_period + PERIOD_MONTHS[rule.period]))
            floor = period_floor(rule.period, effective) if effective else None
            if floor is not None and floor > start:
                start = floor
            stream = (
                Occurrence(raw, next_working_day(raw), ps, pe)
                for ps, pe, raw in _periodic(rule, start)
                if next_working_day(raw) >= after
            )
            return list(islice(stream, count))


def _raw(anchor: date, term: Term) -> date:
    return raw_end(anchor, term)


def next_due(rule: DueRule, effective: date | None, today: date, event: date | None = None) -> Occurrence | None:
    found = occurrences(rule, effective, today, 1, event)
    return found[0] if found else None

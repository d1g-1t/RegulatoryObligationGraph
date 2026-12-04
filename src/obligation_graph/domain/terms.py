import calendar as _calendar
from dataclasses import dataclass
from datetime import date, timedelta
from enum import StrEnum

from obligation_graph.domain.calendar import is_working_day, next_working_day


class Unit(StrEnum):
    CALENDAR_DAYS = "CALENDAR_DAYS"
    WORKING_DAYS = "WORKING_DAYS"
    WEEKS = "WEEKS"
    MONTHS = "MONTHS"
    QUARTERS = "QUARTERS"
    YEARS = "YEARS"


@dataclass(frozen=True, slots=True)
class Term:
    amount: int
    unit: Unit

    def __post_init__(self) -> None:
        if self.amount < 1:
            raise ValueError("срок должен быть положительным")


def add_months(start: date, months: int) -> date:
    index = start.month - 1 + months
    year, month = start.year + index // 12, index % 12 + 1
    return date(year, month, min(start.day, _calendar.monthrange(year, month)[1]))


def raw_end(event: date, term: Term) -> date:
    match term.unit:
        case Unit.CALENDAR_DAYS:
            return event + timedelta(days=term.amount)
        case Unit.WORKING_DAYS:
            day, left = event, term.amount
            while left:
                day += timedelta(days=1)
                if is_working_day(day):
                    left -= 1
            return day
        case Unit.WEEKS:
            return event + timedelta(weeks=term.amount)
        case Unit.MONTHS:
            return add_months(event, term.amount)
        case Unit.QUARTERS:
            return add_months(event, 3 * term.amount)
        case Unit.YEARS:
            return add_months(event, 12 * term.amount)


def term_end(event: date, term: Term) -> date:
    return next_working_day(raw_end(event, term))

from dataclasses import dataclass
from datetime import date, timedelta
from functools import cache

JANUARY_HOLIDAYS: frozenset[tuple[int, int]] = frozenset({(1, d) for d in range(1, 9)})
HOLIDAYS: frozenset[tuple[int, int]] = JANUARY_HOLIDAYS | {(2, 23), (3, 8), (5, 1), (5, 9), (6, 12), (11, 4)}


@dataclass(frozen=True, slots=True)
class Transfer:
    source: date
    target: date


@dataclass(frozen=True, slots=True)
class TransferDecree:
    year: int
    act: str
    published: date
    transfers: tuple[Transfer, ...]


def _t(source: str, target: str) -> Transfer:
    return Transfer(date.fromisoformat(source), date.fromisoformat(target))


DECREES: dict[int, TransferDecree] = {
    2025: TransferDecree(
        2025,
        "Постановление Правительства РФ от 04.10.2024 № 1335",
        date(2024, 10, 7),
        (
            _t("2025-01-04", "2025-05-02"),
            _t("2025-01-05", "2025-12-31"),
            _t("2025-02-23", "2025-05-08"),
            _t("2025-03-08", "2025-06-13"),
            _t("2025-11-01", "2025-11-03"),
        ),
    ),
    2026: TransferDecree(
        2026,
        "Постановление Правительства РФ от 24.09.2025 № 1466",
        date(2025, 9, 25),
        (_t("2026-01-03", "2026-01-09"), _t("2026-01-04", "2026-12-31")),
    ),
    2027: TransferDecree(
        2027,
        "Постановление Правительства РФ от 17.09.2026 № 1187",
        date(2026, 9, 18),
        (_t("2027-01-02", "2027-11-05"), _t("2027-01-03", "2027-12-31"), _t("2027-02-20", "2027-02-22")),
    ),
}


def is_holiday(day: date) -> bool:
    return (day.month, day.day) in HOLIDAYS


def _is_weekend(day: date) -> bool:
    return day.weekday() >= 5


def has_decree(year: int) -> bool:
    return year in DECREES


@cache
def non_working_days(year: int) -> frozenset[date]:
    decree = DECREES.get(year)
    transfers = decree.transfers if decree else ()
    sources = {t.source for t in transfers}
    targets = {t.target for t in transfers}
    off: set[date] = set()
    day = date(year, 1, 1)
    while day.year == year:
        if is_holiday(day) or (_is_weekend(day) and day not in sources):
            off.add(day)
        day += timedelta(days=1)
    off |= targets
    for month, dom in sorted(HOLIDAYS - JANUARY_HOLIDAYS):
        holiday = date(year, month, dom)
        if not _is_weekend(holiday) or holiday in sources:
            continue
        candidate = holiday + timedelta(days=1)
        while candidate in off:
            candidate += timedelta(days=1)
        off.add(candidate)
    return frozenset(off)


def is_working_day(day: date) -> bool:
    return day not in non_working_days(day.year)


def next_working_day(day: date) -> date:
    while not is_working_day(day):
        day += timedelta(days=1)
    return day

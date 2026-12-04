from dataclasses import dataclass, field
from datetime import date

from obligation_graph.domain.acts import SUNSET_KINDS, ActKind
from obligation_graph.domain.terms import add_months

MAX_YEARS = 6


@dataclass(slots=True)
class SunsetCheck:
    required: bool
    limit: date | None
    expires_on: date | None
    basis: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def check_sunset(
    kind: ActKind,
    establishes_requirements: bool,
    effective_date: date | None,
    expires_on: date | None,
    extended_until: date | None = None,
    statutory_exception: bool = False,
) -> SunsetCheck:
    required = kind in SUNSET_KINDS and establishes_requirements and not statutory_exception
    result = SunsetCheck(required=required, limit=None, expires_on=extended_until or expires_on)
    if not required or effective_date is None:
        return result
    result.basis.append("247FZ_3_4")
    result.limit = add_months(effective_date, 12 * MAX_YEARS)
    if expires_on is None:
        result.warnings.append("Акт с обязательными требованиями должен предусматривать срок действия")
    elif expires_on > result.limit:
        result.warnings.append(f"Срок действия превышает шесть лет: предел {result.limit.isoformat()}")
    if extended_until is not None:
        result.basis.append("247FZ_3_5")
        base = expires_on or result.limit
        if extended_until > add_months(base, 12 * MAX_YEARS):
            result.warnings.append("Продление превышает шесть лет")
        if extended_until <= base:
            result.warnings.append("Дата продления не позже исходного срока действия")
    return result


def is_expired(check: SunsetCheck, today: date) -> bool:
    return check.expires_on is not None and today >= check.expires_on

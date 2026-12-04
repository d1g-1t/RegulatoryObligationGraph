from dataclasses import dataclass, field
from datetime import date, timedelta
from enum import StrEnum

from obligation_graph.domain.acts import TAX_SPHERES, ActKind, Sphere, falls_under_247
from obligation_graph.domain.terms import add_months


class Exception247(StrEnum):
    NONE = "NONE"
    SET_BY_LAW_OR_DECREE = "SET_BY_LAW_OR_DECREE"
    EMERGENCY_OR_SECURITY = "EMERGENCY_OR_SECURITY"
    COST_REDUCING_AMENDMENT = "COST_REDUCING_AMENDMENT"


EXCEPTION_BASIS: dict[Exception247, str] = {
    Exception247.SET_BY_LAW_OR_DECREE: "247FZ_3_1",
    Exception247.EMERGENCY_OR_SECURITY: "247FZ_3_2",
    Exception247.COST_REDUCING_AMENDMENT: "247FZ_3_2_1",
}

DEFAULT_LAG: dict[ActKind, tuple[int, str]] = {
    ActKind.FEDERAL_CONSTITUTIONAL_LAW: (10, "5FZ_6"),
    ActKind.FEDERAL_LAW: (10, "5FZ_6"),
    ActKind.PRESIDENTIAL_DECREE: (7, "U763_5"),
    ActKind.GOVERNMENT_RESOLUTION: (7, "U763_6"),
    ActKind.FEDERAL_AGENCY_ACT: (10, "U763_12"),
    ActKind.CENTRAL_BANK_ACT: (10, "CBR_7_3"),
}

REGISTRATION_REQUIRED: frozenset[ActKind] = frozenset({ActKind.FEDERAL_AGENCY_ACT})


@dataclass(frozen=True, slots=True)
class PublicationFacts:
    kind: ActKind
    sphere: Sphere
    published_on: date | None
    establishes_mandatory_requirements: bool = True
    stated_effective_date: date | None = None
    registered_by_minjust: bool | None = None
    exception_247: Exception247 = Exception247.NONE
    next_tax_period_start: date | None = None


@dataclass(slots=True)
class EntryIntoForce:
    effective_date: date | None
    applicable: bool
    rule: str
    basis: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    earliest_compliant_247: date | None = None


def after_days(published: date, days: int) -> date:
    return published + timedelta(days=days + 1)


def earliest_247_date(published: date) -> date:
    floor = after_days(published, 90)
    for year in (floor.year, floor.year + 1):
        for month in (3, 9):
            candidate = date(year, month, 1)
            if candidate >= floor:
                return candidate
    raise AssertionError("unreachable")


def is_247_slot(day: date) -> bool:
    return day.day == 1 and day.month in (3, 9)


def earliest_tax_date(facts: PublicationFacts) -> tuple[date, list[str]]:
    assert facts.published_on is not None
    floor = add_months(facts.published_on, 1) + timedelta(days=1)
    if facts.sphere is Sphere.FEES:
        return floor, ["NK_5_1_2"]
    code = "NK_5_1_3" if facts.sphere is Sphere.INSURANCE_CONTRIBUTIONS else "NK_5_1"
    if facts.next_tax_period_start is None:
        return floor, [code]
    return max(floor, facts.next_tax_period_start), [code]


def compute(facts: PublicationFacts) -> EntryIntoForce:
    if facts.kind in (ActKind.OFFICIAL_CLARIFICATION, ActKind.COMPLIANCE_GUIDE, ActKind.INTERNAL_POLICY):
        return EntryIntoForce(
            effective_date=facts.stated_effective_date or facts.published_on,
            applicable=True,
            rule="Ненормативный документ: дата берётся из самого документа",
            basis=["247FZ_14_1"] if facts.kind is not ActKind.INTERNAL_POLICY else [],
        )
    if facts.published_on is None:
        return EntryIntoForce(
            effective_date=None,
            applicable=False,
            rule="Акт не опубликован официально",
            basis=["247FZ_8_3", "U763_10"] if facts.kind is ActKind.FEDERAL_AGENCY_ACT else ["247FZ_8_3"],
            warnings=["Обязательные требования из неопубликованного акта не применяются"],
        )
    result = EntryIntoForce(effective_date=None, applicable=True, rule="")
    if facts.kind in REGISTRATION_REQUIRED and facts.registered_by_minjust is False:
        result.applicable = False
        result.basis.append("U763_10")
        result.warnings.append("Акт ФОИВ без государственной регистрации не влечёт правовых последствий")
    if facts.stated_effective_date is not None:
        result.effective_date = facts.stated_effective_date
        result.rule = "Дата вступления в силу установлена самим актом"
        if facts.kind in (ActKind.PRESIDENTIAL_DECREE, ActKind.GOVERNMENT_RESOLUTION):
            result.basis.append("U763_7")
        if facts.stated_effective_date < facts.published_on:
            result.warnings.append("Дата вступления в силу раньше даты опубликования")
    elif facts.kind in DEFAULT_LAG:
        days, code = DEFAULT_LAG[facts.kind]
        result.effective_date = after_days(facts.published_on, days)
        result.rule = f"По истечении {days} дней после дня официального опубликования"
        result.basis.append(code)
    else:
        result.rule = "Порядок вступления в силу определяется актами субъекта или муниципалитета"
        result.warnings.append("Укажите дату вступления в силу из текста акта")
        return result

    if facts.sphere in TAX_SPHERES and facts.kind in (ActKind.FEDERAL_LAW, ActKind.REGIONAL_ACT, ActKind.MUNICIPAL_ACT):
        floor, codes = earliest_tax_date(facts)
        result.basis.extend(codes)
        if facts.sphere is not Sphere.FEES and facts.next_tax_period_start is None:
            result.warnings.append("Не указано начало очередного налогового (расчётного) периода")
        if result.effective_date is not None and result.effective_date < floor:
            if facts.stated_effective_date is not None:
                result.warnings.append(f"Дата раньше допустимой по ст. 5 НК РФ: не ранее {floor.isoformat()}")
            else:
                result.effective_date = floor
                result.rule = "Не ранее месяца после опубликования и начала очередного периода"

    if facts.establishes_mandatory_requirements and falls_under_247(facts.kind, facts.sphere):
        slot = earliest_247_date(facts.published_on)
        result.earliest_compliant_247 = slot
        result.basis.append("247FZ_3_1")
        if facts.exception_247 is not Exception247.NONE:
            result.basis.append(EXCEPTION_BASIS[facts.exception_247])
        elif result.effective_date is not None and (
            not is_247_slot(result.effective_date) or result.effective_date < slot
        ):
            result.warnings.append(
                f"Дата не соответствует ч. 1 ст. 3 247-ФЗ: ближайшая допустимая — {slot.isoformat()}"
            )
    elif (facts.establishes_mandatory_requirements and facts.kind is ActKind.CENTRAL_BANK_ACT) or (
        facts.establishes_mandatory_requirements and facts.sphere is not Sphere.GENERAL
    ):
        result.basis.append("247FZ_1_2")
    return result

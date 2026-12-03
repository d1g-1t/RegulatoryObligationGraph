from enum import StrEnum


class ActKind(StrEnum):
    FEDERAL_CONSTITUTIONAL_LAW = "FEDERAL_CONSTITUTIONAL_LAW"
    FEDERAL_LAW = "FEDERAL_LAW"
    PRESIDENTIAL_DECREE = "PRESIDENTIAL_DECREE"
    GOVERNMENT_RESOLUTION = "GOVERNMENT_RESOLUTION"
    FEDERAL_AGENCY_ACT = "FEDERAL_AGENCY_ACT"
    CENTRAL_BANK_ACT = "CENTRAL_BANK_ACT"
    REGIONAL_ACT = "REGIONAL_ACT"
    MUNICIPAL_ACT = "MUNICIPAL_ACT"
    OFFICIAL_CLARIFICATION = "OFFICIAL_CLARIFICATION"
    COMPLIANCE_GUIDE = "COMPLIANCE_GUIDE"
    INTERNAL_POLICY = "INTERNAL_POLICY"


class Sphere(StrEnum):
    GENERAL = "GENERAL"
    TAXES = "TAXES"
    FEES = "FEES"
    INSURANCE_CONTRIBUTIONS = "INSURANCE_CONTRIBUTIONS"
    CURRENCY_CONTROL = "CURRENCY_CONTROL"
    CUSTOMS = "CUSTOMS"
    PUBLIC_PROCUREMENT = "PUBLIC_PROCUREMENT"
    AML = "AML"
    STATE_SECURITY = "STATE_SECURITY"
    EMERGENCY = "EMERGENCY"


LEGAL_FORCE: dict[ActKind, int] = {
    ActKind.FEDERAL_CONSTITUTIONAL_LAW: 100,
    ActKind.FEDERAL_LAW: 90,
    ActKind.PRESIDENTIAL_DECREE: 80,
    ActKind.GOVERNMENT_RESOLUTION: 70,
    ActKind.FEDERAL_AGENCY_ACT: 60,
    ActKind.CENTRAL_BANK_ACT: 60,
    ActKind.REGIONAL_ACT: 50,
    ActKind.MUNICIPAL_ACT: 40,
    ActKind.OFFICIAL_CLARIFICATION: 0,
    ActKind.COMPLIANCE_GUIDE: 0,
    ActKind.INTERNAL_POLICY: 0,
}

NON_NORMATIVE: frozenset[ActKind] = frozenset(
    {ActKind.OFFICIAL_CLARIFICATION, ActKind.COMPLIANCE_GUIDE, ActKind.INTERNAL_POLICY}
)

SUNSET_KINDS: frozenset[ActKind] = frozenset({ActKind.GOVERNMENT_RESOLUTION, ActKind.FEDERAL_AGENCY_ACT})

OUT_OF_247_SPHERES: frozenset[Sphere] = frozenset(
    {
        Sphere.TAXES,
        Sphere.FEES,
        Sphere.INSURANCE_CONTRIBUTIONS,
        Sphere.CURRENCY_CONTROL,
        Sphere.CUSTOMS,
        Sphere.PUBLIC_PROCUREMENT,
        Sphere.AML,
        Sphere.STATE_SECURITY,
        Sphere.EMERGENCY,
    }
)

TAX_SPHERES: frozenset[Sphere] = frozenset({Sphere.TAXES, Sphere.FEES, Sphere.INSURANCE_CONTRIBUTIONS})


def legal_force(kind: ActKind) -> int:
    return LEGAL_FORCE[kind]


def can_establish_obligations(kind: ActKind) -> bool:
    return kind not in NON_NORMATIVE


FEDERAL_247_KINDS: frozenset[ActKind] = frozenset(
    {
        ActKind.FEDERAL_CONSTITUTIONAL_LAW,
        ActKind.FEDERAL_LAW,
        ActKind.PRESIDENTIAL_DECREE,
        ActKind.GOVERNMENT_RESOLUTION,
        ActKind.FEDERAL_AGENCY_ACT,
    }
)


def falls_under_247(kind: ActKind, sphere: Sphere) -> bool:
    return kind in FEDERAL_247_KINDS and sphere not in OUT_OF_247_SPHERES

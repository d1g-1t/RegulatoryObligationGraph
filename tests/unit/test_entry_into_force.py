from datetime import date, timedelta

from hypothesis import given
from hypothesis import strategies as st

from obligation_graph.domain.acts import ActKind, Sphere, can_establish_obligations, falls_under_247, legal_force
from obligation_graph.domain.entry_into_force import (
    Exception247,
    PublicationFacts,
    compute,
    earliest_247_date,
    is_247_slot,
)
from obligation_graph.domain.legal_basis import NORMS, norm
from obligation_graph.domain.sunset import check_sunset, is_expired


def test_federal_law_default_ten_days() -> None:
    r = compute(PublicationFacts(ActKind.FEDERAL_LAW, Sphere.GENERAL, date(2026, 3, 1)))
    assert r.effective_date == date(2026, 3, 12)
    assert r.earliest_compliant_247 == date(2026, 9, 1)
    assert "5FZ_6" in r.basis
    assert "247FZ_3_1" in r.basis
    assert any("247-ФЗ" in w for w in r.warnings)


def test_government_act_with_compliant_slot() -> None:
    r = compute(
        PublicationFacts(
            ActKind.GOVERNMENT_RESOLUTION, Sphere.GENERAL, date(2026, 10, 16), stated_effective_date=date(2027, 3, 1)
        )
    )
    assert r.effective_date == date(2027, 3, 1)
    assert r.warnings == []
    assert "U763_7" in r.basis


def test_slot_too_early_is_flagged() -> None:
    r = compute(
        PublicationFacts(
            ActKind.FEDERAL_AGENCY_ACT,
            Sphere.GENERAL,
            date(2026, 12, 15),
            stated_effective_date=date(2027, 3, 1),
            registered_by_minjust=True,
        )
    )
    assert r.earliest_compliant_247 == date(2027, 9, 1)
    assert r.warnings


def test_exception_suppresses_247_warning() -> None:
    r = compute(
        PublicationFacts(
            ActKind.GOVERNMENT_RESOLUTION,
            Sphere.GENERAL,
            date(2026, 10, 16),
            stated_effective_date=date(2026, 11, 1),
            exception_247=Exception247.EMERGENCY_OR_SECURITY,
        )
    )
    assert r.warnings == []
    assert "247FZ_3_2" in r.basis


def test_decree_default_seven_days_and_non_requirement_act() -> None:
    r = compute(
        PublicationFacts(
            ActKind.PRESIDENTIAL_DECREE, Sphere.GENERAL, date(2026, 5, 4), establishes_mandatory_requirements=False
        )
    )
    assert r.effective_date == date(2026, 5, 12)
    assert r.earliest_compliant_247 is None


def test_unregistered_agency_act_has_no_effect() -> None:
    r = compute(
        PublicationFacts(ActKind.FEDERAL_AGENCY_ACT, Sphere.GENERAL, date(2026, 1, 15), registered_by_minjust=False)
    )
    assert r.applicable is False
    assert "U763_10" in r.basis


def test_unpublished_act_is_not_applicable() -> None:
    r = compute(PublicationFacts(ActKind.FEDERAL_AGENCY_ACT, Sphere.GENERAL, None))
    assert r.applicable is False
    assert r.effective_date is None
    assert r.basis == ["247FZ_8_3", "U763_10"]
    assert compute(PublicationFacts(ActKind.FEDERAL_LAW, Sphere.GENERAL, None)).basis == ["247FZ_8_3"]


def test_central_bank_act_outside_247() -> None:
    r = compute(PublicationFacts(ActKind.CENTRAL_BANK_ACT, Sphere.GENERAL, date(2026, 4, 1)))
    assert r.effective_date == date(2026, 4, 12)
    assert "CBR_7_3" in r.basis
    assert "247FZ_1_2" in r.basis
    assert r.earliest_compliant_247 is None


def test_tax_law_waits_for_next_period() -> None:
    facts = PublicationFacts(
        ActKind.FEDERAL_LAW, Sphere.TAXES, date(2026, 11, 20), next_tax_period_start=date(2027, 1, 1)
    )
    r = compute(facts)
    assert r.effective_date == date(2027, 1, 1)
    assert "NK_5_1" in r.basis
    assert "247FZ_1_2" in r.basis


def test_tax_law_with_too_early_date_and_missing_period() -> None:
    r = compute(
        PublicationFacts(
            ActKind.FEDERAL_LAW,
            Sphere.INSURANCE_CONTRIBUTIONS,
            date(2026, 11, 20),
            stated_effective_date=date(2026, 12, 1),
        )
    )
    assert r.effective_date == date(2026, 12, 1)
    assert len(r.warnings) == 2
    fees = compute(PublicationFacts(ActKind.FEDERAL_LAW, Sphere.FEES, date(2026, 11, 20)))
    assert fees.effective_date == date(2026, 12, 21)
    assert "NK_5_1_2" in fees.basis


def test_regional_act_requires_stated_date() -> None:
    r = compute(PublicationFacts(ActKind.REGIONAL_ACT, Sphere.GENERAL, date(2026, 4, 1)))
    assert r.effective_date is None
    assert r.warnings


def test_stated_date_before_publication_is_flagged() -> None:
    r = compute(
        PublicationFacts(
            ActKind.FEDERAL_LAW,
            Sphere.GENERAL,
            date(2026, 4, 1),
            establishes_mandatory_requirements=False,
            stated_effective_date=date(2026, 3, 1),
        )
    )
    assert r.warnings == ["Дата вступления в силу раньше даты опубликования"]


def test_clarification_takes_own_date() -> None:
    r = compute(PublicationFacts(ActKind.OFFICIAL_CLARIFICATION, Sphere.GENERAL, date(2026, 4, 1)))
    assert r.effective_date == date(2026, 4, 1)
    assert r.basis == ["247FZ_14_1"]
    assert compute(PublicationFacts(ActKind.INTERNAL_POLICY, Sphere.GENERAL, None)).basis == []


@given(st.dates(min_value=date(2021, 2, 1), max_value=date(2035, 12, 31)))
def test_earliest_247_slot_is_tight(published: date) -> None:
    slot = earliest_247_date(published)
    assert is_247_slot(slot)
    assert slot >= published + timedelta(days=91)
    assert (slot - published).days <= 91 + 184


def test_act_classification() -> None:
    assert legal_force(ActKind.FEDERAL_LAW) > legal_force(ActKind.GOVERNMENT_RESOLUTION)
    assert not can_establish_obligations(ActKind.OFFICIAL_CLARIFICATION)
    assert not falls_under_247(ActKind.REGIONAL_ACT, Sphere.GENERAL)
    assert not falls_under_247(ActKind.FEDERAL_LAW, Sphere.PUBLIC_PROCUREMENT)


def test_every_norm_has_quote() -> None:
    assert all(n.quote and n.citation for n in NORMS.values())
    assert norm("GK_193").citation.startswith("ст. 193")


def test_sunset_rules() -> None:
    eff = date(2027, 3, 1)
    missing = check_sunset(ActKind.GOVERNMENT_RESOLUTION, True, eff, None)
    assert missing.required
    assert missing.limit == date(2033, 3, 1)
    assert missing.warnings
    too_long = check_sunset(ActKind.FEDERAL_AGENCY_ACT, True, eff, date(2034, 1, 1))
    assert "шесть лет" in too_long.warnings[0]
    ok = check_sunset(ActKind.FEDERAL_AGENCY_ACT, True, eff, date(2033, 3, 1))
    assert ok.warnings == []
    assert is_expired(ok, date(2033, 3, 1))
    assert not is_expired(ok, date(2033, 2, 28))
    extended = check_sunset(ActKind.FEDERAL_AGENCY_ACT, True, eff, date(2033, 3, 1), date(2040, 1, 1))
    assert "247FZ_3_5" in extended.basis
    assert extended.warnings == ["Продление превышает шесть лет"]
    backwards = check_sunset(ActKind.FEDERAL_AGENCY_ACT, True, eff, date(2033, 3, 1), date(2032, 1, 1))
    assert backwards.warnings
    assert not check_sunset(ActKind.FEDERAL_LAW, True, eff, None).required
    assert not check_sunset(ActKind.GOVERNMENT_RESOLUTION, True, eff, None, statutory_exception=True).required
    assert check_sunset(ActKind.GOVERNMENT_RESOLUTION, True, None, None).limit is None

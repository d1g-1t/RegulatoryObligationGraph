import pytest

from tests.conftest import Api

pytestmark = pytest.mark.integration


async def test_calendar(api: Api) -> None:
    cal = await api.ok("GET", "/legal/calendar/2026")
    assert cal["working_days"] == 247
    assert cal["decree"] == "Постановление Правительства РФ от 24.09.2025 № 1466"
    assert "2026-01-09" in cal["non_working_days"]
    assert "2026-12-31" in cal["non_working_days"]
    assert (await api.ok("GET", "/legal/calendar/2027"))["working_days"] == 247
    assert (await api.ok("GET", "/legal/calendar/2030"))["decree"] is None
    assert (await api.call("GET", "/legal/calendar/1990")).status_code == 422


async def test_entry_into_force_calculator(api: Api) -> None:
    order = await api.ok(
        "POST",
        "/legal/entry-into-force",
        json={"kind": "FEDERAL_AGENCY_ACT", "published_on": "2026-10-05", "registered_by_minjust": False},
    )
    assert order["applicable"] is False
    assert {n["code"] for n in order["basis"]} >= {"U763_10", "U763_12"}
    law = await api.ok("POST", "/legal/entry-into-force", json={"kind": "FEDERAL_LAW", "published_on": "2026-10-05"})
    assert law["effective_date"] == "2026-10-16"
    assert law["earliest_compliant_247"] == "2027-03-01"
    assert law["warnings"]
    tax = await api.ok(
        "POST",
        "/legal/entry-into-force",
        json={
            "kind": "FEDERAL_LAW",
            "sphere": "TAXES",
            "published_on": "2026-10-05",
            "next_tax_period_start": "2027-01-01",
        },
    )
    assert tax["effective_date"] == "2027-01-01"


async def test_deadline_calculator_and_norms(api: Api) -> None:
    result = await api.ok(
        "POST",
        "/legal/deadlines",
        json={
            "rule": {"kind": "AFTER_EFFECTIVE", "term": {"amount": 10, "unit": "WORKING_DAYS"}},
            "effective_date": "2027-03-01",
        },
    )
    assert result["occurrences"][0]["due"] == "2027-03-16"
    periodic = await api.ok(
        "POST",
        "/legal/deadlines",
        json={
            "rule": {"kind": "PERIODIC", "period": "QUARTER", "day_of_following_month": 30},
            "after": "2026-10-16",
            "count": 2,
        },
    )
    assert [o["due"] for o in periodic["occurrences"]] == ["2026-10-30", "2027-02-01"]
    norms = {n["code"]: n for n in await api.ok("GET", "/legal/norms")}
    assert "247FZ_3_1" in norms
    assert all(n["quote"] for n in norms.values())

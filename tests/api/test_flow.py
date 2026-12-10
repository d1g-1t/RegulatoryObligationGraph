import pytest

from tests.api.fixtures import CLARIFICATION, LAW_V1, LAW_V2, RESOLUTION
from tests.conftest import Api

pytestmark = pytest.mark.integration


async def _law(api: Api) -> tuple[str, dict]:
    act = await api.ok(
        "POST",
        "/acts",
        201,
        json={
            "kind": "FEDERAL_LAW",
            "title": "Федеральный закон «Об учебном надзоре» (вымышленный)",
            "number": "999-ФЗ",
            "issuer": "Федеральное Собрание",
        },
    )
    version = await api.ok(
        "POST",
        f"/acts/{act['id']}/versions",
        201,
        json={
            "label": "исходная редакция",
            "text": LAW_V1,
            "published_on": "2026-05-29",
            "publication_source": "pravo.gov.ru",
            "stated_effective_date": "2026-09-01",
        },
    )
    return act["id"], version


async def test_full_compliance_cycle(api: Api) -> None:
    law_id, created = await _law(api)
    version = created["version"]
    assert version["effective_date"] == "2026-09-01"
    assert version["earliest_compliant_247"] == "2026-09-01"
    assert version["eif_warnings"] == []
    assert "247FZ_3_1" in version["eif_basis"]
    assert {n["code"] for n in created["norms"]} == set(version["eif_basis"])
    assert created["change"] is None
    keys = [p["key"] for p in await api.ok("GET", f"/acts/{law_id}/provisions")]
    assert keys == ["ст. 1", "ст. 5", "ст. 5 ч. 1", "ст. 5 ч. 2", "ст. 9"]

    res = await api.ok(
        "POST",
        "/acts",
        201,
        json={
            "kind": "GOVERNMENT_RESOLUTION",
            "title": "Постановление о порядке отчётности (вымышленное)",
            "issuer": "Правительство РФ",
            "expires_on": "2032-09-01",
        },
    )
    rv = await api.ok(
        "POST",
        f"/acts/{res['id']}/versions",
        201,
        json={"label": "исходная", "text": RESOLUTION, "published_on": "2026-08-20"},
    )
    assert rv["version"]["effective_date"] == "2026-08-28"
    assert any("247-ФЗ" in w for w in rv["version"]["eif_warnings"])
    sunset = await api.ok("GET", f"/acts/{res['id']}/sunset")
    assert sunset["required"] is True
    assert sunset["limit"] == "2032-08-28"
    assert sunset["warnings"] == ["Срок действия превышает шесть лет: предел 2032-08-28"]
    patched = await api.ok("PATCH", f"/acts/{res['id']}", json={"expires_on": "2032-08-01"})
    assert patched["expires_on"] == "2032-08-01"

    link = await api.ok("POST", f"/acts/{law_id}/links", 201, json={"target_act_id": res["id"], "relation": "EMPOWERS"})
    assert link["relation"] == "EMPOWERS"
    r = await api.call("POST", f"/acts/{res['id']}/links", json={"target_act_id": law_id, "relation": "EMPOWERS"})
    assert r.status_code == 422
    r = await api.call("POST", f"/acts/{law_id}/links", json={"target_act_id": res["id"], "relation": "EMPOWERS"})
    assert r.status_code == 409

    clar = await api.ok(
        "POST",
        "/acts",
        201,
        json={"kind": "OFFICIAL_CLARIFICATION", "title": "Письмо о политике рисков (вымышленное)", "issuer": "Надзор"},
    )
    await api.ok(
        "POST",
        f"/acts/{clar['id']}/versions",
        201,
        json={"label": "письмо", "text": CLARIFICATION, "published_on": "2026-09-10"},
    )
    await api.ok("POST", f"/acts/{clar['id']}/links", 201, json={"target_act_id": law_id, "relation": "CLARIFIES"})
    r = await api.call(
        "POST",
        "/obligations",
        json={
            "act_id": clar["id"],
            "provision_key": "п. 1",
            "title": "Обязанность из письма",
            "addressee": "Организации",
            "required_action": "Издать приказ",
        },
    )
    assert r.status_code == 422
    assert "ст. 14" in r.json()["detail"]

    policy = await api.ok(
        "POST",
        "/obligations",
        201,
        json={
            "act_id": law_id,
            "provision_key": "ст. 5 ч. 1",
            "title": "Утвердить политику управления рисками",
            "addressee": "Поднадзорная организация",
            "required_action": "Утвердить политику",
            "lead_time_days": 5,
        },
    )
    assert policy["rule_source"] == "provision_text"
    assert policy["obligation"]["due_rule"]["kind"] == "AFTER_EFFECTIVE"
    assert policy["next_due"] == "2026-10-01"
    report = await api.ok(
        "POST",
        "/obligations",
        201,
        json={
            "act_id": res["id"],
            "provision_key": "п. 1",
            "title": "Представить отчёт о рисках",
            "addressee": "Поднадзорная организация",
            "required_action": "Направить отчёт",
            "due_rule": {"kind": "FIXED_DATE", "fixed_date": "2026-11-01"},
        },
    )
    assert report["next_due"] == "2026-11-02"
    responsible = await api.ok(
        "POST",
        "/obligations",
        201,
        json={
            "act_id": law_id,
            "provision_key": "ст. 5 ч. 2",
            "title": "Назначить ответственное лицо",
            "addressee": "Поднадзорная организация",
            "required_action": "Издать приказ",
        },
    )
    assert responsible["rule_source"] == "on_effective_default"
    r = await api.call(
        "POST",
        "/obligations",
        json={
            "act_id": law_id,
            "provision_key": "ст. 77",
            "title": "Нет",
            "addressee": "Все",
            "required_action": "Нет",
        },
    )
    assert r.status_code == 422
    p_id, r_id, s_id = policy["obligation"]["id"], report["obligation"]["id"], responsible["obligation"]["id"]

    deadlines = await api.ok("GET", f"/obligations/{r_id}/deadlines")
    assert deadlines["occurrences"][0]["shifted"] is True

    await api.ok("POST", f"/obligations/{p_id}/prerequisites", 201, json={"other_id": r_id})
    r = await api.call("POST", f"/obligations/{r_id}/prerequisites", json={"other_id": p_id})
    assert r.status_code == 409
    assert r.json()["error"] == "cycle_detected"
    await api.ok("POST", f"/obligations/{s_id}/conflicts", 201, json={"other_id": r_id, "note": "учебный пример"})
    conflicts = await api.ok("GET", "/graph/conflicts")
    assert len(conflicts) == 1
    assert conflicts[0]["prevailing"] == s_id
    assert conflicts[0]["norms"] == ["ч. 7 ст. 3 Федерального закона от 31.07.2020 № 247-ФЗ"]
    assert conflicts[0]["outcome"] == "HIGHER_FORCE_PREVAILS"
    schedule = {i["obligation"]: i for i in await api.ok("GET", "/graph/schedule")}
    assert schedule[p_id]["latest_start"] == "2026-09-26"
    assert schedule[p_id]["late"] is True

    control = await api.ok("POST", "/assets", 201, json={"kind": "CONTROL", "name": "Ежегодный пересмотр политики"})
    policy_doc = await api.ok("POST", "/assets", 201, json={"kind": "POLICY", "name": "Политика управления рисками"})
    await api.ok(
        "POST",
        f"/assets/{control['id']}/links",
        201,
        json={"target_asset_id": policy_doc["id"], "relation": "DOCUMENTED_IN"},
    )
    assert len(await api.ok("GET", "/assets?kind=CONTROL")) == 1
    await api.ok("GET", f"/assets/{control['id']}")
    gaps = await api.ok("GET", "/graph/gaps")
    assert control["id"] in gaps["orphan_controls"]
    await api.ok(
        "POST", f"/obligations/{p_id}/mappings", 201, json={"asset_id": control["id"], "rationale": "покрывает"}
    )
    r = await api.call("POST", f"/obligations/{p_id}/mappings", json={"asset_id": control["id"], "rationale": "повтор"})
    assert r.status_code == 409
    assert len(await api.ok("GET", f"/obligations/{p_id}/mappings")) == 1
    await api.ok(
        "POST", f"/obligations/{p_id}/impact-assessments", 201, json={"level": "HIGH", "rationale": "штрафной риск"}
    )

    task = await api.ok("POST", f"/obligations/{p_id}/tasks", 201, json={"title": "Подготовить проект политики"})
    detail = await api.ok("GET", f"/obligations/{p_id}")
    assert detail["obligation"]["status"] == "IN_PROGRESS"
    assert detail["obligation"]["impact_level"] == "HIGH"
    assert detail["safe_harbor_acts"] == [clar["id"]]
    await api.ok("POST", f"/tasks/{task['id']}/complete", who="owner")
    assert (await api.call("POST", f"/tasks/{task['id']}/complete", who="owner")).status_code == 409
    assert len(await api.ok("GET", f"/obligations/{p_id}/tasks")) == 1

    r = await api.call("POST", f"/obligations/{p_id}/transitions", json={"action": "ATTEST"})
    assert r.status_code == 409
    await api.ok("POST", f"/obligations/{p_id}/transitions", json={"action": "IMPLEMENT"}, who="owner")
    r = await api.call("POST", f"/obligations/{p_id}/attestations", who="auditor", json={"result": "COMPLIANT"})
    assert r.status_code == 422
    evidence = await api.ok(
        "POST",
        f"/obligations/{p_id}/evidence",
        201,
        who="owner",
        json={"title": "Приказ об утверждении политики", "uri": "dms://demo/1", "asset_id": control["id"]},
    )
    r = await api.call(
        "POST",
        f"/obligations/{p_id}/evidence",
        json={"title": "Чужой объект", "uri": "dms://demo/2", "asset_id": policy_doc["id"]},
    )
    assert r.status_code == 422
    r = await api.call("POST", f"/evidence/{evidence['id']}/review", who="owner", json={"decision": "ACCEPTED"})
    assert r.status_code == 403
    await api.ok("POST", f"/evidence/{evidence['id']}/review", who="auditor", json={"decision": "ACCEPTED"})
    assert len(await api.ok("GET", f"/obligations/{p_id}/evidence")) == 1
    r = await api.call(
        "POST",
        f"/obligations/{p_id}/attestations",
        who="auditor",
        json={"result": "COMPLIANT", "relied_on_act_id": res["id"]},
    )
    assert r.status_code == 422
    att = await api.ok(
        "POST",
        f"/obligations/{p_id}/attestations",
        201,
        who="auditor",
        json={"result": "COMPLIANT", "relied_on_act_id": clar["id"], "note": "проверено"},
    )
    assert att["safe_harbor_basis"] == "247FZ_14_3"
    assert att["evidence_ids"] == [evidence["id"]]
    assert (await api.ok("GET", f"/obligations/{p_id}"))["obligation"]["status"] == "ATTESTED"
    assert len(await api.ok("GET", f"/obligations/{p_id}/attestations")) == 1
    assert (await api.ok("GET", "/graph/gaps"))["controls_without_evidence"] == []

    v2 = await api.ok(
        "POST",
        f"/acts/{law_id}/versions",
        201,
        json={"label": "ред. 2", "text": LAW_V2, "published_on": "2026-10-01", "stated_effective_date": "2027-03-01"},
    )
    change = v2["change"]
    assert change["severity"] == "CRITICAL"
    assert v2["orphaned_obligations"] == []
    detail = await api.ok("GET", f"/changes/{change['id']}")
    kinds = {p["key"]: p["kind"] for p in detail["provisions"]}
    assert kinds["ст. 5 ч. 3"] == "ADDED"
    assert kinds["ст. 5 ч. 1"] == "MODIFIED"
    impact = await api.ok("GET", f"/changes/{change['id']}/impact")
    affected = {a["node"] for a in impact["affected"]}
    assert {f"obligation:{p_id}", f"asset:{control['id']}", f"asset:{policy_doc['id']}"} <= affected
    assert impact["counts"]["ASSET"] == 2
    assert len(await api.ok("GET", "/changes?status=NEW")) == 1
    await api.ok("POST", f"/changes/{change['id']}/triage", json={"action": "START_REVIEW"})
    r = await api.call("POST", f"/changes/{change['id']}/triage", json={"action": "START_REVIEW"})
    assert r.status_code == 409
    triaged = await api.ok("POST", f"/changes/{change['id']}/triage", json={"action": "ACCEPT", "reason": "учтено"})
    assert triaged["triage_status"] == "ACCEPTED"
    assert len(await api.ok("GET", f"/acts/{law_id}/versions")) == 2

    readiness = await api.ok("GET", "/analytics/readiness")
    assert readiness["cached"] is False
    assert readiness["total_obligations"] == 3
    assert readiness["by_status"]["ATTESTED"] == 1
    assert readiness["evidence_acceptance_pct"] == 100.0
    assert (await api.ok("GET", "/analytics/readiness"))["cached"] is True

    ego = await api.ok("GET", f"/obligations/{p_id}/graph?radius=2")
    assert any(n["id"] == f"act:{law_id}" for n in ego["nodes"])
    exported = await api.ok("GET", "/graph/export")
    assert len(exported["nodes"]) > 10

    repeal = await api.ok("POST", f"/acts/{law_id}/repeal", json={"repealed_on": "2026-12-01"})
    assert [d["act_id"] for d in repeal["derogated_acts"]] == [res["id"]]
    assert repeal["alerts_created"] == 1
    assert repeal["norms"][0]["code"] == "247FZ_3_8"
    assert (await api.call("POST", f"/acts/{law_id}/repeal", json={"repealed_on": "2026-12-01"})).status_code == 409
    alerts = await api.ok("GET", "/alerts?kind=DEROGATION")
    assert alerts[0]["obligation_id"] == r_id
    assert (await api.ok("GET", f"/obligations/{p_id}"))["safe_harbor_acts"] == [clar["id"]]

    r = await api.call("POST", f"/obligations/{s_id}/transitions", json={"action": "MARK_NOT_APPLICABLE"})
    assert r.status_code == 409
    await api.ok(
        "POST", f"/obligations/{s_id}/transitions", json={"action": "MARK_NOT_APPLICABLE", "reason": "отменён"}
    )
    r = await api.call("POST", f"/obligations/{s_id}/tasks", json={"title": "Поздно"})
    assert r.status_code == 409
    r = await api.call("POST", f"/obligations/{r_id}/transitions", json={"action": "CLOSE"})
    assert r.status_code == 409
    listed = await api.ok("GET", f"/obligations?act_id={law_id}&status=NOT_APPLICABLE")
    assert [o["obligation"]["id"] for o in listed] == [s_id]
    due = await api.ok("GET", "/obligations?due_before=2026-11-30")
    assert {o["obligation"]["id"] for o in due} == {r_id}
    assert (await api.ok("GET", f"/obligations/{p_id}"))["next_due"] == "2027-03-31"

    closed = await api.ok("POST", f"/obligations/{p_id}/transitions", json={"action": "CLOSE", "reason": "акт отменён"})
    assert closed["status"] == "CLOSED"
    timeline = await api.ok("GET", f"/audit/obligation/{p_id}")
    actions = [e["action"] for e in timeline]
    assert actions[0] == "OBLIGATION_CREATED"
    assert "ATTESTED" in actions
    assert len(await api.ok("GET", "/acts")) == 3
    assert (await api.ok("GET", f"/acts/{law_id}"))["repealed_on"] == "2026-12-01"

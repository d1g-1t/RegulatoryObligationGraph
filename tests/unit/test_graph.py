from datetime import date
from uuid import UUID, uuid4

import networkx as nx
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from obligation_graph.domain.acts import ActKind
from obligation_graph.domain.errors import CycleDetected, InvalidTransition
from obligation_graph.domain.graph import (
    ActNode,
    AssetKind,
    AssetNode,
    NodeType,
    ObligationGraph,
    ObligationNode,
    ProvisionNode,
    Relation,
    Snapshot,
    asset_id,
    obligation_id,
)
from obligation_graph.domain.lifecycle import Action, ObligationStatus, TriageStatus, transition, triage


def ids(n: int) -> list[UUID]:
    return [uuid4() for _ in range(n)]


@pytest.fixture
def world() -> tuple[Snapshot, dict[str, UUID]]:
    law, decree, order, guide, regional = ids(5)
    o1, o2, o3, o4 = ids(4)
    control, policy, process, system, orphan = ids(5)
    snap = Snapshot(
        acts=[
            ActNode(law, ActKind.FEDERAL_LAW, "ФЗ"),
            ActNode(decree, ActKind.GOVERNMENT_RESOLUTION, "Постановление"),
            ActNode(order, ActKind.FEDERAL_AGENCY_ACT, "Приказ"),
            ActNode(guide, ActKind.OFFICIAL_CLARIFICATION, "Разъяснение"),
            ActNode(regional, ActKind.REGIONAL_ACT, "Закон субъекта"),
        ],
        provisions=[ProvisionNode(law, "ст. 5"), ProvisionNode(law, "ст. 5 ч. 1"), ProvisionNode(order, "п. 3")],
        obligations=[
            ObligationNode(o1, law, "ст. 5 ч. 1", "Уведомить", "OPEN", date(2027, 3, 1), 10),
            ObligationNode(o2, decree, "п. 2", "Внедрить реестр", "IN_PROGRESS", date(2027, 3, 1), 30),
            ObligationNode(o3, order, "п. 3", "Отчитаться", "OPEN", date(2027, 4, 1), 5),
            ObligationNode(o4, regional, "ст. 1", "Региональная обязанность", "CLOSED", None, 0),
        ],
        assets=[
            AssetNode(control, AssetKind.CONTROL, "Контроль уведомлений", 0),
            AssetNode(policy, AssetKind.POLICY, "Политика"),
            AssetNode(process, AssetKind.PROCESS, "Процесс"),
            AssetNode(system, AssetKind.SYSTEM, "CRM"),
            AssetNode(orphan, AssetKind.CONTROL, "Забытый контроль", 2),
        ],
        act_links=[
            (law, decree, Relation.EMPOWERS),
            (decree, order, Relation.EMPOWERS),
            (guide, order, Relation.CLARIFIES),
        ],
        obligation_links=[
            (o2, o3, Relation.PRECEDES),
            (o1, o2, Relation.PRECEDES),
            (o1, o3, Relation.CONFLICTS),
            (o2, o3, Relation.CONFLICTS),
            (o4, o1, Relation.CONFLICTS),
        ],
        mappings=[(o1, control), (o3, policy)],
        asset_links=[
            (control, policy, Relation.DOCUMENTED_IN),
            (control, process, Relation.PERFORMED_IN),
            (process, system, Relation.RUNS_ON),
        ],
    )
    names = dict(
        law=law,
        decree=decree,
        order=order,
        guide=guide,
        regional=regional,
        o1=o1,
        o2=o2,
        o3=o3,
        o4=o4,
        control=control,
        policy=policy,
        process=process,
        system=system,
        orphan=orphan,
    )
    return snap, names


def test_impact_propagates_to_systems(world: tuple[Snapshot, dict[str, UUID]]) -> None:
    snap, n = world
    hits = ObligationGraph(snap).impact_of_provisions(n["law"], ["ст. 5"])
    by_node = {h.node: h for h in hits}
    assert obligation_id(n["o1"]) in by_node
    system = by_node[asset_id(n["system"])]
    assert (
        system.via
        == (Relation.CONTAINS, Relation.ESTABLISHES, Relation.IMPLEMENTED_BY, Relation.PERFORMED_IN, Relation.RUNS_ON)
        or system.distance >= 4
    )
    assert obligation_id(n["o3"]) in by_node
    assert hits[0].distance == 0
    assert all(h.node_type in set(NodeType) for h in hits)


def test_derogation_follows_empowerment(world: tuple[Snapshot, dict[str, UUID]]) -> None:
    snap, n = world
    graph = ObligationGraph(snap)
    lost = graph.derogations(n["law"])
    assert [d.act for d in lost] == [n["decree"], n["order"]]
    assert lost[0].obligations == (n["o2"],)
    assert lost[1].depth == 2
    snap.act_links.append((n["regional"], n["order"], Relation.EMPOWERS))
    assert [d.act for d in ObligationGraph(snap).derogations(n["law"])] == [n["decree"]]


def test_conflicts_resolved_by_legal_force(world: tuple[Snapshot, dict[str, UUID]]) -> None:
    snap, n = world
    outcomes = {(c.first, c.second): c for c in ObligationGraph(snap).conflicts()}
    assert outcomes[(n["o1"], n["o3"])].prevailing == n["o1"]
    assert outcomes[(n["o2"], n["o3"])].outcome == "HIGHER_FORCE_PREVAILS"
    assert outcomes[(n["o4"], n["o1"])].outcome == "MANUAL_REVIEW"
    snap.acts.append(ActNode(uuid4(), ActKind.FEDERAL_AGENCY_ACT, "Другой приказ"))
    twin = ObligationNode(uuid4(), snap.acts[-1].id, "п. 1", "Двойник", "OPEN")
    snap.obligations.append(twin)
    snap.obligation_links.append((n["o3"], twin.id, Relation.CONFLICTS))
    snap.obligation_links.append((n["o3"], uuid4(), Relation.CONFLICTS))
    last = ObligationGraph(snap).conflicts()
    assert last[-1].outcome == "EITHER_SUFFICES"
    assert len(last) == 4


def test_gaps(world: tuple[Snapshot, dict[str, UUID]]) -> None:
    snap, n = world
    gaps = ObligationGraph(snap).gaps()
    assert set(gaps.uncontrolled_obligations) == {n["o2"], n["o3"]}
    assert gaps.controls_without_evidence == [n["control"]]
    assert gaps.orphan_controls == [n["orphan"]]
    assert gaps.clarifications_without_target == []
    snap.act_links.clear()
    assert ObligationGraph(snap).gaps().clarifications_without_target == [n["guide"]]


def test_safe_harbor_and_ego(world: tuple[Snapshot, dict[str, UUID]]) -> None:
    snap, n = world
    graph = ObligationGraph(snap)
    assert graph.safe_harbor(n["o3"]) == [n["guide"]]
    assert graph.safe_harbor(n["o1"]) == []
    assert graph.safe_harbor(uuid4()) == []
    ego = graph.ego(n["o1"], radius=1)
    assert {node["id"] for node in ego["nodes"]} >= {obligation_id(n["o1"]), asset_id(n["control"])}
    assert graph.ego(uuid4()) == {"nodes": [], "edges": []}
    exported = graph.export()
    assert len(exported["nodes"]) == len(graph.g.nodes)


def test_schedule_backward_pass(world: tuple[Snapshot, dict[str, UUID]]) -> None:
    snap, n = world
    items = {i.obligation: i for i in ObligationGraph(snap).schedule()}
    o3, o2, o1 = items[n["o3"]], items[n["o2"]], items[n["o1"]]
    assert o3.effective_deadline == date(2027, 4, 1)
    assert o3.latest_start == date(2027, 3, 27)
    assert o2.effective_deadline == date(2027, 3, 1)
    assert o2.latest_start == date(2027, 1, 30)
    assert o1.effective_deadline == date(2027, 1, 29)
    assert o1.constrained_by == n["o2"]
    assert o1.infeasible


def test_cycle_detection(world: tuple[Snapshot, dict[str, UUID]]) -> None:
    snap, n = world
    graph = ObligationGraph(snap)
    with pytest.raises(CycleDetected, match="цикл"):
        graph.assert_can_precede(n["o3"], n["o1"])
    with pytest.raises(CycleDetected):
        graph.assert_can_precede(n["o1"], n["o1"])
    graph.assert_can_precede(n["o1"], n["o3"])
    with pytest.raises(CycleDetected):
        graph.assert_can_empower(n["order"], n["law"])
    with pytest.raises(CycleDetected):
        graph.assert_can_empower(n["law"], n["law"])
    graph.assert_can_empower(n["law"], n["order"])
    snap.obligation_links.append((n["o3"], n["o1"], Relation.PRECEDES))
    with pytest.raises(CycleDetected):
        ObligationGraph(snap).schedule()


@settings(max_examples=60)
@given(st.lists(st.tuples(st.integers(0, 9), st.integers(0, 9)), max_size=40))
def test_guarded_insertions_keep_dag(pairs: list[tuple[int, int]]) -> None:
    acts = [ActNode(uuid4(), ActKind.FEDERAL_LAW, "ФЗ")]
    obs = [ObligationNode(uuid4(), acts[0].id, f"ст. {i}", f"О{i}", "OPEN", date(2027, 1, 1 + i), i) for i in range(10)]
    snap = Snapshot(acts=acts, obligations=obs)
    for a, b in pairs:
        try:
            ObligationGraph(snap).assert_can_precede(obs[a].id, obs[b].id)
        except CycleDetected:
            continue
        snap.obligation_links.append((obs[a].id, obs[b].id, Relation.PRECEDES))
    graph = ObligationGraph(snap)
    assert nx.is_directed_acyclic_graph(graph.precedence_graph())
    items = {i.obligation: i for i in graph.schedule()}
    for src, dst, _ in snap.obligation_links:
        assert items[src].effective_deadline < items[dst].latest_start
    for item in items.values():
        assert item.effective_deadline <= item.due


@settings(max_examples=60)
@given(st.lists(st.tuples(st.integers(0, 7), st.integers(0, 7)), max_size=20), st.integers(0, 7))
def test_derogation_never_keeps_live_parent(pairs: list[tuple[int, int]], repealed: int) -> None:
    acts = [ActNode(uuid4(), ActKind.GOVERNMENT_RESOLUTION, f"А{i}") for i in range(8)]
    snap = Snapshot(acts=acts)
    for a, b in pairs:
        try:
            ObligationGraph(snap).assert_can_empower(acts[a].id, acts[b].id)
        except CycleDetected:
            continue
        snap.act_links.append((acts[a].id, acts[b].id, Relation.EMPOWERS))
    lost = {d.act for d in ObligationGraph(snap).derogations(acts[repealed].id)}
    dead = lost | {acts[repealed].id}
    for child in lost:
        parents = {s for s, t, _ in snap.act_links if t == child}
        assert parents
        assert parents <= dead


def test_lifecycle_transitions() -> None:
    assert transition(ObligationStatus.OPEN, Action.START) is ObligationStatus.IN_PROGRESS
    assert transition(ObligationStatus.ATTESTED, Action.CLOSE, "исполнено") is ObligationStatus.CLOSED
    with pytest.raises(InvalidTransition, match="основание"):
        transition(ObligationStatus.ATTESTED, Action.CLOSE, " ")
    with pytest.raises(InvalidTransition, match="недопустим"):
        transition(ObligationStatus.OPEN, Action.ATTEST)
    assert triage(TriageStatus.NEW, "START_REVIEW") is TriageStatus.IN_REVIEW
    with pytest.raises(InvalidTransition):
        triage(TriageStatus.ACCEPTED, "REJECT")

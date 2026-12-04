from collections import deque
from dataclasses import dataclass, field
from datetime import date, timedelta
from enum import StrEnum
from uuid import UUID

import networkx as nx

from obligation_graph.domain.acts import ActKind, legal_force
from obligation_graph.domain.errors import CycleDetected


class NodeType(StrEnum):
    ACT = "ACT"
    PROVISION = "PROVISION"
    OBLIGATION = "OBLIGATION"
    ASSET = "ASSET"


class Relation(StrEnum):
    CONTAINS = "CONTAINS"
    EMPOWERS = "EMPOWERS"
    CLARIFIES = "CLARIFIES"
    ESTABLISHES = "ESTABLISHES"
    PRECEDES = "PRECEDES"
    CONFLICTS = "CONFLICTS"
    IMPLEMENTED_BY = "IMPLEMENTED_BY"
    DOCUMENTED_IN = "DOCUMENTED_IN"
    PERFORMED_IN = "PERFORMED_IN"
    RUNS_ON = "RUNS_ON"
    OWNED_BY = "OWNED_BY"


class AssetKind(StrEnum):
    CONTROL = "CONTROL"
    POLICY = "POLICY"
    PROCESS = "PROCESS"
    SYSTEM = "SYSTEM"
    CONTRACT = "CONTRACT"
    BUSINESS_UNIT = "BUSINESS_UNIT"


ASSET_RELATIONS: frozenset[Relation] = frozenset(
    {Relation.DOCUMENTED_IN, Relation.PERFORMED_IN, Relation.RUNS_ON, Relation.OWNED_BY}
)
IMPACT_RELATIONS: frozenset[Relation] = frozenset(
    {Relation.ESTABLISHES, Relation.PRECEDES, Relation.IMPLEMENTED_BY, Relation.EMPOWERS, Relation.CONTAINS}
    | ASSET_RELATIONS
)
INACTIVE_OBLIGATION_STATUSES: frozenset[str] = frozenset({"CLOSED", "NOT_APPLICABLE"})


@dataclass(frozen=True, slots=True)
class ActNode:
    id: UUID
    kind: ActKind
    title: str
    repealed_on: date | None = None


@dataclass(frozen=True, slots=True)
class ProvisionNode:
    act_id: UUID
    key: str


@dataclass(frozen=True, slots=True)
class ObligationNode:
    id: UUID
    act_id: UUID
    provision_key: str
    title: str
    status: str
    due: date | None = None
    lead_time_days: int = 0


@dataclass(frozen=True, slots=True)
class AssetNode:
    id: UUID
    kind: AssetKind
    name: str
    accepted_evidence: int = 0


@dataclass(frozen=True, slots=True)
class Edge:
    source: str
    target: str
    relation: Relation


@dataclass(slots=True)
class Snapshot:
    acts: list[ActNode] = field(default_factory=list)
    provisions: list[ProvisionNode] = field(default_factory=list)
    obligations: list[ObligationNode] = field(default_factory=list)
    assets: list[AssetNode] = field(default_factory=list)
    act_links: list[tuple[UUID, UUID, Relation]] = field(default_factory=list)
    obligation_links: list[tuple[UUID, UUID, Relation]] = field(default_factory=list)
    mappings: list[tuple[UUID, UUID]] = field(default_factory=list)
    asset_links: list[tuple[UUID, UUID, Relation]] = field(default_factory=list)


def act_id(value: UUID) -> str:
    return f"act:{value}"


def provision_id(act: UUID, key: str) -> str:
    return f"provision:{act}:{key}"


def obligation_id(value: UUID) -> str:
    return f"obligation:{value}"


def asset_id(value: UUID) -> str:
    return f"asset:{value}"


@dataclass(frozen=True, slots=True)
class ImpactHit:
    node: str
    node_type: NodeType
    label: str
    distance: int
    path: tuple[str, ...]
    via: tuple[Relation, ...]


@dataclass(frozen=True, slots=True)
class ConflictResolution:
    first: UUID
    second: UUID
    outcome: str
    prevailing: UUID | None
    basis: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class Derogation:
    act: UUID
    caused_by: UUID
    depth: int
    obligations: tuple[UUID, ...]


@dataclass(frozen=True, slots=True)
class ScheduleItem:
    obligation: UUID
    due: date | None
    effective_deadline: date | None
    latest_start: date | None
    constrained_by: UUID | None
    infeasible: bool


@dataclass(slots=True)
class Gaps:
    uncontrolled_obligations: list[UUID] = field(default_factory=list)
    controls_without_evidence: list[UUID] = field(default_factory=list)
    orphan_controls: list[UUID] = field(default_factory=list)
    clarifications_without_target: list[UUID] = field(default_factory=list)


class ObligationGraph:
    def __init__(self, snapshot: Snapshot) -> None:
        self.snapshot = snapshot
        self.g: nx.MultiDiGraph = nx.MultiDiGraph()
        self._acts = {a.id: a for a in snapshot.acts}
        self._obligations = {o.id: o for o in snapshot.obligations}
        self._assets = {a.id: a for a in snapshot.assets}
        for a in snapshot.acts:
            self.g.add_node(act_id(a.id), type=NodeType.ACT, label=a.title, kind=a.kind.value)
        for p in snapshot.provisions:
            pid = provision_id(p.act_id, p.key)
            self.g.add_node(pid, type=NodeType.PROVISION, label=p.key)
            self._edge(act_id(p.act_id), pid, Relation.CONTAINS)
        for o in snapshot.obligations:
            oid = obligation_id(o.id)
            self.g.add_node(oid, type=NodeType.OBLIGATION, label=o.title, status=o.status)
            pid = provision_id(o.act_id, o.provision_key)
            if pid not in self.g:
                self.g.add_node(pid, type=NodeType.PROVISION, label=o.provision_key)
                self._edge(act_id(o.act_id), pid, Relation.CONTAINS)
            self._edge(pid, oid, Relation.ESTABLISHES)
        for s in snapshot.assets:
            self.g.add_node(asset_id(s.id), type=NodeType.ASSET, label=s.name, kind=s.kind.value)
        for src, dst, rel in snapshot.act_links:
            self._edge(act_id(src), act_id(dst), rel)
        for src, dst, rel in snapshot.obligation_links:
            self._edge(obligation_id(src), obligation_id(dst), rel)
        for ob, asset in snapshot.mappings:
            self._edge(obligation_id(ob), asset_id(asset), Relation.IMPLEMENTED_BY)
        for src, dst, rel in snapshot.asset_links:
            self._edge(asset_id(src), asset_id(dst), rel)

    def _edge(self, source: str, target: str, relation: Relation) -> None:
        if not self.g.has_edge(source, target, key=relation):
            self.g.add_edge(source, target, key=relation, relation=relation)

    def precedence_graph(self) -> nx.DiGraph:
        dag: nx.DiGraph = nx.DiGraph()
        dag.add_nodes_from(self._obligations)
        for src, dst, rel in self.snapshot.obligation_links:
            if rel is Relation.PRECEDES:
                dag.add_edge(src, dst)
        return dag

    def assert_can_precede(self, prerequisite: UUID, dependent: UUID) -> None:
        if prerequisite == dependent:
            raise CycleDetected("обязанность не может предшествовать самой себе")
        dag = self.precedence_graph()
        if dependent in dag and prerequisite in dag and nx.has_path(dag, dependent, prerequisite):
            cycle = nx.shortest_path(dag, dependent, prerequisite)
            raise CycleDetected("цикл зависимостей: " + " → ".join(str(n) for n in [*cycle, dependent]))

    def assert_can_empower(self, source: UUID, target: UUID) -> None:
        if source == target:
            raise CycleDetected("акт не может делегировать полномочия самому себе")
        empower: nx.DiGraph = nx.DiGraph((s, t) for s, t, r in self.snapshot.act_links if r is Relation.EMPOWERS)
        if target in empower and source in empower and nx.has_path(empower, target, source):
            raise CycleDetected("цикл делегирования полномочий между актами")

    def impact(self, seeds: list[str], max_depth: int = 6) -> list[ImpactHit]:
        seen: dict[str, ImpactHit] = {}
        queue: deque[tuple[str, tuple[str, ...], tuple[Relation, ...]]] = deque(
            (s, (s,), ()) for s in seeds if s in self.g
        )
        while queue:
            node, path, via = queue.popleft()
            if node in seen or len(path) - 1 > max_depth:
                continue
            data = self.g.nodes[node]
            seen[node] = ImpactHit(node, data["type"], data["label"], len(path) - 1, path, via)
            for _, nxt, rel in self.g.out_edges(node, keys=True):
                if rel in IMPACT_RELATIONS and nxt not in seen:
                    queue.append((nxt, (*path, nxt), (*via, rel)))
        return sorted(seen.values(), key=lambda h: (h.distance, h.node))

    def impact_of_provisions(self, act: UUID, keys: list[str]) -> list[ImpactHit]:
        seeds = [provision_id(act, k) for k in keys]
        prefixed = [
            n
            for n, d in self.g.nodes(data=True)
            if d["type"] is NodeType.PROVISION and any(n.startswith(s + " ") for s in seeds)
        ]
        return self.impact(seeds + prefixed)

    def derogations(self, repealed: UUID) -> list[Derogation]:
        empower: dict[UUID, set[UUID]] = {}
        for src, dst, rel in self.snapshot.act_links:
            if rel is Relation.EMPOWERS:
                empower.setdefault(dst, set()).add(src)
        lost: dict[UUID, tuple[UUID, int]] = {}
        dead = {repealed} | {a.id for a in self.snapshot.acts if a.repealed_on is not None}
        frontier = [repealed]
        depth = 0
        while frontier:
            depth += 1
            nxt: list[UUID] = []
            for cause in frontier:
                for child, parents in empower.items():
                    if cause in parents and child not in lost and child not in dead and parents <= dead | set(lost):
                        lost[child] = (cause, depth)
                        nxt.append(child)
            frontier = nxt
        return [
            Derogation(
                act=child,
                caused_by=cause,
                depth=d,
                obligations=tuple(
                    sorted(
                        o.id
                        for o in self.snapshot.obligations
                        if o.act_id == child and o.status not in INACTIVE_OBLIGATION_STATUSES
                    )
                ),
            )
            for child, (cause, d) in sorted(lost.items(), key=lambda kv: (kv[1][1], str(kv[0])))
        ]

    def conflicts(self) -> list[ConflictResolution]:
        result = []
        seen: set[frozenset[UUID]] = set()
        for a, b, rel in self.snapshot.obligation_links:
            if rel is not Relation.CONFLICTS or a not in self._obligations or b not in self._obligations:
                continue
            if frozenset((a, b)) in seen:
                continue
            seen.add(frozenset((a, b)))
            result.append(resolve_conflict(self._obligations[a], self._obligations[b], self._acts))
        return result

    def gaps(self) -> Gaps:
        gaps = Gaps()
        controls = {a.id for a in self.snapshot.assets if a.kind is AssetKind.CONTROL}
        controlled: dict[UUID, set[UUID]] = {}
        for ob, asset in self.snapshot.mappings:
            controlled.setdefault(ob, set()).add(asset)
        mapped_controls = {a for assets in controlled.values() for a in assets if a in controls}
        for o in self.snapshot.obligations:
            if o.status in INACTIVE_OBLIGATION_STATUSES:
                continue
            if not controlled.get(o.id, set()) & controls:
                gaps.uncontrolled_obligations.append(o.id)
        for c in sorted(controls, key=str):
            if c not in mapped_controls:
                gaps.orphan_controls.append(c)
            if self._assets[c].accepted_evidence == 0 and c in mapped_controls:
                gaps.controls_without_evidence.append(c)
        clarified = {s for s, _, r in self.snapshot.act_links if r is Relation.CLARIFIES}
        for a in self.snapshot.acts:
            if a.kind in (ActKind.OFFICIAL_CLARIFICATION, ActKind.COMPLIANCE_GUIDE) and a.id not in clarified:
                gaps.clarifications_without_target.append(a.id)
        gaps.uncontrolled_obligations.sort(key=str)
        return gaps

    def safe_harbor(self, obligation: UUID) -> list[UUID]:
        ob = self._obligations.get(obligation)
        if ob is None:
            return []
        return sorted(
            (
                s
                for s, t, r in self.snapshot.act_links
                if r is Relation.CLARIFIES and t == ob.act_id and s in self._acts and self._acts[s].repealed_on is None
            ),
            key=str,
        )

    def schedule(self) -> list[ScheduleItem]:
        dag = self.precedence_graph()
        try:
            order = list(nx.topological_sort(dag))
        except nx.NetworkXUnfeasible as exc:
            raise CycleDetected("граф зависимостей содержит цикл") from exc
        deadline: dict[UUID, date | None] = {}
        start: dict[UUID, date | None] = {}
        cause: dict[UUID, UUID | None] = {}
        for node in reversed(order):
            ob = self._obligations[node]
            best, who = ob.due, None
            for succ in dag.successors(node):
                limit = start[succ]
                if limit is not None:
                    limit -= timedelta(days=1)
                    if best is None or limit < best:
                        best, who = limit, succ
            deadline[node] = best
            cause[node] = who
            start[node] = best - timedelta(days=ob.lead_time_days) if best is not None else None
        items = []
        for node in order:
            ob = self._obligations[node]
            infeasible = any(
                ob.due is not None and self._obligations[s].due is not None and ob.due >= self._obligations[s].due
                for s in dag.successors(node)
            )
            items.append(ScheduleItem(node, ob.due, deadline[node], start[node], cause[node], infeasible))
        return items

    def ego(self, obligation: UUID, radius: int = 2) -> dict[str, object]:
        center = obligation_id(obligation)
        undirected = self.g.to_undirected(as_view=True)
        nodes = nx.ego_graph(undirected, center, radius=radius).nodes if center in self.g else []
        return export(self.g.subgraph(nodes))

    def export(self) -> dict[str, object]:
        return export(self.g)


def export(graph: nx.MultiDiGraph) -> dict[str, object]:
    return {
        "nodes": [
            {"id": n, **{k: (v.value if isinstance(v, StrEnum) else v) for k, v in d.items()}}
            for n, d in sorted(graph.nodes(data=True))
        ],
        "edges": [
            {"source": u, "target": v, "relation": k.value if isinstance(k, StrEnum) else k}
            for u, v, k in sorted(graph.edges(keys=True), key=lambda e: (e[0], e[1], str(e[2])))
        ],
    }


FEDERAL_KINDS: frozenset[ActKind] = frozenset(
    {
        ActKind.FEDERAL_CONSTITUTIONAL_LAW,
        ActKind.FEDERAL_LAW,
        ActKind.PRESIDENTIAL_DECREE,
        ActKind.GOVERNMENT_RESOLUTION,
        ActKind.FEDERAL_AGENCY_ACT,
        ActKind.CENTRAL_BANK_ACT,
    }
)
SUBNATIONAL_KINDS: frozenset[ActKind] = frozenset({ActKind.REGIONAL_ACT, ActKind.MUNICIPAL_ACT})


def resolve_conflict(a: ObligationNode, b: ObligationNode, acts: dict[UUID, ActNode]) -> ConflictResolution:
    kind_a, kind_b = acts[a.act_id].kind, acts[b.act_id].kind
    if {kind_a, kind_b} & SUBNATIONAL_KINDS and {kind_a, kind_b} & FEDERAL_KINDS:
        return ConflictResolution(a.id, b.id, "MANUAL_REVIEW", None, ("KONST_76_5", "247FZ_3_7"))
    force_a, force_b = legal_force(kind_a), legal_force(kind_b)
    if force_a == force_b:
        return ConflictResolution(a.id, b.id, "EITHER_SUFFICES", None, ("247FZ_3_7",))
    winner = a.id if force_a > force_b else b.id
    return ConflictResolution(a.id, b.id, "HIGHER_FORCE_PREVAILS", winner, ("247FZ_3_7",))

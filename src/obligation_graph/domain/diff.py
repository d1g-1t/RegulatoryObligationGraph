import re
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from enum import IntEnum, StrEnum

from obligation_graph.domain.provisions import Provision
from obligation_graph.domain.terms import Term, Unit


class ChangeKind(StrEnum):
    ADDED = "ADDED"
    REMOVED = "REMOVED"
    MODIFIED = "MODIFIED"


class Severity(IntEnum):
    INFO = 0
    LOW = 1
    MEDIUM = 2
    HIGH = 3
    CRITICAL = 4


class Modality(StrEnum):
    DUTY = "DUTY"
    PROHIBITION = "PROHIBITION"
    PERMISSION = "PERMISSION"
    SANCTION = "SANCTION"
    DEADLINE = "DEADLINE"


PATTERNS: dict[Modality, re.Pattern[str]] = {
    Modality.PROHIBITION: re.compile(r"\b(не допускается|запрещается|не вправе|не может|не могут)\b", re.I),
    Modality.DUTY: re.compile(r"\b(обязан[аоы]?|должн[аоы]?|долж[её]н|обеспечива[ею]т|подлеж[аи]т)\b", re.I),
    Modality.PERMISSION: re.compile(r"(?<!не )\b(вправе|может|могут)\b", re.I),
    Modality.SANCTION: re.compile(r"\b(штраф\w*|ответственност\w*|дисквалификац\w*)\b", re.I),
    Modality.DEADLINE: re.compile(r"\b(в течение|не позднее|не реже|срок\w*)\b", re.I),
}

NUMBER_WORDS: dict[str, int] = {
    "одного": 1,
    "двух": 2,
    "трех": 3,
    "трёх": 3,
    "пяти": 5,
    "семи": 7,
    "десяти": 10,
    "пятнадцати": 15,
    "двадцати": 20,
    "тридцати": 30,
    "сорока пяти": 45,
    "шестидесяти": 60,
    "девяноста": 90,
}
TERM = re.compile(
    r"в течение\s+(?P<num>\d+|[а-яё]+(?: пяти)?)\s*(?:\([^)]*\)\s*)?(?P<kind>рабочих\s+|календарных\s+)?"
    r"(?P<unit>дн|недел|месяц|лет|год)",
    re.I,
)


@dataclass(frozen=True, slots=True)
class ProvisionChange:
    key: str
    kind: ChangeKind
    old_text: str | None
    new_text: str | None
    similarity: float
    severity: Severity
    modalities_added: tuple[Modality, ...] = ()
    modalities_removed: tuple[Modality, ...] = ()
    old_term: Term | None = None
    new_term: Term | None = None
    notes: tuple[str, ...] = ()


@dataclass(slots=True)
class DiffResult:
    changes: list[ProvisionChange] = field(default_factory=list)

    @property
    def severity(self) -> Severity:
        return max((c.severity for c in self.changes), default=Severity.INFO)

    @property
    def changed_keys(self) -> list[str]:
        return [c.key for c in self.changes]


def modalities(text: str | None) -> frozenset[Modality]:
    if not text:
        return frozenset()
    found = {m for m, p in PATTERNS.items() if p.search(text)}
    if Modality.PROHIBITION in found and not PATTERNS[Modality.PERMISSION].search(
        PATTERNS[Modality.PROHIBITION].sub("", text)
    ):
        found.discard(Modality.PERMISSION)
    return frozenset(found)


def sanction_tokens(text: str | None) -> set[str]:
    if not text:
        return set()
    return {m.group(0).lower()[:7] for m in PATTERNS[Modality.SANCTION].finditer(text)}


def extract_term(text: str | None) -> Term | None:
    if not text:
        return None
    m = TERM.search(text)
    if not m:
        return None
    raw = m.group("num").lower()
    amount = int(raw) if raw.isdigit() else NUMBER_WORDS.get(raw)
    if not amount:
        return None
    unit_stem = m.group("unit").lower()
    if unit_stem == "дн":
        unit = Unit.WORKING_DAYS if (m.group("kind") or "").lower().startswith("рабоч") else Unit.CALENDAR_DAYS
    elif unit_stem == "недел":
        unit = Unit.WEEKS
    elif unit_stem == "месяц":
        unit = Unit.MONTHS
    else:
        unit = Unit.YEARS
    return Term(amount, unit)


APPROX_DAYS: dict[Unit, float] = {
    Unit.CALENDAR_DAYS: 1,
    Unit.WORKING_DAYS: 1.4,
    Unit.WEEKS: 7,
    Unit.MONTHS: 30.4,
    Unit.QUARTERS: 91.3,
    Unit.YEARS: 365.25,
}


def approx_days(term: Term) -> float:
    return term.amount * APPROX_DAYS[term.unit]


def _severity(
    kind: ChangeKind, added: frozenset[Modality], removed: frozenset[Modality], old: Term | None, new: Term | None
) -> tuple[Severity, list[str]]:
    notes: list[str] = []
    level = Severity.LOW
    if Modality.SANCTION in added:
        level = Severity.CRITICAL
        notes.append("Введена или изменена ответственность")
    if added & {Modality.DUTY, Modality.PROHIBITION}:
        level = max(level, Severity.HIGH)
        notes.append("Новая обязанность или запрет")
    if old and new and approx_days(new) < approx_days(old):
        level = max(level, Severity.HIGH)
        notes.append("Срок исполнения сокращён")
    elif old and new and approx_days(new) > approx_days(old):
        level = max(level, Severity.MEDIUM)
        notes.append("Срок исполнения увеличен")
    if removed & {Modality.DUTY, Modality.PROHIBITION} and not added & {Modality.DUTY, Modality.PROHIBITION}:
        level = max(level, Severity.MEDIUM)
        notes.append("Обязанность или запрет отменены")
    if kind is ChangeKind.MODIFIED and level is Severity.LOW and (added or removed):
        level = Severity.MEDIUM
    return level, notes


def diff(previous: list[Provision], current: list[Provision]) -> DiffResult:
    before = {p.key: p.text for p in previous}
    after = {p.key: p.text for p in current}
    result = DiffResult()
    ordered = [p.key for p in current] + [p.key for p in previous if p.key not in after]
    for key in ordered:
        old, new = before.get(key), after.get(key)
        if old == new:
            continue
        if old is None:
            kind, similarity = ChangeKind.ADDED, 0.0
        elif new is None:
            kind, similarity = ChangeKind.REMOVED, 0.0
        else:
            kind, similarity = ChangeKind.MODIFIED, round(SequenceMatcher(None, old, new).ratio(), 4)
        old_m, new_m = modalities(old), modalities(new)
        old_t, new_t = extract_term(old), extract_term(new)
        added = new_m - old_m
        if sanction_tokens(new) - sanction_tokens(old):
            added |= {Modality.SANCTION}
        severity, notes = _severity(kind, added, old_m - new_m, old_t, new_t)
        result.changes.append(
            ProvisionChange(
                key=key,
                kind=kind,
                old_text=old,
                new_text=new,
                similarity=similarity,
                severity=severity,
                modalities_added=tuple(sorted(added)),
                modalities_removed=tuple(sorted(old_m - new_m)),
                old_term=old_t,
                new_term=new_t,
                notes=tuple(notes),
            )
        )
    return result

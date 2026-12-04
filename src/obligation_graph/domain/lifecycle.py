from enum import StrEnum

from obligation_graph.domain.errors import InvalidTransition


class ObligationStatus(StrEnum):
    OPEN = "OPEN"
    IN_PROGRESS = "IN_PROGRESS"
    IMPLEMENTED = "IMPLEMENTED"
    ATTESTED = "ATTESTED"
    CLOSED = "CLOSED"
    NOT_APPLICABLE = "NOT_APPLICABLE"


class Action(StrEnum):
    START = "START"
    IMPLEMENT = "IMPLEMENT"
    ATTEST = "ATTEST"
    REOPEN = "REOPEN"
    CLOSE = "CLOSE"
    MARK_NOT_APPLICABLE = "MARK_NOT_APPLICABLE"


S = ObligationStatus
TRANSITIONS: dict[tuple[ObligationStatus, Action], ObligationStatus] = {
    (S.OPEN, Action.START): S.IN_PROGRESS,
    (S.OPEN, Action.IMPLEMENT): S.IMPLEMENTED,
    (S.IN_PROGRESS, Action.IMPLEMENT): S.IMPLEMENTED,
    (S.IMPLEMENTED, Action.ATTEST): S.ATTESTED,
    (S.IMPLEMENTED, Action.REOPEN): S.IN_PROGRESS,
    (S.ATTESTED, Action.REOPEN): S.IN_PROGRESS,
    (S.ATTESTED, Action.CLOSE): S.CLOSED,
    (S.OPEN, Action.MARK_NOT_APPLICABLE): S.NOT_APPLICABLE,
    (S.IN_PROGRESS, Action.MARK_NOT_APPLICABLE): S.NOT_APPLICABLE,
    (S.CLOSED, Action.REOPEN): S.IN_PROGRESS,
    (S.NOT_APPLICABLE, Action.REOPEN): S.OPEN,
}
REASON_REQUIRED: frozenset[Action] = frozenset({Action.CLOSE, Action.MARK_NOT_APPLICABLE, Action.REOPEN})


def transition(status: ObligationStatus, action: Action, reason: str | None = None) -> ObligationStatus:
    target = TRANSITIONS.get((status, action))
    if target is None:
        raise InvalidTransition(f"переход {action} недопустим из статуса {status}")
    if action in REASON_REQUIRED and not (reason and reason.strip()):
        raise InvalidTransition(f"для {action} нужно указать основание")
    return target


class AttestationResult(StrEnum):
    COMPLIANT = "COMPLIANT"
    PARTIALLY_COMPLIANT = "PARTIALLY_COMPLIANT"
    NON_COMPLIANT = "NON_COMPLIANT"


class EvidenceStatus(StrEnum):
    PENDING = "PENDING"
    ACCEPTED = "ACCEPTED"
    REJECTED = "REJECTED"


class TaskStatus(StrEnum):
    OPEN = "OPEN"
    DONE = "DONE"
    CANCELLED = "CANCELLED"


class TriageStatus(StrEnum):
    NEW = "NEW"
    IN_REVIEW = "IN_REVIEW"
    ACCEPTED = "ACCEPTED"
    REJECTED = "REJECTED"


TRIAGE: dict[tuple[TriageStatus, str], TriageStatus] = {
    (TriageStatus.NEW, "START_REVIEW"): TriageStatus.IN_REVIEW,
    (TriageStatus.NEW, "ACCEPT"): TriageStatus.ACCEPTED,
    (TriageStatus.NEW, "REJECT"): TriageStatus.REJECTED,
    (TriageStatus.IN_REVIEW, "ACCEPT"): TriageStatus.ACCEPTED,
    (TriageStatus.IN_REVIEW, "REJECT"): TriageStatus.REJECTED,
}


def triage(status: TriageStatus, action: str) -> TriageStatus:
    target = TRIAGE.get((status, action))
    if target is None:
        raise InvalidTransition(f"действие {action} недопустимо для изменения в статусе {status}")
    return target


class Role(StrEnum):
    ADMIN = "ADMIN"
    COMPLIANCE_OFFICER = "COMPLIANCE_OFFICER"
    LEGAL_COUNSEL = "LEGAL_COUNSEL"
    CONTROL_OWNER = "CONTROL_OWNER"
    AUDITOR = "AUDITOR"
    VIEWER = "VIEWER"


EDITORS: frozenset[Role] = frozenset({Role.ADMIN, Role.COMPLIANCE_OFFICER, Role.LEGAL_COUNSEL})
EXECUTORS: frozenset[Role] = EDITORS | {Role.CONTROL_OWNER}
REVIEWERS: frozenset[Role] = frozenset({Role.ADMIN, Role.COMPLIANCE_OFFICER, Role.AUDITOR})

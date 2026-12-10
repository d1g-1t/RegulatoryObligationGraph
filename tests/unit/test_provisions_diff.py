from hypothesis import given
from hypothesis import strategies as st

from obligation_graph.domain.diff import ChangeKind, Modality, Severity, diff, extract_term, modalities
from obligation_graph.domain.provisions import Provision, parse
from obligation_graph.domain.terms import Term, Unit

LAW_V1 = """
Статья 5. Обязанности оператора
1. Оператор обязан уведомить уполномоченный орган в течение 10 рабочих дней.
2. Оператор вправе поручить обработку другому лицу.
1) при наличии договора;
2) при наличии согласия.
а) в письменной форме;
Статья 6. Ответственность
За нарушение применяется предупреждение.
"""

LAW_V2 = """
Статья 5. Обязанности оператора
1. Оператор обязан уведомить уполномоченный орган в течение 3 рабочих дней.
2. Оператор вправе поручить обработку другому лицу.
1) при наличии договора;
3. Оператор не вправе передавать данные за рубеж без уведомления.
Статья 6. Ответственность
За нарушение налагается административный штраф.
"""

ORDER = """
Утвердить порядок.
1. Организации представляют отчёт ежеквартально.
1) в электронной форме;
а) с электронной подписью;
2. Отчёт должен содержать сведения о контролях.
"""


def test_parse_law_structure() -> None:
    keys = [p.key for p in parse(LAW_V1)]
    assert keys == [
        "ст. 5",
        "ст. 5 ч. 1",
        "ст. 5 ч. 2",
        "ст. 5 ч. 2 п. 1",
        "ст. 5 ч. 2 п. 2",
        "ст. 5 ч. 2 п. 2 пп. а",
        "ст. 6",
    ]
    assert parse(LAW_V1)[-1].text == "Ответственность За нарушение применяется предупреждение."


def test_parse_order_without_articles() -> None:
    keys = [p.key for p in parse(ORDER)]
    assert keys == ["преамбула", "п. 1", "п. 1 пп. 1", "п. 1 пп. 1 пп. а", "п. 2"]


def test_structural_diff_and_severity() -> None:
    result = diff(parse(LAW_V1), parse(LAW_V2))
    by_key = {c.key: c for c in result.changes}
    assert by_key["ст. 5 ч. 1"].kind is ChangeKind.MODIFIED
    assert by_key["ст. 5 ч. 1"].new_term == Term(3, Unit.WORKING_DAYS)
    assert "Срок исполнения сокращён" in by_key["ст. 5 ч. 1"].notes
    assert by_key["ст. 5 ч. 3"].kind is ChangeKind.ADDED
    assert by_key["ст. 5 ч. 3"].severity is Severity.HIGH
    assert by_key["ст. 5 ч. 2 п. 2"].kind is ChangeKind.REMOVED
    assert by_key["ст. 6"].severity is Severity.CRITICAL
    assert result.severity is Severity.CRITICAL
    assert "ст. 5 ч. 2" not in by_key


def test_relief_and_extension() -> None:
    old = [Provision("п. 1", "Организация обязана представить отчёт в течение пяти дней.", 0)]
    new = [Provision("п. 1", "Организация представляет отчёт по желанию в течение 2 месяцев.", 0)]
    change = diff(old, new).changes[0]
    assert change.severity is Severity.MEDIUM
    assert "Срок исполнения увеличен" in change.notes
    assert "Обязанность или запрет отменены" in change.notes
    assert diff([], []).severity is Severity.INFO


def test_modalities_and_terms() -> None:
    assert modalities("Не допускается обработка") == {Modality.PROHIBITION}
    assert Modality.PERMISSION in modalities("Оператор вправе")
    assert modalities(None) == frozenset()
    assert extract_term("в течение тридцати календарных дней") == Term(30, Unit.CALENDAR_DAYS)
    assert extract_term("в течение 2 (двух) недель") == Term(2, Unit.WEEKS)
    assert extract_term("в течение одного года") == Term(1, Unit.YEARS)
    assert extract_term("в течение нескольких дней") is None
    assert extract_term("без срока") is None
    assert extract_term(None) is None


provision_lists = st.dictionaries(
    st.sampled_from([f"п. {i}" for i in range(1, 9)]),
    st.text(alphabet="абвгд обязан вправе", min_size=1, max_size=40),
    max_size=8,
).map(lambda d: [Provision(k, v, i) for i, (k, v) in enumerate(d.items())])


@given(provision_lists)
def test_diff_identity(items: list[Provision]) -> None:
    assert diff(items, items).changes == []


@given(provision_lists, provision_lists)
def test_diff_is_antisymmetric(a: list[Provision], b: list[Provision]) -> None:
    forward = {c.key: c.kind for c in diff(a, b).changes}
    backward = {c.key: c.kind for c in diff(b, a).changes}
    assert forward.keys() == backward.keys()
    mirror = {ChangeKind.ADDED: ChangeKind.REMOVED, ChangeKind.REMOVED: ChangeKind.ADDED}
    for key, kind in forward.items():
        assert backward[key] is mirror.get(kind, ChangeKind.MODIFIED)
    texts_a, texts_b = {p.key: p.text for p in a}, {p.key: p.text for p in b}
    expected = {k for k in texts_a.keys() | texts_b.keys() if texts_a.get(k) != texts_b.get(k)}
    assert set(forward) == expected

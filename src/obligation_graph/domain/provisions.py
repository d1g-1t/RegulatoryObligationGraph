import re
from dataclasses import dataclass

ARTICLE = re.compile(r"^Статья\s+(\d+(?:\.\d+)*)\.?\s*(.*)$")
PART = re.compile(r"^(\d+(?:\.\d+)*)\.\s+(.+)$")
CLAUSE = re.compile(r"^(\d+(?:\.\d+)*)\)\s*(.+)$")
SUBCLAUSE = re.compile(r"^([а-яё])\)\s*(.+)$")


@dataclass(frozen=True, slots=True)
class Provision:
    key: str
    text: str
    ordinal: int


def normalize(text: str) -> str:
    return re.sub(r"\s+", " ", text.replace("\u00a0", " ")).strip()


def parse(text: str) -> list[Provision]:
    has_articles = any(ARTICLE.match(normalize(line)) for line in text.splitlines())
    level_names = ("ч.", "п.", "пп.") if has_articles else ("п.", "пп.", "пп.")
    article: str | None = None
    part: str | None = None
    clause: str | None = None
    current: str | None = None
    order: list[str] = []
    bodies: dict[str, list[str]] = {}

    def open_node(key: str, body: str) -> str:
        if key not in bodies:
            order.append(key)
            bodies[key] = []
        if body:
            bodies[key].append(body)
        return key

    for raw in text.splitlines():
        line = normalize(raw)
        if not line:
            continue
        if m := ARTICLE.match(line):
            article, part, clause = m.group(1), None, None
            current = open_node(f"ст. {article}", m.group(2))
        elif m := PART.match(line):
            part, clause = m.group(1), None
            prefix = f"ст. {article} " if article else ""
            current = open_node(f"{prefix}{level_names[0]} {part}", m.group(2))
        elif (m := CLAUSE.match(line)) and (part or article):
            clause = m.group(1)
            current = open_node(f"{_base(article, part, level_names)} {level_names[1]} {clause}", m.group(2))
        elif (m := SUBCLAUSE.match(line)) and clause:
            key = f"{_base(article, part, level_names)} {level_names[1]} {clause} {level_names[2]} {m.group(1)}"
            current = open_node(key, m.group(2))
        else:
            current = open_node(current or "преамбула", line)
    return [Provision(key, " ".join(bodies[key]), i) for i, key in enumerate(order) if bodies[key]]


def _base(article: str | None, part: str | None, names: tuple[str, str, str]) -> str:
    segments = []
    if article:
        segments.append(f"ст. {article}")
    if part:
        segments.append(f"{names[0]} {part}")
    return " ".join(segments)

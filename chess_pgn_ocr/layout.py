"""Геометрия экрана: строки, колонки, поиск панели ходов.

Ключевая идея «универсальности»: мы не привязываемся к координатам
конкретного сайта. Мы группируем OCR-боксы в строки, отбираем строки,
похожие на «12. Bxc6+ 2.3s bxc6 2.2s», и считаем панелью самый длинный
устойчивый кластер таких строк в любом месте кадра.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterable, Optional, Sequence

from .ocr import TextBox
from .san import is_time_token, move_number, resolve


# ---------------------------------------------------------------------------
# Строки
# ---------------------------------------------------------------------------

@dataclass
class Row:
    """Горизонтальная строка OCR-боксов (y-координаты общие)."""

    boxes: list[TextBox] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.boxes.sort(key=lambda b: b.x0)

    def add(self, box: TextBox) -> None:
        self.boxes.append(box)
        self.boxes.sort(key=lambda b: b.x0)

    @property
    def y0(self) -> float:
        return min(b.y0 for b in self.boxes)

    @property
    def y1(self) -> float:
        return max(b.y1 for b in self.boxes)

    @property
    def x0(self) -> float:
        return min(b.x0 for b in self.boxes)

    @property
    def x1(self) -> float:
        return max(b.x1 for b in self.boxes)

    @property
    def cy(self) -> float:
        return (self.y0 + self.y1) / 2.0

    @property
    def height(self) -> float:
        return self.y1 - self.y0

    @property
    def text(self) -> str:
        return " ".join(b.text for b in self.boxes)


def group_rows(boxes: Sequence[TextBox], join_ratio: float = 0.5) -> list[Row]:
    """Склеивает боксы в строки по вертикальному перекрытию.

    ``join_ratio`` — какая доля меньшей высоты должна пересекаться,
    чтобы боксы считались одной строкой.
    """
    rows: list[Row] = []
    for box in sorted(boxes, key=lambda b: (b.cy, b.x0)):
        target: Optional[Row] = None
        for row in reversed(rows):
            overlap = min(row.y1, box.y1) - max(row.y0, box.y0)
            smaller = min(row.height, box.height)
            if smaller > 0 and overlap / smaller >= join_ratio:
                target = row
                break
            if row.cy < box.cy - 3 * max(box.height, 1.0):
                break
        if target is None:
            rows.append(Row([box]))
        else:
            target.add(box)
    rows.sort(key=lambda r: r.cy)
    return rows


# ---------------------------------------------------------------------------
# Разбор одной строки списка ходов
# ---------------------------------------------------------------------------

@dataclass
class ParsedRow:
    """Строка вида «12. Bxc6+ 2.3s bxc6 2.2s» в разобранном виде.

    ``number`` может быть ``None``: OCR иногда теряет номер хода, и тогда
    номер восстанавливается по соседним строкам (см. :func:`assign_numbers`).
    """

    number: Optional[int]
    tokens: list[tuple[str, float]]  # [(SAN, центр по X), ...]
    raw: str
    conf: float
    y0: float
    y1: float
    x0: float = 0.0
    x1: float = 0.0

    @property
    def cy(self) -> float:
        return (self.y0 + self.y1) / 2.0


def _find_number_index(boxes: Sequence[TextBox]) -> Optional[int]:
    """Ищет бокс с номером хода, за которым сразу идёт SAN-ход.

    Такой поиск переживает «слипшиеся» строки, когда OCR склеил в одну строку
    текст соседнего элемента интерфейса («Moves 7. h3 1.6s Bxf3 1.5s»).
    """
    for i, box in enumerate(boxes[:-1]):
        if move_number(box.text) is None:
            continue
        j = i + 1
        if j < len(boxes) and boxes[j].text.strip() in (".", "..", ".,"):
            j += 1
        if j >= len(boxes) or is_time_token(boxes[j].text):
            continue
        san, _legal = resolve(boxes[j].text)
        if san:
            return i
    return None


def parse_row(row: Row, require_number: bool = True) -> Optional[ParsedRow]:
    """Пытается увидеть в строке «номер + один-два хода».

    :param require_number: ``True`` — строка без номера отбрасывается;
        ``False`` — возвращается с ``number=None`` (номер досчитаем позже,
        когда станет понятно, что строка лежит внутри панели ходов).
    """
    boxes = row.boxes
    if not boxes:
        return None

    idx = _find_number_index(boxes)
    if idx is None:
        if require_number:
            return None
        number: Optional[int] = None
        start = 0
    else:
        number = move_number(boxes[idx].text)
        start = idx + 1
        if start < len(boxes) and boxes[start].text.strip() in (".", "..", ".,"):
            start += 1

    tokens: list[tuple[str, float]] = []
    confs: list[float] = []
    # границы «содержимого» строки: только номер и сами ходы, без текста
    # соседних элементов интерфейса, который OCR мог склеить в ту же строку
    xs: list[float] = [boxes[idx].x0, boxes[idx].x1] if idx is not None else []
    for box in boxes[start:]:
        text = box.text.strip()
        if not text or is_time_token(text):
            continue
        san, _legal = resolve(text)  # без доски: только синтаксис SAN
        if san:
            tokens.append((san, box.cx))
            confs.append(box.conf)
            xs.extend((box.x0, box.x1))

    if not tokens:
        return None

    return ParsedRow(
        number=number,
        tokens=tokens,
        raw=row.text,
        conf=min(confs),
        y0=row.y0,
        y1=row.y1,
        x0=min(xs),
        x1=max(xs),
    )


# ---------------------------------------------------------------------------
# Разделение на колонки «белые / чёрные»
# ---------------------------------------------------------------------------

def _two_means_1d(xs: Sequence[float], iterations: int = 25) -> Optional[tuple[float, float]]:
    """Простейшая 1-D кластеризация на две колонки (белые / чёрные)."""
    if len(xs) < 4:
        return None
    lo, hi = min(xs), max(xs)
    if hi - lo < 1e-6:
        return None
    c1 = lo + (hi - lo) * 0.25
    c2 = lo + (hi - lo) * 0.75
    for _ in range(iterations):
        g1 = [x for x in xs if abs(x - c1) <= abs(x - c2)]
        g2 = [x for x in xs if abs(x - c1) > abs(x - c2)]
        if not g1 or not g2:
            return None
        n1, n2 = sum(g1) / len(g1), sum(g2) / len(g2)
        converged = abs(n1 - c1) < 0.5 and abs(n2 - c2) < 0.5
        c1, c2 = n1, n2
        if converged:
            break
    if c1 > c2:
        c1, c2 = c2, c1
    return c1, c2


@dataclass
class MoveRow:
    """Итоговая строка: номер хода + ход белых + ход чёрных."""

    number: int
    white: Optional[str] = None
    black: Optional[str] = None
    conf: float = 1.0
    raw: str = ""

    def as_tuple(self) -> tuple[int, Optional[str], Optional[str]]:
        return self.number, self.white, self.black


def assign_sides(parsed: Sequence[ParsedRow]) -> list[MoveRow]:
    """Раскладывает токены строк по колонкам белых и чёрных."""
    xs = [cx for p in parsed for _, cx in p.tokens]
    split = _two_means_1d(xs)
    threshold = (split[0] + split[1]) / 2.0 if split else None

    result: list[MoveRow] = []
    for p in parsed:
        toks = sorted(p.tokens, key=lambda t: t[1])
        white: Optional[str] = None
        black: Optional[str] = None
        if threshold is None:
            white = toks[0][0] if toks else None
            black = toks[1][0] if len(toks) > 1 else None
        else:
            for san, cx in toks:
                if cx < threshold and white is None:
                    white = san
                elif cx >= threshold and black is None:
                    black = san
        if white is None and black is None:
            continue
        result.append(MoveRow(p.number, white, black, p.conf, p.raw))
    return result


# ---------------------------------------------------------------------------
# Поиск панели
# ---------------------------------------------------------------------------

@dataclass
class Panel:
    """Найденная панель со списком ходов."""

    x0: float
    y0: float
    x1: float
    y1: float
    rows: list[MoveRow] = field(default_factory=list)
    score: float = 0.0

    @property
    def width(self) -> float:
        return self.x1 - self.x0

    @property
    def height(self) -> float:
        return self.y1 - self.y0

    def bbox(self, pad: int = 0, shape: Optional[tuple[int, ...]] = None) -> tuple[int, int, int, int]:
        """Возвращает (left, top, width, height) с отступом и обрезкой по кадру."""
        x0 = int(round(self.x0)) - pad
        y0 = int(round(self.y0)) - pad
        x1 = int(round(self.x1)) + pad
        y1 = int(round(self.y1)) + pad
        if shape is not None:
            height, width = shape[0], shape[1]
            x0, y0 = max(0, x0), max(0, y0)
            x1, y1 = min(width, x1), min(height, y1)
        return x0, y0, max(1, x1 - x0), max(1, y1 - y0)

    def as_dict(self) -> dict:
        return {
            "bbox": [int(self.x0), int(self.y0), int(self.x1), int(self.y1)],
            "score": round(self.score, 2),
            "rows": [
                {
                    "n": r.number,
                    "w": r.white,
                    "b": r.black,
                    "conf": round(r.conf, 2),
                    "raw": r.raw,
                }
                for r in self.rows
            ],
        }


def _overlap_ratio(a0: float, a1: float, b0: float, b1: float) -> float:
    inter = min(a1, b1) - max(a0, b0)
    if inter <= 0:
        return 0.0
    smaller = min(a1 - a0, b1 - b0)
    return inter / smaller if smaller > 0 else 0.0


def _cluster_score(cluster: Sequence[ParsedRow]) -> float:
    """Чем больше строк, чем ровнее нумерация и плотнее ходы — тем лучше."""
    n = len(cluster)
    consecutive = sum(1 for a, b in zip(cluster, cluster[1:]) if b.number - a.number == 1)
    two_moves = sum(1 for p in cluster if len(p.tokens) >= 2)
    return n + 0.5 * consecutive + 0.5 * two_moves + 0.2 * sum(p.conf for p in cluster)


def assign_numbers(rows: Sequence[ParsedRow]) -> list[ParsedRow]:
    """Восстанавливает потерянные OCR номера ходов внутри панели.

    Строки идут сверху вниз по возрастанию номера, поэтому пропуск
    вычисляется по соседям: и вперёд, и назад от первого известного номера.
    """
    ordered = sorted(rows, key=lambda r: r.cy)
    first_known = next((i for i, r in enumerate(ordered) if r.number is not None), None)
    if first_known is None:
        return []

    # назад от первого известного номера
    base = ordered[first_known].number or 1
    for i in range(first_known - 1, -1, -1):
        base -= 1
        ordered[i].number = base

    # вперёд по списку
    expected: Optional[int] = None
    for row in ordered:
        if row.number is not None:
            expected = row.number + 1
            continue
        if expected is not None:
            row.number = expected
            expected += 1

    return [r for r in ordered if r.number is not None and r.number > 0]


def find_move_panel(
    boxes: Sequence[TextBox],
    shape: Optional[tuple[int, ...]] = None,
    min_rows: int = 2,
    pad_ratio: float = 0.75,
) -> Optional[Panel]:
    """Ищет панель со списком ходов в произвольном месте кадра.

    :param boxes: все OCR-боксы кадра.
    :param shape: (h, w) кадра — для обрезки bbox по границам.
    :param min_rows: минимум строк в панели (одиночная строка с двумя ходами
        тоже принимается — например, только что начавшаяся партия).
    """
    rows = group_rows(boxes)
    parsed = [p for p in (parse_row(r, require_number=False) for r in rows) if p is not None]
    anchors = [p for p in parsed if p.number is not None]
    if not anchors:
        return None

    parsed.sort(key=lambda p: (p.cy, p.number or 0))
    heights = sorted(p.y1 - p.y0 for p in anchors)
    median_h = heights[len(heights) // 2] if heights else 12.0
    gap_tol = 2.0 * median_h

    # --- кластеризация строк в панели -------------------------------------
    # Кластеризуем все «похожие на ход» строки, а потом выбрасываем кластеры
    # без единого номера — так строки, где OCR потерял «3.», не рвут панель.
    clusters: list[list[ParsedRow]] = []
    for p in parsed:
        for cluster in clusters:
            last = cluster[-1]
            gap = p.y0 - last.y1
            if -median_h < gap <= gap_tol and _overlap_ratio(last.x0, last.x1, p.x0, p.x1) >= 0.3:
                cluster.append(p)
                break
        else:
            clusters.append([p])

    # --- нумерация и выбор лучшего кластера -------------------------------
    candidates: list[list[ParsedRow]] = []
    for cluster in clusters:
        if not any(p.number is not None for p in cluster):
            continue
        numbered = assign_numbers(cluster)
        if numbered:
            candidates.append(numbered)

    if not candidates:
        return None

    candidates.sort(key=_cluster_score, reverse=True)
    best = candidates[0]
    numbered_count = sum(1 for p in best if p.number is not None)
    if numbered_count < min_rows and not (len(best) == 1 and len(best[0].tokens) >= 2):
        return None

    move_rows = assign_sides(best)
    if not move_rows:
        return None

    pad = median_h * pad_ratio
    return Panel(
        x0=min(p.x0 for p in best) - pad,
        y0=min(p.y0 for p in best) - pad,
        x1=max(p.x1 for p in best) + pad,
        y1=max(p.y1 for p in best) + pad,
        rows=move_rows,
        score=_cluster_score(best),
    )


# ---------------------------------------------------------------------------
# Вспомогательное
# ---------------------------------------------------------------------------

def rows_to_moves(rows: Iterable[MoveRow]) -> dict[int, tuple[Optional[str], Optional[str]]]:
    """Схлопывает список строк в словарь {номер: (белые, чёрные)}."""
    out: dict[int, tuple[Optional[str], Optional[str]]] = {}
    for r in rows:
        white, black = out.get(r.number, (None, None))
        out[r.number] = (white or r.white, black or r.black)
    return out

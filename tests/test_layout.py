"""Тесты геометрии: строки, колонки, поиск панели (на синтетических боксах)."""

from __future__ import annotations

from chess_pgn_ocr.layout import find_move_panel, group_rows, parse_row
from chess_pgn_ocr.ocr import TextBox


def _row_boxes(number: int | None, white: str | None, black: str | None, y: float) -> list[TextBox]:
    """Строка вида «3. Nc3 0.4s Qa5 0.7s» в виде OCR-боксов."""
    boxes: list[TextBox] = []
    if number is not None:
        boxes.append(TextBox(f"{number}.", 10, y, 30, y + 18, 0.9))
    if white:
        boxes.append(TextBox(white, 62, y, 110, y + 18, 0.9))
        boxes.append(TextBox("0.5s", 150, y, 185, y + 18, 0.8))
    if black:
        boxes.append(TextBox(black, 200, y + 1, 250, y + 19, 0.9))  # слегка иной базлайн
        boxes.append(TextBox("0.7s", 290, y, 325, y + 18, 0.8))
    return boxes


def test_group_rows_merges_same_line():
    boxes = _row_boxes(1, "e4", "d5", 14) + _row_boxes(2, "exd5", "Qxd5", 50)
    rows = group_rows(boxes)
    assert len(rows) == 2
    assert rows[0].text.startswith("1.")
    assert "exd5" in rows[1].text


def test_parse_row_extracts_number_and_moves():
    row = group_rows(_row_boxes(20, "Bxc6+", "bxc6", 14))[0]
    parsed = parse_row(row)
    assert parsed is not None
    assert parsed.number == 20
    assert [t[0] for t in parsed.tokens] == ["Bxc6+", "bxc6"]


def test_parse_row_survives_missing_number():
    boxes = _row_boxes(None, "Nc3", "Qa5", 86)
    row = group_rows(boxes)[0]
    assert parse_row(row, require_number=True) is None
    parsed = parse_row(row, require_number=False)
    assert parsed is not None and parsed.number is None
    assert [t[0] for t in parsed.tokens] == ["Nc3", "Qa5"]


def test_assign_numbers_restores_lost_number():
    boxes = []
    for i, (n, w, b) in enumerate(
        [(1, "e4", "d5"), (2, "exd5", "Qxd5"), (None, "Nc3", "Qa5"), (4, "d4", "Nf6")], start=0
    ):
        boxes += _row_boxes(n, w, b, 14 + i * 36)
    panel = find_move_panel(boxes, min_rows=2)
    assert panel is not None
    assert [r.number for r in panel.rows] == [1, 2, 3, 4]
    assert (panel.rows[2].white, panel.rows[2].black) == ("Nc3", "Qa5")


def test_panel_found_among_distractors():
    """Панель должна находиться, даже если вокруг полно другого текста."""
    boxes = [
        TextBox("PlayerOne (2412)", 120, 40, 400, 62, 0.95),
        TextBox("04:32", 860, 100, 960, 134, 0.95),
        TextBox("Moves", 860, 300, 930, 322, 0.95),
        TextBox("Chat", 860, 340, 900, 362, 0.95),
        TextBox("Analysis", 860, 380, 960, 402, 0.95),
    ]
    for i in range(6):
        boxes += _row_boxes(i + 1, "e4", "d5", 120 + i * 36)
    panel = find_move_panel(boxes, min_rows=2)
    assert panel is not None
    assert len(panel.rows) == 6
    assert panel.x0 < 62 and panel.x1 > 250


def test_assign_sides_puts_moves_into_columns():
    boxes = []
    for i, (w, b) in enumerate([("e4", "d5"), ("Nf3", "Nf6"), ("Bc4", "Be7")]):
        boxes += _row_boxes(i + 1, w, b, 14 + i * 36)
    panel = find_move_panel(boxes, min_rows=2)
    assert panel is not None
    assert [(r.white, r.black) for r in panel.rows] == [("e4", "d5"), ("Nf3", "Nf6"), ("Bc4", "Be7")]


def test_panel_without_numbers_returns_none():
    boxes = [TextBox("hello", 10, 10, 60, 28, 0.9), TextBox("world", 80, 10, 140, 28, 0.9)]
    assert find_move_panel(boxes) is None

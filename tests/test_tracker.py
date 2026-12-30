"""Тесты накопления ходов (скролл панели), голосования и сборки PGN."""

from __future__ import annotations

from chess_pgn_ocr.layout import MoveRow
from chess_pgn_ocr.pgn import moves_to_pgn
from chess_pgn_ocr.tracker import GameTracker

# Короткая партия для проверки (все ходы легальны).
GAME = [
    (1, "e4", "d5"),
    (2, "exd5", "Qxd5"),
    (3, "Nc3", "Qa5"),
    (4, "d4", "Nf6"),
    (5, "Nf3", "c6"),
    (6, "Be2", "Bg4"),
    (7, "h3", "Bxf3"),
    (8, "Bxf3", "e6"),
    (9, "O-O", "Bd6"),
]


def _rows(start: int, stop: int) -> list[MoveRow]:
    return [MoveRow(n, w, b, 0.9) for n, w, b in GAME[start:stop]]


def test_scrolling_panel_is_merged_into_full_game():
    """Панель листается: каждый кадр видит только часть партии."""
    tracker = GameTracker()
    tracker.feed(_rows(0, 4))  # кадр 1: ходы 1-4
    tracker.feed(_rows(3, 7))  # кадр 2: 4-7
    tracker.feed(_rows(6, 9))  # кадр 3: 7-9

    game = tracker.resolve()
    assert [game.moves[n] for n in sorted(game.moves)] == [(w, b) for _n, w, b in GAME]
    assert game.warnings == []
    assert game.ply_count == 18


def test_majority_vote_fixes_single_ocr_error():
    tracker = GameTracker()
    tracker.feed([MoveRow(1, "e4", "d5")])
    tracker.feed([MoveRow(1, "e4", "d5")])
    tracker.feed([MoveRow(1, "e4", "d6")])  # один кадр прочитался неверно
    assert tracker.resolve().moves[1] == ("e4", "d5")


def test_legality_check_rejects_illegal_reading():
    tracker = GameTracker()
    tracker.feed([MoveRow(1, "e4", "e5")])
    # «Qh5» на 2-м ходу белых нелегален (мешает пешка e4? нет — легален).
    # Берём заведомо невозможный ход: «Ke3» после 1.e4 e5.
    tracker.feed([MoveRow(2, "Ke3", "Nf6")])
    tracker.feed([MoveRow(2, "Nf3", "Nf6")])
    game = tracker.resolve()
    assert game.moves[2][0] == "Nf3"  # легальный вариант побеждает


def test_partial_rows_are_kept():
    tracker = GameTracker()
    tracker.feed([MoveRow(1, "e4", None), MoveRow(2, None, "Nf6")])
    game = tracker.resolve()
    assert game.moves[1][0] == "e4"
    assert game.moves[2][1] == "Nf6"


def test_first_move_and_reset():
    tracker = GameTracker()
    tracker.feed(_rows(0, 3))
    assert tracker.first_move() == "e4"
    tracker.reset()
    assert tracker.ply_count == 0
    assert tracker.first_move() is None


def test_pgn_text_structure():
    tracker = GameTracker()
    tracker.feed(_rows(0, 9))
    text = tracker.pgn()

    assert text.startswith('[Event "?"]')
    assert '[Result "*"]' in text
    assert text.endswith("\n")
    body = text.split("\n\n", 1)[1]
    assert body.startswith("1. e4 d5 2. exd5 Qxd5 3. Nc3 Qa5")
    assert body.rstrip().endswith("*")


def test_pgn_without_headers_and_line_wrap():
    moves = {n: (w, b) for n, w, b in GAME}
    text = moves_to_pgn(moves, include_headers=False, line_width=30)
    assert all(len(line) <= 30 for line in text.strip().split("\n"))
    assert "9. O-O Bd6" in text


def test_pgn_handles_unfinished_game():
    text = moves_to_pgn({1: ("e4", None), 2: ("Nf3", "Nf6")}, include_headers=False)
    assert "1. e4 2. Nf3 Nf6 *" in text

"""Тесты текстового слоя: нормализация SAN и номера ходов."""

from __future__ import annotations

import chess
import pytest

from chess_pgn_ocr.san import clean_token, is_time_token, move_number, resolve


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("e4", "e4"),
        ("exd5", "exd5"),
        ("Bxc6+", "Bxc6+"),
        ("Bxc6*", "Bxc6"),  # звёздочка-аннотация со скриншота rochess
        ("Rxf7+", "Rxf7+"),
        ("O-O", "O-O"),
        ("0-0", "O-O"),  # типичная ошибка OCR
        ("0–0–0", "O-O-O"),
        ("Nbd7", "Nbd7"),
        ("fxg3", "fxg3"),
        ("Нf3", "Нf3"),  # не SAN — должно вернуться None
    ],
)
def test_resolve_without_board(raw, expected):
    san, _legal = resolve(raw)
    if expected == "Нf3":
        assert san is None
    else:
        assert san == expected


def test_resolve_checks_legality():
    board = chess.Board()
    san, legal = resolve("e4", board)
    assert (san, legal) == ("e4", True)
    # ход синтаксически верный, но нелегальный на стартовой позиции
    san, legal = resolve("Qh5", board)
    assert san == "Qh5" and legal is False


def test_resolve_fixes_single_ocr_confusion():
    board = chess.Board()
    board.push_san("e4")
    board.push_san("d5")
    # OCR прочитал «exd5» как «exdS»
    san, legal = resolve("exdS", board)
    assert san == "exd5" and legal is True


def test_clean_token_strips_decoration():
    assert clean_token(" 12. ") == "12"
    assert clean_token("“Bxc6+”") == "Bxc6+"


def test_move_number():
    assert move_number("12.") == 12
    assert move_number("12") == 12
    assert move_number("l2.") == 12  # l -> 1
    assert move_number("e4") is None
    assert move_number("0.7s") is None


def test_is_time_token():
    assert is_time_token("1.0s")
    assert is_time_token("14s")
    assert is_time_token("2,3 с")
    assert not is_time_token("e4")

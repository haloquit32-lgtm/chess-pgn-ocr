"""Накопление ходов во времени (скролл панели) и сборка PGN-текста.

Панель со списком ходов листается сама, поэтому один кадр видит только
часть партии. :class:`GameTracker` голосует за каждый ход по всем кадрам
и собирает партию целиком.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass, field
from typing import Iterable, Optional

from .layout import MoveRow
from .san import SAN_RE

try:
    import chess  # type: ignore
except Exception:  # pragma: no cover
    chess = None


Side = str  # "w" | "b"


@dataclass
class ResolvedGame:
    """Итог: ходы по номерам + предупреждения о сомнительных местах."""

    moves: dict[int, tuple[Optional[str], Optional[str]]] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)

    @property
    def ply_count(self) -> int:
        return sum((1 if w else 0) + (1 if b else 0) for w, b in self.moves.values())


class GameTracker:
    """Копилка наблюдений за панелью ходов.

    Каждое наблюдение хода — голос за конкретную строку SAN. Итог выбирается
    по большинству, а при наличии python-chess — с проверкой легальности,
    что отсекает случайные ошибки OCR.
    """

    def __init__(self) -> None:
        self._votes: dict[tuple[int, Side], Counter[str]] = defaultdict(Counter)
        self._conf: dict[tuple[int, Side], float] = defaultdict(float)
        self.last_row_numbers: tuple[int, ...] = ()

    # --- наполнение -------------------------------------------------------
    def feed(self, rows: Iterable[MoveRow]) -> int:
        """Добавляет наблюдения из одного кадра. Возвращает число новых голосов."""
        added = 0
        numbers: list[int] = []
        for row in rows:
            numbers.append(row.number)
            for side, san in (("w", row.white), ("b", row.black)):
                if not san:
                    continue
                key = (row.number, side)
                self._votes[key][san] += 1
                self._conf[key] = max(self._conf[key], row.conf)
                added += 1
        self.last_row_numbers = tuple(sorted(numbers))
        return added

    def reset(self) -> None:
        self._votes.clear()
        self._conf.clear()
        self.last_row_numbers = ()

    # --- состояние --------------------------------------------------------
    @property
    def known_numbers(self) -> list[int]:
        return sorted({n for n, _ in self._votes})

    @property
    def ply_count(self) -> int:
        return len(self._votes)

    def first_move(self) -> Optional[str]:
        """Первый ход белых (нужен, чтобы понять, что началась новая партия)."""
        counter = self._votes.get((1, "w"))
        if not counter:
            return None
        return self.best_guess(1, "w")

    def best_guess(self, number: int, side: Side) -> Optional[str]:
        counter = self._votes.get((number, side))
        if not counter:
            return None
        san, _count = max(counter.items(), key=lambda kv: (kv[1], self._conf[(number, side)]))
        return san

    # --- финальный разбор ------------------------------------------------
    def resolve(self) -> ResolvedGame:
        """Выбирает по ходу на каждую позицию с проверкой легальности."""
        game = ResolvedGame()
        board = chess.Board() if chess is not None else None

        numbers = self.known_numbers
        # номер без белого хода, но с чёрным — игнорируем (битый OCR)
        for number in numbers:
            slot: list[Optional[str]] = [None, None]
            for idx, side in enumerate(("w", "b")):
                counter = self._votes.get((number, side))
                if not counter:
                    continue
                # кандидаты: сначала по частоте, потом по уверенности OCR
                ranked = sorted(
                    counter.items(),
                    key=lambda kv: (kv[1], self._conf[(number, side)]),
                    reverse=True,
                )
                chosen: Optional[str] = None
                if board is not None and board.turn == (chess.WHITE if side == "w" else chess.BLACK):
                    for san, _count in ranked:
                        try:
                            move = board.parse_san(san)
                        except Exception:
                            continue
                        chosen = board.san(move)
                        board.push(move)
                        break
                if chosen is None:
                    chosen = ranked[0][0]
                    if board is not None:
                        # пытаемся хоть как-то продвинуть доску, иначе проверка
                        # легальности дальше станет бессмысленной
                        try:
                            board.push_san(chosen)
                        except Exception:
                            game.warnings.append(
                                f"ход {number}{'.' if side == 'w' else '...'} {chosen}: "
                                "не легален / не распознан однозначно"
                            )
                            board = None  # дальше проверять нечем
                    elif not SAN_RE.match(chosen):
                        game.warnings.append(f"ход {number}{side}: подозрительная запись {chosen!r}")
                slot[idx] = chosen

            if slot[0] is None and slot[1] is None:
                continue
            game.moves[number] = (slot[0], slot[1])
        return game

    def pgn(self, headers: Optional[dict[str, str]] = None) -> str:
        """Готовый PGN-текст текущего состояния."""
        from .pgn import moves_to_pgn

        game = self.resolve()
        return moves_to_pgn(game.moves, headers=headers)

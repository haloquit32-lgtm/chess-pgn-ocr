"""Сохранение партий на диск: PGN (+ опционально PNG-картинка)."""

from __future__ import annotations

import time
from pathlib import Path
from typing import Optional

from .pgn import moves_to_pgn, render_pgn_png, write_text
from .tracker import GameTracker


class Session:
    """Пишет PGN текущей партии; при необходимости заводит новый файл.

    Режимы:

    * ``out`` оканчивается на ``.pgn`` — всё пишется в один файл;
    * иначе ``out`` — каталог, для каждой партии создаётся ``game_<время>.pgn``.
    """

    def __init__(self, out: str | Path, *, render_png: bool = True, headers: Optional[dict] = None) -> None:
        self.out = Path(out)
        self.single_file = self.out.suffix.lower() == ".pgn"
        self.render_png = render_png
        self.headers = headers
        self._path: Optional[Path] = self.out if self.single_file else None

    # --- файлы ------------------------------------------------------------
    def _new_path(self) -> Path:
        stamp = time.strftime("%Y%m%d-%H%M%S")
        if self.single_file:
            return self.out
        candidate = self.out / f"game_{stamp}.pgn"
        index = 2
        while candidate.exists():
            candidate = self.out / f"game_{stamp}-{index}.pgn"
            index += 1
        return candidate

    def rotate(self) -> None:
        """Начать новую партию (новый файл)."""
        self._path = None if not self.single_file else self.out

    # --- запись -----------------------------------------------------------
    def save(self, tracker: GameTracker) -> Optional[Path]:
        """Пишет текущее состояние партии. Возвращает путь к PGN."""
        game = tracker.resolve()
        if not game.moves:
            return None
        text = moves_to_pgn(game.moves, headers=self.headers)
        path = self._path or self._new_path()
        self._path = path
        write_text(path, text)
        if self.render_png:
            render_pgn_png(text, path.with_suffix(".png"))
        return path

    @property
    def current_path(self) -> Optional[Path]:
        return self._path

"""Связка «кадр -> OCR -> панель -> строки ходов».

Здесь живёт логика авто-поиска панели и повторного чтения уже найденной
области (кроп читается быстро, поэтому опрос можно делать хоть каждые 0.3 с).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

import numpy as np

from .layout import MoveRow, Panel, find_move_panel
from .ocr import OcrBackend

BBox = tuple[int, int, int, int]  # (left, top, width, height) в координатах кадра


@dataclass
class ReaderStats:
    """Диагностика последнего чтения (удобно для --dry-run и логов)."""

    detected_bbox: Optional[BBox] = None
    rows: int = 0


class MovePanelReader:
    """Находит панель ходов в кадре и читает её содержимое.

    :param backend: движок OCR.
    :param upscale: апскейл кропа перед распознаванием (мелкий шрифт).
    :param panel_bbox: если задан — панель уже известна, авто-поиск не нужен.
    :param detect: ``False`` — считать панелью весь кадр (рамка не двигается).
    :param redetect_after: сколько пустых кадров подряд терпеть, прежде чем
        искать панель заново (могли переключить вкладку или сдвинуть окно).
    """

    def __init__(
        self,
        backend: OcrBackend,
        *,
        upscale: float = 2.0,
        panel_bbox: Optional[BBox] = None,
        detect: bool = True,
        redetect_after: int = 4,
        pad: int = 10,
    ) -> None:
        self.backend = backend
        self.upscale = upscale
        self.panel_bbox = panel_bbox
        self.detect = detect
        self.redetect_after = redetect_after
        self.pad = pad
        # в режиме --no-detect рамку не двигаем: её задал пользователь
        self.lock_bbox = not detect
        self._empty_streak = 0
        self.stats = ReaderStats(detected_bbox=panel_bbox)

    # --- поиск панели -----------------------------------------------------
    def detect_panel(self, frame: np.ndarray) -> Optional[Panel]:
        """Один проход OCR по всему кадру + поиск панели ходов."""
        boxes = self.backend.recognize(frame, upscale=1.0)
        panel = find_move_panel(boxes, frame.shape)
        if panel is not None:
            self.panel_bbox = panel.bbox(pad=self.pad, shape=frame.shape)
            self.stats.detected_bbox = self.panel_bbox
        return panel

    # --- чтение -----------------------------------------------------------
    def read(self, frame: np.ndarray) -> list[MoveRow]:
        """Возвращает строки ходов из текущего кадра (может быть пусто)."""
        if self.panel_bbox is None:
            if self.detect:
                panel = self.detect_panel(frame)
                rows = panel.rows if panel is not None else []
                self.stats.rows = len(rows)
                self._empty_streak = 0 if rows else self._empty_streak + 1
                return rows
            # --no-detect: вся переданная область считается панелью
            height, width = frame.shape[0], frame.shape[1]
            self.panel_bbox = (0, 0, width, height)

        left, top, width, height = self.panel_bbox
        crop = frame[top : top + height, left : left + width]
        if crop.size == 0:
            return []
        rows = self._read_crop(crop)
        self.stats.rows = len(rows)
        if rows:
            self._empty_streak = 0
        else:
            self._empty_streak += 1
            if self._empty_streak >= self.redetect_after and not self.lock_bbox:
                # панель могли закрыть или сдвинуть — ищем заново
                self.panel_bbox = None
                self._empty_streak = 0
        return rows

    # --- внутреннее -------------------------------------------------------
    def _read_crop(self, crop: np.ndarray) -> list[MoveRow]:
        boxes = self.backend.recognize(crop, upscale=self.upscale)
        panel = find_move_panel(boxes, crop.shape, min_rows=1)
        if panel is None:
            return []
        # панель внутри кропа могла «съехать» — подтягиваем рамку к содержимому
        if self.panel_bbox is not None and not self.lock_bbox and panel.score >= 2.0:
            left, top, _w, _h = self.panel_bbox
            new_left = left + int(panel.x0) - self.pad
            new_top = top + int(panel.y0) - self.pad
            new_w = int(panel.width) + 2 * self.pad
            new_h = int(panel.height) + 2 * self.pad
            if new_w > 20 and new_h > 20:
                self.panel_bbox = (max(0, new_left), max(0, new_top), new_w, new_h)
        return panel.rows


# ---------------------------------------------------------------------------
# Разовый разбор картинки (для тестов и для `parse-image`)
# ---------------------------------------------------------------------------

def read_image(
    image_bgr: np.ndarray,
    backend: OcrBackend,
    *,
    upscale: float = 1.0,
    whole_image: bool = False,
    min_rows: int = 2,
) -> list[MoveRow]:
    """OCR статичной картинки -> строки ходов.

    ``whole_image=True`` — считать всю картинку панелью (полезно, когда на
    скриншоте только сам список ходов).
    """
    boxes = backend.recognize(image_bgr, upscale=upscale)
    panel = find_move_panel(boxes, image_bgr.shape, min_rows=1 if whole_image else min_rows)
    return panel.rows if panel is not None else []

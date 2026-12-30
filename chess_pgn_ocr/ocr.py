"""Слой OCR: единый интерфейс к разным движкам распознавания.

Поддерживаются:
* ``rapidocr`` — rapidocr-onnxruntime, ставится через pip, работает офлайн;
* ``tesseract`` — pytesseract + системный бинарник tesseract.

Оба возвращают список :class:`TextBox` в координатах переданного изображения.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, Protocol, Sequence

import numpy as np


@dataclass(frozen=True)
class TextBox:
    """Распознанный фрагмент текста с прямоугольником в пикселях."""

    text: str
    x0: float
    y0: float
    x1: float
    y1: float
    conf: float = 1.0

    # --- удобные свойства -------------------------------------------------
    @property
    def cx(self) -> float:
        return (self.x0 + self.x1) / 2.0

    @property
    def cy(self) -> float:
        return (self.y0 + self.y1) / 2.0

    @property
    def width(self) -> float:
        return self.x1 - self.x0

    @property
    def height(self) -> float:
        return self.y1 - self.y0


class OcrBackend(Protocol):
    """Интерфейс движка OCR."""

    name: str

    def recognize(self, img_bgr: np.ndarray, upscale: float = 1.0) -> list[TextBox]:
        """Возвращает боксы текста в координатах исходного ``img_bgr``."""


def _scale_boxes(boxes: Sequence[TextBox], factor: float) -> list[TextBox]:
    """Переводит координаты из увеличенного изображения обратно."""
    if abs(factor - 1.0) < 1e-6:
        return list(boxes)
    inv = 1.0 / factor
    return [
        TextBox(b.text, b.x0 * inv, b.y0 * inv, b.x1 * inv, b.y1 * inv, b.conf)
        for b in boxes
    ]


def _resize(img_bgr: np.ndarray, factor: float) -> np.ndarray:
    """Апскейл (или даунскейл) кадра — мелкий шрифт так читается лучше."""
    if abs(factor - 1.0) < 1e-6:
        return img_bgr
    import cv2

    h, w = img_bgr.shape[:2]
    interp = cv2.INTER_CUBIC if factor > 1 else cv2.INTER_AREA
    return cv2.resize(img_bgr, (max(1, int(w * factor)), max(1, int(h * factor))), interpolation=interp)


# ---------------------------------------------------------------------------
# rapidocr
# ---------------------------------------------------------------------------

class RapidOcrBackend:
    """Бэкенд на rapidocr-onnxruntime (pip install rapidocr-onnxruntime)."""

    name = "rapidocr"

    def __init__(self, min_conf: float = 0.35) -> None:
        from rapidocr_onnxruntime import RapidOCR  # ленивый импорт

        self._engine = RapidOCR()
        self.min_conf = min_conf

    def recognize(self, img_bgr: np.ndarray, upscale: float = 1.0) -> list[TextBox]:
        img = _resize(img_bgr, upscale)
        result, _elapse = self._engine(img)
        boxes: list[TextBox] = []
        for item in result or []:
            pts, text, score = item[0], str(item[1]), float(item[2])
            if score < self.min_conf:
                continue
            xs = [float(p[0]) for p in pts]
            ys = [float(p[1]) for p in pts]
            boxes.append(TextBox(text, min(xs), min(ys), max(xs), max(ys), score))
        return _scale_boxes(boxes, upscale)


# ---------------------------------------------------------------------------
# tesseract
# ---------------------------------------------------------------------------

class TesseractBackend:
    """Бэкенд на pytesseract (нужен установленный tesseract в системе)."""

    name = "tesseract"

    def __init__(self, min_conf: float = 40.0, lang: str = "eng") -> None:
        import pytesseract  # ленивый импорт

        self._pt = pytesseract
        self.min_conf = min_conf
        self.lang = lang
        self._config = (
            "--oem 3 --psm 6 "
            "-c tessedit_char_whitelist="
            "0123456789.KQRBNOabcdefghx=+#sS-!*"
        )

    def recognize(self, img_bgr: np.ndarray, upscale: float = 1.0) -> list[TextBox]:
        img = _resize(img_bgr, upscale)
        gray = img
        if img.ndim == 3:
            import cv2

            gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        data = self._pt.image_to_data(gray, lang=self.lang, config=self._config, output_type=self._pt.Output.DICT)

        lines: dict[tuple[int, int, int], list[tuple[str, float, float, float, float, float]]] = {}
        for i, text in enumerate(data["text"]):
            text = (text or "").strip()
            if not text:
                continue
            conf = float(data["conf"][i])
            if conf < self.min_conf:
                continue
            key = (data["block_num"][i], data["par_num"][i], data["line_num"][i])
            x, y, w, h = data["left"][i], data["top"][i], data["width"][i], data["height"][i]
            lines.setdefault(key, []).append((text, x, y, x + w, y + h, conf))

        boxes: list[TextBox] = []
        for words in lines.values():
            x0 = min(w[1] for w in words)
            y0 = min(w[2] for w in words)
            x1 = max(w[3] for w in words)
            y1 = max(w[4] for w in words)
            text = " ".join(w[0] for w in words)
            conf = min(w[5] for w in words) / 100.0
            boxes.append(TextBox(text, x0, y0, x1, y1, conf))
        return _scale_boxes(boxes, upscale)


# ---------------------------------------------------------------------------
# Фабрика
# ---------------------------------------------------------------------------

def create_backend(name: str = "auto", min_conf: float | None = None) -> OcrBackend:
    """Создаёт движок OCR по имени: ``auto`` | ``rapidocr`` | ``tesseract``."""
    name = (name or "auto").lower()

    if name == "rapidocr":
        return RapidOcrBackend(min_conf=0.35 if min_conf is None else min_conf)
    if name == "tesseract":
        return TesseractBackend(min_conf=40.0 if min_conf is None else min_conf)

    if name != "auto":
        raise ValueError(f"неизвестный OCR-бэкенд: {name!r}")

    errors: list[str] = []
    try:
        return RapidOcrBackend(min_conf=0.35 if min_conf is None else min_conf)
    except Exception as exc:  # pragma: no cover - зависит от окружения
        errors.append(f"rapidocr: {exc}")
    try:
        return TesseractBackend(min_conf=40.0 if min_conf is None else min_conf)
    except Exception as exc:  # pragma: no cover
        errors.append(f"tesseract: {exc}")
    raise RuntimeError("не найден ни один OCR-движок: " + "; ".join(errors))


def filter_boxes(boxes: Iterable[TextBox], min_conf: float) -> list[TextBox]:
    """Отбрасывает неуверенные распознавания."""
    return [b for b in boxes if b.conf >= min_conf]

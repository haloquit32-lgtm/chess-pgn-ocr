"""Интеграционный тест: картинка -> OCR -> панель -> PGN.

Использует синтетические скриншоты (tests/make_fixtures.py), поэтому
не требует реального экрана. Пропускается, если OCR-движок недоступен.
"""

from __future__ import annotations

import cv2
import pytest

from chess_pgn_ocr.layout import find_move_panel
from chess_pgn_ocr.ocr import create_backend
from chess_pgn_ocr.pipeline import MovePanelReader, read_image
from chess_pgn_ocr.tracker import GameTracker
from tests.make_fixtures import SAMPLE_ROWS, save_fixtures


@pytest.fixture(scope="module")
def backend():
    try:
        return create_backend("auto")
    except Exception as exc:  # pragma: no cover
        pytest.skip(f"OCR недоступен: {exc}")


@pytest.fixture(scope="module")
def fixtures(tmp_path_factory):
    folder = tmp_path_factory.mktemp("fixtures")
    return save_fixtures(folder)


def test_panel_image_gives_full_game(backend, fixtures):
    image = cv2.imread(str(fixtures["panel"]))
    rows = read_image(image, backend, upscale=2.0, whole_image=True)

    assert len(rows) == len(SAMPLE_ROWS)
    assert [(r.number, r.white, r.black) for r in rows] == [(n, w, b) for n, w, _wt, b, _bt in SAMPLE_ROWS]


def test_light_theme_without_times(backend, fixtures):
    image = cv2.imread(str(fixtures["panel_light"]))
    rows = read_image(image, backend, upscale=2.0, whole_image=True)
    assert [(r.number, r.white, r.black) for r in rows] == [
        (n, w, b) for n, w, _wt, b, _bt in SAMPLE_ROWS[:10]
    ]


def test_panel_is_found_on_full_mock_screen(backend, fixtures):
    image = cv2.imread(str(fixtures["screen"]))
    boxes = backend.recognize(image, upscale=1.0)
    panel = find_move_panel(boxes, image.shape)

    assert panel is not None
    # панель нарисована в правой части экрана
    assert panel.x0 > image.shape[1] * 0.6
    assert len(panel.rows) >= 15
    assert (panel.rows[0].number, panel.rows[0].white, panel.rows[0].black) == (1, "e4", "d5")


def test_reader_detects_and_reads_frames(backend, fixtures):
    """Полный цикл: кадр -> авто-поиск панели -> чтение -> PGN."""
    image = cv2.imread(str(fixtures["screen"]))
    reader = MovePanelReader(backend, upscale=2.0)

    rows = reader.read(image)
    assert reader.panel_bbox is not None
    assert len(rows) >= 15

    tracker = GameTracker()
    tracker.feed(rows)
    text = tracker.pgn()
    assert "1. e4 d5 2. exd5 Qxd5 3. Nc3 Qa5" in text


def test_scrolling_panel_is_glued_into_one_game(backend, fixtures):
    """Режем картинку панели на «окна» — как будто список пролистывается."""
    image = cv2.imread(str(fixtures["panel"]))
    height = image.shape[0]
    tracker = GameTracker()

    # три кадра с перекрытием, как при автопрокрутке
    for top in (0, height // 3, 2 * height // 3):
        window = image[top : min(height, top + height // 2)]
        rows = read_image(window, backend, upscale=2.0, whole_image=True)
        tracker.feed(rows)

    game = tracker.resolve()
    got = [(n, w, b) for n, (w, b) in sorted(game.moves.items())]
    assert got == [(n, w, b) for n, w, _wt, b, _bt in SAMPLE_ROWS]

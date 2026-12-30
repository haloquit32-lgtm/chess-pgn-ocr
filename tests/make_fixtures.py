"""Генератор синтетических скриншотов для тестов (без реального экрана).

Рисует панель ходов в стиле rochess: тёмный фон, колонки
«номер | ход белых | время | ход чёрных | время».
"""

from __future__ import annotations

from pathlib import Path
from typing import Iterable, Sequence

from PIL import Image, ImageDraw, ImageFont

FONT_CANDIDATES = (
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "C:/Windows/Fonts/arial.ttf",
    "/Library/Fonts/Arial.ttf",
)

# Партия со скриншота пользователя (ходы по номерам).
SAMPLE_ROWS: list[tuple[int, str, str, str, str]] = [
    (1, "e4", "1.0s", "d5", "0.7s"),
    (2, "exd5", "1.1s", "Qxd5", "1.0s"),
    (3, "Nc3", "0.4s", "Qa5", "0.7s"),
    (4, "d4", "4.0s", "Nf6", "0.7s"),
    (5, "Nf3", "6.6s", "c6", "0.5s"),
    (6, "Be2", "13s", "Bg4", "0.7s"),
    (7, "h3", "1.6s", "Bxf3", "1.5s"),
    (8, "Bxf3", "0.9s", "e6", "0.8s"),
    (9, "O-O", "5.5s", "Bd6", "2.8s"),
    (10, "Ne2", "14s", "Qc7", "1.5s"),
    (11, "c4", "29s", "Nbd7", "0.7s"),
    (12, "Kh1", "16s", "Bh2", "0.9s"),
    (13, "g3", "17s", "Bxg3", "0.8s"),
    (14, "fxg3", "2.4s", "h5", "0.7s"),
    (15, "Bf4", "6.7s", "Qb6", "1.2s"),
    (16, "b3", "12s", "g5", "1.0s"),
    (17, "Bxg5", "3.4s", "Rg8", "0.8s"),
    (18, "Bxf6", "9.0s", "Nxf6", "0.9s"),
    (19, "Kh2", "26s", "Qc7", "0.9s"),
    (20, "Bxc6+", "6.3s", "bxc6", "2.2s"),
    (21, "Rxf6", "2.3s", "Ke7", "1.1s"),
    (22, "Qf1", "16s", "h4", "0.6s"),
    (23, "Rxf7+", "14s", "Kd8", "1.6s"),
    (24, "Rxc7", "0.9s", "Kxc7", "0.7s"),
]


def _font(size: int) -> ImageFont.FreeTypeFont:
    for candidate in FONT_CANDIDATES:
        try:
            return ImageFont.truetype(candidate, size)
        except Exception:
            continue
    return ImageFont.load_default()


def render_panel(
    rows: Sequence[tuple[int, str, str, str, str]] = SAMPLE_ROWS,
    *,
    size: int = 17,
    width: int = 330,
    row_height: int = 36,
    bg: tuple[int, int, int] = (34, 46, 43),
    fg: tuple[int, int, int] = (236, 240, 238),
    dim: tuple[int, int, int] = (150, 165, 160),
    columns: Iterable[int] = (10, 62, 150, 200, 290),
) -> Image.Image:
    """Рисует одну панель ходов (без остального интерфейса)."""
    font = _font(size)
    top_pad = 14
    height = top_pad * 2 + row_height * len(rows)
    image = Image.new("RGB", (width, height), bg)
    draw = ImageDraw.Draw(image)
    col = list(columns)
    for i, (number, white, wtime, black, btime) in enumerate(rows):
        y = top_pad + i * row_height
        draw.text((col[0], y), f"{number}.", font=font, fill=dim)
        draw.text((col[1], y), white, font=font, fill=fg)
        draw.text((col[2], y), wtime, font=_font(size - 4), fill=dim)
        draw.text((col[3], y), black, font=font, fill=fg)
        draw.text((col[4], y), btime, font=_font(size - 4), fill=dim)
    return image


def render_mock_screen(
    panel: Image.Image,
    *,
    screen: tuple[int, int] = (1600, 900),
    offset: tuple[int, int] = (1180, 80),
    bg: tuple[int, int, int] = (28, 38, 36),
) -> Image.Image:
    """Рисует «интерфейс сайта»: доска, часы, кнопки и панель ходов сбоку."""
    width, height = screen
    image = Image.new("RGB", screen, bg)
    draw = ImageDraw.Draw(image)
    font = _font(22)
    small = _font(15)

    # «доска»
    cell = 72
    for rank in range(8):
        for file in range(8):
            color = (238, 238, 210) if (rank + file) % 2 == 0 else (118, 150, 86)
            x0, y0 = 120 + file * cell, 90 + rank * cell
            draw.rectangle([x0, y0, x0 + cell, y0 + cell], fill=color)
    draw.rectangle([120, 90, 120 + cell * 8, 90 + cell * 8], outline=(20, 20, 20), width=3)

    # «игроки» и часы
    draw.text((120, 40), "PlayerOne (2412)", font=font, fill=(240, 240, 240))
    draw.text((120, 700), "PlayerTwo (2388)", font=font, fill=(240, 240, 240))
    draw.text((860, 100), "04:32", font=_font(34), fill=(250, 250, 250))
    draw.text((860, 660), "02:11", font=_font(34), fill=(250, 250, 250))
    draw.text((860, 300), "Moves", font=font, fill=(200, 210, 205))
    draw.text((860, 340), "Chat", font=small, fill=(150, 160, 155))
    draw.text((860, 380), "Analysis", font=small, fill=(150, 160, 155))

    image.paste(panel, offset)
    return image


def save_fixtures(directory: str | Path) -> dict[str, Path]:
    """Создаёт набор картинок: панель отдельно и «полный экран»."""
    folder = Path(directory)
    folder.mkdir(parents=True, exist_ok=True)
    panel = render_panel()
    panel_path = folder / "panel.png"
    panel.save(panel_path)

    screen = render_mock_screen(panel)
    screen_path = folder / "screen.png"
    screen.save(screen_path)

    # «светлая тема» + колонки без времени (как на lichess)
    light_rows = [(n, w, "", b, "") for n, w, _wt, b, _bt in SAMPLE_ROWS[:10]]
    light = render_panel(
        light_rows,
        bg=(255, 255, 255),
        fg=(20, 20, 20),
        dim=(120, 120, 120),
        columns=(10, 60, 150, 200, 280),
    )
    light_path = folder / "panel_light.png"
    light.save(light_path)

    return {"panel": panel_path, "screen": screen_path, "panel_light": light_path}


if __name__ == "__main__":  # pragma: no cover
    import sys

    target = sys.argv[1] if len(sys.argv) > 1 else "fixtures"
    for name, path in save_fixtures(target).items():
        print(f"{name}: {path}")

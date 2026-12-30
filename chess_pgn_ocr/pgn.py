"""Сериализация партии в PGN и (опционально) рендер PGN в картинку."""

from __future__ import annotations

from pathlib import Path
from typing import Mapping, Optional

DEFAULT_HEADERS: dict[str, str] = {
    "Event": "?",
    "Site": "?",
    "Date": "????.??.??",
    "Round": "?",
    "White": "?",
    "Black": "?",
    "Result": "*",
}


def moves_to_pgn(
    moves: Mapping[int, tuple[Optional[str], Optional[str]]],
    headers: Optional[Mapping[str, str]] = None,
    include_headers: bool = True,
    result: str = "*",
    line_width: int = 80,
) -> str:
    """Собирает PGN: заголовки (опционально) + текст ходов, свёрнутый по ширине.

    ``moves`` — словарь {номер хода: (ход_белых, ход_чёрных)}; любой из ходов
    может быть ``None`` (например, партия ещё идёт и ход чёрных не сыгран).
    """
    body_parts: list[str] = []
    for number in sorted(moves):
        white, black = moves[number]
        if white is None and black is None:
            continue
        chunk = f"{number}."
        if white:
            chunk += f" {white}"
        if black:
            chunk += f" {black}"
        body_parts.append(chunk)

    body_parts.append(result)
    body = _wrap(body_parts, line_width)

    if not include_headers:
        return body + "\n"

    head = dict(DEFAULT_HEADERS)
    if headers:
        for key, value in headers.items():
            head[key] = value
    head["Result"] = result
    head_lines = [f'[{key} "{value}"]' for key, value in head.items()]
    return "\n".join(head_lines) + "\n\n" + body + "\n"


def _wrap(parts: list[str], width: int) -> str:
    """Свёртка токенов PGN по ширине строки (как требует спецификация)."""
    lines: list[str] = []
    current = ""
    for part in parts:
        if not current:
            current = part
        elif len(current) + 1 + len(part) <= width:
            current += " " + part
        else:
            lines.append(current)
            current = part
    if current:
        lines.append(current)
    return "\n".join(lines)


def write_text(path: str | Path, text: str) -> Path:
    """Пишет текст в файл (UTF-8), создавая каталоги."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")
    return target


# ---------------------------------------------------------------------------
# Бонус: PGN -> PNG (на случай, если нужна именно картинка)
# ---------------------------------------------------------------------------

def render_pgn_png(
    pgn_text: str,
    path: str | Path,
    font_size: int = 18,
    padding: int = 24,
    theme: str = "light",
) -> Path:
    """Рисует текст PGN в PNG-файл (моноширинный шрифт)."""
    from PIL import Image, ImageDraw, ImageFont

    fonts = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
        "C:/Windows/Fonts/consola.ttf",
        "/Library/Fonts/Courier New.ttf",
        "/System/Library/Fonts/Supplemental/Courier New.ttf",
    ]
    font = None
    for candidate in fonts:
        try:
            font = ImageFont.truetype(candidate, font_size)
            break
        except Exception:
            continue
    if font is None:  # запасной вариант — встроенный шрифт
        font = ImageFont.load_default()

    lines = pgn_text.rstrip("\n").split("\n")
    char_w = font.getbbox("M")[2] - font.getbbox("M")[0] if hasattr(font, "getbbox") else font_size * 0.6
    line_h = int(font_size * 1.45)
    max_chars = max((len(line) for line in lines), default=1)
    width = int(char_w * max_chars) + padding * 2
    height = line_h * len(lines) + padding * 2

    bg, fg = (250, 250, 248), (24, 24, 24)
    if theme == "dark":
        bg, fg = (24, 26, 28), (232, 232, 232)

    image = Image.new("RGB", (max(64, width), max(64, height)), bg)
    draw = ImageDraw.Draw(image)
    for i, line in enumerate(lines):
        draw.text((padding, padding + i * line_h), line, font=font, fill=fg)
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    image.save(out, "PNG")
    return out

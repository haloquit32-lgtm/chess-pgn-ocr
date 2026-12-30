"""Разбор и нормализация шахматной нотации (SAN).

Модуль чисто текстовый: никакого OCR/экрана. Отвечает за то, чтобы
из «грязного» результата распознавания получить корректный SAN-ход.
"""

from __future__ import annotations

import re
from typing import Iterable, Optional

try:  # python-chess нужен только для проверки легальности ходов
    import chess  # type: ignore
except Exception:  # pragma: no cover - без библиотеки работаем деградированно
    chess = None

# ---------------------------------------------------------------------------
# Регулярные выражения
# ---------------------------------------------------------------------------

_CASTLE = r"O-O(?:-O)?"
_PIECE = r"[KQRBN][a-h]?[1-8]?x?[a-h][1-8]"
_PAWN = r"[a-h](?:x[a-h])?[1-8]"

#: SAN-ход (суффиксы +, #, !, ?). Фигурные скобки удвоены, т.к. это f-строка.
SAN_RE = re.compile(rf"^(?:{_CASTLE}|{_PIECE}|{_PAWN})(?:=[QRBN])?(?:[+#]{{0,2}})?[!?]*$")

#: Время на ход в списке ходов: "1.0s", "0.7s", "14s", "2,3 с", "1.2"
TIME_RE = re.compile(r"^\d{1,3}(?:[.,]\d{1,3})?\s*(?:s|sec|с|сек)?\.?$", re.IGNORECASE)

#: Номер хода: "12", "12.", "12)"
NUMBER_RE = re.compile(r"^[lI|]?(\d{1,3})\s*[.)\]]?$")

#: Знаки, которые часто «прилипают» к ходу на скриншотах (например "*" в rochess)
_DECOR_RE = re.compile(r"[*†‡!?]+$")

#: Замены, которые почти всегда безопасны (типографика/кириллица-двойники)
_BASE_REPLACEMENTS = {
    "\u2013": "-",  # – en dash
    "\u2014": "-",  # — em dash
    "\u2212": "-",  # − минус
    "\u2010": "-",
    "\u2011": "-",
    "×": "x",
    "✕": "x",
    "х": "x",  # кириллическая «х»
    "Х": "x",
    "†": "+",
    "‡": "#",
    "＝": "=",
    "．": ".",
}

#: Пары «частая ошибка OCR -> правильный символ» для перебора гипотез
_CONFUSIONS: tuple[tuple[str, str], ...] = (
    ("0", "O"),
    ("O", "0"),
    ("o", "O"),
    ("l", "1"),
    ("I", "1"),
    ("1", "l"),
    ("S", "5"),
    ("s", "5"),
    ("5", "S"),
    ("B", "8"),
    ("8", "B"),
    ("b", "6"),
    ("6", "b"),
    ("c", "с"),
    ("с", "c"),
    ("x", "+"),
    ("+", "x"),
    ("Z", "7"),
    ("z", "2"),
    ("q", "Q"),
    ("k", "K"),
    ("n", "N"),
    ("r", "R"),
)


# ---------------------------------------------------------------------------
# Очистка токена
# ---------------------------------------------------------------------------

def clean_token(raw: str) -> str:
    """Убирает мусор, который OCR цепляет к токену."""
    t = raw.strip()
    for bad, good in _BASE_REPLACEMENTS.items():
        t = t.replace(bad, good)
    t = t.replace("\u00a0", "").replace(" ", "")
    t = t.strip("\"«»„“”'`.,;:|[]{}(()")
    t = t.rstrip(".")
    return t


def fix_castling(t: str) -> str:
    """`0-0`, `O–О`, `0-0-0` и прочие искажения -> нормальная рокировка."""
    compact = t.replace(" ", "")
    if re.fullmatch(r"[0OoОоoоО][-—–−][0OoОоoоО](?:[-—–−][0OoОоoоО])?", compact):
        digits = re.sub(r"[0OoОоoоО]", "O", compact)
        return re.sub(r"[-—–−]", "-", digits)
    return t


def looks_like_san(t: str) -> bool:
    return bool(SAN_RE.match(fix_castling(clean_token(t))))


# ---------------------------------------------------------------------------
# Гипотезы
# ---------------------------------------------------------------------------

def _variants(t: str) -> list[str]:
    """Основные варианты «как OCR мог исказить тот же ход»."""
    out: list[str] = []

    def add(s: str) -> None:
        if s and s not in out:
            out.append(s)

    base = fix_castling(t)
    add(base)
    stripped = _DECOR_RE.sub("", base)
    add(stripped)
    add(stripped.rstrip("+#"))

    for s in (base, stripped):
        if not s:
            continue
        # «nf3» -> «Nf3», «bd3» -> «Bd3»
        if s[0].islower() and len(s) >= 3 and s[0] in "kqrbn":
            add(s[0].upper() + s[1:])
        # «e8q» / «e8Q» -> «e8=Q»
        m = re.fullmatch(r"([a-h](?:x[a-h])?[18])([QRBNqrbn])", s)
        if m:
            add(f"{m.group(1)}={m.group(2).upper()}")
        m = re.fullmatch(r"([a-h](?:x[a-h])?[18])=?([QRBNqrbn])([+#])?", s)
        if m:
            add(f"{m.group(1)}={m.group(2).upper()}{m.group(3) or ''}")
        # лишний «+» перед «#»
        if s.endswith("#") and not s.endswith("+#"):
            add(s[:-1] + "+#")
            add(s[:-1])
    return out


def _single_substitutions(t: str) -> Iterable[str]:
    """Гипотезы с одной заменой символа по карте путаницы OCR."""
    for i, ch in enumerate(t):
        for bad, good in _CONFUSIONS:
            if ch == bad:
                yield t[:i] + good + t[i + 1 :]


# ---------------------------------------------------------------------------
# Публичное API
# ---------------------------------------------------------------------------

def resolve(token: str, board: "chess.Board | None" = None) -> tuple[Optional[str], Optional[bool]]:
    """Приводит токен к SAN.

    Возвращает ``(san, legal)``:

    * ``san`` — нормализованный ход или ``None``, если токен вообще не похож на ход;
    * ``legal`` — ``True``, если ход легален на переданной доске, ``False`` —
      если токен похож на ход, но проверить не удалось, ``None`` — доски нет.
    """
    raw = clean_token(token)
    if not raw:
        return None, None

    cands = _variants(raw)

    if board is None:
        for c in cands:
            if SAN_RE.match(c):
                return c, None
        return None, None

    for c in cands:
        try:
            move = board.parse_san(c)
            return board.san(move), True
        except Exception:
            continue

    # Вторая попытка: одна замена символа (OCR перепутал 0/O, l/1, x/+ ...)
    for base in cands[:3]:
        for c in _single_substitutions(base):
            try:
                move = board.parse_san(c)
                return board.san(move), True
            except Exception:
                continue

    for c in cands:
        if SAN_RE.match(c):
            return c, False  # синтаксически похоже на ход, но не легально
    return None, False


def move_number(token: str) -> Optional[int]:
    """Достаёт номер хода из токена вида ``12.`` / ``12`` / ``l2.``."""
    t = clean_token(token)
    if not t:
        return None
    # OCR часто путает «1» с «l»/«I»/«|»: l2. -> 12.
    if t[0] in "lI|" and len(t) > 1 and t[1].isdigit():
        t = "1" + t[1:]
    m = NUMBER_RE.match(t)
    if not m:
        return None
    value = int(m.group(1))
    return value if 1 <= value <= 500 else None


def is_time_token(token: str) -> bool:
    """Токен — время на ход («1.0s», «0.7s», «14s»)? """
    t = clean_token(token)
    if not t:
        return False
    return bool(TIME_RE.match(t))

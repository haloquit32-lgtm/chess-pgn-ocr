"""Командная строка chess-pgn-ocr.

Команды:

* ``run``         — основной цикл: смотреть на экран и писать PGN;
* ``detect``      — разово найти панель ходов и показать её координаты;
* ``parse-image`` — разобрать готовый скриншот в PGN (удобно для проверки);
* ``select``      — выбрать область мышкой и напечатать координаты;
* ``render``      — отрисовать PGN-файл в PNG.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path
from typing import Optional, Sequence

from .capture import grab, parse_region, select_region_interactive
from .layout import MoveRow
from .ocr import create_backend
from .pgn import moves_to_pgn, render_pgn_png, write_text
from .pipeline import MovePanelReader, read_image
from .session import Session
from .tracker import GameTracker


# ---------------------------------------------------------------------------
# Общие хелперы
# ---------------------------------------------------------------------------

def _build_backend(name: str, min_conf: Optional[float]):
    return create_backend(name, min_conf=min_conf)


def _region_from_args(args) -> Optional[tuple[int, int, int, int]]:
    if getattr(args, "region", None):
        return parse_region(args.region)
    if getattr(args, "select", False):
        region = select_region_interactive()
        if region is None:
            raise SystemExit("выделение отменено")
        print(f"регион: {region[0]},{region[1]},{region[2]},{region[3]}")
        return region
    return None


def _grab(region, monitor: int):
    """Снимок экрана с понятной ошибкой, если дисплея нет."""
    try:
        return grab(region, monitor=monitor)
    except Exception as exc:  # mss падает, если нет DISPLAY / прав на захват
        raise SystemExit(
            f"[!] не удалось снять экран: {exc}\n"
            "    Нужен графический дисплей и разрешение на захват экрана."
        )


def _print_rows(rows: Sequence[MoveRow]) -> None:
    for row in rows:
        white = row.white or "-"
        black = row.black or "-"
        print(f"  {row.number:>3}. {white:<8} {black:<8}  conf={row.conf:.2f}  raw={row.raw!r}")


# ---------------------------------------------------------------------------
# run
# ---------------------------------------------------------------------------

def cmd_run(args) -> int:
    backend = _build_backend(args.backend, args.min_conf)
    region = _region_from_args(args)

    reader = MovePanelReader(
        backend,
        upscale=args.upscale,
        panel_bbox=None,
        detect=not args.no_detect,
        redetect_after=args.redetect_after,
    )
    tracker = GameTracker()
    session = Session(args.out, render_png=args.png)
    started = time.monotonic()
    polls = 0

    print(
        f"[i] OCR: {getattr(backend, 'name', '?')} | интервал {args.interval} c | "
        f"вывод: {session.out}{'' if session.single_file else '/'}"
    )

    try:
        while True:
            if args.duration and (time.monotonic() - started) >= args.duration:
                break
            tick = time.monotonic()

            frame = _grab(region, args.monitor)
            rows = reader.read(frame)
            polls += 1

            if args.dry_run:
                print(f"[{polls}] bbox={reader.panel_bbox} строк={len(rows)}")
                _print_rows(rows)

            # новая партия: снова появилась строка «1. <другой ход>»
            if args.split and rows:
                firsts = [r for r in rows if r.number == 1 and r.white]
                old_first = tracker.first_move()
                if firsts and old_first and firsts[0].white != old_first and tracker.ply_count >= 8:
                    print(f"[i] похоже, началась новая партия (1. {firsts[0].white} вместо 1. {old_first})")
                    session.save(tracker)
                    session.rotate()
                    tracker.reset()

            new_votes = tracker.feed(rows)
            if new_votes > 0:
                path = session.save(tracker)
                if not args.quiet:
                    numbers = tracker.known_numbers
                    span = f"{numbers[0]}..{numbers[-1]}" if numbers else "-"
                    print(f"[+] {path} | ходов в базе: {tracker.ply_count} | диапазон: {span}")

            if args.debug_dir and rows:
                _dump_debug(args.debug_dir, polls, reader, rows)

            elapsed = time.monotonic() - tick
            time.sleep(max(0.05, args.interval - elapsed))
    except KeyboardInterrupt:
        print("\n[i] остановлено пользователем")

    if tracker.ply_count:
        path = session.save(tracker)
        game = tracker.resolve()
        print(f"[=] итог: {path} | полуходов: {game.ply_count}")
        for warning in game.warnings[:20]:
            print(f"    ! {warning}")
    else:
        print("[=] ничего не распознано — проверьте регион/панель командой detect")
    return 0


def _dump_debug(directory: str, index: int, reader: MovePanelReader, rows: Sequence[MoveRow]) -> None:
    folder = Path(directory)
    folder.mkdir(parents=True, exist_ok=True)
    payload = {
        "poll": index,
        "bbox": reader.panel_bbox,
        "rows": [
            {"n": r.number, "w": r.white, "b": r.black, "conf": r.conf, "raw": r.raw} for r in rows
        ],
    }
    (folder / f"poll_{index:05d}.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


# ---------------------------------------------------------------------------
# detect
# ---------------------------------------------------------------------------

def cmd_detect(args) -> int:
    backend = _build_backend(args.backend, args.min_conf)
    region = _region_from_args(args)
    frame = _grab(region, args.monitor)
    reader = MovePanelReader(backend, upscale=args.upscale)
    panel = reader.detect_panel(frame)

    if panel is None:
        print("[!] панель ходов не найдена. Попробуйте указать --region вручную.")
        return 1

    left, top, width, height = reader.panel_bbox
    offset_left = region[0] if region else 0
    offset_top = region[1] if region else 0
    absolute = (left + offset_left, top + offset_top, width, height)

    if args.json:
        payload = panel.as_dict()
        payload["bbox_absolute"] = list(absolute)
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print(f"[+] панель найдена: left={absolute[0]} top={absolute[1]} width={absolute[2]} height={absolute[3]}")
        print(f"    строк: {len(panel.rows)} | уверенность: {panel.score:.1f}")
        _print_rows(panel.rows)

    if args.save:
        import cv2

        crop = frame[top : top + height, left : left + width]
        cv2.imwrite(args.save, crop)
        print(f"[i] кроп панели сохранён: {args.save}")
    return 0


# ---------------------------------------------------------------------------
# parse-image
# ---------------------------------------------------------------------------

def cmd_parse_image(args) -> int:
    import cv2

    image = cv2.imread(args.image)
    if image is None:
        print(f"[!] не удалось открыть файл: {args.image}")
        return 1
    if args.region:
        left, top, width, height = parse_region(args.region)
        image = image[top : top + height, left : left + width]

    backend = _build_backend(args.backend, args.min_conf)
    rows = read_image(image, backend, upscale=args.upscale, whole_image=args.whole_image)

    tracker = GameTracker()
    tracker.feed(rows)
    game = tracker.resolve()
    text = moves_to_pgn(game.moves)

    if args.json:
        print(
            json.dumps(
                {
                    "rows": [
                        {"n": r.number, "w": r.white, "b": r.black, "conf": r.conf, "raw": r.raw}
                        for r in rows
                    ],
                    "moves": {str(k): list(v) for k, v in sorted(game.moves.items())},
                    "warnings": game.warnings,
                    "pgn": text,
                },
                ensure_ascii=False,
                indent=2,
            )
        )
    else:
        print(f"[i] строк распознано: {len(rows)}")
        _print_rows(rows)
        print("-" * 60)
        print(text)
        for warning in game.warnings:
            print(f"! {warning}")

    if args.out:
        write_text(args.out, text)
        print(f"[+] PGN сохранён: {args.out}")
    if args.png:
        render_pgn_png(text, args.png)
        print(f"[+] PNG сохранён: {args.png}")
    return 0 if game.moves else 1


# ---------------------------------------------------------------------------
# select / render
# ---------------------------------------------------------------------------

def cmd_select(args) -> int:
    region = select_region_interactive()
    if region is None:
        print("[i] отменено")
        return 1
    print(f"--region {region[0]},{region[1]},{region[2]},{region[3]}")
    return 0


def cmd_render(args) -> int:
    text = Path(args.pgn).read_text(encoding="utf-8")
    out = render_pgn_png(text, args.out, font_size=args.font_size, theme=args.theme)
    print(f"[+] PNG: {out}")
    return 0


# ---------------------------------------------------------------------------
# Парсер аргументов
# ---------------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="chess-pgn-ocr",
        description="Читает список ходов с экрана (chess.com / lichess / rochess / …) и пишет PGN.",
    )
    parser.add_argument("--version", action="store_true", help="показать версию")

    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--backend", default="auto", choices=["auto", "rapidocr", "tesseract"], help="движок OCR")
    common.add_argument("--min-conf", type=float, default=None, help="порог уверенности OCR")
    common.add_argument("--upscale", type=float, default=2.0, help="апскейл перед распознаванием")

    sub = parser.add_subparsers(dest="cmd")

    p_run = sub.add_parser("run", parents=[common], help="смотреть на экран и писать PGN")
    _add_capture_args(p_run)
    p_run.add_argument("--out", "-o", default="games", help="каталог или файл .pgn")
    p_run.add_argument("--interval", type=float, default=1.0, help="период опроса, сек")
    p_run.add_argument("--duration", type=float, default=0.0, help="сколько секунд работать (0 — бесконечно)")
    p_run.add_argument("--no-detect", action="store_true", help="не искать панель, считать панелью весь кадр/регион")
    p_run.add_argument("--redetect-after", type=int, default=4, help="сколько пустых кадров ждать до нового поиска панели")
    p_run.add_argument("--split", dest="split", action="store_true", default=True, help="новая партия -> новый файл")
    p_run.add_argument("--no-split", dest="split", action="store_false", help="писать всё в один файл")
    p_run.add_argument("--png", dest="png", action="store_true", default=True, help="рисовать PGN в PNG рядом")
    p_run.add_argument("--no-png", dest="png", action="store_false", help="не рисовать PNG")
    p_run.add_argument("--dry-run", action="store_true", help="только печатать распознанные строки")
    p_run.add_argument("--debug-dir", default=None, help="складывать json с распознанными строками")
    p_run.add_argument("--quiet", action="store_true", help="меньше вывода")
    p_run.set_defaults(func=cmd_run)

    p_det = sub.add_parser("detect", parents=[common], help="найти панель ходов на экране")
    _add_capture_args(p_det)
    p_det.add_argument("--json", action="store_true")
    p_det.add_argument("--save", default=None, help="сохранить кроп найденной панели")
    p_det.set_defaults(func=cmd_detect)

    p_img = sub.add_parser("parse-image", parents=[common], help="разобрать скриншот в PGN")
    p_img.add_argument("image")
    p_img.add_argument("--region", default=None, help="left,top,width,height внутри картинки")
    p_img.add_argument("--whole-image", action="store_true", help="считать всю картинку панелью ходов")
    p_img.add_argument("--out", "-o", default=None, help="куда сохранить .pgn")
    p_img.add_argument("--png", default=None, help="куда сохранить .png с текстом PGN")
    p_img.add_argument("--json", action="store_true")
    p_img.set_defaults(func=cmd_parse_image)

    p_sel = sub.add_parser("select", help="выбрать область мышкой и получить --region")
    p_sel.set_defaults(func=cmd_select)

    p_ren = sub.add_parser("render", help="отрисовать .pgn в PNG")
    p_ren.add_argument("pgn")
    p_ren.add_argument("-o", "--out", default=None, help="выходной .png")
    p_ren.add_argument("--font-size", type=int, default=18)
    p_ren.add_argument("--theme", default="light", choices=["light", "dark"])
    p_ren.set_defaults(func=cmd_render)

    return parser


def _add_capture_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--region", default=None, help="left,top,width,height (без него — весь монитор)")
    parser.add_argument("--select", action="store_true", help="выбрать область мышкой перед стартом")
    parser.add_argument("--monitor", type=int, default=1, help="номер монитора (1 — основной)")


def main(argv: Optional[Sequence[str]] = None) -> int:
    from . import __version__

    parser = build_parser()
    args = parser.parse_args(argv)

    if getattr(args, "version", False) and not getattr(args, "cmd", None):
        print(__version__)
        return 0
    if not getattr(args, "cmd", None):
        parser.print_help()
        return 0
    if getattr(args, "pgn", None) and args.cmd == "render" and not args.out:
        args.out = str(Path(args.pgn).with_suffix(".png"))
    return int(args.func(args) or 0)


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())

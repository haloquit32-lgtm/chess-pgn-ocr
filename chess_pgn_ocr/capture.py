"""Захват экрана и выбор области мышкой."""

from __future__ import annotations

from typing import Optional

import numpy as np

Region = tuple[int, int, int, int]  # (left, top, width, height)


def parse_region(text: str) -> Region:
    """Разбирает строку «left,top,width,height»."""
    parts = [p.strip() for p in text.replace("x", ",").split(",")]
    if len(parts) != 4:
        raise ValueError(f"регион должен быть в формате left,top,width,height — получено {text!r}")
    left, top, width, height = (int(float(p)) for p in parts)
    if width <= 0 or height <= 0:
        raise ValueError("ширина и высота региона должны быть > 0")
    return left, top, width, height


def monitor_region(monitor: int = 1) -> Region:
    """Полная область монитора (нумерация mss: 1 — основной)."""
    import mss

    with mss.mss() as sct:
        info = sct.monitors[monitor]
        return info["left"], info["top"], info["width"], info["height"]


def grab(region: Optional[Region] = None, monitor: int = 1) -> np.ndarray:
    """Снимок экрана в формате BGR (как у OpenCV)."""
    import mss

    with mss.mss() as sct:
        if region is None:
            info = sct.monitors[monitor]
        else:
            left, top, width, height = region
            info = {"left": left, "top": top, "width": width, "height": height}
        shot = np.array(sct.grab(info))  # BGRA
    return shot[:, :, :3].copy()


def select_region_interactive(title: str = "Выделите панель ходов мышкой") -> Optional[Region]:
    """Полноэкранная рамка: пользователь тянет прямоугольник, Esc — отмена.

    Нужен графический дисплей (tkinter). Возвращает (left, top, width, height)
    в координатах физических пикселей экрана.
    """
    try:
        import tkinter as tk
    except Exception as exc:  # pragma: no cover
        raise RuntimeError("tkinter недоступен — задайте регион вручную через --region") from exc

    result: dict[str, Optional[Region]] = {"region": None}

    root = tk.Tk()
    root.attributes("-fullscreen", True)
    root.attributes("-alpha", 0.25)
    root.configure(bg="black")
    canvas = tk.Canvas(root, cursor="cross", bg="black", highlightthickness=0)
    canvas.pack(fill=tk.BOTH, expand=True)
    canvas.create_text(20, 20, anchor="nw", fill="white", text=title, font=("Arial", 18))

    state: dict[str, float] = {}

    def on_press(event) -> None:
        state["x0"], state["y0"] = event.x_root, event.y_root

    def on_drag(event) -> None:
        if "x0" not in state:
            return
        canvas.delete("sel")
        canvas.create_rectangle(
            state["x0"], state["y0"], event.x_root, event.y_root, outline="red", width=2, tags="sel"
        )

    def on_release(event) -> None:
        if "x0" not in state:
            return
        x0, y0 = min(state["x0"], event.x_root), min(state["y0"], event.y_root)
        x1, y1 = max(state["x0"], event.x_root), max(state["y0"], event.y_root)
        if x1 - x0 > 5 and y1 - y0 > 5:
            result["region"] = (int(x0), int(y0), int(x1 - x0), int(y1 - y0))
        root.destroy()

    def on_cancel(_event=None) -> None:
        root.destroy()

    canvas.bind("<ButtonPress-1>", on_press)
    canvas.bind("<B1-Motion>", on_drag)
    canvas.bind("<ButtonRelease-1>", on_release)
    root.bind("<Escape>", on_cancel)
    root.mainloop()
    return result["region"]

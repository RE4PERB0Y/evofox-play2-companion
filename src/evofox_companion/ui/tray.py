"""Windows system tray ("Show hidden icons") controller for minimize-to-tray support."""

from __future__ import annotations

import sys
import threading
from pathlib import Path
from typing import Callable, Optional

from PIL import Image, ImageDraw
import pystray


def load_tray_icon_image() -> Image.Image:
    """Load the application icon for the Windows notification area, with fallback."""
    candidates = [
        Path(getattr(sys, "_MEIPASS", "")) / "evofox_play2.ico",
        Path(sys.executable).parent / "evofox_play2.ico",
        Path(__file__).resolve().parents[3] / "assets" / "evofox_play2.ico",
    ]
    for path in candidates:
        if path.is_file():
            try:
                return Image.open(path).convert("RGBA").resize((64, 64), Image.Resampling.LANCZOS)
            except Exception:
                continue

    img = Image.new("RGBA", (64, 64), (15, 21, 32, 255))
    draw = ImageDraw.Draw(img)
    draw.rounded_rectangle([4, 4, 60, 60], radius=14, outline=(0, 168, 255, 255), width=4)
    draw.rounded_rectangle([18, 18, 46, 26], radius=3, fill=(0, 190, 255, 255))
    return img


class SystemTrayController:
    """Manages a background pystray icon in the Windows notification area."""

    def __init__(
        self,
        on_restore: Callable[[], None],
        on_exit: Callable[[], None],
        on_lightbar_off: Optional[Callable[[], None]] = None,
        get_status_text: Optional[Callable[[], str]] = None,
    ) -> None:
        self._on_restore = on_restore
        self._on_exit = on_exit
        self._on_lightbar_off = on_lightbar_off
        self._get_status_text = get_status_text or (lambda: "Running in background")

        self._lock = threading.Lock()
        self._icon: Optional[pystray.Icon] = None
        self._thread: Optional[threading.Thread] = None
        self._visible = False

    def _build_menu(self) -> pystray.Menu:
        items = [
            pystray.MenuItem(
                "Open EvoFox Play 2 Companion",
                lambda _icon, _item: self._on_restore(),
                default=True,
            ),
            pystray.MenuItem(
                lambda _item: self._get_status_text(),
                None,
                enabled=False,
            ),
            pystray.Menu.SEPARATOR,
        ]
        if self._on_lightbar_off is not None:
            items.append(
                pystray.MenuItem(
                    "Turn Off Light Bar",
                    lambda _icon, _item: self._on_lightbar_off(),
                )
            )
        items.append(
            pystray.MenuItem(
                "Exit",
                lambda _icon, _item: self._on_exit(),
            )
        )
        return pystray.Menu(*items)

    def show(self) -> None:
        """Ensure the tray icon is running and visible in the taskbar notification area."""
        with self._lock:
            self._visible = True
            if self._icon is not None:
                try:
                    self._icon.visible = True
                    return
                except Exception:
                    pass

            icon = pystray.Icon(
                "EvoFoxPlay2Companion",
                load_tray_icon_image(),
                "EvoFox Play 2 Companion",
                menu=self._build_menu(),
            )
            self._icon = icon
            self._thread = threading.Thread(target=self._run_icon, args=(icon,), daemon=True, name="EvoFoxTrayThread")
            self._thread.start()

    def _run_icon(self, icon: pystray.Icon) -> None:
        try:
            icon.run()
        except Exception:
            pass

    def hide(self) -> None:
        """Hide the tray icon while the main window is visible."""
        with self._lock:
            self._visible = False
            icon = self._icon
        if icon is not None:
            try:
                icon.visible = False
            except Exception:
                pass

    def update_tooltip(self, text: str) -> None:
        with self._lock:
            icon = self._icon
            visible = self._visible
        if icon is not None and visible:
            try:
                icon.title = text[:127]
            except Exception:
                pass

    def stop(self) -> None:
        with self._lock:
            icon = self._icon
            self._icon = None
            self._visible = False
        if icon is not None:
            try:
                icon.stop()
            except Exception:
                pass

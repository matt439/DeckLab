"""System tray integration for the Deck Lab companion app.

Uses ``pystray`` + ``Pillow`` when available and cleanly degrades when running
headless, with ``--no-tray``, or without ``pystray`` installed.
"""
from __future__ import annotations

import webbrowser
from collections.abc import Callable

from . import APP_NAME, shared_web_dir


def _build_icon_image():
    """Load the Deck Lab icon PNG or draw a crisp Precision Violet fallback."""
    from PIL import Image, ImageDraw

    icon_path = shared_web_dir() / "icons" / "icon-192.png"
    if icon_path.is_file():
        try:
            return Image.open(icon_path).convert("RGBA").resize((64, 64))
        except Exception:  # noqa: BLE001
            pass

    size = 64
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    # Rounded Precision Violet tile with a minimalist card-stack glyph.
    draw.rounded_rectangle((2, 2, size - 3, size - 3), radius=14, fill=(91, 52, 214, 255))
    draw.rounded_rectangle((14, 14, 42, 48), radius=5, fill=(255, 255, 255, 110))
    draw.rounded_rectangle((22, 16, 50, 50), radius=5, fill=(255, 255, 255, 245))
    draw.polygon([(36, 24), (42, 33), (36, 42), (30, 33)], fill=(91, 52, 214, 255))
    return img


def run_tray(
    url_fn: Callable[[], str],
    on_quit: Callable[[], None],
) -> bool:
    """Run the system tray icon on the current thread.

    Returns ``True`` if the tray ran and exited cleanly, or ``False`` when
    ``pystray`` / ``Pillow`` is unavailable so callers can fall back to waiting.
    """
    try:
        import pystray
    except ImportError:
        return False

    try:
        image = _build_icon_image()
    except Exception:  # noqa: BLE001
        return False

    def open_app(_icon, _item) -> None:
        webbrowser.open(url_fn())

    def open_qr(_icon, _item) -> None:
        webbrowser.open(f"{url_fn()}/#scanner-qr")

    def quit_app(icon, _item) -> None:
        try:
            on_quit()
        finally:
            icon.stop()

    menu = pystray.Menu(
        pystray.MenuItem(f"Open {APP_NAME}", open_app, default=True),
        pystray.MenuItem("LAN Phone QR", open_qr),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("Quit", quit_app),
    )
    icon = pystray.Icon("DeckLab", image, APP_NAME, menu)
    icon.run()
    return True

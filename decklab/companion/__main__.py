"""Entrypoint for the Deck Lab zero-DB desktop companion app.

Usage:
    python -m decklab.companion [--port 8644] [--data-dir PATH] [--no-browser] [--no-tray] [--lan]
"""
from __future__ import annotations

import argparse
import signal
import sys
import threading
import webbrowser

from . import APP_NAME, DEFAULT_PORT, VERSION, configure_data_dir


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="decklab-companion", description=f"{APP_NAME} desktop companion ({VERSION}).")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT, help=f"Local port (default: {DEFAULT_PORT})")
    parser.add_argument("--host", default=None, help="Bind host override (default: 127.0.0.1, or 0.0.0.0 with --lan)")
    parser.add_argument("--data-dir", default=None, help="Writable local data folder (overrides DECKLAB_DATA_DIR)")
    parser.add_argument("--lan", action="store_true", help="Bind 0.0.0.0 so phones on Wi-Fi can connect")
    parser.add_argument("--no-browser", action="store_true", help="Do not auto-open the default browser on launch")
    parser.add_argument("--no-tray", action="store_true", help="Run without a system tray icon")
    return parser.parse_args(argv)


def _log(msg: str) -> None:
    if sys.stderr is not None:
        sys.stderr.write(msg.rstrip("\n") + "\n")
        sys.stderr.flush()


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    # Export DECKLAB_DATA_DIR before importing card/forge/scan engines.
    data_dir = configure_data_dir(args.data_dir)

    from .server import CompanionServer
    from .tray import run_tray

    server = CompanionServer(
        data_dir=data_dir,
        host=args.host,
        port=args.port,
        lan_override=True if args.lan else None,
    )
    server.start()
    _log(f"{APP_NAME} running at {server.local_url} (data: {data_dir})")

    stop_event = threading.Event()

    def shutdown() -> None:
        stop_event.set()
        server.stop()

    def _handle_sig(_signum, _frame) -> None:
        shutdown()

    for sig_name in ("SIGINT", "SIGTERM"):
        sig = getattr(signal, sig_name, None)
        if sig is not None:
            try:
                signal.signal(sig, _handle_sig)
            except (OSError, ValueError):
                pass

    if not args.no_browser:
        try:
            webbrowser.open(server.local_url)
        except Exception:  # noqa: BLE001
            pass

    try:
        ran_tray = False
        if not args.no_tray:
            ran_tray = run_tray(lambda: server.local_url, shutdown)
        if not ran_tray:
            while not stop_event.wait(0.5):
                pass
    except KeyboardInterrupt:
        pass
    finally:
        server.stop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

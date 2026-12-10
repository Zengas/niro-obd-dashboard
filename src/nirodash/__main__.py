"""Entry point: ``python -m nirodash [--mock] [--mock-state STATE] [--replay FILE]``."""

from __future__ import annotations

import argparse
import logging
import sys

from nirodash import __version__


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(prog="nirodash", description="NiroDash - read-only Kia Niro EV dashboard")
    p.add_argument("--mock", action="store_true", help="connect to the built-in simulator at start-up")
    p.add_argument("--mock-state", default="ready", choices=["ready", "charging", "off", "asleep"])
    p.add_argument("--replay", metavar="CAPTURE.jsonl", help="replay a capture file instead of the adapter")
    p.add_argument("--lang", choices=["pt_PT", "en"], help="UI language (overrides settings)")
    p.add_argument("--theme", choices=["dark", "light"], help="UI theme (overrides settings)")
    p.add_argument("--debug", action="store_true", help="verbose logging")
    p.add_argument("--version", action="version", version=f"NiroDash {__version__}")
    return p.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)

    from PySide6.QtWidgets import QApplication

    from nirodash.config import Settings
    from nirodash.i18n import tr
    from nirodash.logging_setup import setup_logging
    from nirodash.ui.main_window import MainWindow
    from nirodash.worker import Backend

    log_path = setup_logging(logging.DEBUG if args.debug else logging.INFO)
    logging.getLogger(__name__).info("NiroDash %s starting; log at %s", __version__, log_path)

    settings = Settings.load()
    if args.lang:
        settings.language = args.lang
    if args.theme:
        settings.theme = args.theme
    tr.set_language(settings.language)

    app = QApplication(sys.argv)
    app.setApplicationName("NiroDash")
    app.setApplicationVersion(__version__)

    backend = Backend()
    backend.auto_reconnect = settings.auto_reconnect
    backend.captures_dir = settings.captures_dir
    backend.mask_vin = settings.mask_vin_in_captures
    backend.db_path = settings.documents_dir / "nirodash.db"

    win = MainWindow(backend, settings)
    win.show()

    if args.replay:
        backend.connect_replay(args.replay)
    elif args.mock:
        backend.connect_simulator(args.mock_state)

    return app.exec()


if __name__ == "__main__":
    sys.exit(main())

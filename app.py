from __future__ import annotations

import sys
import ctypes

# Initialize COM as STA before importing third-party modules.
# This must execute on the GUI main thread.
if sys.platform == "win32":
    _capturecraft_ole32 = ctypes.OleDLL("ole32")
    _capturecraft_ole32.CoInitializeEx(None, 0x2)

import logging
from pathlib import Path

from PyQt6.QtWidgets import QApplication, QMessageBox

from core.settings import get_log_path
from ui.main_window import MainWindow


def setup_logging() -> None:
    log_path = get_log_path()
    Path(log_path).parent.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
        handlers=[logging.FileHandler(log_path, encoding="utf-8"), logging.StreamHandler(sys.stdout)],
    )


def main() -> int:
    setup_logging()
    logger = logging.getLogger("CaptureCraft")

    app = QApplication(sys.argv)
    app.setApplicationName("CaptureCraft")
    app.setApplicationVersion("1.1.0")
    app.setOrganizationName("CaptureCraft")
    app.setQuitOnLastWindowClosed(False)
    app.setStyle("Fusion")

    def excepthook(exc_type, exc, tb):
        logger.exception("Uncaught exception", exc_info=(exc_type, exc, tb))
        QMessageBox.critical(None, "CaptureCraft error", f"Unexpected error:\n{exc}")

    sys.excepthook = excepthook

    window = MainWindow()
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())

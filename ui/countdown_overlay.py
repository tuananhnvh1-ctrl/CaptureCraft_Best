from __future__ import annotations

from PyQt6.QtCore import QTimer, Qt, pyqtSignal
from PyQt6.QtGui import QFont
from PyQt6.QtWidgets import QApplication, QLabel


class CountdownOverlay(QLabel):
    finished = pyqtSignal()

    def __init__(self, seconds: int = 3) -> None:
        super().__init__(None)
        self.seconds = max(1, int(seconds))
        self._remaining = self.seconds
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, False)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setStyleSheet("background-color: rgba(0, 0, 0, 170); color: white;")
        font = QFont()
        font.setPointSize(96)
        font.setBold(True)
        self.setFont(font)
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)

    def start(self) -> None:
        self._remaining = self.seconds
        self.setText(str(self._remaining))
        geo = QApplication.primaryScreen().virtualGeometry()
        self.setGeometry(geo)
        self.show()
        self._timer.start(1000)

    def _tick(self) -> None:
        self._remaining -= 1
        if self._remaining <= 0:
            self._timer.stop()
            self.hide()
            self.finished.emit()
            self.deleteLater()
        else:
            self.setText(str(self._remaining))

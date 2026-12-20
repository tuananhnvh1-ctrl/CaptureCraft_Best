from __future__ import annotations

from PyQt6.QtCore import QPoint, QRect, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QPainter, QPen
from PyQt6.QtWidgets import QApplication, QWidget


class RegionOverlay(QWidget):
    selected = pyqtSignal(QRect)
    cancelled = pyqtSignal()

    def __init__(self) -> None:
        super().__init__(None)
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setCursor(Qt.CursorShape.CrossCursor)
        self.setGeometry(QApplication.primaryScreen().virtualGeometry())
        self._origin = QPoint()
        self._current = QPoint()
        self._dragging = False

    def keyPressEvent(self, event):  # noqa: ANN001
        if event.key() == Qt.Key.Key_Escape:
            self.cancelled.emit()
            self.close()
        else:
            super().keyPressEvent(event)

    def mousePressEvent(self, event):  # noqa: ANN001
        if event.button() == Qt.MouseButton.LeftButton:
            self._dragging = True
            self._origin = event.globalPosition().toPoint()
            self._current = self._origin
            self.update()

    def mouseMoveEvent(self, event):  # noqa: ANN001
        if self._dragging:
            self._current = event.globalPosition().toPoint()
            self.update()

    def mouseReleaseEvent(self, event):  # noqa: ANN001
        if event.button() == Qt.MouseButton.LeftButton and self._dragging:
            self._dragging = False
            rect = QRect(self._origin, self._current).normalized()
            if rect.width() > 10 and rect.height() > 10:
                self.selected.emit(rect)
            else:
                self.cancelled.emit()
            self.close()

    def paintEvent(self, event):  # noqa: ANN001
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor(0, 0, 0, 120))
        if self._dragging:
            global_rect = QRect(self._origin, self._current).normalized()
            local_rect = global_rect.translated(-self.geometry().topLeft())
            painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_Clear)
            painter.fillRect(local_rect, Qt.GlobalColor.transparent)
            painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
            painter.setPen(QPen(QColor(0, 170, 255), 2))
            painter.drawRect(local_rect)
            painter.setPen(QPen(Qt.GlobalColor.white, 1))
            painter.drawText(local_rect.topLeft() + QPoint(5, -8), f"{global_rect.width()} x {global_rect.height()}")

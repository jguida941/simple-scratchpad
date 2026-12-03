"""Small native widgets that respect actual host font metrics."""

from __future__ import annotations

from PySide6 import QtCore, QtWidgets


class WrappingLabel(QtWidgets.QLabel):
    """Reserve the height of wrapped text at the current width and font."""

    def __init__(self, text: str) -> None:
        super().__init__(text)
        self.setTextFormat(QtCore.Qt.PlainText)
        self.setWordWrap(True)
        policy = QtWidgets.QSizePolicy(
            QtWidgets.QSizePolicy.Expanding, QtWidgets.QSizePolicy.Minimum
        )
        policy.setHeightForWidth(True)
        self.setSizePolicy(policy)

    def _fit_text(self) -> None:
        if self.width() <= 0:
            return
        height = self.heightForWidth(self.width())
        if height >= 0 and self.minimumHeight() != height:
            self.setMinimumHeight(height)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._fit_text()

    def changeEvent(self, event) -> None:
        super().changeEvent(event)
        if event.type() in (QtCore.QEvent.FontChange, QtCore.QEvent.StyleChange):
            self._fit_text()

    def setText(self, text: str) -> None:
        super().setText(text)
        self._fit_text()


class ElidedLabel(QtWidgets.QLabel):
    """Keep a bounded single-line label without losing the accessible name."""

    def __init__(self, full_text: str) -> None:
        super().__init__(full_text)
        self._full_text = full_text
        self.setTextFormat(QtCore.Qt.PlainText)
        self.setAccessibleName(full_text)
        self.setMinimumWidth(0)
        self.setSizePolicy(QtWidgets.QSizePolicy.Ignored, QtWidgets.QSizePolicy.Preferred)

    def _fit_text(self) -> None:
        if not hasattr(self, "_full_text"):
            return
        width = max(0, self.contentsRect().width())
        elided = self.fontMetrics().elidedText(
            self._full_text, QtCore.Qt.ElideRight, width
        )
        if self.text() != elided:
            super().setText(elided)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._fit_text()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._fit_text()

    def changeEvent(self, event) -> None:
        super().changeEvent(event)
        if event.type() in (QtCore.QEvent.FontChange, QtCore.QEvent.StyleChange):
            self._fit_text()

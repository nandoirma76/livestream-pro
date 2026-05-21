"""Reusable glass-style panel (rounded rect with translucent fill + blur)."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QGraphicsDropShadowEffect, QVBoxLayout, QWidget


class GlassPanel(QFrame):
    """A QFrame styled as a glass card via ``styles.qss`` selectors."""

    def __init__(self, parent: QWidget | None = None, *, object_name: str = "glassPanel",
                 padding: int = 16) -> None:
        super().__init__(parent)
        self.setObjectName(object_name)
        self.setProperty("class", "glassPanel")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(padding, padding, padding, padding)
        layout.setSpacing(10)
        self._layout = layout

        shadow = QGraphicsDropShadowEffect(self)
        shadow.setBlurRadius(24)
        shadow.setOffset(0, 4)
        shadow.setColor(Qt.GlobalColor.black)
        self.setGraphicsEffect(shadow)

    def body_layout(self) -> QVBoxLayout:
        return self._layout

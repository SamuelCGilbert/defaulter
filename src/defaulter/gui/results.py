"""A compact, palette-aware list for both stages of the picker."""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from PySide6.QtCore import QRect, QSize, Qt
from PySide6.QtGui import QColor, QFontMetrics, QIcon, QPalette
from PySide6.QtWidgets import QListWidget, QListWidgetItem, QStyle, QStyledItemDelegate

from .. import api

ROW = Qt.ItemDataRole.UserRole


@lru_cache(maxsize=512)
def icon(name: str, fallback: str = "application-x-executable") -> QIcon:
    if name and Path(name).is_absolute():
        result = QIcon(name)
    else:
        result = QIcon.fromTheme(name)
    return result if not result.isNull() else QIcon.fromTheme(fallback)


@dataclass(frozen=True)
class Row:
    value: api.FileType | api.Choice
    detail: str = ""
    badge: str = ""

    def image(self) -> QIcon:
        if isinstance(self.value, api.Choice):
            return icon(self.value.app.icon)
        return icon(self.value.icon_name, self.value.generic_icon_name)


class ResultDelegate(QStyledItemDelegate):
    """Paint just the visible rows. Qt keeps the navigation and accessibility."""

    def sizeHint(self, option, index):
        height = option.fontMetrics.height()
        return QSize(1, max(42, height + 20) if index.data(ROW) else height + 14)

    def paint(self, painter, option, index):
        painter.save()
        rect = option.rect.adjusted(4, 1, -4, -1)
        palette = option.palette
        text = palette.color(QPalette.ColorGroup.Active, QPalette.ColorRole.Text)
        quiet = QColor(text)
        quiet.setAlphaF(0.72)
        line = QColor(text)
        line.setAlphaF(0.16)
        font = option.font
        title = index.data()
        row = index.data(ROW)
        if row is None:
            font.setBold(True)
            painter.setFont(font)
            painter.setPen(quiet)
            painter.drawText(rect.adjusted(8, 0, 0, 0), Qt.AlignmentFlag.AlignVCenter, title)
            left = rect.left() + QFontMetrics(font).horizontalAdvance(title) + 18
            painter.setPen(line)
            painter.drawLine(left, rect.center().y(), rect.right() - 8, rect.center().y())
            painter.restore()
            return

        painter.setRenderHint(painter.RenderHint.Antialiasing)
        selected = option.state & QStyle.StateFlag.State_Selected
        if selected or option.state & QStyle.StateFlag.State_MouseOver:
            accent = palette.color(QPalette.ColorRole.Highlight)
            painter.setPen(accent if selected else Qt.PenStyle.NoPen)
            accent.setAlphaF(0.20 if selected else 0.10)
            painter.setBrush(accent)
            painter.drawRoundedRect(rect.adjusted(0, 0, -1, -1), 5, 5)

        area = rect.adjusted(10, 0, -12, 0)
        size = min(32, area.height() - 6)
        image = QRect(area.left(), area.top() + (area.height() - size) // 2, size, size)
        row.image().paint(painter, image)
        area.setLeft(image.right() + 12)
        if row.badge:
            small = option.font
            small.setPointSizeF(max(8, small.pointSizeF() - 1))
            fm = QFontMetrics(small)
            badge = QRect(0, 0, fm.horizontalAdvance(row.badge) + 14, fm.height() + 4)
            badge.moveCenter(area.center())
            badge.moveRight(area.right())
            painter.setPen(line)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(badge, 4, 4)
            painter.setFont(small)
            painter.setPen(quiet)
            painter.drawText(badge, Qt.AlignmentFlag.AlignCenter, row.badge)
            area.setRight(badge.left() - 10)
        painter.setFont(font)
        fm = option.fontMetrics
        if row.detail:
            detail = fm.elidedText(row.detail, Qt.TextElideMode.ElideRight, area.width() * 2 // 5)
            painter.setPen(quiet)
            painter.drawText(area, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, detail)
            area.setRight(area.right() - fm.horizontalAdvance(detail) - 14)
        painter.setPen(text)
        painter.drawText(
            area, Qt.AlignmentFlag.AlignVCenter, fm.elidedText(title, Qt.TextElideMode.ElideRight, area.width())
        )
        painter.restore()


class Results(QListWidget):
    def __init__(self):
        super().__init__()
        self.setItemDelegate(ResultDelegate(self))
        self.setMouseTracking(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollMode(self.ScrollMode.ScrollPerPixel)
        self.setEditTriggers(self.EditTrigger.NoEditTriggers)

    def heading(self, title: str):
        item = QListWidgetItem(title)
        item.setFlags(Qt.ItemFlag.NoItemFlags)
        self.addItem(item)

    def add(self, title: str, row: Row, tip: str):
        item = QListWidgetItem(title)
        item.setData(ROW, row)
        item.setData(Qt.ItemDataRole.AccessibleDescriptionRole, ", ".join(filter(None, (row.detail, row.badge, tip))))
        item.setToolTip(tip)
        self.addItem(item)

    def selected(self) -> api.Choice | api.FileType | None:
        item = self.currentItem()
        row = item.data(ROW) if item else None
        return row.value if row else None

    def move_selection(self, step: int):
        i = self.currentRow() + step
        while 0 <= i < self.count():
            if self.item(i).data(ROW):
                self.setCurrentRow(i)
                break
            i += step

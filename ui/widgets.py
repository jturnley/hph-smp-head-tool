"""Small building blocks: cards, switches, option rows, status rows, folder fields."""
import os
import webbrowser

from PySide6.QtCore import Property, QEasingCurve, QPropertyAnimation, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import (QAbstractButton, QFileDialog, QFrame, QHBoxLayout, QLabel, QLineEdit, QPushButton,
                               QSizePolicy, QVBoxLayout, QWidget)

from i18n import tr

from . import theme


def label(text="", *, muted=False, wrap=True, name=None, rich=False):
    lab = QLabel(text)
    lab.setWordWrap(wrap)
    lab.setTextFormat(Qt.RichText if rich else Qt.PlainText)
    if rich:
        lab.setOpenExternalLinks(True)
    if muted:
        lab.setProperty("muted", True)
    if name:
        lab.setObjectName(name)
    return lab


class Card(QFrame):
    """A rounded panel with a title and an optional line under it."""

    def __init__(self, title=None, subtitle=None):
        super().__init__()
        self.setObjectName("card")
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(20, 16, 20, 18)
        self.lay.setSpacing(10)
        if title:
            self.lay.addWidget(label(title, name="cardTitle"))
        if subtitle:
            self.lay.addWidget(label(subtitle, muted=True))

    def add(self, w):
        self.lay.addWidget(w)
        return w


class Switch(QAbstractButton):
    """An on/off switch (a checkable button drawn as a track and a knob)."""

    def __init__(self, checked=False):
        super().__init__()
        self.setCheckable(True)
        self.setChecked(checked)
        self.setCursor(Qt.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        self._pos = 1.0 if checked else 0.0
        self._anim = QPropertyAnimation(self, b"knob", self)
        self._anim.setDuration(140)
        self._anim.setEasingCurve(QEasingCurve.OutCubic)
        self.toggled.connect(self._animate)

    def sizeHint(self):
        return QSize(42, 24)

    def _animate(self, on):
        self._anim.stop()
        self._anim.setStartValue(self._pos)
        self._anim.setEndValue(1.0 if on else 0.0)
        self._anim.start()

    def get_knob(self):
        return self._pos

    def set_knob(self, v):
        self._pos = v
        self.update()

    knob = Property(float, get_knob, set_knob)

    def setChecked(self, on):
        super().setChecked(on)
        self._pos = 1.0 if on else 0.0
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(1, 2, 40, 20)
        on = self.isChecked()
        track = QColor(theme.C["accent"] if on else theme.C["track"])
        if not self.isEnabled():
            track.setAlphaF(0.4)
        p.setPen(Qt.NoPen)
        p.setBrush(track)
        p.drawRoundedRect(r, 10, 10)
        x = r.left() + 3 + self._pos * (r.width() - 20)
        knob = QColor("#ffffff")
        if not self.isEnabled():
            knob.setAlphaF(0.7)
        p.setBrush(knob)
        p.drawEllipse(QRectF(x, r.top() + 3, 14, 14))


class OptionRow(QWidget):
    """A switch with a title, a description and an optional note (why it's unavailable, say)."""
    toggled = Signal(bool)

    def __init__(self, title, description="", checked=False):
        super().__init__()
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 4, 0, 4)
        lay.setSpacing(14)
        self.switch = Switch(checked)
        lay.addWidget(self.switch, 0, Qt.AlignTop)
        text = QVBoxLayout()
        text.setSpacing(2)
        self.title = label(title, name="rowTitle")
        text.addWidget(self.title)
        self.desc = label(description, muted=True)
        self.desc.setVisible(bool(description))
        text.addWidget(self.desc)
        self.note = label("", name="rowNote", rich=True)
        self.note.hide()
        text.addWidget(self.note)
        lay.addLayout(text, 1)
        self.switch.toggled.connect(self.toggled)

    def mouseReleaseEvent(self, e):
        if self.switch.isEnabled() and e.button() == Qt.LeftButton:
            self.switch.toggle()

    def isChecked(self):
        return self.switch.isChecked()

    def setChecked(self, on):
        if on != self.switch.isChecked():
            self.switch.setChecked(on)
            self.toggled.emit(on)

    def set_available(self, ok, note=""):
        """Grey the row out (and switch it off) when it can't be used; `note` says why."""
        self.switch.setEnabled(ok)
        self.title.setEnabled(ok)
        if not ok and self.switch.isChecked():
            self.setChecked(False)
        self.note.setText(note)
        self.note.setVisible(bool(note))


STATUS = {"ok": ("✓", "ok"), "missing": ("✕", "bad"), "optional": ("–", "muted"), "warn": ("!", "warn")}


class StatusRow(QWidget):
    """One detected mod: a coloured mark, its name, what it's for, and a download link when it's missing."""

    def __init__(self, name, url):
        super().__init__()
        self.url = url
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 3, 0, 3)
        lay.setSpacing(12)
        self.mark = QLabel()
        self.mark.setFixedSize(24, 24)
        self.mark.setAlignment(Qt.AlignCenter)
        lay.addWidget(self.mark, 0, Qt.AlignTop)
        text = QVBoxLayout()
        text.setSpacing(1)
        text.addWidget(label(name, name="rowTitle"))
        self.detail = label("", muted=True)
        text.addWidget(self.detail)
        lay.addLayout(text, 1)
        self.get = QPushButton(tr("Get it"))
        self.get.setObjectName("link")
        self.get.setCursor(Qt.PointingHandCursor)
        self.get.clicked.connect(lambda: webbrowser.open(self.url))
        lay.addWidget(self.get, 0, Qt.AlignTop)

    def set(self, state, detail):
        glyph, colour = STATUS[state]
        c = theme.C[colour]
        self.mark.setText(glyph)
        self.mark.setStyleSheet(f"color: {c}; border: 1.5px solid {c}; border-radius: 12px; font-weight: 700;")
        self.detail.setText(detail)
        self.get.setVisible(state != "ok")


class PathField(QWidget):
    """A folder (or file) box with a Browse button."""
    changed = Signal(str)

    def __init__(self, placeholder="", file_filter=None):
        super().__init__()
        self.file_filter = file_filter
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)
        self.edit = QLineEdit()
        self.edit.setPlaceholderText(placeholder)
        lay.addWidget(self.edit, 1)
        b = QPushButton(tr("Browse…"))
        b.clicked.connect(self.browse)
        lay.addWidget(b)
        self.edit.editingFinished.connect(lambda: self.changed.emit(self.text()))

    def text(self):
        return self.edit.text().strip()

    def setText(self, t):
        self.edit.setText(t or "")

    def browse(self):
        start = self.text() or None
        if self.file_filter:
            f, _ = QFileDialog.getOpenFileName(self, "", os.path.dirname(start) if start else "", self.file_filter)
        else:
            f = QFileDialog.getExistingDirectory(self, "", start or "")
        if f:
            self.setText(os.path.normpath(f))
            self.changed.emit(self.text())


def field_row(title, widget, hint=None):
    """A labelled field: the title above, the field, an optional hint below."""
    w = QWidget()
    lay = QVBoxLayout(w)
    lay.setContentsMargins(0, 2, 0, 2)
    lay.setSpacing(5)
    lay.addWidget(label(title, name="rowTitle"))
    lay.addWidget(widget)
    if hint:
        lay.addWidget(label(hint, muted=True))
    return w


class Banner(QFrame):
    """A coloured message box across the top of a page, with optional buttons."""

    def __init__(self, kind="bad"):
        super().__init__()
        self.setObjectName("bannerBad" if kind == "bad" else "bannerInfo")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 12, 16, 12)
        self.title = label("", name="rowTitle")
        lay.addWidget(self.title)
        self.text = label("")
        lay.addWidget(self.text)
        self.buttons = QHBoxLayout()
        self.buttons.addStretch(1)
        lay.addLayout(self.buttons)

    def add_button(self, text, slot):
        b = QPushButton(text)
        b.clicked.connect(slot)
        self.buttons.addWidget(b)
        return b

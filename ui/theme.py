"""Colours and the style sheet. Light or dark follows Windows' app mode."""
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont, QPalette
from PySide6.QtWidgets import QApplication

LIGHT = {
    "bg": "#f3f4f7", "side": "#e9ebf0", "card": "#ffffff", "border": "#dfe2e8", "text": "#1d2129",
    "muted": "#5d6574", "accent": "#4f6bed", "accent_hover": "#3f5bdc", "accent_text": "#ffffff",
    "ok": "#1f8a4c", "warn": "#b26b00", "bad": "#c4314b", "field": "#ffffff", "hover": "#e2e5ec",
    "selected": "#dfe5fd", "track": "#c3c8d2", "banner_bad": "#fde7ea", "banner_info": "#e8edfd",
    "log": "#f7f8fa",
}
DARK = {
    "bg": "#1b1d22", "side": "#15171b", "card": "#24272e", "border": "#343842", "text": "#e8eaef",
    "muted": "#9aa1ae", "accent": "#7189ff", "accent_hover": "#8a9dff", "accent_text": "#0f1220",
    "ok": "#4cc382", "warn": "#f0b35a", "bad": "#ff6b81", "field": "#1d2026", "hover": "#2d313a",
    "selected": "#2f3657", "track": "#4a4f5b", "banner_bad": "#3a2328", "banner_info": "#252c48",
    "log": "#1d2026",
}

C = dict(LIGHT)      # the active colours; widgets read this


def is_dark(app):
    try:
        return app.styleHints().colorScheme() == Qt.ColorScheme.Dark
    except AttributeError:          # Qt before 6.5
        return False


def apply(app: QApplication):
    C.clear()
    C.update(DARK if is_dark(app) else LIGHT)
    app.setStyle("Fusion")
    pal = QPalette()
    for role, key in ((QPalette.Window, "bg"), (QPalette.Base, "field"), (QPalette.AlternateBase, "card"),
                      (QPalette.Text, "text"), (QPalette.WindowText, "text"), (QPalette.Button, "card"),
                      (QPalette.ButtonText, "text"), (QPalette.Highlight, "accent"),
                      (QPalette.HighlightedText, "accent_text"), (QPalette.ToolTipBase, "card"),
                      (QPalette.ToolTipText, "text"), (QPalette.PlaceholderText, "muted"), (QPalette.Link, "accent")):
        pal.setColor(role, QColor(C[key]))
    pal.setColor(QPalette.Disabled, QPalette.Text, QColor(C["muted"]))
    pal.setColor(QPalette.Disabled, QPalette.WindowText, QColor(C["muted"]))
    pal.setColor(QPalette.Disabled, QPalette.ButtonText, QColor(C["muted"]))
    app.setPalette(pal)
    f = QFont()
    f.setFamilies(["Segoe UI Variable Text", "Segoe UI", "Arial"])
    f.setPointSizeF(10)
    app.setFont(f)
    app.setStyleSheet(QSS.format(**C))


QSS = """
QWidget {{ color: {text}; }}
QMainWindow, #content {{ background: {bg}; }}
#sidebar {{ background: {side}; border-right: 1px solid {border}; }}
#appName {{ font-size: 15pt; font-weight: 600; }}
#appVersion, .muted, QLabel[muted="true"] {{ color: {muted}; }}
#pageTitle {{ font-size: 20pt; font-weight: 600; }}
#pageSubtitle {{ color: {muted}; font-size: 10.5pt; }}

QPushButton#nav {{
    text-align: left; padding: 9px 14px; border: none; border-radius: 8px; font-size: 10.5pt; background: transparent;
}}
QPushButton#nav:hover {{ background: {hover}; }}
QPushButton#nav:checked {{ background: {selected}; color: {accent}; font-weight: 600; }}

QFrame#card {{ background: {card}; border: 1px solid {border}; border-radius: 12px; }}
#cardTitle {{ font-size: 12pt; font-weight: 600; }}
#rowTitle {{ font-weight: 600; }}
#rowNote {{ color: {warn}; }}

QFrame#bannerBad {{ background: {banner_bad}; border: 1px solid {bad}; border-radius: 10px; }}
QFrame#bannerInfo {{ background: {banner_info}; border: 1px solid {accent}; border-radius: 10px; }}

QLineEdit, QComboBox, QSpinBox {{
    background: {field}; border: 1px solid {border}; border-radius: 7px; padding: 6px 9px; min-height: 20px;
    selection-background-color: {accent}; selection-color: {accent_text};
}}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus {{ border: 1px solid {accent}; }}
QLineEdit:disabled, QComboBox:disabled {{ color: {muted}; }}
QComboBox::drop-down {{ border: none; width: 22px; }}
QComboBox QAbstractItemView {{ background: {card}; border: 1px solid {border}; selection-background-color: {selected};
    selection-color: {text}; outline: none; }}

QPushButton {{
    background: {card}; border: 1px solid {border}; border-radius: 7px; padding: 7px 14px;
}}
QPushButton:hover {{ background: {hover}; }}
QPushButton:disabled {{ color: {muted}; }}
QPushButton#primary {{
    background: {accent}; color: {accent_text}; border: none; font-weight: 600; padding: 10px 26px; font-size: 11pt;
}}
QPushButton#primary:hover {{ background: {accent_hover}; }}
QPushButton#primary:disabled {{ background: {track}; color: {card}; }}
QPushButton#link {{ border: none; background: transparent; color: {accent}; padding: 2px 4px; }}
QPushButton#link:hover {{ text-decoration: underline; }}
QPushButton#segment {{ border-radius: 0; padding: 7px 16px; }}
QPushButton#segment:checked {{ background: {accent}; color: {accent_text}; border-color: {accent}; }}
QPushButton#segmentLeft {{ border-top-right-radius: 0; border-bottom-right-radius: 0; padding: 7px 16px; }}
QPushButton#segmentRight {{ border-top-left-radius: 0; border-bottom-left-radius: 0; padding: 7px 16px;
    border-left: none; }}
QPushButton#segmentLeft:checked, QPushButton#segmentRight:checked {{
    background: {accent}; color: {accent_text}; border-color: {accent}; }}

QPlainTextEdit#log {{
    background: {log}; border: 1px solid {border}; border-radius: 8px; padding: 6px;
    font-family: "Cascadia Mono", Consolas, monospace; font-size: 9pt;
}}
QProgressBar {{ background: {track}; border: none; border-radius: 3px; max-height: 6px; min-height: 6px; }}
QProgressBar::chunk {{ background: {accent}; border-radius: 3px; }}

QScrollArea {{ border: none; background: transparent; }}
QScrollArea > QWidget > QWidget {{ background: transparent; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: {track}; border-radius: 4px; min-height: 30px; }}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
QToolTip {{ background: {card}; color: {text}; border: 1px solid {border}; padding: 5px; }}
"""

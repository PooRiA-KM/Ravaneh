from string import Template

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QPalette


# Shared semantic colors keep every foreground paired with its intended surface.
LIGHT = dict(window="#f5f8f5", surface="#ffffff", text="#203d32", muted="#51695e",
             accent="#18553c", edge="#b9cfc0", subtle="#e8efe9", hover="#dfedda",
             alternate="#f7faf7", selected="#d3ead9", selected_text="#163c30",
             primary="#24774d", primary_hover="#195e3b", on_primary="#ffffff",
             focus="#217643", error="#9c382d")
DARK = dict(window="#14201b", surface="#1e2d26", text="#e6f1e9", muted="#b1c5b8",
            accent="#a2e4b6", edge="#607c69", subtle="#2a3c32", hover="#344e3e",
            alternate="#223229", selected="#365942", selected_text="#f5fff4",
            primary="#9ad9ac", primary_hover="#b2edc2", on_primary="#132d1e",
            focus="#a2e4b6", error="#ffb5aa")

SHEET = Template("""
QWidget { color:$text; font-size:14px; }
QMainWindow, QDialog, QStackedWidget, QStatusBar { background:$window; }
QFrame#bar { background:$surface; border-bottom:1px solid $edge; }
QFrame#hero { background:qlineargradient(x1:0,y1:1,x2:1,y2:0,stop:0 #205d47,stop:1 #103d34); border-radius:16px; }
QLabel#heroTitle { color:#f3ffed; font-size:31px; font-weight:bold; }
QLabel#heroHint { color:#daeedc; font-size:15px; }
QLabel#section { color:$text; font-weight:bold; font-size:19px; }
QFrame#empty, QLabel#emptyNote { background:$surface; border:1px dashed $edge; border-radius:12px; }
QLabel#brand { color:$accent; font-size:32px; font-weight:bold; }
QLabel#title { color:$text; font-size:27px; font-weight:bold; }
QLabel#hint { color:$muted; }
QLabel#error { color:$error; }
QFrame#card, QTableWidget, QListWidget { background:$surface; border:1px solid $edge; border-radius:9px; }
QAbstractItemView { alternate-background-color:$alternate; selection-background-color:$selected; selection-color:$selected_text; }
QHeaderView::section { background:$subtle; color:$text; border:none; padding:8px 2px; }
QPushButton { background:$surface; color:$text; border:1px solid $edge; padding:6px 10px; border-radius:7px; min-height:24px; }
QPushButton:hover { background:$hover; }
QPushButton#primary { background:$primary; color:$on_primary; border-color:$primary; font-weight:bold; }
QPushButton#primary:hover { background:$primary_hover; }
QPushButton#nav { color:$text; border:1px solid transparent; background:transparent; padding:8px 18px; }
QPushButton#nav:checked, QPushButton#nav:hover { color:$accent; background:$hover; }
QPushButton:disabled { color:$muted; background:$subtle; }
QLineEdit, QComboBox, QSpinBox, QTimeEdit, QTextEdit { color:$text; border:1px solid $edge; border-radius:6px; padding:4px 7px; background:$surface; }
QLineEdit:focus, QComboBox:focus, QTextEdit:focus, QSpinBox:focus, QTimeEdit:focus, QPushButton:focus { border:1px solid $focus; }
QComboBox QAbstractItemView, QMenu, QToolTip { color:$text; background:$surface; }
""")


def apply_theme(app, scheme):
    colors = DARK if scheme == Qt.ColorScheme.Dark else LIGHT
    palette = QPalette()
    for role, key in dict(Window="window", WindowText="text", Base="surface",
                          AlternateBase="alternate", Text="text", Button="surface",
                          ButtonText="text", ToolTipBase="surface", ToolTipText="text",
                          PlaceholderText="muted", Highlight="selected", HighlightedText="selected_text",
                          Link="accent", BrightText="error").items():
        palette.setColor(getattr(QPalette.ColorRole, role), QColor(colors[key]))
    app.setPalette(palette)
    app.setStyleSheet(SHEET.substitute(colors))


def follow_system_theme(app):
    hints = app.styleHints()
    hints.colorSchemeChanged.connect(lambda scheme: apply_theme(app, scheme))
    apply_theme(app, hints.colorScheme())

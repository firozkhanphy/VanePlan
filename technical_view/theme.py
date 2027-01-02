"""Light workstation roles for Qt and the drawing surface."""

import json
from pathlib import Path

from PySide6.QtGui import QFont

_root = Path(__file__).resolve().parent
_tokens = _root / "design/theme-tokens.json"
if not _tokens.is_file():  # In a source checkout, use the same file as the wheel build.
    _tokens = _root.parent / "docs/design/theme-tokens.json"
TOKENS = json.loads(_tokens.read_text("utf8"))
UI = TOKENS["ui"]
VIEW = TOKENS["viewport"]
DENSITY = TOKENS["density"]


def font(size=13, bold=False):
    f = QFont()
    f.setFamilies([DENSITY["baseFontFamily"], "Inter", "Liberation Sans", "Arial"])
    f.setPixelSize(size)
    f.setWeight(QFont.Weight.DemiBold if bold else QFont.Weight.Normal)
    return f


def stylesheet():
    """Scope to the optical workspace. Leave legacy tool palettes alone."""
    return """
    QWidget { color: %(text)s; background: %(panel)s; }
    QLabel[section="true"], QLabel[title="true"] { font-weight: 600; }
    QLabel[section="true"] { padding: 4px; background: %(toolbar)s; font-size: 11px;
        border-bottom: 1px solid %(separator)s; }
    QPushButton[menuButton="true"] { padding-right: 22px; }
    QPushButton[action="true"]:enabled { background: %(primaryAction)s; color: white; }
    QScrollArea {border: none;}
    QMenuBar, QToolBar, QStatusBar, QTabBar, QHeaderView, QSplitter {
        background: %(toolbar)s; }
    QMenuBar::item { padding: 4px 11px; }
    QMenuBar::item:selected, QMenu::item:selected, QToolButton:hover, QPushButton:hover {
        background: %(selectionBackground)s; color: %(selectionText)s; }
    QMenu { border: 1px solid %(border)s; padding: 3px; }
    QMenu::item { padding: 5px 25px; }
    QToolBar { padding: 3px 6px; border: 0; border-top: 1px solid %(border)s;
        border-bottom: 1px solid %(border)s; spacing: 3px; }
    QToolBar::separator { width: 1px; background: %(border)s; margin: 3px 7px; }
    QPushButton, QToolButton { border-radius: 2px; padding: 4px 9px;
        border: 1px solid %(border)s; background: %(toolbar)s; min-height: 17px; }
    QToolButton { border-color: transparent; padding: 4px 7px; }
    QPushButton#run:enabled { color: %(primaryActionText)s; background: %(primaryAction)s;
        border-color: %(focusOutline)s; font-weight: 600; padding: 4px 19px; }
    QPushButton#run:hover:enabled { background: %(selectionText)s; }
    QPushButton:disabled, QToolButton:disabled, QLabel:disabled { color: %(disabledText)s; }
    QLineEdit, QComboBox {
        background: %(input)s; min-height: 22px; border: 1px solid %(border)s;
        border-radius: 2px; padding: 1px 4px; selection-background-color: %(primaryAction)s; }
    QDoubleSpinBox { min-height: 24px; background: %(input)s; }
    QDoubleSpinBox:focus, QLineEdit:focus { border: 1px solid %(focusOutline)s; }
    QToolButton:checked, QToolButton:hover, QPushButton:hover, QWidget:focus {
        border-color: %(focusOutline)s; }
    QToolButton:checked { background: %(selectionBackground)s; }
    QTreeWidget, QTableWidget, QPlainTextEdit { background: %(input)s; border: none;
        gridline-color: %(separator)s; alternate-background-color: %(panel)s;
        selection-background-color: %(selectionBackground)s;
        selection-color: %(selectionText)s; }
    QTreeWidget::item { height: 26px; }
    QTreeWidget::item:selected, QTableWidget::item:selected {
        background: %(selectionBackground)s; color: %(selectionText)s; }
    QHeaderView::section { border: none; border-right: 1px solid %(separator)s;
        border-bottom: 1px solid %(border)s; background: %(toolbar)s;
        padding: 5px 4px; font-weight: 600; }
    QTabWidget::pane { border: none; border-top: 1px solid %(border)s; }
    QTabBar::tab { background: %(toolbar)s; border-right: 1px solid %(separator)s;
        border-bottom: 2px solid transparent; padding: 6px 13px; }
    QTabBar::tab:selected { background: %(input)s; border-bottom-color: %(primaryAction)s;
        font-weight: 600; }
    QLabel[bar="true"] { background: %(toolbar)s; font-weight: 600; padding: 6px 9px;
        border-top: 1px solid %(separator)s; border-bottom: 1px solid %(border)s; }
    QSplitter::handle { background: %(separator)s; }
    QStatusBar { border-top: 1px solid %(border)s; padding: 1px 6px; }
    QStatusBar QLabel, QToolBar QLabel { background: transparent; }
    QStatusBar::item { border: none; }
    QToolTip { color: %(text)s; background: %(input)s; border: 1px solid %(border)s; }
    """ % UI

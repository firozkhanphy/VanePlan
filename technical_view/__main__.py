"""Launch from a VanePlan source checkout with the desktop extra."""

import sys

from PySide6.QtWidgets import QApplication

from .theme import font
from .workbench import Workbench


def main():
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setFont(font())
    win = Workbench()
    win.showMaximized()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())

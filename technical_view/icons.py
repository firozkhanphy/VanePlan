"""Compact line icons drawn with Qt at display resolution."""

from PySide6.QtCore import QByteArray
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

from .theme import UI

PATHS = {
    "new": "M5 2H14L20 8V22H5ZM14 2V8H20",
    "open": "M2 19V5H9L12 8H21V11M2 19L6 11H23L19 19Z",
    "save": "M3 3H17L21 7V21H3ZM7 3V10H16V3M7 21V14H17V21",
    "undo": "M9 4L3 10L9 16M3 10H15C23 10 23 21 15 21H11",
    "redo": "M15 4L21 10L15 16M21 10H9C1 10 1 21 9 21H13",
    "iso": "M12 2L22 7V17L12 22L2 17V7ZM2 7L12 12L22 7M12 12V22",
    "fit": "M3 9V3H9M15 3H21V9M21 15V21H15M9 21H3V15",
    "plus": "M12 2A8 8 0 1 0 12 18A8 8 0 1 0 12 2M18 16L23 21M8 10H16M12 6V14",
    "minus": "M12 2A8 8 0 1 0 12 18A8 8 0 1 0 12 2M18 16L23 21M8 10H16",
    "grid": "M2 5H22M2 12H22M2 19H22M5 2V22M12 2V22M19 2V22",
    "axes": "M5 3V19H22M5 19L18 6M2 6L5 3L8 6M19 16L22 19L19 22",
    "measure": "M2 16L16 2L22 8L8 22ZM6 12L9 15M10 8L13 11M14 4L17 7",
    "paths": "M2 20L11 7L22 4M11 7L22 14M11 7L18 20M17 2L22 4L19 8",
    "stop": "M6 6L18 18M6 18L18 6",
    "play": "M6 4L19 12L6 20Z",
    "laser": "M4 10L17 5C22 4 24 13 20 14L7 19C3 20 0 12 4 10ZM4 10Q11 10 7 19",
    "mirror": "M3 17C0 10 18 -1 21 6C24 13 6 25 3 17ZM4 18L6 20Q18 20 22 8",
    "baffle": "M12 2A10 10 0 1 0 12 22A10 10 0 1 0 12 2M12 8A4 4 0 1 0 12 16A4 4 0 1 0 12 8",
    "detector": "M4 3L20 6V19L4 16ZM11 18V21M7 22H16M8 8L16 10V14L8 12Z",
}


def icon(name):
    color = UI["primaryActionText" if name == "play" else "text"]
    data = f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24"><path d="{PATHS[name]}" stroke="{color}" stroke-width="1.7" fill="none" stroke-linejoin="round" stroke-linecap="round"/></svg>'
    image = QPixmap(48, 48)
    image.fill("transparent")
    p = QPainter(image)
    QSvgRenderer(QByteArray(data.encode())).render(p)
    p.end()
    image.setDevicePixelRatio(2)
    return QIcon(image)

"""Native widgets for Nexus. Dynamic strings are always rendered as plain text."""

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPalette, QPen, QPixmap, QPolygonF
from PySide6.QtWidgets import (QFrame, QHBoxLayout, QLabel, QPushButton,
                               QScrollArea, QSizePolicy, QVBoxLayout)


def label(text, role="body", wrap=False):
    widget = QLabel()
    widget.setTextFormat(Qt.PlainText)
    widget.setText(str(text))
    widget.setProperty("role", role)
    widget.setWordWrap(wrap)
    widget.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Minimum)
    return widget


def button(text, callback, role="normal"):
    widget = QPushButton(text)
    widget.setProperty("role", role)
    widget.setCursor(Qt.PointingHandCursor)
    widget.clicked.connect(lambda: callback())
    return widget


def row(*widgets):
    layout = QHBoxLayout()
    layout.setSpacing(10)
    for widget in widgets:
        if widget is None:
            layout.addStretch()
        else:
            layout.addWidget(widget)
    return layout


def clear(layout):
    while layout.count():
        item = layout.takeAt(0)
        if item.widget() is not None:
            item.widget().deleteLater()
        elif item.layout() is not None:
            clear(item.layout())


class Card(QFrame):
    def __init__(self, title=""):
        super().__init__()
        self.setObjectName("card")
        self.box = QVBoxLayout(self)
        self.box.setContentsMargins(19, 17, 19, 17)
        self.box.setSpacing(12)
        if title:
            self.box.addWidget(label(title, "heading"))


def scroll(content):
    area = QScrollArea()
    area.setWidgetResizable(True)
    area.setFrameShape(QFrame.NoFrame)
    area.setWidget(content)
    return area


def icon(name, color="#a9b5bf", size=20):
    """Resolution-independent strokes on a 24-unit grid."""
    canvas = QPixmap(size * 3, size * 3)
    canvas.setDevicePixelRatio(3)
    canvas.fill(Qt.transparent)
    painter = QPainter(canvas)
    painter.setRenderHint(QPainter.Antialiasing)
    painter.scale(size / 24, size / 24)
    ink = QColor(color)
    painter.setPen(QPen(ink, 1.65, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))

    def stroke(*points):
        painter.drawPolyline(QPolygonF([QPointF(*point) for point in points]))

    def box(x, y, width, height, radius=1.5):
        painter.drawRoundedRect(QRectF(x, y, width, height), radius, radius)

    def circle(x, y, radius):
        painter.drawEllipse(QPointF(x, y), radius, radius)

    if name == "Nexus":
        painter.setPen(Qt.NoPen)
        for fill, points in (
            ("#67ded6", [(2, 6), (6.5, 3.5), (17.5, 15), (17.5, 20.5), (13.5, 18.5)]),
            ("#a2eee5", [(2, 6), (6.5, 10.6), (6.5, 20.5), (2, 18)]),
            ("#42b3c2", [(17.5, 3.5), (22, 6), (22, 18), (17.5, 20.5)]),
        ):
            painter.setBrush(QColor(fill))
            painter.drawPolygon(QPolygonF([QPointF(*point) for point in points]))
    elif name == "Overview":
        for x in (3, 14):
            for y in (3, 14):
                box(x, y, 7, 7)
    elif name == "Conversation":
        box(3, 3, 18, 15, 4)
        stroke((6, 18), (5, 22), (11, 18))
        stroke((8, 9), (16, 9))
        stroke((8, 13), (13, 13))
    elif name == "Investigations":
        circle(10, 10, 7)
        stroke((15, 15), (21, 21))
    elif name == "Approvals":
        stroke((12, 2), (20, 5), (20, 12), (18, 17), (12, 22), (6, 17), (4, 12), (4, 5), (12, 2))
        stroke((8, 11), (11, 14), (16, 9))
    elif name == "Evaluations":
        stroke((8, 3), (16, 3))
        stroke((10, 3), (10, 9), (3, 20), (4, 21), (20, 21), (21, 20), (14, 9), (14, 3))
        stroke((7, 14), (17, 14))
    elif name == "Models":
        stroke((12, 2), (21, 7), (21, 17), (12, 22), (3, 17), (3, 7), (12, 2))
        stroke((3, 7), (12, 12), (21, 7))
        stroke((12, 12), (12, 22))
    elif name == "Diagnostics":
        stroke((2, 12), (6, 12), (10, 4), (14, 20), (18, 12), (22, 12))
    elif name == "Settings":
        for y, x in ((5, 8), (12, 16), (19, 10)):
            stroke((3, y), (x - 2, y))
            circle(x, y, 2)
            stroke((x + 2, y), (21, y))
    elif name == "Start":
        stroke((6, 4), (19, 12), (6, 20), (6, 4))
    elif name == "Stop":
        box(5, 5, 14, 14)
    elif name == "Refresh":
        painter.drawArc(QRectF(4, 4, 16, 16), 40 * 16, 288 * 16)
        stroke((18, 2), (18.5, 7.5), (13, 7.5))
    elif name == "CPU":
        box(5, 5, 14, 14, 3)
        box(9, 9, 6, 6)
        for k in (8, 12, 16):
            stroke((k, 2), (k, 5))
            stroke((k, 19), (k, 22))
            stroke((2, k), (5, k))
            stroke((19, k), (22, k))
    elif name == "Arrow":
        stroke((8, 5), (15, 12), (8, 19))
    painter.end()
    return QIcon(canvas)


def style(app, large=False):
    app.setStyle("Fusion")
    palette = app.palette()
    for role, color in ((QPalette.Window, "#171a1f"), (QPalette.WindowText, "#e3e9ee"),
                        (QPalette.Base, "#191e24"), (QPalette.Text, "#e3e9ee"),
                        (QPalette.Button, "#2a3039"), (QPalette.ButtonText, "#d2dee7"),
                        (QPalette.Highlight, "#305d60"), (QPalette.PlaceholderText, "#8896a4")):
        palette.setColor(role, QColor(color))
    app.setPalette(palette)
    app.setStyleSheet("""
    QWidget { color: #e3e9ee; font-size: FONTpx; }
    QMainWindow, QDialog, QWidget#surface, QScrollArea, QStackedWidget { background: #171a1f; }
    QFrame#sidebar { background: #1d2127; border-right: 1px solid #30363e; }
    QFrame#card { background: #21262d; border: 1px solid #323941; border-radius: 12px; }
    QFrame#line { background: #343b44; max-height: 1px; }
    QLabel { background: transparent; border: none; }
    QLabel[role="brand"] { font-size: 20px; font-weight: 650; }
    QLabel[role="title"] { font-size: 26px; font-weight: 650; }
    QLabel[role="heading"] { font-size: 16px; font-weight: 600; }
    QLabel[role="metric"] { font-size: 20px; font-weight: 600; }
    QLabel[role="small"] { font-size: 12px; color: #9eacb9; }
    QLabel[role="category"] { font-size: 11px; color: #8996a3; font-weight: 600; letter-spacing: 1.3px; }
    QLabel[role="muted"] { color: #a4b1be; }
    QLabel[role="accent"] { color: #75ded5; font-weight: 600; }
    QLabel[role="warning"] { color: #f0bc7b; }
    QPushButton, QComboBox, QSpinBox, QLineEdit, QPlainTextEdit, QTextEdit, QTextBrowser,
    QListWidget, QTreeWidget, QTableWidget {
        background: #191e24; border: 1px solid #39424d; border-radius: 9px;
        padding: 8px 11px; selection-background-color: #305d60; selection-color: white;
    }
    QLineEdit, QPlainTextEdit, QTextEdit, QTextBrowser { padding: 10px 12px; }
    QPushButton { background: #2a3039; font-weight: 500; padding: 9px 15px; }
    QPushButton:hover, QComboBox:hover { background: #343e48; border-color: #506273; }
    QPushButton:pressed { background: #1d3337; }
    QPushButton[role="primary"] { background: #72d9ce; color: #12242a; border-color: #72d9ce; font-weight: 650; }
    QPushButton[role="primary"]:hover { background: #95e9df; }
    QPushButton[role="danger"] { color: #ffa9a5; background: #402c34; border-color: #66434b; }
    QPushButton[role="danger"]:hover { background: #5a3741; }
    QPushButton[role="normal"]:disabled, QPushButton:disabled, QPushButton[role="primary"]:disabled,
    QPushButton[role="danger"]:disabled { background: #242931; color: #828e9b; border-color: #333941; }
    QPushButton[role="nav"] { background: transparent; color: #b2bec9; text-align: left;
        border: 0; border-radius: 9px; padding: 11px 12px; }
    QPushButton[role="nav"]:hover { background: #2b313a; color: #ebefef; }
    QPushButton[role="nav"]:checked { background: #243f42; color: #82e1d6; font-weight: 600; }
    QPushButton[role="link"] { background: transparent; color: #7ed9d2; border: none; padding: 5px; }
    QPushButton[role="link"]:hover { background: #283c40; }
    QPushButton:focus, QComboBox:focus, QSpinBox:focus, QLineEdit:focus, QPlainTextEdit:focus,
    QTextEdit:focus, QListWidget:focus, QTableWidget:focus { border-color: #68cec5; }
    QComboBox QAbstractItemView { background: #292f37; color: #e5eaed; selection-background-color: #30585c; }
    QComboBox { padding-right: 26px; }
    QCheckBox { spacing: 9px; padding: 4px 0; }
    QCheckBox::indicator { width: 16px; height: 16px; border: 1px solid #62717c; border-radius: 5px; background: #171e24; }
    QCheckBox::indicator:checked { background: #6ed9cc; border: 3px solid #367a76; width: 12px; height: 12px; }
    QAbstractItemView { background: #1c2027; alternate-background-color: #21262e; border: none;
        selection-background-color: #28484d; selection-color: #a5ede0; outline: 0; }
    QListWidget::item, QTreeWidget::item { padding: 7px; border-radius: 5px; }
    QHeaderView::section { background: #292f37; padding: 6px; color: #b6c3cf; border: none; }
    QProgressBar { background: #333c46; border: none; border-radius: 4px; height: 8px; }
    QProgressBar::chunk { background: #63c5bf; border-radius: 4px; }
    QScrollBar:vertical { background: transparent; width: 9px; }
    QScrollBar::handle:vertical { background: #454e5b; border-radius: 4px; min-height: 35px; }
    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
    QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background: transparent; }
    QToolTip { background: #303944; color: #e9eeee; border: 1px solid #465564; padding: 5px; }
    QSplitter::handle { background: #303843; }
    """.replace("FONT", "16" if large else "14"))

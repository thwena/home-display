"""Scalable weather symbols for the native display."""
from PySide6.QtCore import QLineF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen


def draw_icon(painter, rect, condition, foreground):
    size = min(rect.width(), rect.height())
    painter.save()
    try:
        painter.translate(rect.center().x() - size / 2, rect.center().y() - size / 2)
        painter.scale(size / 48, size / 48)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        def pen(color, width=2.5):
            painter.setPen(QPen(QColor(color), width, Qt.PenStyle.SolidLine,
                                Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))

        def line(x1, y1, x2, y2):
            painter.drawLine(QLineF(x1, y1, x2, y2))

        if condition in {"sunny", "partlycloudy"}:
            pen("#ffcb74")
            x, y = (17, 16) if condition == "partlycloudy" else (24, 24)
            painter.drawEllipse(QRectF(x - 8, y - 8, 16, 16))
            for dx, dy in ((1,0),(-1,0),(0,1),(0,-1),(0.7,0.7),(-0.7,0.7),(0.7,-0.7),(-0.7,-0.7)):
                line(x + dx * 12, y + dy * 12, x + dx * 16, y + dy * 16)
            if condition == "sunny":
                return
        if condition == "clear-night":
            pen("#c7c9ff")
            moon = QPainterPath()
            moon.moveTo(29, 6)
            moon.cubicTo(8, 4, 4, 28, 17, 38)
            moon.cubicTo(25, 44, 38, 41, 42, 32)
            moon.cubicTo(24, 37, 15, 19, 29, 6)
            painter.drawPath(moon)
            return
        if condition in {"windy", "windy-variant", "fog"}:
            pen(foreground)
            for y, end in ((15, 32), (24, 43), (33, 35)):
                line(5, y, end, y)
            return
        if condition == "exceptional":
            pen("#ffcb74")
            warning = QPainterPath()
            warning.moveTo(24, 5)
            warning.lineTo(44, 41)
            warning.lineTo(4, 41)
            warning.closeSubpath()
            painter.drawPath(warning)
            line(24, 17, 24, 28)
            line(24, 33, 24, 34)
            return
        cloud_states = {"partlycloudy", "cloudy", "rainy", "pouring", "lightning",
                        "lightning-rainy", "snowy", "snowy-rainy", "hail"}
        if condition not in cloud_states:
            pen(foreground)
            painter.drawEllipse(QRectF(8, 8, 32, 32))
            path = QPainterPath()
            path.moveTo(18, 18)
            path.cubicTo(18, 10, 34, 13, 28, 21)
            path.cubicTo(25, 24, 24, 24, 24, 28)
            painter.drawPath(path)
            line(24, 33, 24, 34)
            return
        pen(foreground)
        painter.setBrush(QColor("#344158"))
        cloud = QPainterPath()
        cloud.moveTo(12, 32)
        cloud.cubicTo(2, 32, 3, 18, 13, 18)
        cloud.cubicTo(16, 6, 34, 7, 35, 20)
        cloud.cubicTo(46, 19, 48, 32, 38, 32)
        cloud.closeSubpath()
        if condition == "partlycloudy":
            cloud.translate(4, 7)
        painter.drawPath(cloud)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        if condition in {"rainy", "pouring", "lightning-rainy", "snowy-rainy"}:
            pen("#7dc8ff")
            for x in ((11, 33) if condition in {"lightning-rainy", "snowy-rainy"} else (12, 24, 36)):
                line(x, 36, x - 3, 44)
        if condition in {"lightning", "lightning-rainy"}:
            pen("#ffcb74")
            line(26, 32, 21, 39)
            line(21, 39, 27, 39)
            line(27, 39, 22, 46)
        if condition in {"snowy", "snowy-rainy", "hail"}:
            pen("#d5efff", 1.5)
            for x in ((24,) if condition == "snowy-rainy" else (13, 24, 35)):
                if condition == "hail":
                    painter.drawEllipse(QRectF(x - 2, 38, 4, 4))
                else:
                    line(x - 3, 41, x + 3, 41)
                    line(x, 37, x, 45)
                    line(x - 2, 38, x + 2, 44)
                    line(x + 2, 38, x - 2, 44)
    finally:
        painter.restore()

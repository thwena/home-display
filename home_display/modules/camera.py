"""Render camera tiles and synthetic frames using the shared canvas."""
from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QImage

from ..video import Pixels

PANEL = "#1b2331"
ACCENT = "#a5e7dc"


def render(canvas, rect, tile):
    key = canvas.video.key(tile)
    feed = canvas.video.feeds.get(key)
    painter = canvas.painter
    painter.fillRect(rect, QColor(PANEL))
    if feed and feed.frame is not None:
        frame = feed.frame
        if isinstance(frame, Pixels):
            image = QImage(frame.data, frame.width, frame.height, frame.stride, QImage.Format.Format_RGB888)
            scale = max if tile.fit == "cover" else min
            ratio = scale(rect.width() / frame.width, rect.height() / frame.height)
            target = QRectF(0, 0, frame.width * ratio, frame.height * ratio)
            target.moveCenter(rect.center())
            painter.drawImage(target, image)
        else:
            pattern(canvas, rect, frame, tile.source)
    elif key is None:
        canvas.text(rect, "Selected stream is not configured", 23)
    elif not feed or feed.offline is None:
        canvas.text(rect, "Camera preview" if canvas.draft_preview else "Connecting…", 23)
    if feed and feed.offline is not None:
        painter.fillRect(rect, QColor(8, 12, 18, 190))
        last = feed.wall.astimezone().strftime("%H:%M:%S") if feed.wall else "No frame received"
        age = int(max(0, canvas.now - feed.offline))
        canvas.text(rect, f"OFFLINE\nLast frame  {last}  ·  Outage  {age}s", 23)
    if tile.settings.get("show_label", True):
        name = tile.label or tile.source
        label = QRectF(rect.x(), rect.bottom() - 36, rect.width(), 36)
        painter.fillRect(label, QColor(8, 12, 18, 215))
        canvas.text(label.adjusted(12, 0, 0, 0), name, 17,
                  alignment=Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)

def pattern(canvas, rect, timestamp, source):
    palette = ("#275d70", "#416681", "#516394", "#387d7d", "#487561", "#906550")
    seed = sum(map(ord, source))
    for index in range(6):
        stripe = QRectF(rect.x() + rect.width() * index / 6, rect.y(),
                        rect.width() / 6 + 1, rect.height())
        canvas.painter.fillRect(stripe, QColor(palette[(index + seed) % 6]))
    x = rect.x() + (timestamp * 120 + seed * 20) % rect.width()
    canvas.painter.setBrush(QColor(ACCENT))
    canvas.painter.setPen(Qt.PenStyle.NoPen)
    radius = min(rect.width(), rect.height()) * .055
    canvas.painter.drawEllipse(QRectF(x - radius, rect.center().y() - radius, 2 * radius, 2 * radius))

"""One native Qt surface composites every visible widget."""
from datetime import date
from math import cos, sin, tau
from time import monotonic

from PySide6.QtCore import QCoreApplication, QPointF, QLineF, QRectF, Qt, QTimer, QUrl
from PySide6.QtGui import QColor, QCursor, QFont, QFontMetricsF, QImage, QKeySequence, QPainter, QPainterPath, QPen, QShortcut, QTransform
from PySide6.QtWidgets import (
    QApplication, QHBoxLayout, QInputDialog, QLineEdit, QPushButton, QVBoxLayout, QWidget,
)

from .modules import MODULES
from .outputs import Output, OutputController, needs_rotation
from .backgrounds import image_bytes
from .metrics import Metrics
from .modules.clock import DIGITAL_COLORS, digital_parts, hand_dimensions, hand_styles
from .capabilities import DISPLAY_ACTIONS, apply_content, apply_display_action, apply_tv_action
from .modules.tv_cec import CecError, TV_ACTIONS
from .modules.weather_icons import draw_icon
from .widgets import ENTITY_ICONS

BACKGROUND = "#10141c"
PANEL = "#1b2331"
TEXT = "#f2f5f8"
ACCENT = "#a5e7dc"
CENTER = Qt.AlignmentFlag.AlignCenter


class Canvas(QWidget):
    def __init__(self, display, registry, video, gap, *, animate=True):
        super().__init__()
        self.display = display
        self.registry = registry
        self.video = video
        self.gap = gap
        self.orientation = "auto"
        self.photo_directory = None
        self.draft_preview = not animate
        self.photos = {}
        self.slideshow_started = {}
        self.metrics = Metrics()
        self.painter = None
        self.now = monotonic()
        self.web_views = {}
        self.previous_camera_keys = set()
        if animate:
            display.on_lock(self.clear_web_views)
            display.on_lock(video.clear)
            display.on_lock(self.repaint)
            self.timer = QTimer(self)
            self.timer.timeout.connect(self.tick)
            self.timer.start(50)

    def tick(self):
        self.now = monotonic()
        self.display.tick_content()
        visible = self.display.visible(self.registry)
        wanted = {self.video.key(tile) for tile in visible
                  if self.registry.modules[tile.kind].uses_video}
        self.update_web_views(visible)
        if not self.display.locked and not self.display.sleeping:
            if any(tile.kind == "web_page" and tile.settings.get("keep_cameras_loaded") for tile in visible):
                wanted |= self.previous_camera_keys
            self.previous_camera_keys = wanted
            self.video.tick(wanted, self.now)
        self.update()

    def clear_web_views(self):
        self.previous_camera_keys.clear()
        for _, view in self.web_views.values():
            view.hide()
            view.stop()
            view.deleteLater()
        self.web_views.clear()

    def update_web_views(self, visible):
        pages = {tile.id: tile for tile in visible if tile.kind == "web_page"}
        camera_emphasis = any(tile.kind == "camera" and
                              (tile.global_overlay or tile.settings.get("emphasis_group"))
                              for tile in visible)
        retained = {
            tile.id: tile.settings["url"]
            for page, tiles in self.display.pages.items() if page != self.display.lock_page
            for tile in tiles if tile.kind == "web_page" and tile.settings.get("keep_loaded", True)
            and self.registry.allows(tile.kind, self.display.locked)
        }
        retained.update((tile.id, tile.settings["url"]) for tile in pages.values())
        for widget_id, (address, view) in tuple(self.web_views.items()):
            if retained.get(widget_id) != address:
                view.hide()
                view.stop()
                view.deleteLater()
                del self.web_views[widget_id]
            elif widget_id not in pages or camera_emphasis:
                view.hide()
        if camera_emphasis:
            return
        if not pages or "web_page" in self.display.module_failures:
            return
        try:
            from PySide6.QtWebEngineWidgets import QWebEngineView
        except ImportError:
            self.display.module_failures["web_page"] = "Qt WebEngine is not installed"
            return
        width, height = self.layout_size()
        for tile in pages.values():
            address = tile.settings["url"]
            if tile.id not in self.web_views:
                view = QWebEngineView(self)
                view.setFocusPolicy(Qt.FocusPolicy.NoFocus)
                view.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
                view.setUrl(QUrl(address))
                self.web_views[tile.id] = address, view
            _, view = self.web_views[tile.id]
            x, y, w, h = tile.rect
            rect = QRectF(x * width, y * height, w * width, h * height)
            if needs_rotation(self.orientation, self.width(), self.height()):
                rect = QTransform().translate(self.width(), 0).rotate(90).mapRect(rect)
            view.setGeometry(rect.toAlignedRect())
            view.show()
            view.raise_()

    def layout_size(self):
        width, height = self.width(), self.height()
        return (height, width) if needs_rotation(self.orientation, width, height) else (width, height)

    def paintEvent(self, _event):
        painter = QPainter(self)
        try:
            if needs_rotation(self.orientation, self.width(), self.height()):
                painter.translate(self.width(), 0)
                painter.rotate(90)
            self.paint_scene(painter, *self.layout_size())
        finally:
            painter.end()

    def paint_background(self, painter, rect):
        if self.display.sleeping:
            painter.fillRect(rect, QColor("#000000"))
            return
        settings = self.display.backgrounds.get(self.display.page(), {})
        painter.fillRect(rect, QColor(settings.get("color", BACKGROUND)))
        self.paint_photo(painter, rect, settings.get("image"), settings.get("fit", "fill"),
                         dim=settings.get("dim", 0))

    def paint_photo(self, painter, rect, image, fit, *, dim=0):
        if not image or self.photo_directory is None:
            return
        photo = self.photos.get(image)
        if photo is None:
            photo = QImage(str(self.photo_directory / (image + ".jpg")))
            if photo.isNull():
                return
            if len(self.photos) >= 6:
                self.photos.pop(next(iter(self.photos)))
            self.photos[image] = photo
        scale = max if fit in ("fill", "cover") else min
        ratio = scale(rect.width() / photo.width(), rect.height() / photo.height())
        target = QRectF(0, 0, photo.width() * ratio, photo.height() * ratio)
        target.moveCenter(rect.center())
        painter.drawImage(target, photo)
        if dim:
            painter.fillRect(rect, QColor(0, 0, 0, round(255 * dim / 100)))

    def slideshow(self, rect, tile):
        self.painter.fillRect(rect, QColor("#000000"))
        images = tile.settings.get("images", ())
        if images:
            started = self.slideshow_started.setdefault(tile.id, self.now)
            index = int((self.now - started) / tile.settings.get("interval", 10)) % len(images)
            self.paint_photo(self.painter, rect, images[index], tile.fit)

    def snapshot(self, size):
        width, height = (max(1, value) for value in size)
        ratio = min(1, 1280 / max(width, height))
        image = QImage(max(1, round(width * ratio)), max(1, round(height * ratio)),
                       QImage.Format.Format_RGB32)
        painter = QPainter(image)
        try:
            painter.scale(image.width() / width, image.height() / height)
            self.paint_scene(painter, width, height)
        finally:
            painter.end()
        return image_bytes(image)

    def paint_scene(self, painter, layout_width, layout_height):
        self.painter = painter
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        try:
            self.paint_background(painter, QRectF(0, 0, layout_width, layout_height))
            diagnostics = self.display.status()["diagnostics"] and self.registry.allows("diagnostics", False)
            visible = self.display.visible(self.registry)
            if self.slideshow_started:
                visible_slideshows = {tile.id for tile in visible if tile.kind == "slideshow"}
                for widget_id in self.slideshow_started.keys() - visible_slideshows:
                    del self.slideshow_started[widget_id]
            for tile in visible:
                if diagnostics and tile.global_overlay:
                    self.diagnostics(QRectF(16, 16, min(770, layout_width - 32), 115))
                    diagnostics = False
                x, y, width, height = tile.rect
                gap_x = min(self.gap, width * layout_width / 4)
                gap_y = min(self.gap, height * layout_height / 4)
                rect = QRectF(x * layout_width + gap_x, y * layout_height + gap_y,
                              width * layout_width - 2 * gap_x, height * layout_height - 2 * gap_y)
                painter.save()
                try:
                    painter.setClipRect(rect)
                    self.registry.modules[tile.kind].render(self, rect, tile)
                except Exception:
                    self.display.module_failures[tile.kind] = "Widget rendering failed"
                    painter.fillRect(rect, QColor(PANEL))
                    self.text(rect, "Widget unavailable", 20)
                finally:
                    painter.restore()
            if diagnostics:
                self.diagnostics(QRectF(16, 16, min(770, layout_width - 32), 115))
        finally:
            self.painter = None

    def text(self, rect, value, size, color=TEXT, alignment=CENTER, family=None, minimum_size=10):
        self.painter.setPen(QColor(color))
        font = QFont(family) if family else QFont()
        font.setPixelSize(max(minimum_size, round(size)))
        self.painter.setFont(font)
        self.painter.drawText(rect, alignment, value)

    def color(self, value, settings):
        color = QColor(value)
        brightness = settings.get("brightness", 1)
        return QColor.fromRgbF(color.redF() * brightness, color.greenF() * brightness,
                               color.blueF() * brightness)

    def styled_text(self, rect, value, settings, *, size=None, fit_font=False, wrap=False):
        if "background" in settings:
            self.painter.fillRect(rect, self.color(settings["background"], settings))
        alignment = {"left": Qt.AlignmentFlag.AlignLeft, "right": Qt.AlignmentFlag.AlignRight,
                     "center": Qt.AlignmentFlag.AlignHCenter}[settings.get("alignment", "center")]
        alignment |= Qt.AlignmentFlag.AlignVCenter
        if wrap:
            flags = alignment.value | Qt.TextFlag.TextWordWrap.value
            font = QFont(settings["font"]) if settings.get("font") else QFont()
            size = size if size is not None else settings.get("size", rect.height() * .7)
            lower, upper = 1, max(1, round(size))
            while lower < upper:
                candidate = (lower + upper + 1) // 2
                font.setPixelSize(candidate)
                bounds = QFontMetricsF(font).boundingRect(rect, flags, value)
                if bounds.width() <= rect.width() and bounds.height() <= rect.height():
                    lower = candidate
                else:
                    upper = candidate - 1
            self.text(rect, value, lower, self.color(settings.get("foreground", TEXT), settings),
                      flags, settings.get("font"), minimum_size=1)
            return
        limit = min(rect.height() * .7, rect.width() * 1.5 / max(2, len(value)))
        size = size if size is not None else settings.get("size", limit)
        percent = settings.get("size_percent") if fit_font else None
        if fit_font:
            width_limit = rect.width()
            if percent is not None:
                width_limit *= .98 * percent / 100
                size = rect.height() * 2
            font = QFont(settings["font"]) if settings.get("font") else QFont()
            lower, upper = 10, max(10, round(size))
            while lower < upper:
                candidate = (lower + upper + 1) // 2
                font.setPixelSize(candidate)
                metrics = QFontMetricsF(font)
                width = max(metrics.horizontalAdvance(value), metrics.boundingRect(value).width())
                if width <= width_limit and metrics.height() <= rect.height():
                    lower = candidate
                else:
                    upper = candidate - 1
            limit = lower
        self.text(rect, value, min(size, limit), self.color(settings.get("foreground", TEXT), settings),
                  alignment, settings.get("font"),
                  minimum_size=1 if percent is not None else 10)

    def weather_appearance(self, rect, settings):
        if "background" in settings:
            self.painter.fillRect(rect, self.color(settings["background"], settings))
        appearance = dict(settings, size_percent=92)
        appearance.pop("background", None)
        return appearance

    def weather(self, rect, label, temperature, condition, state, settings):
        appearance = self.weather_appearance(rect, settings)
        foreground = self.color(settings.get("foreground", TEXT), settings)
        y = rect.top()
        height = rect.height()
        if label:
            self.styled_text(QRectF(rect.left(), y, rect.width(), height * .18), label, appearance, fit_font=True)
            y += height * .18
            height *= .82
        icon_width = min(rect.width() * .42, height)
        draw_icon(self.painter, QRectF(rect.left(), y, icon_width, height), state, foreground)
        right = rect.left() + icon_width
        width = rect.width() - icon_width
        if temperature:
            self.styled_text(QRectF(right, y, width, height * .7), temperature, appearance, fit_font=True)
            y += height * .7
            height *= .3
        elif state not in {"unknown", "unavailable"}:
            self.styled_text(QRectF(right, y, width, height * .65), "—", appearance, fit_font=True)
            y += height * .65
            height *= .35
        self.styled_text(QRectF(right, y, width, height), condition, appearance, fit_font=True)

    def weather_forecast(self, rect, label, days, settings):
        appearance = self.weather_appearance(rect, settings)
        if not days:
            self.styled_text(rect, "Forecast unavailable", appearance, fit_font=True)
            return
        foreground = self.color(settings.get("foreground", TEXT), settings)
        area = QRectF(rect)
        if label:
            heading = QRectF(rect.left(), rect.top(), rect.width(), rect.height() * .16)
            self.styled_text(heading, label, appearance, fit_font=True)
            area.setTop(heading.bottom())
        columns = len(days) if area.width() >= area.height() else min(2, len(days))
        rows = (len(days) + columns - 1) // columns
        width, height = area.width() / columns, area.height() / rows
        for index, day in enumerate(days):
            x = area.left() + (index % columns) * width
            y = area.top() + (index // columns) * height
            weekday = date.fromisoformat(day["day"]).strftime("%a")
            self.styled_text(QRectF(x, y, width, height * .24), weekday, appearance, fit_font=True)
            draw_icon(self.painter, QRectF(x, y + height * .24, width, height * .48), day["condition"], foreground)
            temperatures = " / ".join(filter(None, (day["high"], day["low"])))
            self.styled_text(QRectF(x, y + height * .72, width, height * .28),
                             temperatures or "—", appearance, fit_font=True)

    def entity_status(self, rect, icon, state, label, settings):
        painter = self.painter
        if "background" in settings:
            painter.fillRect(rect, self.color(settings["background"], settings))

        inactive, active = ENTITY_ICONS[icon]
        known = state in (inactive, active)
        is_active = state == active
        colors = (("#b2bac8", ACCENT) if icon in ("light", "power") else (ACCENT, "#ffbd7a"))
        color = colors[int(is_active)] if known else "#b2bac8"
        captions = [label] if label else []
        if settings.get("show_state", True):
            captions.append(state.replace("_", " ").capitalize())

        row_height = min(rect.height() * .19, rect.width() * .18)
        size = min(rect.width() * .82, (rect.height() - row_height * len(captions)) * .92)
        top = rect.center().y() - (size + row_height * len(captions)) / 2
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.translate(rect.center().x() - size / 2, top)
        painter.scale(size / 24, size / 24)
        pen = QPen(self.color(color, settings), 1.65)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)

        path = QPainterPath()
        if not known:
            painter.drawEllipse(QRectF(3, 3, 18, 18))
            path.moveTo(9, 10)
            path.cubicTo(9, 6, 16, 6, 15, 10)
            path.cubicTo(15, 12, 12, 12, 12, 14)
            painter.drawPoint(QPointF(12, 17))
        elif icon == "lock":
            painter.drawRoundedRect(QRectF(5, 10, 14, 11), 2, 2)
            path.moveTo(8, 10)
            path.lineTo(8, 6)
            path.cubicTo(8, 1, 16, 1, 16, 6)
            path.lineTo(16, 7 if is_active else 10)
            painter.drawLine(QLineF(12, 14, 12, 17))
        elif icon == "garage":
            path.moveTo(3, 20)
            path.lineTo(3, 8)
            path.lineTo(12, 3)
            path.lineTo(21, 8)
            path.lineTo(21, 20)
            painter.drawRect(QRectF(6, 9, 12, 3 if is_active else 11))
            if not is_active:
                painter.drawLine(QLineF(6, 13, 18, 13))
                painter.drawLine(QLineF(6, 16.5, 18, 16.5))
        elif icon == "door":
            painter.drawRect(QRectF(5, 3, 14, 18))
            if is_active:
                path.moveTo(5, 3)
                path.lineTo(15, 6)
                path.lineTo(15, 19)
                path.lineTo(5, 21)
            painter.drawPoint(QPointF(12 if is_active else 15, 12))
        elif icon == "window":
            painter.drawRect(QRectF(3, 4, 18, 16))
            painter.drawLine(QLineF(12, 4, 12, 20))
            if is_active:
                path.moveTo(12, 4)
                path.lineTo(17, 7)
                path.lineTo(17, 17)
                path.lineTo(12, 20)
            else:
                painter.drawLine(QLineF(3, 12, 21, 12))
        elif icon == "gate":
            painter.drawLine(QLineF(3, 5, 3, 21))
            painter.drawLine(QLineF(21, 5, 21, 21))
            end = 13 if is_active else 21
            painter.drawRect(QRectF(3, 8, end - 3, 10))
            for fraction in (.25, .5, .75):
                x = 3 + (end - 3) * fraction
                painter.drawLine(QLineF(x, 8, x, 18))
        elif icon == "light":
            path.moveTo(9, 17)
            path.cubicTo(9, 14, 7, 14, 7, 11)
            path.cubicTo(7, 4, 17, 4, 17, 11)
            path.cubicTo(17, 14, 15, 14, 15, 17)
            path.closeSubpath()
            painter.drawLine(QLineF(10, 20, 14, 20))
            if is_active:
                for ray in (QLineF(12, 2, 12, 3), QLineF(2, 10, 4, 10), QLineF(20, 10, 22, 10)):
                    painter.drawLine(ray)
        else:
            painter.drawArc(QRectF(4, 5, 16, 16), 125 * 16, 290 * 16)
            painter.drawLine(QLineF(12, 3, 12, 11))
            if not is_active:
                painter.drawLine(QLineF(5, 19, 19, 5))
        painter.drawPath(path)
        painter.restore()

        foreground = self.color(settings.get("foreground", TEXT), settings)
        font = QFont(settings["font"]) if settings.get("font") else QFont()
        font.setPixelSize(max(1, int(row_height * .68)))
        metrics = QFontMetricsF(font)
        for index, caption in enumerate(captions):
            row = QRectF(rect.x(), top + size + index * row_height, rect.width(), row_height)
            width = metrics.horizontalAdvance(caption)
            font_size = font.pixelSize() * min(1, rect.width() * .96 / max(1, width))
            self.text(row, caption, font_size, foreground,
                      family=settings.get("font"), minimum_size=1)

    def part_text(self, rect, parts, settings):
        if "background" in settings:
            self.painter.fillRect(rect, self.color(settings["background"], settings))
        font = QFont(settings["font"]) if settings.get("font") else QFont()
        available = rect.width() * settings.get("size_percent", 100) / 100 * .98
        low, high = 1, max(1, int(settings.get("size", rect.height() * 2)))
        while low < high:
            mid = (low + high + 1) // 2
            font.setPixelSize(mid)
            metrics = QFontMetricsF(font)
            width = sum(metrics.horizontalAdvance(text) for text, _ in parts)
            if width <= available and metrics.height() <= rect.height():
                low = mid
            else:
                high = mid - 1
        font.setPixelSize(low)
        metrics = QFontMetricsF(font)
        self.painter.setFont(font)
        widths = [metrics.horizontalAdvance(text) for text, _ in parts]
        offset = {"left": 0, "center": .5, "right": 1}[settings.get("alignment", "center")]
        x = rect.x() + (rect.width() - sum(widths)) * offset
        baseline = rect.center().y() + (metrics.ascent() - metrics.descent()) / 2
        for (text, key), advance in zip(parts, widths):
            self.painter.setPen(self.color(settings.get(key, settings.get("foreground", TEXT)), settings))
            self.painter.drawText(QPointF(x, baseline), text)
            x += advance

    def clock(self, rect, parts, settings):
        value, date = parts
        if "background" in settings:
            self.painter.fillRect(rect, self.color(settings["background"], settings))
        text_settings = {key: item for key, item in settings.items() if key != "background"}
        body = QRectF(rect.x(), rect.y(), rect.width(), rect.height() * .8) if date else rect
        if any(key in settings for key in DIGITAL_COLORS):
            self.part_text(body, digital_parts(value), text_settings)
        else:
            self.styled_text(body, value, text_settings, fit_font="size" in settings or "size_percent" in settings)
        if date:
            caption = QRectF(rect.x(), body.bottom(), rect.width(), rect.height() * .2)
            self.styled_text(caption, date, text_settings, size=rect.height() * .08)

    def analog_clock(self, rect, parts, settings):
        hands, date = parts
        painter = self.painter
        if "background" in settings:
            painter.fillRect(rect, self.color(settings["background"], settings))
        face_height = rect.height() * (.8 if date else 1)
        diameter = min(rect.width(), face_height)
        percent = settings.get("size_percent")
        if percent is None:
            radius = min(diameter * .98, settings.get("size", diameter * .9)) / 2
        else:
            radius = min(rect.width() * .98, face_height * .98 * percent / 100) / 2
        face = settings.get("face", "ticks")
        classic = face == "classic"
        color = self.color(settings.get("foreground", TEXT), settings)
        painter.save()
        try:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.translate(rect.center().x(), rect.y() + face_height / 2)
            rim = color.darker(450) if classic else color
            painter.setPen(QPen(rim, max(1, radius * (.026 if classic else .015))))
            if face != "minimal":
                painter.drawEllipse(QRectF(-radius, -radius, radius * 2, radius * 2))
            if face in ("numbers", "classic", "quarter-numbers"):
                painter.setPen(color)
                font = QFont(settings["font"]) if settings.get("font") else QFont()
                font.setBold(classic)
                font.setPixelSize(max(1, round(radius * .145)))
                painter.setFont(font)
                label_size = radius * .32
                hours = (3, 6, 9, 12) if face == "quarter-numbers" else range(1, 13)
                for hour in hours:
                    angle = hour * tau / 12
                    x = sin(angle) * radius * .72
                    y = -cos(angle) * radius * .72
                    painter.drawText(QRectF(x - label_size / 2, y - label_size / 2,
                                            label_size, label_size), CENTER, str(hour))
            if face != "numbers":
                marks = {"ticks": 12, "classic": 60, "railway": 60, "minimal": 4,
                         "quarter-numbers": 12, "quarter-diamonds": 12}[face]
                for mark in range(marks):
                    minor = marks == 60 and mark % 5 != 0
                    if classic:
                        painter.setPen(QPen(color.darker(210) if minor else color,
                                            max(1, radius * (.009 if minor else .018))))
                    else:
                        painter.setPen(QPen(color, max(1, radius * .015)))
                    inner = .92 if minor and classic else .89 if minor else .85 if classic else .83
                    if face == "quarter-diamonds":
                        if mark % 3 == 0:
                            # Short outer tip and a long taper toward the hub.
                            diamond = QPainterPath()
                            diamond.moveTo(0, -radius * .96)
                            diamond.lineTo(radius * .052, -radius * .85)
                            diamond.cubicTo(radius * .049, -radius * .76,
                                            radius * .018, -radius * .69, 0, -radius * .60)
                            diamond.cubicTo(-radius * .018, -radius * .69,
                                            -radius * .049, -radius * .76,
                                            -radius * .052, -radius * .85)
                            diamond.closeSubpath()
                            painter.fillPath(diamond, color)
                        else:
                            painter.setPen(QPen(color, max(1, radius * .028)))
                            painter.drawLine(QLineF(0, -radius * .78, 0, -radius * .93))
                    elif face != "quarter-numbers" or mark % 3 != 0:
                        painter.drawLine(QLineF(0, -radius * inner, 0, -radius * .97))
                    painter.rotate(360 / marks)
            dimensions = hand_dimensions(settings)
            styles = hand_styles(settings)
            foreground = settings.get("foreground", TEXT)
            hand_colors = (
                self.color(settings.get("hour_color", foreground), settings),
                self.color(settings.get("minute_color", foreground), settings),
                self.color(settings.get("second_color", "#e54747" if classic else foreground), settings),
            )
            for index, (angle, (length, width)) in enumerate(zip(hands, dimensions)):
                painter.save()
                painter.rotate(angle)
                second = classic and index == 2
                hand_style = styles[index]
                if hand_style == "bars":
                    pen = QPen(hand_colors[index], max(1, radius * width))
                    if classic:
                        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
                    painter.setPen(pen)
                    tail = radius * .12 if second else 0
                    painter.drawLine(QLineF(0, tail, 0, -radius * length))
                else:
                    painter.setPen(Qt.PenStyle.NoPen)
                    painter.setBrush(hand_colors[index])
                    hand_length, hand_width = radius * length, radius * width
                    painter.drawPath(self.analog_hand_shape(hand_style, hand_length, hand_width))
                    if hand_style in ("beveled-blade", "inlaid-sword"):
                        base = hand_colors[index]
                        if base.lightness() < 140:
                            components = (base.redF(), base.greenF(), base.blueF())
                            accent = QColor.fromRgbF(*(0.24 + value * 0.76 for value in components))
                        else:
                            accent = base.darker(140)
                        painter.setBrush(accent)
                        painter.drawPath(self.analog_hand_detail(hand_style, hand_length, hand_width))
                painter.restore()
            hub = max(1.5, radius * (.035 if classic else .05))
            if not classic:
                bar_width = max((width for (_, width), style in zip(dimensions[:len(hands)], styles)
                                 if style == "bars"), default=0)
                hub = max(hub, radius * bar_width * .71)
            painter.setPen(Qt.PenStyle.NoPen)
            hub_color = hand_colors[0]
            if classic:
                hub_color = hand_colors[2] if len(hands) == 3 else color
            painter.setBrush(hub_color)
            painter.drawEllipse(QRectF(-hub, -hub, hub * 2, hub * 2))
        finally:
            painter.restore()
        if date:
            caption = QRectF(rect.x(), rect.y() + face_height, rect.width(), rect.height() - face_height)
            text_settings = {key: item for key, item in settings.items() if key != "background"}
            self.styled_text(caption, date, text_settings, size=rect.height() * .08)

    @staticmethod
    def analog_hand_shape(style, length, width):
        path = QPainterPath()
        if style == "beveled-blade":
            return Canvas.hand_polygon(((-width * .5, length * .15), (-width * .5, 0),
                                        (0, -length), (width * .5, 0),
                                        (width * .5, length * .15), (0, length * .19)))
        if style == "inlaid-sword":
            return Canvas.hand_polygon(((-width * .19, 0), (-width * .47, -length * .15),
                                        (-width * .48, -length * .76), (0, -length),
                                        (width * .48, -length * .76), (width * .47, -length * .15),
                                        (width * .19, 0)))
        stem = width * .18
        path.moveTo(-stem, 0)
        if style == "diamond":
            path.lineTo(-stem, -length * .23)
            path.lineTo(-width * .48, -length * .42)
            path.lineTo(0, -length)
            path.lineTo(width * .48, -length * .42)
            path.lineTo(stem, -length * .23)
        else:
            path.lineTo(-stem, -length * .67)
            path.cubicTo(-width * .67, -length * .70, -width * .62, -length * .77,
                         -width * .27, -length * .82)
            path.cubicTo(-width * .12, -length * .85, -width * .13, -length * .93, 0, -length)
            path.cubicTo(width * .13, -length * .93, width * .12, -length * .85,
                         width * .27, -length * .82)
            path.cubicTo(width * .62, -length * .77, width * .67, -length * .70,
                         stem, -length * .67)
        path.lineTo(stem, 0)
        path.closeSubpath()
        return path

    @staticmethod
    def hand_polygon(points):
        path = QPainterPath()
        path.moveTo(*points[0])
        for point in points[1:]:
            path.lineTo(*point)
        path.closeSubpath()
        return path

    @staticmethod
    def analog_hand_detail(style, length, width):
        if style == "beveled-blade":
            return Canvas.hand_polygon(((0, length * .19), (-width * .5, length * .15),
                                        (-width * .5, 0), (0, -length)))
        return Canvas.hand_polygon(((-width * .25, -length * .18), (-width * .25, -length * .76),
                                    (width * .25, -length * .76), (width * .25, -length * .18)))

    def countdown(self, rect, tile):
        timer = self.display.content.timers.get(tile.id)
        settings = dict(tile.settings)
        seconds = timer.remaining(self.now) if timer else settings.get("duration", 0)
        if timer and timer.expired and timer.hide_on_expiry:
            return
        if timer:
            for warning in sorted(settings.get("warnings", ()), key=lambda item: item["seconds"]):
                if seconds <= warning["seconds"]:
                    settings["foreground"] = warning["color"]
                    break
        value = timer.text(self.now) if timer else f"{int(seconds // 60):02}:{int(seconds % 60):02}"
        self.styled_text(rect, value, settings)

    def announcement(self, rect, tile):
        value = self.display.content.text(tile.id, tile.settings.get("text", ""))
        if tile.settings.get("flash", False) and self.now * tile.settings.get("flash_speed", 1) % 1 >= 0.5:
            value = ""
        self.styled_text(rect, value, tile.settings, wrap=True)

    def diagnostics(self, rect):
        self.painter.fillRect(rect, QColor(8, 12, 18, 230))
        workers = getattr(self.video, "workers", {})
        decoders = ", ".join(sorted({w.decoder for w in workers.values() if w.decoder}))
        online = sum(feed.last is not None and feed.offline is None for feed in self.video.feeds.values())
        reconnects = sum(w.reconnects for w in workers.values())
        metrics = self.metrics.sample()
        values = []
        for name, suffix in (("cpu", "%"), ("ram", "%"), ("temperature", "°C"), ("storage", "%")):
            value = metrics[name]
            values.append(f"{name.capitalize()} {value}{suffix}" if value is not None else
                          f"{name.capitalize()} unavailable")
        drops = sum(worker.dropped for worker in workers.values())
        fps = sum(worker.fps for key, worker in workers.items() if self.video.feeds[key].offline is None)
        network = metrics["network"]
        network_text = f"{network / 1048576:.0f} MiB" if network is not None else "unavailable"
        self.text(rect, f"Video  {online} live  ·  {fps:.1f} decoded FPS  ·  {drops} queue drops  ·  {reconnects} reconnects\n"
                  f"Decoder  {decoders or 'Unavailable'}  ·  Network total  {network_text}\n"
                  + "  ·  ".join(values), 16, ACCENT)


class Window(QWidget):
    def __init__(self, display, registry, video, gap, demo=False, deck=False, verify=None, controls=None):
        super().__init__()
        self.setWindowTitle("Home Display")
        self.setStyleSheet(
            "QWidget { background: #10141c; color: #f2f5f8; }"
            "QPushButton { padding: 10px; background: #283344; border-radius: 5px; }"
            "QPushButton:focus { border: 2px solid #a5e7dc; }"
        )
        self.display, self.video = display, video
        self.demo, self.deck, self.verify = demo, deck, verify
        self.more = False
        self.control_page = "main"
        self.control_pages = controls or {}
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.canvas = Canvas(display, registry, video, gap)
        layout.addWidget(self.canvas, 1)
        self.controls_widget = QWidget()
        self.controls = QHBoxLayout(self.controls_widget)
        self.controls.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.controls_widget)
        if not demo and verify is not None:
            self.unlock_shortcut = QShortcut(QKeySequence("Ctrl+Shift+U"), self)
            self.unlock_shortcut.activated.connect(self.unlock)
        self.pending_keys = {}
        display.on_lock(self.cancel_pending_keys)
        display.on_lock(self.refresh)
        display.on_remote_unlock = self.refresh
        self.refresh()

    def refresh(self):
        while self.controls.count():
            button = self.controls.takeAt(0).widget()
            if button:
                button.hide()
                button.deleteLater()
        if self.display.sleeping:
            actions = [("Enable display", self.display.enable_display)]
        elif self.display.locked:
            actions = [("Unlock demo", self.unlock)] if self.demo else []
        elif self.control_pages:
            actions = [(spec["label"], lambda spec=spec: self.run_key(spec))
                       for spec in self.control_pages[self.control_page]]
        elif self.more:
            actions = [("Diagnostics", self.toggle_diagnostics), ("Lock", self.lock),
                       ("Fullscreen", self.toggle_fullscreen)]
            if self.demo:
                actions.extend((f"Cycle Camera {i + 1} failure", lambda source=source: self.video.cycle(source))
                               for i, source in enumerate(tuple(self.video.feeds)[:2]))
            actions.append(("Back", self.toggle_more))
        else:
            names = [name for name in self.display.pages if name != self.display.lock_page]
            actions = [(("Overview" if name == "overview" else name.replace("cam", "Camera ") if self.demo else name),
                        lambda page=name: self.select(page)) for name in names[:3 if self.deck else 6]]
            actions += [("Auto", self.display.resume), ("Pin Layout", self.pin), ("More", self.toggle_more)]
        self.actions = actions
        physical_deck = self.display.deck_model is not None and "streamdeck" in self.display.enabled
        show_controls = self.display.show_on_screen_controls and (
            self.demo or (not physical_deck and (
                self.display.sleeping or (
                    not self.display.locked and (self.display.privacy or bool(self.control_pages))
                )
            ))
        )
        self.controls_widget.setVisible(show_controls)
        if not show_controls:
            return
        for title, action in actions:
            button = QPushButton(title)
            button.clicked.connect(action)
            self.controls.addWidget(button)

    def cancel_pending_keys(self):
        for timer in self.pending_keys.values():
            timer.stop()
            timer.deleteLater()
        self.pending_keys.clear()

    def run_key(self, spec):
        key = id(spec)
        previous = self.pending_keys.pop(key, None)
        if previous is not None:
            previous.stop()
            previous.deleteLater()
        steps = iter((spec, *spec.get("then", ())))

        def advance():
            for step in steps:
                if self.display.locked or (self.display.sleeping and step["action"] not in {"wait", "display.enable"}):
                    return
                if step["action"] != "wait":
                    if self.control(step) is False:
                        return
                    continue
                timer = QTimer(self)
                timer.setSingleShot(True)
                self.pending_keys[key] = timer

                def resume():
                    if self.pending_keys.get(key) is not timer:
                        return
                    del self.pending_keys[key]
                    timer.deleteLater()
                    advance()

                timer.timeout.connect(resume)
                timer.start(max(1, round(step["seconds"] * 1000)))
                return

        advance()

    def control(self, spec):
        action = spec["action"]
        if action == "select":
            self.select(spec["target"], spec.get("duration", 30))
        elif action == "page":
            self.control_page = spec["target"]
            self.refresh()
        elif action == "blank":
            self.display.blank()
        elif action in DISPLAY_ACTIONS:
            apply_display_action(self.display, action)
        elif action in TV_ACTIONS:
            try:
                apply_tv_action(self.display, action)
            except CecError as error:
                self.setWindowTitle(f"Home Display — {error}")
                return False
        elif "." in action:
            try:
                apply_content(self.display, action, spec["target"], spec.get("seconds"),
                              spec.get("text"), spec.get("expires"), fallback_text="Announcement")
            except ValueError:
                self.setWindowTitle("Home Display — Action unavailable")
        else:
            actions = {"auto": self.display.resume, "pin": self.pin, "lock": self.lock,
                       "diagnostics": self.toggle_diagnostics, "fullscreen": self.toggle_fullscreen,
                       "restore": self.display.wake}
            actions[action]()

    def set_controls(self, controls):
        self.cancel_pending_keys()
        self.control_pages = controls
        self.control_page = "main"
        self.refresh()

    def unlock(self):
        if not self.display.locked or self.display.sleeping:
            return
        if self.demo:
            self.display.unlock_local(lambda: True)
        elif self.verify:
            pin, accepted = QInputDialog.getText(self, "Unlock display", "Local PIN", QLineEdit.EchoMode.Password)
            if accepted and not self.display.unlock_local(lambda: self.verify(pin)):
                self.setWindowTitle("Home Display — PIN rejected")
        self.refresh()

    def select(self, page, duration=30):
        self.display.requests.pop("local-manual", None)
        self.display.select("local-manual", page, duration=duration)

    def pin(self):
        self.display.pin(self.display.page())

    def lock(self):
        self.more = False
        self.control_page = "main"
        self.display.lock()
        self.refresh()

    def toggle_more(self):
        self.more = not self.more
        self.refresh()

    def toggle_diagnostics(self):
        self.display.diagnostics = not self.display.diagnostics

    def toggle_fullscreen(self):
        if self.isFullScreen():
            self.showNormal()
        else:
            self.showFullScreen()


def run(display, registry, video, options, gap=8, verify=None, bridge=None, controls=None, output=None):
    if not MODULES["web_page"].missing():
        QCoreApplication.setAttribute(Qt.ApplicationAttribute.AA_ShareOpenGLContexts)
    app = QApplication([])
    window = Window(display, registry, video, gap, options.demo, options.streamdeck == "mini", verify, controls)
    if options.config:
        window.canvas.photo_directory = options.config.parent / "backgrounds"
    if options.fullscreen and not options.demo:
        blank_cursor = QCursor(Qt.CursorShape.BlankCursor)
        window.setCursor(blank_cursor)
        window.canvas.setCursor(blank_cursor)
        app.setOverrideCursor(blank_cursor)
    detach_deck = None
    attached_model = None

    def sync_deck():
        nonlocal detach_deck, attached_model
        enabled = not options.demo and "streamdeck" in display.enabled
        model = display.deck_model if enabled else None
        if detach_deck is not None and model != attached_model:
            detach_deck()
            detach_deck = None
        if enabled and model is None:
            display.module_failures["streamdeck"] = "Select a physical Stream Deck model"
        if model is not None and detach_deck is None:
            from .modules import MODULES
            if MODULES["streamdeck"].missing():
                display.module_failures["streamdeck"] = "Install StreamDeck and Pillow"
            else:
                from .deck import attach
                try:
                    detach_deck = attach(window, verify)
                    attached_model = model
                except (ImportError, OSError, RuntimeError, ValueError):
                    display.module_failures["streamdeck"] = "Stream Deck initialization failed"
        window.deck = detach_deck is not None or options.demo and options.streamdeck == "mini"

    def apply_controls(updated_controls):
        sync_deck()
        window.set_controls(updated_controls)

    apply_controls(controls)
    if bridge:
        window.canvas.timer.timeout.connect(bridge.drain)
    if not options.demo:
        from .reload import ConfigReload
        reload = ConfigReload(options.config, display, video, window.canvas, apply_controls, options.credentials)
        if bridge:
            bridge.note_editor_save = reload.note_editor_save
        reload_timer = QTimer(window)
        reload_timer.timeout.connect(reload.poll)
        reload_timer.start(1000)
    controller = OutputController(window, options.fullscreen)
    output = output or Output(width=options.resolution[0], height=options.resolution[1])
    try:
        controller.apply(output)
    except ValueError as exc:
        controller.error = str(exc)
        if output.kind != "ndi" or not bridge:
            raise
    if bridge:
        bridge.output = controller
        bridge.snapshot = lambda: window.canvas.snapshot(controller.layout_size())

        def preview(config, page):
            from .sim import SimVideo
            from .widgets import builtins

            draft = config.display
            draft.default = page
            draft.locked = page == draft.lock_page
            draft.clock = display.clock
            draft.entity_states = display.entity_states.copy()
            draft.weather_temperatures = display.weather_temperatures.copy()
            draft.weather_forecasts = display.weather_forecasts.copy()
            canvas = Canvas(draft, builtins(config.disabled), SimVideo([]), config.gap, animate=False)
            canvas.photo_directory = window.canvas.photo_directory
            return canvas.snapshot(controller.layout_size())

        bridge.preview = preview

    def display_power(enabled):
        if not enabled:
            video.clear()
        window.refresh()
        window.canvas.repaint()
        controller.set_power(enabled)

    display.on_display_power = display_power
    try:
        return app.exec()
    finally:
        if display.disabled_since is not None:
            controller.set_power(True)
        controller.close()
        display.lock()
        if detach_deck is not None:
            detach_deck()

"""One native Qt surface composites every visible widget."""
from time import monotonic

from PySide6.QtCore import QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QImage, QPainter
from PySide6.QtWidgets import (
    QApplication, QHBoxLayout, QInputDialog, QLineEdit, QPushButton, QVBoxLayout, QWidget,
)

from .gstreamer import Pixels
from .metrics import Metrics

BACKGROUND = "#10141c"
PANEL = "#1b2331"
TEXT = "#f2f5f8"
ACCENT = "#a5e7dc"
CENTER = Qt.AlignmentFlag.AlignCenter


class Canvas(QWidget):
    def __init__(self, display, registry, video, gap):
        super().__init__()
        self.display = display
        self.registry = registry
        self.video = video
        self.gap = gap
        self.metrics = Metrics()
        self.painter = None
        self.now = monotonic()
        display.on_lock(video.clear)
        display.on_lock(self.repaint)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.timer.start(50)

    def tick(self):
        self.now = monotonic()
        visible = self.display.visible(self.registry)
        wanted = {self.video.key(tile) for tile in visible
                  if self.registry.modules[tile.kind].uses_video}
        if not self.display.locked and not self.display.sleeping:
            self.video.tick(wanted, self.now)
        self.update()

    def paintEvent(self, _event):
        painter = QPainter(self)
        self.painter = painter
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        painter.fillRect(self.rect(), QColor(BACKGROUND))
        try:
            for tile in self.display.visible(self.registry):
                x, y, width, height = tile.rect
                gap_x = min(self.gap, width * self.width() / 4)
                gap_y = min(self.gap, height * self.height() / 4)
                rect = QRectF(x * self.width() + gap_x, y * self.height() + gap_y,
                              width * self.width() - 2 * gap_x, height * self.height() - 2 * gap_y)
                painter.save()
                try:
                    painter.setClipRect(rect)
                    self.registry.modules[tile.kind].render(self, rect, tile)
                finally:
                    painter.restore()
            if self.display.status()["diagnostics"]:
                self.diagnostics(QRectF(16, 16, min(770, self.width() - 32), 115))
        finally:
            self.painter = None
            painter.end()

    def text(self, rect, value, size, color=TEXT, alignment=CENTER):
        self.painter.setPen(QColor(color))
        font = QFont()
        font.setPixelSize(max(10, round(size)))
        self.painter.setFont(font)
        self.painter.drawText(rect, alignment, value)

    def clock(self, rect, date):
        w, h = rect.width(), rect.height()
        size = min(w * .18, h * .26)
        self.text(QRectF(rect.x(), rect.center().y() - size, w, size * 1.3),
                  date.strftime("%H:%M"), size)
        self.text(QRectF(rect.x(), rect.center().y() + size * .4, w, size * .45),
                  date.strftime("%A, %B %d"), size * .24, ACCENT)

    def camera(self, rect, tile):
        key = self.video.key(tile)
        feed = self.video.feeds.get(key)
        painter = self.painter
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
                self.pattern(rect, frame, tile.source)
        elif not feed or feed.offline is None:
            self.text(rect, "Connecting…", 23)
        if feed and feed.offline is not None:
            painter.fillRect(rect, QColor(8, 12, 18, 190))
            last = feed.wall.astimezone().strftime("%H:%M:%S") if feed.wall else "No frame received"
            age = int(max(0, self.now - feed.offline))
            self.text(rect, f"OFFLINE\nLast frame  {last}  ·  Outage  {age}s", 23)
        name = tile.label or tile.source
        label = QRectF(rect.x(), rect.bottom() - 36, rect.width(), 36)
        painter.fillRect(label, QColor(8, 12, 18, 215))
        self.text(label.adjusted(12, 0, 0, 0), name, 17,
                  alignment=Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)

    def pattern(self, rect, timestamp, source):
        palette = ("#275d70", "#416681", "#516394", "#387d7d", "#487561", "#906550")
        seed = sum(map(ord, source))
        for index in range(6):
            stripe = QRectF(rect.x() + rect.width() * index / 6, rect.y(),
                            rect.width() / 6 + 1, rect.height())
            self.painter.fillRect(stripe, QColor(palette[(index + seed) % 6]))
        x = rect.x() + (timestamp * 120 + seed * 20) % rect.width()
        self.painter.setBrush(QColor(ACCENT))
        self.painter.setPen(Qt.PenStyle.NoPen)
        radius = min(rect.width(), rect.height()) * .055
        self.painter.drawEllipse(QRectF(x - radius, rect.center().y() - radius, 2 * radius, 2 * radius))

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
        self.controls = QHBoxLayout()
        layout.addLayout(self.controls)
        display.on_lock(self.refresh)
        self.refresh()

    def refresh(self):
        while self.controls.count():
            button = self.controls.takeAt(0).widget()
            if button:
                button.hide()
                button.deleteLater()
        if self.display.locked:
            actions = [("Unlock demo" if self.demo else "Unlock", self.unlock)]
        elif self.control_pages:
            actions = [(spec["label"], lambda spec=spec: self.control(spec))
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
        for title, action in actions:
            button = QPushButton(title)
            button.clicked.connect(action)
            self.controls.addWidget(button)

    def control(self, spec):
        action = spec["action"]
        if action == "select":
            self.select(spec["target"])
        elif action == "page":
            self.control_page = spec["target"]
            self.refresh()
        else:
            actions = {"auto": self.display.resume, "pin": self.pin, "lock": self.lock,
                       "diagnostics": self.toggle_diagnostics, "fullscreen": self.toggle_fullscreen}
            actions[action]()

    def set_controls(self, controls):
        self.control_pages = controls
        self.control_page = "main"
        self.refresh()

    def unlock(self):
        if self.demo:
            self.display.unlock_local(lambda: True)
        elif self.verify:
            pin, accepted = QInputDialog.getText(self, "Unlock display", "Local PIN", QLineEdit.EchoMode.Password)
            if accepted and not self.display.unlock_local(lambda: self.verify(pin)):
                self.setWindowTitle("Home Display — PIN rejected")
        self.refresh()

    def select(self, page):
        self.display.requests.pop("local-manual", None)
        self.display.select("local-manual", page)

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


def run(display, registry, video, options, gap=8, verify=None, bridge=None, controls=None):
    app = QApplication([])
    window = Window(display, registry, video, gap, options.demo, options.streamdeck == "mini" or options.usb_deck, verify, controls)
    deck = None
    if options.usb_deck:
        import PIL
        import StreamDeck
        from .deck import Deck, Keypad

        deck = Deck()
        keypad = Keypad(verify, lambda check: (display.unlock_local(check), window.refresh()))
        keypad.length = verify.record().get("length", 0)
        display.on_lock(keypad.clear)

        def deck_event(index, pressed, when):
            if display.locked:
                if keypad.length:
                    keypad.key(index, pressed, when)
            elif pressed and index < len(window.actions) and index < 6:
                window.actions[index][1]()

        def deck_tick():
            keypad.refresh()
            if display.locked:
                if keypad.length:
                    labels = tuple(str(index) if index != 6 else f"6  [{len(keypad.value)}]"
                                   for index in range(1, 7))
                else:
                    labels = ("PIN setup",)
            else:
                labels = tuple(title for title, _ in window.actions[:6])
            deck.set_labels(labels)
            deck.drain(deck_event)

        window.canvas.timer.timeout.connect(deck_tick)
    if bridge:
        window.canvas.timer.timeout.connect(bridge.drain)
    if not options.demo:
        from .reload import ConfigReload
        reload = ConfigReload(options.config, display, video, window.canvas, window.set_controls)
        reload_timer = QTimer(window)
        reload_timer.timeout.connect(reload.poll)
        reload_timer.start(1000)
    window.resize(*options.resolution)
    if options.fullscreen:
        window.showFullScreen()
    else:
        window.show()
    try:
        return app.exec()
    finally:
        display.lock()
        if deck:
            deck.halt.set()
            deck.thread.join(timeout=1)

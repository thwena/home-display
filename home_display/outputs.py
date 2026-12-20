"""Selectable presentation backends. Qt paints the same canvas for each."""
from dataclasses import asdict, dataclass
import os
from subprocess import DEVNULL, SubprocessError, run


ORIENTATIONS = ("auto", "landscape", "portrait")


def needs_rotation(orientation, width, height):
    return (orientation == "portrait" and width > height) or (
        orientation == "landscape" and height > width
    )


@dataclass(frozen=True)
class Output:
    kind: str = "hdmi"
    target: str = ""
    width: int = 1280
    height: int = 720
    fps: int = 15
    orientation: str = "auto"

    def __post_init__(self):
        if self.kind not in {"hdmi", "displaylink", "ndi"}:
            raise ValueError("Unknown display output")
        if not isinstance(self.target, str) or len(self.target) > 120 or any(ord(c) < 32 for c in self.target):
            raise ValueError("Invalid output target")
        if self.orientation not in ORIENTATIONS:
            raise ValueError("Invalid display orientation")
        for value, low, high in ((self.width, 320, 3840), (self.height, 200, 2160), (self.fps, 1, 30)):
            if type(value) is not int or not low <= value <= high:
                raise ValueError("Invalid output dimensions or frame rate")

    @property
    def oriented_size(self):
        if needs_rotation(self.orientation, self.width, self.height):
            return self.height, self.width
        return self.width, self.height


class NdiSender:
    def __init__(self, output):
        try:
            import gi
            gi.require_version("Gst", "1.0")
            from gi.repository import Gst
            Gst.init(None)
            self.pipeline = Gst.parse_launch(
                "appsrc name=source is-live=true format=time do-timestamp=true block=false "
                "max-buffers=1 leaky-type=downstream ! ndisink name=output sync=false"
            )
        except Exception as exc:
            raise ValueError("NDI requires GStreamer introspection, gst-plugin-ndi and the NDI runtime") from exc
        self.gst = Gst
        self.source = self.pipeline.get_by_name("source")
        self.pipeline.get_by_name("output").set_property("ndi-name", output.target or "Home Display")
        width, height = output.oriented_size
        self.source.set_property("caps", Gst.Caps.from_string(
            f"video/x-raw,format=RGBA,width={width},height={height},framerate={output.fps}/1"
        ))

    def start(self):
        if self.pipeline.set_state(self.gst.State.PLAYING) == self.gst.StateChangeReturn.FAILURE:
            self.stop()
            raise ValueError("NDI sender could not start")
        self.check()

    def check(self):
        if self.pipeline.get_bus().pop_filtered(self.gst.MessageType.ERROR | self.gst.MessageType.EOS):
            raise ValueError("NDI sender stopped unexpectedly")

    def stop(self):
        self.pipeline.set_state(self.gst.State.NULL)

    def send(self, data, fps):
        buffer = self.gst.Buffer.new_allocate(None, len(data), None)
        buffer.fill(0, data)
        buffer.duration = self.gst.SECOND // fps
        if self.source.emit("push-buffer", buffer) != self.gst.FlowReturn.OK:
            raise ValueError("NDI sender refused a frame")
        self.check()


class OutputController:
    def __init__(self, window, fullscreen):
        from PySide6.QtCore import QTimer
        self.window = window
        self.fullscreen = fullscreen
        self.current = None
        self.sender = None
        self.previous = None
        self.error = None
        self.power_error = None
        self.wayland_power_target = None
        self.timer = QTimer(window)
        self.timer.timeout.connect(self.publish)
        window.display.on_lock(self.flush)

    def apply(self, output):
        from PySide6.QtGui import QGuiApplication
        platform = QGuiApplication.platformName()
        sender = None
        screen = None
        width, height = output.oriented_size
        if output.kind == "ndi":
            sender = NdiSender(output)
            try:
                sender.start()
                sender.send(bytes(width * height * 4), output.fps)
                sender.check()
            except Exception:
                sender.stop()
                raise
        else:
            if platform in {"offscreen", "minimal"}:
                raise ValueError("Physical output requires restarting under a graphical kiosk session")
            screens = QGuiApplication.screens()
            screen = next((screen for screen in screens if screen.name() == output.target), None)
            if output.target and screen is None:
                raise ValueError("Selected display is unavailable")
        previous = self.current
        self.close()
        self.current, self.sender, self.error = output, sender, None
        self.previous = previous
        self.window.canvas.orientation = output.orientation
        if sender:
            self.window.controls_widget.hide()
            self.window.resize(width, height)
            if platform in {"offscreen", "minimal"}:
                self.window.showNormal()
            else:
                self.window.hide()
            self.window.canvas.resize(width, height)
            self.timer.start(round(1000 / output.fps))
        else:
            if self.window.demo or self.window.display.privacy or self.window.control_pages:
                self.window.controls_widget.show()
            self.window.resize(width, height)
            if screen:
                self.window.winId()
                self.window.windowHandle().setScreen(screen)
                self.window.move(screen.geometry().topLeft())
            if self.fullscreen:
                self.window.showFullScreen()
            else:
                self.window.show()

    def set_power(self, enabled):
        from PySide6.QtGui import QGuiApplication

        if self.current is None or self.current.kind == "ndi":
            return
        platform = QGuiApplication.platformName()
        if platform.startswith("wayland"):
            screen = self.window.screen()
            target = self.wayland_power_target or self.current.target or (screen.name() if screen else "")
            if not target:
                self.power_error = "The Wayland output has no name"
                return
            command = ["wlopm", "--on" if enabled else "--off", target]
            if not enabled:
                self.wayland_power_target = target
        elif platform == "xcb":
            command = ["xset", "dpms", "force", "on" if enabled else "off"]
        else:
            self.power_error = "Monitor standby is unavailable on this display platform"
            return
        try:
            run(command, stdin=DEVNULL, stdout=DEVNULL, stderr=DEVNULL, timeout=1, check=True)
        except FileNotFoundError:
            self.power_error = f"Install {command[0]} to control monitor standby"
        except (OSError, SubprocessError):
            self.power_error = f"{command[0]} could not change monitor power"
        else:
            self.power_error = None
            if enabled:
                self.wayland_power_target = None

    def publish(self):
        from PySide6.QtGui import QImage
        output = self.current
        width, height = output.oriented_size
        try:
            image = QImage(width, height, QImage.Format.Format_RGBA8888)
            image.fill(0xff000000)
            self.window.canvas.resize(width, height)
            self.window.canvas.render(image)
            self.sender.send(bytes(image.constBits()), output.fps)
        except (RuntimeError, ValueError) as exc:
            reason = str(exc)
            self.close()
            if self.previous and self.previous.kind != "ndi":
                try:
                    self.apply(self.previous)
                except ValueError:
                    pass
            self.error = reason

    def flush(self):
        if self.sender:
            self.sender.stop()
            try:
                self.sender.start()
            except (RuntimeError, ValueError) as exc:
                self.error = str(exc)
                self.close()

    def close(self):
        self.timer.stop()
        if self.sender:
            self.sender.stop()
            self.sender = None

    def layout_size(self):
        if self.sender:
            return self.current.oriented_size
        return self.window.canvas.layout_size()

    def status(self):
        from PySide6.QtGui import QGuiApplication
        return {
            "active": asdict(self.current) if self.current else None,
            "error": self.error,
            "power_error": self.power_error,
            "screens": [screen.name() for screen in QGuiApplication.screens()
                        if QGuiApplication.platformName() not in {"offscreen", "minimal"}],
            "available": ["hdmi", "displaylink", "ndi"],
        }


def prepare_environment(output):
    if output.kind == "ndi" and not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
        os.environ["QT_QPA_PLATFORM"] = "offscreen"

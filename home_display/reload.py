"""Apply a validated replacement on the compositor thread."""
from .config import parse
from .widgets import builtins


class ConfigReload:
    def __init__(self, path, display, video, canvas, refresh):
        self.path = path
        self.display = display
        self.video = video
        self.canvas = canvas
        self.refresh = refresh
        self.previous = path.read_bytes()
        self.invalid = False

    def poll(self):
        try:
            document = self.path.read_bytes()
            if document == self.previous:
                return
            self.previous = document
            config = parse(document)
        except (OSError, ValueError):
            self.invalid = True
            return
        self.invalid = False
        self.display.lock()
        self.display.pages = config.display.pages
        self.display.default = config.display.default
        self.display.lock_page = config.display.lock_page
        self.display.requests = {
            key: request for key, request in self.display.requests.items()
            if request.page in self.display.pages and request.page != self.display.lock_page
        }
        self.video.sources = config.sources
        self.video.release_delay = config.release_delay
        self.canvas.registry = builtins(config.disabled)
        self.canvas.gap = config.gap
        self.refresh(config.controls)

"""Apply a validated replacement on the compositor thread."""
from .config import parse
from .widgets import builtins


class ConfigReload:
    def __init__(self, path, display, video, canvas, refresh, credentials=None):
        self.path = path
        self.display = display
        self.video = video
        self.canvas = canvas
        self.refresh = refresh
        self.credentials = credentials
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
        self.display.privacy = config.display.privacy
        self.display.lock()
        self.display.enabled = config.display.enabled
        self.display.deck_model = config.display.deck_model
        self.display.deck_dials = config.display.deck_dials
        self.display.module_failures.clear()
        self.display.pages = config.display.pages
        self.display.default = config.display.default
        self.display.lock_page = config.display.lock_page
        self.display.requests = {
            key: request for key, request in self.display.requests.items()
            if request.page in self.display.pages and request.page != self.display.lock_page
        }
        self.video.configure(config, self.credentials)
        self.display.module_failures.update(config.display.module_failures)
        self.canvas.registry = builtins(config.disabled)
        self.canvas.gap = config.gap
        self.refresh(config.controls)

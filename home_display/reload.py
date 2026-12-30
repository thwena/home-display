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
        self.editor_document = None

    def note_editor_save(self, document):
        encoded = document.encode()
        self.editor_document = encoded if encoded != self.previous else None

    def poll(self):
        try:
            document = self.path.read_bytes()
            if document == self.previous:
                return
            self.previous = document
            editor_save = document == self.editor_document
            self.editor_document = None
            config = parse(document)
        except (OSError, ValueError):
            self.invalid = True
            return
        self.invalid = False
        enables_privacy = config.display.privacy and not self.display.privacy
        self.display.privacy = config.display.privacy
        if not editor_save or enables_privacy:
            self.display.lock()
        self.display.enabled = config.display.enabled
        self.display.web_editor = config.display.web_editor
        self.display.control_api = config.display.control_api
        self.display.remote_unlock = config.display.remote_unlock
        self.display.backgrounds = config.display.backgrounds
        self.display.live_preview = config.display.live_preview
        self.display.show_on_screen_controls = config.display.show_on_screen_controls
        self.display.cec_device = config.display.cec_device
        self.display.sleep_lock_seconds = config.display.sleep_lock_seconds
        self.display.check_sleep_lock()
        self.display.deck_model = config.display.deck_model
        self.display.deck_dials = config.display.deck_dials
        self.display.module_failures.clear()
        previous_cameras = {
            tile.id: (tile.source, tile.camera_visible_by_default)
            for tiles in self.display.pages.values() for tile in tiles if tile.kind == "camera"
        }
        self.display.pages = config.display.pages
        self.display.camera_pair = ()
        self.display.camera_visibility = {
            tile.id: self.display.camera_visibility[tile.id]
            for tiles in self.display.pages.values() for tile in tiles
            if tile.kind == "camera" and tile.id in self.display.camera_visibility
            and previous_cameras.get(tile.id) == (tile.source, tile.camera_visible_by_default)
        } if "camera" in self.display.enabled else {}
        self.display.default = config.display.default
        if self.display.layout_rotation != config.display.layout_rotation:
            self.display.layout_rotation = config.display.layout_rotation
            self.display.reset_rotation()
        self.display.lock_page = config.display.lock_page
        allowed_entities = self.display.entity_ids()
        self.display.entity_states = {
            key: value for key, value in self.display.entity_states.items() if key in allowed_entities
        }
        forecast_entities = self.display.entity_ids(("weather_forecast",))
        self.display.weather_forecasts = {
            key: value for key, value in self.display.weather_forecasts.items() if key in forecast_entities
        }
        self.display.weather_temperatures = {
            key: value for key, value in self.display.weather_temperatures.items()
            if "weather" in self.display.enabled and key in allowed_entities
        }
        self.display.requests = {
            key: request for key, request in self.display.requests.items()
            if request.page in self.display.pages and request.page != self.display.lock_page
        }
        self.video.configure(config, self.credentials)
        self.display.module_failures.update(config.display.module_failures)
        self.canvas.registry = builtins(config.disabled)
        self.canvas.gap = config.gap
        self.refresh(config.controls)

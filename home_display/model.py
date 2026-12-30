"""Display state, view arbitration and the shared privacy gate."""
from dataclasses import dataclass, field
from time import monotonic
from typing import Callable

from .modules.content import Content

DEFAULT_SLEEP_LOCK_SECONDS = 300

PRIORITY = {"event": 0, "manual": 1, "pinned": 2, "emergency": 3}


@dataclass(frozen=True)
class Tile:
    id: str
    kind: str
    rect: tuple[float, float, float, float]
    source: str = ""
    label: str = ""
    quality: str = "auto"
    fit: str = "contain"
    layer: int = 0
    settings: dict = field(default_factory=dict)

    @property
    def global_overlay(self):
        return self.kind in {"text", "countdown", "camera"} and self.settings.get("all_pages", False)

    @property
    def camera_visible_by_default(self):
        return self.settings.get("show_by_default", not self.global_overlay)

    @property
    def global_announcement(self):
        return self.kind == "text" and self.settings.get("all_pages", False)


@dataclass(frozen=True)
class Request:
    trigger: str
    page: str
    mode: str
    priority: int
    expires: float | None
    order: int


@dataclass
class Display:
    pages: dict[str, tuple[Tile, ...]]
    default: str
    lock_page: str
    clock: object = monotonic
    locked: bool = field(default=True, init=False)
    sleeping: bool = False
    diagnostics: bool = False
    privacy: bool = True
    enabled: frozenset = field(default_factory=frozenset)
    deck_model: str | None = None
    deck_dials: dict = field(default_factory=dict)
    module_failures: dict = field(default_factory=dict)
    content: object = field(default_factory=lambda: Content())
    entity_states: dict = field(default_factory=dict, init=False)
    weather_forecasts: dict = field(default_factory=dict, init=False)
    weather_temperatures: dict = field(default_factory=dict, init=False)
    web_editor: bool = True
    control_api: bool = True
    cec_device: str = "/dev/cec0"
    remote_unlock: bool = False
    backgrounds: dict = field(default_factory=dict)
    live_preview: bool = False
    show_on_screen_controls: bool = True
    layout_rotation: tuple[tuple[str, int], ...] = ()
    on_remote_unlock: Callable[[], None] | None = field(default=None, init=False, repr=False)
    sleep_lock_seconds: int = DEFAULT_SLEEP_LOCK_SECONDS
    disabled_since: float | None = field(default=None, init=False)
    on_display_power: Callable[[bool], None] | None = field(default=None, init=False, repr=False)

    def entity_ids(self, kinds=("entity_status", "weather", "weather_forecast")):
        return {tile.settings["entity_id"] for tiles in self.pages.values()
                for tile in tiles if tile.kind in kinds and tile.kind in self.enabled}

    def weather_forecast(self, entity_id):
        if self.entity_state(entity_id) in ("unknown", "unavailable"):
            return ()
        return self.weather_forecasts.get(entity_id, ())

    def weather_temperature(self, entity_id):
        if self.entity_state(entity_id) in ("unknown", "unavailable"):
            return ""
        return self.weather_temperatures.get(entity_id, "")

    def entity_state(self, entity_id):
        state, expires = self.entity_states.get(entity_id, ("unavailable", 0))
        return state if self.clock() < expires else "unavailable"

    def __post_init__(self):
        self.locked = self.privacy
    requests: dict[str, Request] = field(default_factory=dict, init=False)
    _order: int = field(default=0, init=False)
    _rotation_index: int = field(default=0, init=False)
    _rotation_deadline: float | None = field(default=None, init=False)
    _save_pin: object = field(default=None, init=False)
    _countdown_view_orders: dict[str, int] = field(default_factory=dict, init=False)
    _lock_callbacks: list = field(default_factory=list, init=False)
    camera_visibility: dict[str, bool] = field(default_factory=dict, init=False)
    camera_pair: tuple[Tile, ...] = field(default=(), init=False)
    camera_pair_until: float = field(default=0, init=False)
    pending_sequences: dict = field(default_factory=dict, init=False)

    def start_sequence(self, key, steps, apply):
        if key not in self.pending_sequences and len(self.pending_sequences) >= 32:
            raise ValueError("Too many pending action sequences")
        self.pending_sequences[key] = self.clock(), iter(steps), apply
        self.advance_sequence(key)

    def advance_sequence(self, key):
        deadline, steps, apply = self.pending_sequences[key]
        if self.clock() < deadline:
            return
        try:
            for step in steps:
                if step["action"] == "wait":
                    self.pending_sequences[key] = self.clock() + step["seconds"], steps, apply
                    return
                if apply(step) is False:
                    break
        except Exception:
            self.pending_sequences.pop(key, None)
            raise
        self.pending_sequences.pop(key, None)

    def on_lock(self, callback):
        self._lock_callbacks.append(callback)

    def remove_lock_callback(self, callback):
        self._lock_callbacks.remove(callback)

    def lock(self):
        self.locked = self.privacy
        self.reset_rotation()
        self.camera_pair = ()
        for callback in self._lock_callbacks:
            callback()

    def disable_display(self):
        if self.disabled_since is None:
            self.disabled_since = self.clock()
        self.sleeping = True
        self._rotation_deadline = None
        self.check_sleep_lock()
        if self.on_display_power:
            self.on_display_power(False)

    def enable_display(self):
        self.check_sleep_lock()
        self.disabled_since = None
        self.sleeping = False
        if self.on_display_power:
            self.on_display_power(True)

    def check_sleep_lock(self):
        if (self.disabled_since is not None and self.privacy and not self.locked
                and self.clock() - self.disabled_since >= self.sleep_lock_seconds):
            self.lock()

    def blank(self):
        self.sleeping = True
        self.lock()

    def wake(self):
        self.lock()
        self.enable_display()

    def unlock_remote(self):
        if not self.remote_unlock or self.sleeping or not self.privacy:
            return False
        if self.locked:
            self.locked = False
            if self.on_remote_unlock:
                self.on_remote_unlock()
        return True

    def unlock_local(self, verify):
        if not self.sleeping and verify():
            self.locked = False
        return not self.locked

    def select(self, trigger, page, mode="manual", duration=30, priority=0):
        if not trigger or page not in self.pages or page == self.lock_page or mode not in PRIORITY:
            raise ValueError("Invalid view request")
        indefinite = mode == "pinned" or (mode == "manual" and duration is None)
        if not indefinite and (duration is None or not 0 < duration <= 86400):
            raise ValueError("Duration must be between 0 and 86400 seconds")
        if trigger in self.requests:
            self.active()
            if trigger in self.requests:
                return False
        self._order += 1
        expires = None if indefinite else self.clock() + duration
        self.requests[trigger] = Request(trigger, page, mode, priority, expires, self._order)
        return True

    def attach_pin_storage(self, load, save):
        page = load()
        if page in self.pages and page != self.lock_page:
            self.select("pin", page, mode="pinned")
        self._save_pin = save

    def pin(self, page):
        if page == self.lock_page or page not in self.pages:
            raise ValueError("Invalid pinned page")
        if self._save_pin:
            self._save_pin(page)
        self.requests.pop("pin", None)
        self.select("pin", page, mode="pinned")

    def resume(self):
        self.reset_rotation()
        self._countdown_view_orders.clear()
        if self._save_pin:
            self._save_pin(None)
        self.requests = {
            key: req for key, req in self.requests.items() if req.mode in {"event", "emergency"}
        }

    def active(self):
        now = self.clock()
        for key, req in tuple(self.requests.items()):
            if req.expires is not None and req.expires <= now:
                del self.requests[key]
        return max(self.requests.values(),
                   key=lambda req: (PRIORITY[req.mode], req.priority, req.order), default=None)

    def reset_rotation(self):
        self._rotation_index = 0
        self._rotation_deadline = None

    def page(self):
        if self.locked and self.lock_page is not None:
            return self.lock_page
        active = self.active()
        if active:
            self._rotation_deadline = None
            return active.page
        if not self.layout_rotation or self.locked or self.sleeping:
            return self.default
        now = self.clock()
        if self._rotation_deadline is not None and now >= self._rotation_deadline:
            self._rotation_index = (self._rotation_index + 1) % len(self.layout_rotation)
            self._rotation_deadline = None
        layout, seconds = self.layout_rotation[self._rotation_index]
        if self._rotation_deadline is None:
            self._rotation_deadline = now + seconds
        return layout

    def track_countdown_view(self, target):
        self._countdown_view_orders[target] = self._order

    def tick_content(self):
        self.check_sleep_lock()
        self.content.tick(self.return_from_countdown, self.finish_countdown)
        for key in tuple(self.pending_sequences):
            if key in self.pending_sequences:
                self.advance_sequence(key)

    def return_from_countdown(self, target, page):
        if self._countdown_view_orders.pop(target, None) != self._order:
            return
        if page not in self.pages or page == self.lock_page:
            return
        self.requests.pop("local-manual", None)
        self.select("local-manual", page, duration=None)

    def camera_visible(self, tile):
        return self.camera_visibility.get(tile.id, tile.camera_visible_by_default)

    def overlay_visible(self, tile, registry):
        if not tile.global_overlay or not registry.allows(tile.kind, self.locked):
            return False
        if self.locked and not tile.settings.get("show_when_locked", False):
            return False
        if tile.kind == "camera":
            return self.camera_visible(tile)
        if tile.global_announcement:
            return tile.id in self.content.messages
        return self.content.countdown_visible(tile.id)

    def visible(self, registry):
        if self.sleeping:
            return ()
        page = self.page()
        local = tuple(
            tile for tile in sorted(self.pages[page], key=lambda tile: tile.layer)
            if not tile.global_overlay and registry.allows(tile.kind, self.locked)
            and (tile.kind != "camera"
                 or self.camera_visible(tile))
        )
        if self.camera_pair and self.clock() >= self.camera_pair_until:
            self.camera_pair = ()
        pair = self.camera_pair if registry.allows("camera", self.locked) else ()
        overlays = (
            tile for name, tiles in self.pages.items() if name != self.lock_page
            for tile in tiles if self.overlay_visible(tile, registry) and (not pair or tile.kind != "camera")
        )
        return local + tuple(sorted((*overlays, *pair), key=lambda tile: tile.layer))

    def finish_countdown(self, countdown_id):
        from .capabilities import apply_expiry_action

        self.announce_countdown_expiry(countdown_id)
        if "countdown" not in self.enabled or "countdown" in self.module_failures:
            return
        countdown = next((tile for page, tiles in self.pages.items() if page != self.lock_page
                          for tile in tiles if tile.kind == "countdown" and tile.id == countdown_id), None)
        if countdown is None:
            return
        def apply(step):
            try:
                apply_expiry_action(self, step)
            except ValueError:
                # A configured module can become unavailable at runtime.
                pass

        steps = countdown.settings.get("expiry_actions", ())
        if steps:
            try:
                self.start_sequence(("countdown", countdown_id), steps, apply)
            except ValueError:
                # Keep rendering if the delayed-action queue is full.
                pass

    def announce_countdown_expiry(self, countdown_id):
        if not {"countdown", "announcements"} <= self.enabled:
            return
        tiles = tuple(tile for name, page in self.pages.items() if name != self.lock_page for tile in page)
        countdown = next((tile for tile in tiles if tile.kind == "countdown" and tile.id == countdown_id), None)
        if countdown is None:
            return
        target = countdown.settings.get("expiry_announcement")
        overlay = next((tile for tile in tiles if tile.global_announcement and tile.id == target
                        and not tile.settings.get("show_when_locked")), None)
        if overlay is not None:
            self.content.action(
                "announcement.show", overlay.id,
                text=countdown.settings.get("expiry_text") or overlay.settings.get("text") or "Countdown complete",
                expires=countdown.settings.get("expiry_seconds", 15),
            )

    def status(self):
        active = None if self.locked or self.sleeping else self.active()
        return {
            "display_id": "default",
            "layout": self.page(),
            "mode": "sleeping" if self.sleeping else "locked" if self.locked
                    else active.mode if active else "auto",
            "locked": self.locked,
            "sleeping": self.sleeping,
            "trigger": active.trigger if active else None,
            "remaining": max(0, active.expires - self.clock())
                         if active and active.expires is not None else None,
            "diagnostics": self.diagnostics and not (self.locked or self.sleeping),
        }

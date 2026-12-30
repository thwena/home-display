"""Built-in modules and their privacy metadata."""
from dataclasses import dataclass
from .modules.clock import analog, date_parts, formatted
from typing import Callable


@dataclass(frozen=True)
class Widget:
    render: Callable
    public: bool = False
    uses_video: bool = False


class Registry:
    def __init__(self, disabled=()):
        self.disabled = frozenset(disabled)
        self.modules = {}

    def register(self, name, widget):
        if name in self.modules:
            raise ValueError("Duplicate widget type")
        self.modules[name] = widget

    def allows(self, name, locked):
        widget = self.modules.get(name)
        return widget is not None and name not in self.disabled and (not locked or widget.public)


def render_camera(canvas, rect, tile):
    from .modules.camera import render
    render(canvas, rect, tile)


def draw_clock(canvas, rect, tile):
    settings = tile.settings
    if settings.get("style") == "analog":
        canvas.analog_clock(rect, analog(settings), settings)
    else:
        canvas.clock(rect, formatted(settings), settings)


ENTITY_ICONS = {
    "lock": ("locked", "unlocked"),
    "garage": ("closed", "open"),
    "door": ("closed", "open"),
    "window": ("closed", "open"),
    "gate": ("closed", "open"),
    "light": ("off", "on"),
    "power": ("off", "on"),
}


def draw_entity_status(canvas, rect, tile):
    settings = tile.settings
    entity_id = settings["entity_id"]
    state = canvas.display.entity_state(entity_id)
    icon = settings.get("icon", "auto")
    if icon == "auto":
        domain, name = entity_id.split(".", 1)
        if domain == "lock":
            icon = "lock"
        elif domain == "light":
            icon = "light"
        elif domain == "switch":
            icon = "power"
        elif domain in ("cover", "binary_sensor"):
            parts = set(name.split("_"))
            icon = next((kind for kind in ("garage", "gate", "window", "door") if kind in parts), "text")
        else:
            icon = "text"
    if icon == "text":
        canvas.styled_text(rect, (tile.label or entity_id) + ": " + state, settings)
    else:
        if entity_id.startswith("binary_sensor.") and icon in ("garage", "door", "window", "gate"):
            state = {"off": "closed", "on": "open"}.get(state, state)
        canvas.entity_status(rect, icon, state, tile.label, settings)


def draw_weather(canvas, rect, tile):
    entity_id = tile.settings["entity_id"]
    state = canvas.display.entity_state(entity_id)
    condition = {
        "clear-night": "Clear night", "partlycloudy": "Partly cloudy",
        "lightning-rainy": "Thunderstorms", "snowy-rainy": "Wintry mix",
        "windy-variant": "Windy",
    }.get(state, state.replace("_", " ").replace("-", " ").capitalize())
    temperature = canvas.display.weather_temperature(entity_id)
    canvas.weather(rect, tile.label, temperature, condition or "Unavailable", state, tile.settings)


def draw_forecast(canvas, rect, tile):
    days = canvas.display.weather_forecast(tile.settings["entity_id"])
    canvas.weather_forecast(rect, tile.label, days, tile.settings)


def builtins(disabled=()):
    registry = Registry(disabled)
    registry.register("date", Widget(
        lambda canvas, rect, tile: canvas.part_text(rect, date_parts(tile.settings), tile.settings),
        public=True
    ))
    registry.register("clock", Widget(
        draw_clock, public=True
    ))
    registry.register("entity_status", Widget(draw_entity_status))
    registry.register("web_page", Widget(
        lambda canvas, rect, tile: canvas.text(rect, tile.label or "Web page", 20)))
    registry.register("weather", Widget(draw_weather, public=True))
    registry.register("weather_forecast", Widget(draw_forecast, public=True))
    registry.register("camera", Widget(
        render_camera, uses_video=True
    ))
    registry.register("slideshow", Widget(lambda canvas, rect, tile: canvas.slideshow(rect, tile)))
    registry.register("diagnostics", Widget(
        lambda canvas, rect, tile: canvas.diagnostics(rect)
    ))
    registry.register("countdown", Widget(lambda canvas, rect, tile: canvas.countdown(rect, tile), public=True))
    registry.register("label", Widget(lambda canvas, rect, tile: canvas.styled_text(
        rect, tile.settings.get("text", ""), tile.settings, wrap=True), public=True))
    registry.register("text", Widget(lambda canvas, rect, tile: canvas.announcement(rect, tile), public=True))
    return registry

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


def builtins(disabled=()):
    registry = Registry(disabled)
    registry.register("date", Widget(
        lambda canvas, rect, tile: canvas.part_text(rect, date_parts(tile.settings), tile.settings),
        public=True
    ))
    registry.register("clock", Widget(
        draw_clock, public=True
    ))
    registry.register("entity_status", Widget(lambda canvas, rect, tile: canvas.styled_text(
        rect, (tile.label or tile.settings["entity_id"]) + ": "
        + canvas.display.entity_state(tile.settings["entity_id"]), tile.settings)))
    registry.register("camera", Widget(
        render_camera, uses_video=True
    ))
    registry.register("diagnostics", Widget(
        lambda canvas, rect, tile: canvas.diagnostics(rect)
    ))
    registry.register("countdown", Widget(lambda canvas, rect, tile: canvas.countdown(rect, tile), public=True))
    registry.register("label", Widget(lambda canvas, rect, tile: canvas.styled_text(
        rect, tile.settings.get("text", ""), tile.settings), public=True))
    registry.register("text", Widget(lambda canvas, rect, tile: canvas.announcement(rect, tile), public=True))
    return registry

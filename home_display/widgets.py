"""Built-in modules and their privacy metadata."""
from dataclasses import dataclass
from .modules.clock import formatted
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


def builtins(disabled=()):
    registry = Registry(disabled)
    registry.register("clock", Widget(
        lambda canvas, rect, tile: canvas.clock(rect, formatted(tile.settings), tile.settings), public=True
    ))
    registry.register("camera", Widget(
        render_camera, uses_video=True
    ))
    registry.register("diagnostics", Widget(
        lambda canvas, rect, tile: canvas.diagnostics(rect)
    ))
    registry.register("countdown", Widget(lambda canvas, rect, tile: canvas.countdown(rect, tile), public=True))
    registry.register("text", Widget(lambda canvas, rect, tile: canvas.announcement(rect, tile), public=True))
    return registry

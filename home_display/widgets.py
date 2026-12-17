"""Built-in modules and their privacy metadata."""
from dataclasses import dataclass
from datetime import datetime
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


def builtins(disabled=()):
    registry = Registry(disabled)
    registry.register("clock", Widget(
        lambda canvas, rect, tile: canvas.clock(rect, datetime.now().astimezone()), public=True
    ))
    registry.register("camera", Widget(
        lambda canvas, rect, tile: canvas.camera(rect, tile), uses_video=True
    ))
    registry.register("diagnostics", Widget(
        lambda canvas, rect, tile: canvas.diagnostics(rect)
    ))
    return registry

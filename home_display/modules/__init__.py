"""First-party widget and service definitions."""
from dataclasses import dataclass
from importlib.util import find_spec

from .tv_cec import TV_ACTIONS


@dataclass(frozen=True)
class Module:
    widget: str | None = None
    python: tuple = ()
    packages: tuple = ()
    actions: tuple = ()

    def missing(self):
        return tuple(name for name in self.python if find_spec(name.split(".")[0]) is None or find_spec(name) is None)


DECK_MODELS = {
    "mini": ("Stream Deck Mini", 2, 3),
    "standard": ("Stream Deck / MK.2", 3, 5),
    "plus": ("Stream Deck +", 2, 4),
    "xl": ("Stream Deck XL", 4, 8),
}


LEGACY_WEB_MODULES = frozenset({"web_editor", "control_api"})


MODULES = {
    "web_editor": Module(),
    "control_api": Module(),
    "tv_cec": Module(packages=("v4l-utils",), actions=TV_ACTIONS),
    "entity_status": Module("entity_status"),
    "web_page": Module("web_page", ("PySide6.QtWebEngineWidgets",),
                       ("python3-pyside6.qtwebenginewidgets",)),
    "weather": Module("weather"),
    "weather_forecast": Module("weather_forecast"),
    "label": Module("label"),
    "slideshow": Module("slideshow"),
    "date": Module("date", packages=("tzdata",)),
    "clock": Module("clock", packages=("tzdata",)),
    "camera": Module("camera", ("gi",), (
        "python3-gi", "gir1.2-gstreamer-1.0", "gir1.2-gst-plugins-base-1.0",
        "gstreamer1.0-plugins-base", "gstreamer1.0-plugins-good", "gstreamer1.0-libav",
    ), actions=("camera.show", "camera.hide", "camera.pair")),
    "streamdeck": Module(None, ("StreamDeck", "PIL"), ("libhidapi-libusb0", "python3-pil", "python3-elgato-streamdeck")),
    "diagnostics": Module("diagnostics"),
    "countdown": Module("countdown", actions=(
        "countdown.start", "countdown.pause", "countdown.resume", "countdown.stop", "countdown.reset",
    )),
    "announcements": Module("text", actions=("announcement.show", "announcement.clear")),
}


def status(enabled, failures=None):
    failures = failures or {}
    return {
        name: {
            "available": True, "installed": not module.missing(), "enabled": name in enabled,
            "missing_dependencies": list(module.missing()), "os_packages": list(module.packages),
            "state": ("disabled" if name not in enabled else
                      "missing_dependencies" if module.missing() else
                      "failed" if name in failures else "running"),
            "error": failures.get(name),
        }
        for name, module in MODULES.items()
    }

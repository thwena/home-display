"""YAML validation and same-directory atomic replacement."""
import os
from dataclasses import dataclass
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.parse import urlsplit

from .model import Display, Tile
from .widgets import builtins


@dataclass(frozen=True)
class Config:
    display: Display
    sources: dict
    disabled: tuple
    gap: float
    release_delay: float
    controls: dict


def parse(document):
    import yaml

    try:
        raw = yaml.safe_load(document)
        if type(raw["version"]) is not int or raw["version"] != 1:
            raise ValueError("Expected configuration version 1")
        sources = raw.get("sources", {})
        for source, streams in sources.items():
            if not isinstance(source, str) or not source or "main" not in streams:
                raise ValueError("Each source requires an ID and a main stream")
            for quality, location in streams.items():
                url = urlsplit(location)
                if (quality not in {"main", "sub"} or url.scheme not in {"rtsp", "rtsps"}
                        or not url.hostname or "@" in url.netloc or url.query or url.fragment):
                    raise ValueError("Expected a credential-free RTSP or RTSPS URL")
        disabled = tuple(raw.get("disabled_modules", []))
        registry = builtins(disabled)
        if set(disabled) - registry.modules.keys() or "clock" in disabled:
            raise ValueError("Invalid disabled module")
        pages = {}
        for name, definitions in raw["pages"].items():
            if not isinstance(name, str) or not name or not isinstance(definitions, list):
                raise ValueError("Invalid page")
            tiles = []
            for definition in definitions:
                tile = Tile(**(definition | {"rect": tuple(definition["rect"])}))
                x, y, w, h = tile.rect
                if (not isinstance(tile.id, str) or not tile.id
                        or tile.kind not in registry.modules or not 0 <= x < 1 or not 0 <= y < 1
                        or not 0 < w <= 1 - x + 1e-9 or not 0 < h <= 1 - y + 1e-9
                        or tile.quality not in {"main", "sub", "auto"}
                        or tile.fit not in {"contain", "cover"}
                        or type(tile.layer) is not int or not isinstance(tile.label, str)
                        or (tile.kind == "camera" and tile.source not in sources)):
                    raise ValueError("Invalid widget")
                tiles.append(tile)
            if len({tile.id for tile in tiles}) != len(tiles):
                raise ValueError("Duplicate widget ID within page")
            pages[name] = tuple(tiles)
        default, lock_page = raw["default"], raw["lock_page"]
        if default == lock_page or default not in pages or lock_page not in pages:
            raise ValueError("Expected separate default and lock pages")
        if not pages[lock_page] or not all(registry.allows(tile.kind, True) for tile in pages[lock_page]):
            raise ValueError("Lock page accepts only public widgets")
        gap, delay = float(raw.get("gap", 8)), float(raw.get("release_delay", 3))
        if not 0 <= gap <= 80 or not 0 <= delay <= 60:
            raise ValueError("Invalid display gap or stream release delay")
        controls = raw.get("controls", {})
        for name, buttons in controls.items():
            if not isinstance(name, str) or not name or not isinstance(buttons, list) or not 1 <= len(buttons) <= 6:
                raise ValueError("Invalid control page")
            for button in buttons:
                action = button["action"]
                if (not isinstance(button["label"], str) or not 1 <= len(button["label"]) <= 32
                        or action not in {"select", "page", "auto", "pin", "lock", "diagnostics", "fullscreen"}
                        or action == "select" and (button.get("target") not in pages or button["target"] == lock_page)
                        or action == "page" and button.get("target") not in controls):
                    raise ValueError("Invalid button")
        if controls and "main" not in controls:
            raise ValueError("Control pages require a main page")
        return Config(Display(pages, default, lock_page), sources, disabled, gap, delay, controls)
    except (AttributeError, KeyError, TypeError, ValueError, yaml.YAMLError):
        raise ValueError("Invalid Home Display configuration") from None


def load(path):
    return parse(Path(path).read_text())


def atomic_write(path, contents):
    path = Path(path)
    with NamedTemporaryFile(dir=path.parent, delete=False) as pending:
        temporary = Path(pending.name)
        try:
            pending.write(contents)
            pending.flush()
            os.fsync(pending.fileno())
            os.replace(temporary, path)
        finally:
            temporary.unlink(missing_ok=True)


def save(path, document):
    cfg = parse(document)
    path = Path(path)
    if path.exists():
        atomic_write(path.with_suffix(path.suffix + ".bak"), path.read_bytes())
    atomic_write(path, document.encode())
    return cfg

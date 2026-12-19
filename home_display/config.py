"""YAML validation and same-directory atomic replacement."""
import os
from dataclasses import dataclass
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.parse import urlsplit

from .capabilities import EXPIRY_ACTIONS
from .model import Display, Tile
from .modules import DECK_MODELS, MODULES
from .modules.clock import validate as validate_appearance
from .modules.content import duration
from .outputs import Output
from .widgets import builtins


@dataclass(frozen=True)
class Config:
    display: Display
    sources: dict
    disabled: tuple
    gap: float
    release_delay: float
    controls: dict
    output: Output


def validate_announcement_action(step):
    if step["action"] != "announcement.show":
        return
    if "text" in step and (not isinstance(step["text"], str) or not 1 <= len(step["text"]) <= 4096):
        raise ValueError("Invalid announcement text")
    if step.get("expires") is not None:
        duration(step["expires"])


def parse(document, *, allow_legacy_ids=False):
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
        if set(disabled) - MODULES.keys():
            raise ValueError("Invalid disabled module")
        pages = {}
        widget_ids = set()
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
                if not isinstance(tile.settings, dict):
                    raise ValueError("Invalid widget settings")
                validate_appearance(tile.settings)
                if "all_pages" in tile.settings and (
                    tile.kind not in {"text", "countdown"} or type(tile.settings["all_pages"]) is not bool
                    or (tile.global_overlay and name == raw.get("lock_page"))
                ):
                    raise ValueError("Global overlays require an unlocked source page")
                if "show_when_locked" in tile.settings and (
                    tile.kind not in {"text", "countdown"} or type(tile.settings["show_when_locked"]) is not bool
                    or (tile.settings["show_when_locked"] and not tile.global_overlay)
                ):
                    raise ValueError("Lock-screen visibility requires a global overlay")
                if tile.kind == "countdown":
                    if "expiry_seconds" in tile.settings:
                        duration(tile.settings["expiry_seconds"])
                    if "expiry_text" in tile.settings and (
                        not isinstance(tile.settings["expiry_text"], str) or len(tile.settings["expiry_text"]) > 4096
                    ):
                        raise ValueError("Invalid countdown announcement text")
                    if "duration" in tile.settings:
                        duration(tile.settings["duration"])
                    for warning in tile.settings.get("warnings", ()):
                        duration(warning["seconds"])
                        validate_appearance({"foreground": warning["color"]})
                    if tile.settings.get("on_expiry", "zero") not in {"zero", "hide"}:
                        raise ValueError("Invalid expiry behavior")
                if not allow_legacy_ids and (
                    tile.id in widget_ids or tile.id != tile.id.strip() or len(tile.id) > 120
                    or any(ord(ch) < 32 or ord(ch) == 127 for ch in tile.id)
                ):
                    raise ValueError("Invalid or duplicate widget ID")
                widget_ids.add(tile.id)
                tiles.append(tile)
            if len({tile.id for tile in tiles}) != len(tiles):
                raise ValueError("Duplicate widget ID within page")
            pages[name] = tuple(tiles)
        if allow_legacy_ids:
            # Even a legacy layout must never share a global overlay ID with a lock widget.
            from collections import Counter
            counts = Counter(tile.id for tiles in pages.values() for tile in tiles)
            if any(counts[t.id] > 1 for tiles in pages.values() for t in tiles if t.global_overlay):
                raise ValueError("Global overlay ID must be unique")
        default, lock_page = raw["default"], raw.get("lock_page")
        if default == lock_page or default not in pages or lock_page is not None and lock_page not in pages:
            raise ValueError("Invalid default or lock page")
        if lock_page is not None and (
            not pages[lock_page] or not all(registry.modules[tile.kind].public for tile in pages[lock_page])
        ):
            raise ValueError("Lock page accepts only public widgets")
        expiry_targets = {tile.id for name, tiles in pages.items() if name != lock_page
                          for tile in tiles if tile.global_announcement and not tile.settings.get("show_when_locked")}
        action_targets = {(tile.kind, tile.id): tile for name, tiles in pages.items() if name != lock_page
                          for tile in tiles}
        for name, tiles in pages.items():
            for tile in tiles:
                if "expiry_actions" in tile.settings:
                    steps = tile.settings["expiry_actions"]
                    if (tile.kind != "countdown" or name == lock_page or not isinstance(steps, list)
                            or len(steps) > 8):
                        raise ValueError("Expiry actions require an unlocked countdown and at most eight actions")
                    for step in steps:
                        if not isinstance(step, dict) or step.get("action") not in EXPIRY_ACTIONS:
                            raise ValueError("Invalid countdown expiry action")
                        action, target = step["action"], step.get("target")
                        if action == "select":
                            if target not in pages or target == lock_page:
                                raise ValueError("Countdown expiry must select an unlocked layout")
                            if step.get("duration") is not None:
                                duration(step["duration"])
                        elif action.startswith("announcement."):
                            if ("text", target) not in action_targets:
                                raise ValueError("Countdown expiry requires an announcement widget")
                            validate_announcement_action(step)
                        elif action.startswith("countdown."):
                            target_tile = action_targets.get(("countdown", target))
                            if target_tile is None:
                                raise ValueError("Countdown expiry requires a countdown widget")
                            if action == "countdown.start":
                                duration(target_tile.settings.get("duration"))
                if "expiry_announcement" in tile.settings and (
                    tile.kind != "countdown" or tile.settings["expiry_announcement"] not in expiry_targets
                ):
                    raise ValueError("Countdown expiry requires an unlocked-pages announcement")
                target = tile.settings.get("return_layout")
                if target is not None and (target == lock_page or target not in pages):
                    raise ValueError("Unknown return layout")
        used = {tile.kind for tiles in pages.values() for tile in tiles}
        desired = raw.get("modules")
        if desired is None:
            desired = [name for name, module in MODULES.items() if module.widget in used or
                       name == "camera" and sources or name == "diagnostics"]
        if not isinstance(desired, list) or set(desired) - MODULES.keys():
            raise ValueError("Invalid enabled modules")
        enabled = frozenset(desired) - set(disabled)
        privacy = lock_page is not None or any(
            not registry.modules[tile.kind].public and tile.kind != "diagnostics"
            for tiles in pages.values() for tile in tiles
        )
        disabled = tuple(name for name, module in MODULES.items()
                         if name not in enabled and module.widget)
        disabled = tuple(MODULES[name].widget for name in disabled)
        gap, delay = float(raw.get("gap", 8)), float(raw.get("release_delay", 3))
        if not 0 <= gap <= 80 or not 0 <= delay <= 60:
            raise ValueError("Invalid display gap or stream release delay")
        deck_model = raw.get("deck_model")
        if deck_model is not None and deck_model not in DECK_MODELS:
            raise ValueError("Invalid Stream Deck model")
        _, deck_rows, deck_columns = DECK_MODELS[deck_model] if deck_model else ("", 2, 3)
        controls = raw.get("controls", {})
        deck_dials = raw.get("deck_dials", {})
        if deck_dials and deck_model != "plus":
            raise ValueError("Dial mappings require a Stream Deck +")
        dial_actions = []
        for name, dials in deck_dials.items():
            if name not in controls or not isinstance(dials, dict):
                raise ValueError("Invalid dial page")
            for index, dial in dials.items():
                if index not in ("1", "2", "3", "4") or not isinstance(dial, dict):
                    raise ValueError("Invalid dial slot")
                label = dial["label"]
                if not isinstance(label, str) or not 1 <= len(label) <= 32:
                    raise ValueError("Invalid dial label")
                events = set(dial) - {"label"}
                if not events or events - {"left", "right", "press"}:
                    raise ValueError("Invalid dial events")
                dial_actions.extend(dict(dial[event], label=label) for event in events)
        for name, buttons in controls.items():
            if not isinstance(name, str) or not name or not isinstance(buttons, list) or not 1 <= len(buttons) <= deck_rows * deck_columns:
                raise ValueError("Invalid control page")
        actions = list(dial_actions)
        for buttons in controls.values():
            for button in buttons:
                validate_appearance({key: button[key] for key in ("foreground", "background") if key in button})
                font_size = button.get("font_size", 18)
                if type(font_size) is not int or not 8 <= font_size <= 48:
                    raise ValueError("Invalid key font size")
                following = button.get("then", [])
                if not isinstance(following, list) or len(following) > 7:
                    raise ValueError("A key supports up to eight actions")
                actions.append(button)
                for step in following:
                    if not isinstance(step, dict) or "then" in step:
                        raise ValueError("Invalid key action step")
                    actions.append(dict(step, label=button["label"]))
        for button in actions:
            action = button["action"]
            validate_announcement_action(button)
            if action == "select" and button.get("duration") is not None:
                duration(button["duration"])
            if (not isinstance(button["label"], str) or not 1 <= len(button["label"]) <= 32
                    or action not in {"select", "page", "auto", "pin", "lock", "diagnostics", "fullscreen", "blank",
                                   "restore", *MODULES["countdown"].actions, *MODULES["announcements"].actions}
                    or action == "select" and (button.get("target") not in pages or button["target"] == lock_page)
                    or action == "page" and button.get("target") not in controls
                    or "." in action and not any(
                        tile.id == button.get("target")
                        and tile.kind == ("countdown" if action.startswith("countdown.") else "text")
                        for tiles in pages.values() for tile in tiles
                    )):
                raise ValueError("Invalid button")
        if controls and "main" not in controls:
            raise ValueError("Control pages require a main page")
        output = Output(**raw.get("output", {}))
        return Config(Display(pages, default, lock_page, privacy=privacy, enabled=enabled, deck_model=deck_model,
                              deck_dials=deck_dials),
                      sources, disabled, gap, delay, controls, output)
    except (AttributeError, KeyError, TypeError, ValueError, yaml.YAMLError):
        raise ValueError("Invalid Home Display configuration") from None


def load(path, *, allow_legacy_ids=False):
    return parse(Path(path).read_text(), allow_legacy_ids=allow_legacy_ids)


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

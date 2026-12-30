"""YAML validation and same-directory atomic replacement."""
import os
import re
from dataclasses import dataclass
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.parse import urlsplit

from .backgrounds import validated_backgrounds
from .capabilities import DISPLAY_ACTIONS, EXPIRY_ACTIONS
from .model import DEFAULT_SLEEP_LOCK_SECONDS, Display, Tile
from .modules import DECK_MODELS, LEGACY_WEB_MODULES, MODULES, TV_ACTIONS
from .modules.clock import validate as validate_appearance
from .modules.content import duration
from .modules.slideshow import validate as validate_slideshow
from .outputs import Output
from .widgets import ENTITY_ICONS, builtins


@dataclass(frozen=True)
class Config:
    display: Display
    sources: dict
    disabled: tuple
    gap: float
    release_delay: float
    controls: dict
    output: Output
    camera_quality: str = "widget"
    keep_camera_streams_loaded: bool = False


class LayoutValidationError(ValueError):
    """A validation error with a message safe to display in the editor."""

    def __init__(self, detail):
        super().__init__("Invalid Home Display configuration")
        self.detail = detail


def validate_announcement_action(step):
    if step["action"] != "announcement.show":
        return
    if "text" in step and (not isinstance(step["text"], str) or not 1 <= len(step["text"]) <= 4096):
        raise LayoutValidationError("Invalid announcement text")
    if step.get("expires") is not None:
        duration(step["expires"])


def parse(document, *, allow_legacy_ids=False):
    import yaml

    try:
        raw = yaml.safe_load(document)
        if type(raw["version"]) is not int or raw["version"] != 1:
            raise LayoutValidationError("Expected configuration version 1")
        sources = raw.get("sources", {})
        for source, streams in sources.items():
            if not isinstance(source, str) or not source or "main" not in streams:
                raise LayoutValidationError("Each source requires an ID and a main stream")
            for quality, location in streams.items():
                if quality == "credential_id":
                    if not isinstance(location, str) or not location.strip() or location != location.strip():
                        raise LayoutValidationError("Camera credential ID must be non-empty text without surrounding spaces")
                    continue
                url = urlsplit(location)
                if (quality not in {"main", "sub"} or url.scheme not in {"rtsp", "rtsps"}
                        or not url.hostname or "@" in url.netloc or url.query or url.fragment):
                    raise LayoutValidationError("Expected a credential-free RTSP or RTSPS URL")
        disabled = tuple(raw.get("disabled_modules", []))
        registry = builtins(disabled)
        if set(disabled) - MODULES.keys():
            raise LayoutValidationError("Invalid disabled module")
        pages = {}
        widget_ids = set()
        for name, definitions in raw["pages"].items():
            if not isinstance(name, str) or not name or not isinstance(definitions, list):
                raise LayoutValidationError("Invalid page")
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
                    raise LayoutValidationError("Invalid widget")
                if not isinstance(tile.settings, dict):
                    raise LayoutValidationError("Invalid widget settings")
                if tile.kind == "web_page":
                    address = tile.settings.get("url")
                    if (not isinstance(address, str) or len(address) > 2048
                            or "\\" in address
                            or any(char.isspace() or ord(char) < 32 for char in address)):
                        raise LayoutValidationError("Web page requires a valid HTTPS URL")
                    url = urlsplit(address)
                    if (url.scheme != "https" or not url.hostname or url.username is not None
                            or url.password is not None):
                        raise LayoutValidationError("Web page requires a credential-free HTTPS URL")
                    if type(tile.settings.get("keep_loaded", True)) is not bool:
                        raise LayoutValidationError("Keep web page loaded must be a checkbox setting")
                    if type(tile.settings.get("keep_cameras_loaded", False)) is not bool:
                        raise LayoutValidationError("Keep cameras loaded must be a checkbox setting")
                if tile.kind == "slideshow":
                    try:
                        validate_slideshow(tile.settings)
                    except ValueError as exc:
                        raise LayoutValidationError(str(exc)) from exc
                if "show_by_default" in tile.settings and (
                    tile.kind != "camera" or type(tile.settings["show_by_default"]) is not bool
                ):
                    raise LayoutValidationError("Show camera by default must be a checkbox setting on a camera")
                if "flash" in tile.settings and (
                    tile.kind != "text" or type(tile.settings["flash"]) is not bool
                ):
                    raise LayoutValidationError("Flash must be a checkbox setting on an announcement")
                if "flash_speed" in tile.settings:
                    speed = tile.settings["flash_speed"]
                    if tile.kind != "text" or type(speed) not in (int, float) or speed not in (0.5, 1, 2):
                        raise LayoutValidationError("Announcement flash speed must be 0.5, 1, or 2 flashes per second")
                if tile.kind == "entity_status":
                    entity_id = tile.settings.get("entity_id", "")
                    if (not isinstance(entity_id, str) or len(entity_id) > 255
                            or not re.fullmatch(r"[a-z0-9_]+\.[a-z0-9_]+", entity_id)):
                        raise LayoutValidationError("An entity status widget requires a Home Assistant entity ID")
                    icon = tile.settings.get("icon", "auto")
                    if icon not in ("auto", "text", *ENTITY_ICONS):
                        raise LayoutValidationError("Invalid entity status icon")
                    if type(tile.settings.get("show_state", True)) is not bool:
                        raise LayoutValidationError("Show state text must be a checkbox setting")
                if tile.kind in {"weather", "weather_forecast"}:
                    entity_id = tile.settings.get("entity_id", "")
                    if (not isinstance(entity_id, str) or len(entity_id) > 255
                            or not re.fullmatch(r"weather\.[a-z0-9_]+", entity_id)):
                        raise LayoutValidationError("A weather widget requires a Home Assistant weather entity ID")
                validate_appearance(tile.settings)
                if "all_pages" in tile.settings and (
                    tile.kind not in {"text", "countdown", "camera"} or type(tile.settings["all_pages"]) is not bool
                    or (tile.global_overlay and name == raw.get("lock_page"))
                ):
                    raise LayoutValidationError("Global overlays require an unlocked source page")
                if "emphasis_group" in tile.settings:
                    group = tile.settings["emphasis_group"]
                    if (tile.kind != "camera" or not tile.global_overlay
                            or not isinstance(group, str) or not re.fullmatch(r"[a-z0-9_-]{1,64}", group)):
                        raise LayoutValidationError("Camera emphasis groups require an all-pages camera and a group ID")
                if "show_when_locked" in tile.settings and (
                    tile.kind not in {"text", "countdown"} or type(tile.settings["show_when_locked"]) is not bool
                    or (tile.settings["show_when_locked"] and not tile.global_overlay)
                ):
                    raise LayoutValidationError("Lock-screen visibility requires a global overlay")
                if tile.kind == "countdown":
                    if "expiry_seconds" in tile.settings:
                        duration(tile.settings["expiry_seconds"])
                    if "expiry_text" in tile.settings and (
                        not isinstance(tile.settings["expiry_text"], str) or len(tile.settings["expiry_text"]) > 4096
                    ):
                        raise LayoutValidationError("Invalid countdown announcement text")
                    if "duration" in tile.settings:
                        duration(tile.settings["duration"])
                    for warning in tile.settings.get("warnings", ()):
                        duration(warning["seconds"])
                        validate_appearance({"foreground": warning["color"]})
                    if tile.settings.get("on_expiry", "zero") not in {"zero", "hide"}:
                        raise LayoutValidationError("Invalid expiry behavior")
                if not allow_legacy_ids and (
                    tile.id in widget_ids or tile.id != tile.id.strip() or len(tile.id) > 120
                    or any(ord(ch) < 32 or ord(ch) == 127 for ch in tile.id)
                ):
                    raise LayoutValidationError("Invalid or duplicate widget ID")
                widget_ids.add(tile.id)
                tiles.append(tile)
            if len({tile.id for tile in tiles}) != len(tiles):
                raise LayoutValidationError("Duplicate widget ID within page")
            pages[name] = tuple(tiles)
        if allow_legacy_ids:
            # Even a legacy layout must never share a global overlay ID with a lock widget.
            from collections import Counter
            counts = Counter(tile.id for tiles in pages.values() for tile in tiles)
            if any(counts[t.id] > 1 for tiles in pages.values() for t in tiles if t.global_overlay):
                raise LayoutValidationError("Global overlay ID must be unique")
        default, lock_page = raw["default"], raw.get("lock_page")
        if default == lock_page or default not in pages or lock_page is not None and lock_page not in pages:
            raise LayoutValidationError("Invalid default or lock page")
        if lock_page is not None and (
            not pages[lock_page] or not all(registry.modules[tile.kind].public for tile in pages[lock_page])
        ):
            raise LayoutValidationError("Lock page accepts only public widgets")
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
                        raise LayoutValidationError("Expiry actions require an unlocked countdown and at most eight actions")
                    for step in steps:
                        if not isinstance(step, dict) or step.get("action") not in EXPIRY_ACTIONS:
                            raise LayoutValidationError("Invalid countdown expiry action")
                        action, target = step["action"], step.get("target")
                        if action == "wait":
                            duration(step.get("seconds"))
                        elif action == "select":
                            if target not in pages or target == lock_page:
                                raise LayoutValidationError("Countdown expiry must select an unlocked layout")
                            if step.get("duration") is not None:
                                duration(step["duration"])
                        elif action.startswith("announcement."):
                            if ("text", target) not in action_targets:
                                raise LayoutValidationError("Countdown expiry requires an announcement widget")
                            validate_announcement_action(step)
                        elif action.startswith("countdown."):
                            target_tile = action_targets.get(("countdown", target))
                            if target_tile is None:
                                raise LayoutValidationError("Countdown expiry requires a countdown widget")
                            if action == "countdown.start":
                                duration(target_tile.settings.get("duration"))
                if "expiry_announcement" in tile.settings and (
                    tile.kind != "countdown" or tile.settings["expiry_announcement"] not in expiry_targets
                ):
                    raise LayoutValidationError("Countdown expiry requires an unlocked-pages announcement")
                target = tile.settings.get("return_layout")
                if target is not None and (target == lock_page or target not in pages):
                    raise LayoutValidationError("Unknown return layout")
        used = {tile.kind for tiles in pages.values() for tile in tiles}
        desired = raw.get("modules")
        if desired is None:
            desired = [name for name, module in MODULES.items() if module.widget in used or
                       name == "camera" and sources or name == "diagnostics" or
                       name == "streamdeck" and raw.get("deck_model")]
        if not isinstance(desired, list) or set(desired) - MODULES.keys():
            raise LayoutValidationError("Invalid enabled modules")
        enabled = (frozenset(desired) | LEGACY_WEB_MODULES) - set(disabled)
        privacy = lock_page is not None or any(
            not registry.modules[tile.kind].public and tile.kind != "diagnostics"
            for tiles in pages.values() for tile in tiles
        )
        disabled = tuple(name for name, module in MODULES.items()
                         if name not in enabled and module.widget)
        disabled = tuple(MODULES[name].widget for name in disabled)
        gap, delay = float(raw.get("gap", 8)), float(raw.get("release_delay", 3))
        if not 0 <= gap <= 80 or not 0 <= delay <= 60:
            raise LayoutValidationError("Invalid display gap or stream release delay")
        deck_model = raw.get("deck_model")
        if deck_model is not None and deck_model not in DECK_MODELS:
            raise LayoutValidationError("Invalid Stream Deck model")
        _, deck_rows, deck_columns = DECK_MODELS[deck_model] if deck_model else ("", 2, 3)
        controls = raw.get("controls", {})
        deck_dials = raw.get("deck_dials", {})
        if deck_dials and deck_model != "plus":
            raise LayoutValidationError("Dial mappings require a Stream Deck +")
        actions = []

        def add_sequence(control, spec):
            following = spec.get("then", [])
            if not isinstance(following, list) or len(following) > 7:
                raise LayoutValidationError("A Stream Deck control supports up to eight actions")
            for index, step in enumerate((spec, *following), start=1):
                if not isinstance(step, dict) or (index > 1 and "then" in step):
                    raise LayoutValidationError("Invalid Stream Deck action step")
                if step.get("action") == "wait":
                    try:
                        duration(step.get("seconds"))
                    except ValueError:
                        raise LayoutValidationError(f"{control}, action {index} requires a wait above 0 and at most 86400 seconds.") from None
                else:
                    actions.append((f"{control}, action {index}", dict(step, label=spec["label"])))
        for name, dials in deck_dials.items():
            if name not in controls or not isinstance(dials, dict):
                raise LayoutValidationError("Invalid dial page")
            for index, dial in dials.items():
                if index not in ("1", "2", "3", "4") or not isinstance(dial, dict):
                    raise LayoutValidationError("Invalid dial slot")
                label = dial["label"]
                if not isinstance(label, str) or not 1 <= len(label) <= 32:
                    raise LayoutValidationError("Invalid dial label")
                events = set(dial) - {"label"}
                if not events or events - {"left", "right", "press"}:
                    raise LayoutValidationError("Invalid dial events")
                for event in sorted(events):
                    add_sequence(f"Stream Deck page {name!r}, dial {index} ({label!r}), {event}",
                                 dict(dial[event], label=label))
        for name, buttons in controls.items():
            if not isinstance(name, str) or not name or not isinstance(buttons, list) or not 1 <= len(buttons) <= deck_rows * deck_columns:
                raise LayoutValidationError("Invalid control page")
        for name, buttons in controls.items():
            for index, button in enumerate(buttons, start=1):
                control = f"Stream Deck page {name!r}, button {index} ({button['label']!r})"
                validate_appearance({key: button[key] for key in ("foreground", "background") if key in button})
                font_size = button.get("font_size", 18)
                if type(font_size) is not int or not 8 <= font_size <= 48:
                    raise LayoutValidationError("Invalid key font size")
                add_sequence(control, button)
        widget_actions = {action: MODULES[name].widget
                          for name in ("camera", "countdown", "announcements") for action in MODULES[name].actions}
        for control, button in actions:
            action = button["action"]
            if action == "select" and lock_page is not None and button.get("target") == lock_page:
                raise LayoutValidationError(f"{control} selects the lock page {lock_page!r}. Use the lock action instead.")
            validate_announcement_action(button)
            if action == "select" and button.get("duration") is not None:
                duration(button["duration"])
            if (not isinstance(button["label"], str) or not 1 <= len(button["label"]) <= 32
                    or action not in {"select", "page", "auto", "pin", "lock", "diagnostics", "fullscreen", "blank",
                                   "restore", *DISPLAY_ACTIONS, *TV_ACTIONS, *widget_actions}
                    or action == "select" and button.get("target") not in pages
                    or action == "page" and button.get("target") not in controls
                    or action in widget_actions and not any(
                        tile.id == button.get("target")
                        and tile.kind == widget_actions.get(action)
                        for tiles in pages.values() for tile in tiles
                    )):
                raise LayoutValidationError(f"{control} has an invalid action, label, or target.")
        if controls and "main" not in controls:
            raise LayoutValidationError("Control pages require a main page")
        sleep_lock_seconds = raw.get("sleep_lock_seconds", DEFAULT_SLEEP_LOCK_SECONDS)
        if type(sleep_lock_seconds) is not int or not 0 <= sleep_lock_seconds <= 86400:
            raise LayoutValidationError("Lock after display disable must be 0 to 86400 seconds")
        cec_device = raw.get("cec_device", "/dev/cec0")
        if not isinstance(cec_device, str) or not re.fullmatch(r"/dev/cec[0-9]{1,3}", cec_device):
            raise LayoutValidationError("CEC device must be a device path such as /dev/cec0")
        try:
            backgrounds = validated_backgrounds(raw.get("backgrounds", {}), pages)
        except ValueError as error:
            raise LayoutValidationError(str(error)) from None
        show_on_screen_controls = raw.get("show_on_screen_controls", True)
        if type(show_on_screen_controls) is not bool:
            raise LayoutValidationError("Show on-screen controls must be a checkbox setting")
        live_preview = raw.get("live_preview", False)
        if type(live_preview) is not bool:
            raise LayoutValidationError("Live output preview must be true or false")
        remote_unlock = raw.get("remote_unlock", False)
        if type(remote_unlock) is not bool:
            raise LayoutValidationError("Remote unlock must be true or false")
        camera_quality = raw.get("camera_quality", "widget")
        if camera_quality not in ("widget", "main", "sub"):
            raise LayoutValidationError("Camera quality must be widget, main or sub")
        keep_camera_streams_loaded = raw.get("keep_camera_streams_loaded", False)
        if type(keep_camera_streams_loaded) is not bool:
            raise LayoutValidationError("Keep camera streams loaded must be true or false")
        rotation = raw.get("layout_rotation", [])
        if not isinstance(rotation, list):
            raise LayoutValidationError("Layout rotation must be a list")
        for step in rotation:
            if (not isinstance(step, dict) or set(step) != {"layout", "seconds"}
                    or not isinstance(step["layout"], str) or step["layout"] not in pages
                    or step["layout"] == lock_page or type(step["seconds"]) is not int
                    or not 1 <= step["seconds"] <= 86400):
                raise LayoutValidationError("Each rotation step requires an unlocked layout and 1 to 86400 seconds")
        output = Output(**raw.get("output", {}))
        return Config(Display(pages, default, lock_page, privacy=privacy, enabled=enabled, deck_model=deck_model,
                              deck_dials=deck_dials, web_editor="web_editor" in enabled,
                              control_api="control_api" in enabled, sleep_lock_seconds=sleep_lock_seconds,
                              remote_unlock=remote_unlock, cec_device=cec_device,
                              backgrounds=backgrounds, live_preview=live_preview,
                              show_on_screen_controls=show_on_screen_controls,
                              layout_rotation=tuple((step['layout'], step['seconds']) for step in rotation)),
                      sources, disabled, gap, delay, controls, output, camera_quality, keep_camera_streams_loaded)
    except LayoutValidationError:
        raise
    except yaml.YAMLError as error:
        mark = getattr(error, "problem_mark", None)
        detail = f"Invalid YAML at line {mark.line + 1}, column {mark.column + 1}." if mark else "Invalid YAML."
        raise LayoutValidationError(detail) from None
    except (AttributeError, KeyError, TypeError, ValueError):
        raise LayoutValidationError("Check the configuration structure and field values.") from None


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

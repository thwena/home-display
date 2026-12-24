"""Capabilities and module commands shared by local and remote controls."""
from .modules import MODULES, TV_ACTIONS
from .modules.tv_cec import CecError, send


DISPLAY_ACTIONS = ("display.enable", "display.disable")
EXPIRY_ACTIONS = frozenset({"select", "auto", "lock", "wait", *DISPLAY_ACTIONS, *TV_ACTIONS, *MODULES["announcements"].actions,
                            *MODULES["countdown"].actions})


def capabilities(display):
    actions = ["select", "pin", "auto", "blank", "restore", *DISPLAY_ACTIONS]
    if display.privacy:
        actions.append("lock")
    if not display.enabled or "diagnostics" in display.enabled:
        actions.append("diagnostics")
    widgets = {}
    for name in sorted(display.enabled):
        module = MODULES[name]
        if name not in display.module_failures:
            actions.extend(module.actions)
        if module.widget and module.actions and name not in display.module_failures:
            widgets[name] = sorted({tile.id for page, tiles in display.pages.items()
                                    if page != display.lock_page for tile in tiles
                                    if tile.kind == module.widget})
    return {"display_id": "default", "actions": actions, "widgets": widgets,
            "layouts": [page for page in display.pages if page != display.lock_page]}


def apply_content(display, action, target, seconds, text, expires, *, fallback_text=None):
    module = {"camera": "camera", "countdown": "countdown", "announcement": "announcements"}.get(
        action.partition(".")[0]
    )
    caps = capabilities(display)
    if action == "camera.hide" and target == "all-emphasis" and action in caps["actions"]:
        for page, tiles in display.pages.items():
            if page == display.lock_page:
                continue
            for tile in tiles:
                if tile.kind == "camera" and (tile.global_overlay or tile.settings.get("emphasis_group")):
                    display.camera_visibility[tile.id] = False
        return
    if action not in caps["actions"] or target not in caps["widgets"].get(module, ()):
        raise ValueError("Unsupported widget action")
    if module == "camera":
        if action == "camera.show":
            cameras = [tile for tiles in display.pages.values() for tile in tiles if tile.kind == "camera"]
            selected = next(tile for tile in cameras if tile.id == target)
            group = selected.settings.get("emphasis_group")
            if group:
                for tile in cameras:
                    if tile.id != target and tile.settings.get("emphasis_group") == group:
                        display.camera_visibility[tile.id] = False
        display.camera_visibility[target] = action == "camera.show"
        return
    candidates = [tile for tile in display.pages[display.page()] if tile.id == target]
    candidates.extend(tile for tiles in display.pages.values() for tile in tiles if tile.id == target)
    tile = next(tile for tile in candidates if tile.kind == MODULES[module].widget)
    if action == "announcement.show" and text is None and fallback_text is not None:
        text = tile.settings.get("text") or fallback_text
    display.content.action(
        action, target, seconds=seconds if seconds is not None else tile.settings.get("duration"),
        text=text, expires=expires, return_layout=tile.settings.get("return_layout"),
        hide_on_expiry=tile.settings.get("on_expiry") == "hide",
    )
    if action in {"countdown.start", "countdown.reset"} and tile.settings.get("return_layout"):
        display.track_countdown_view(target)


def apply_display_action(display, action):
    if action == "display.disable":
        display.disable_display()
    else:
        display.enable_display()


def apply_tv_action(display, action):
    if "tv_cec" not in display.enabled:
        raise CecError("The HDMI-CEC module is disabled")
    send(action, display.cec_device)


def apply_expiry_action(display, step):
    action = step["action"]
    if action == "select":
        display.requests.pop("local-manual", None)
        display.select("local-manual", step["target"], duration=step.get("duration"))
    elif action == "auto":
        display.resume()
    elif action == "lock":
        display.lock()
    elif action in DISPLAY_ACTIONS:
        apply_display_action(display, action)
    elif action in TV_ACTIONS:
        apply_tv_action(display, action)
    elif action.startswith("announcement."):
        apply_content(display, action, step["target"], None, step.get("text"), step.get("expires"),
                      fallback_text="Countdown complete")
    else:
        apply_content(display, action, step["target"], None, None, None)

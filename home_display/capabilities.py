"""Capabilities and module commands shared by local and remote controls."""
from .modules import MODULES


def capabilities(display):
    actions = ["select", "pin", "auto", "blank", "restore"]
    if display.privacy:
        actions.append("lock")
    if not display.enabled or "diagnostics" in display.enabled:
        actions.append("diagnostics")
    widgets = {}
    for name in sorted(display.enabled):
        module = MODULES[name]
        if name not in display.module_failures:
            actions.extend(module.actions)
        if module.actions and name not in display.module_failures:
            widgets[name] = sorted({tile.id for page, tiles in display.pages.items()
                                    if page != display.lock_page for tile in tiles
                                    if tile.kind == module.widget})
    return {"display_id": "default", "actions": actions, "widgets": widgets,
            "layouts": [page for page in display.pages if page != display.lock_page]}


def apply_content(display, action, target, seconds, text, expires):
    module = "countdown" if action.startswith("countdown.") else "announcements"
    caps = capabilities(display)
    if action not in caps["actions"] or target not in caps["widgets"].get(module, ()):
        raise ValueError("Unsupported widget action")
    candidates = [tile for tile in display.pages[display.page()] if tile.id == target]
    candidates.extend(tile for tiles in display.pages.values() for tile in tiles if tile.id == target)
    tile = next(tile for tile in candidates if tile.kind == MODULES[module].widget)
    display.content.action(
        action, target, seconds=seconds if seconds is not None else tile.settings.get("duration"),
        text=text, expires=expires, return_layout=tile.settings.get("return_layout"),
        hide_on_expiry=tile.settings.get("on_expiry") == "hide",
    )
    if action in {"countdown.start", "countdown.reset"} and tile.settings.get("return_layout"):
        display.track_countdown_view(target)

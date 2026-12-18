"""Offline clock formatting and shared text appearance validation."""
from datetime import datetime
from math import isfinite
import re
from zoneinfo import ZoneInfo


HANDS = ("hour", "minute", "second")


def hand_dimensions(settings):
    """Return each hand's length and thickness as fractions of the dial radius."""
    classic = settings.get("face") == "classic"
    lengths = (49, 72, 79) if classic else (50, 72, 84)
    widths = (.075, .045, .018) if classic else (.045, .028, .012)
    return tuple((settings.get(f"{name}_length_percent", length) / 100,
                  width * (settings.get(f"{name}_thickness_percent", 100) / 100))
                 for name, length, width in zip(HANDS, lengths, widths))


def validate(settings):
    for hand in HANDS:
        for prop, low, high in (("length", 10, 90), ("thickness", 25, 200)):
            key = f"{hand}_{prop}_percent"
            if key in settings:
                value = settings[key]
                if type(value) not in (int, float) or not low <= value <= high:
                    raise ValueError(f"{key} must be between {low} and {high}")
    for key in ("foreground", "background", "hour_color", "minute_color", "second_color"):
        if key in settings and not re.fullmatch(r"#[0-9a-fA-F]{6}", settings[key]):
            raise ValueError("Colors must use six hexadecimal digits")
    for key, minimum, maximum in (("brightness", 0, 1), ("size", 10, 2000)):
        if key in settings:
            value = settings[key]
            if type(value) not in (int, float) or not isfinite(value) or not minimum <= value <= maximum:
                raise ValueError("Invalid text appearance")
    if settings.get("alignment", "center") not in {"left", "center", "right"}:
        raise ValueError("Invalid alignment")
    for key in ("font", "text"):
        if key in settings and (not isinstance(settings[key], str) or len(settings[key]) > 4096):
            raise ValueError("Invalid text setting")
    for key in ("seconds", "date"):
        if key in settings and type(settings[key]) is not bool:
            raise ValueError("Expected a boolean")
    if "size_percent" in settings:
        value = settings["size_percent"]
        if type(value) not in (int, float) or not isfinite(value) or not 1 <= value <= 100:
            raise ValueError("Clock size_percent must be between 1 and 100")
    if settings.get("hand_style", "bars") not in ("bars", "spade", "diamond"):
        raise ValueError("Unknown analog clock hand style")
    if settings.get("face", "ticks") not in ("ticks", "numbers", "railway", "minimal", "classic",
                                            "quarter-numbers", "quarter-diamonds"):
        raise ValueError("Unknown analog clock face")
    if settings.get("style", "digital") not in ("digital", "analog"):
        raise ValueError("Clock style must be digital or analog")
    if settings.get("format", 24) not in (12, 24):
        raise ValueError("Clock format must be 12 or 24")
    if "timezone" in settings:
        try:
            ZoneInfo(settings["timezone"])
        except (KeyError, TypeError) as exc:
            raise ValueError("Unknown timezone") from exc


def local_time(settings, now=None):
    zone = ZoneInfo(settings["timezone"]) if "timezone" in settings else None
    return datetime.now(zone).astimezone(zone) if now is None else now.astimezone(zone)


def formatted(settings, now=None):
    now = local_time(settings, now)
    twelve = settings.get("format") == 12
    pattern = "%I:%M" if twelve else "%H:%M"
    pattern += ":%S" if settings.get("seconds") else ""
    pattern += " %p" if twelve else ""
    text = now.strftime(pattern)
    return (text.lstrip("0") if twelve else text,
            now.strftime("%A, %B %d") if settings.get("date", True) else "")


def analog(settings, now=None):
    now = local_time(settings, now)
    hands = (now.hour * 30 + now.minute / 2, now.minute * 6 + now.second / 10)
    if settings.get("seconds"):
        hands += (now.second * 6,)
    return hands, now.strftime("%A, %B %d") if settings.get("date", True) else ""

"""Offline clock formatting and shared text appearance validation."""
from datetime import datetime
from math import isfinite
import re
from zoneinfo import ZoneInfo


DATE_FORMAT = "dddd, MMMM D, YYYY"
DATE_TOKEN = re.compile(r"dddd|ddd|MMMM|MMM|MM|M|DD|D|YYYY|YY")
DATE_COLORS = ("weekday_color", "month_color", "day_color", "year_color", "separator_color")
DIGITAL_COLORS = ("digital_hour_color", "digital_minute_color", "digital_second_color",
                  "separator_color", "period_color")


def date_parts(settings, now=None):
    dt = local_time(settings, now)
    pattern = settings.get("date_format", DATE_FORMAT)
    values = {"dddd": dt.strftime("%A"), "ddd": dt.strftime("%a"),
              "MMMM": dt.strftime("%B"), "MMM": dt.strftime("%b"),
              "MM": f"{dt.month:02}", "M": str(dt.month), "DD": f"{dt.day:02}",
              "D": str(dt.day), "YYYY": f"{dt.year:04}", "YY": f"{dt.year % 100:02}"}
    keys = {"d": "weekday_color", "M": "month_color", "D": "day_color", "Y": "year_color"}
    parts = []
    start = 0
    for match in DATE_TOKEN.finditer(pattern):
        if match.start() > start:
            parts.append((pattern[start:match.start()], "separator_color"))
        token = match.group()
        parts.append((values[token], keys[token[0]]))
        start = match.end()
    if start < len(pattern):
        parts.append((pattern[start:], "separator_color"))
    return parts


def digital_parts(value):
    digits, space, period = value.partition(" ")
    parts = []
    for index, number in enumerate(digits.split(":")):
        if index:
            parts.append((":", "separator_color"))
        parts.append((number, DIGITAL_COLORS[index]))
    if period:
        parts.append((space + period, "period_color"))
    return parts


HANDS = ("hour", "minute", "second")


HAND_STYLES = ("bars", "spade", "diamond", "beveled-blade", "inlaid-sword")
HAND_STYLE_KEYS = ("hour_hand_style", "minute_hand_style", "second_hand_style")


def hand_styles(settings):
    shared = settings.get("hand_style", "bars")
    return tuple(settings.get(key, default)
                 for key, default in zip(HAND_STYLE_KEYS, (shared, shared, "bars")))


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
    pattern = settings.get("date_format", DATE_FORMAT)
    if (not isinstance(pattern, str) or len(pattern) > 80 or not DATE_TOKEN.search(pattern)
            or re.search(r"[A-Za-z%\x00-\x1f]", DATE_TOKEN.sub("", pattern))):
        raise ValueError("Invalid date format")
    for key in ("foreground", "background", "hour_color", "minute_color", "second_color",
                *DATE_COLORS, *DIGITAL_COLORS):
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
    if any(settings.get(key, "bars") not in HAND_STYLES for key in ("hand_style", *HAND_STYLE_KEYS)):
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

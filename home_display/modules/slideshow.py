"""Slideshow settings for photos in the display's managed image store."""

from ..backgrounds import PHOTO_ID


def validate(settings):
    images = settings.get("images", [])
    if (not isinstance(images, list) or len(images) > 100
            or any(not isinstance(image, str) or not PHOTO_ID.fullmatch(image) for image in images)):
        raise ValueError("A slideshow accepts up to 100 uploaded photo IDs")
    interval = settings.get("interval", 10)
    if type(interval) is not int or not 2 <= interval <= 3600:
        raise ValueError("Slideshow timing must be 2–3600 seconds per photo")

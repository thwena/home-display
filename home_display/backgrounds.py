"""Validated layout background settings and their private photo store."""
import re
from hashlib import sha256

PHOTO_ID = re.compile(r"[0-9a-f]{64}")
PHOTO_BYTES = 8 * 1024 * 1024


def validated_backgrounds(value, pages):
    if not isinstance(value, dict) or value.keys() - pages.keys():
        raise ValueError("Backgrounds must refer to existing pages")
    for settings in value.values():
        if not isinstance(settings, dict) or settings.keys() - {"color", "image", "fit", "dim"}:
            raise ValueError("Invalid page background settings")
        color = settings.get("color", "#10141c")
        image = settings.get("image")
        dim = settings.get("dim", 0)
        if (not isinstance(color, str) or not re.fullmatch(r"#[0-9a-fA-F]{6}", color)
                or image is not None and (not isinstance(image, str) or not PHOTO_ID.fullmatch(image))
                or settings.get("fit", "fill") not in ("fill", "fit")
                or type(dim) is not int or not 0 <= dim <= 100):
            raise ValueError("Invalid page background color, image, fit, or dim level")
    return value


def image_bytes(image, quality=85):
    from PySide6.QtCore import QBuffer, QIODevice

    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    if not image.save(buffer, "JPEG", quality):
        raise ValueError("Could not encode the image")
    return bytes(buffer.data())


def store_photo(directory, content):
    from PySide6.QtCore import QByteArray, QBuffer, QIODevice, QSize, Qt
    from PySide6.QtGui import QImageReader

    from .config import atomic_write

    buffer = QBuffer()
    buffer.setData(QByteArray(content))
    buffer.open(QIODevice.OpenModeFlag.ReadOnly)
    reader = QImageReader(buffer)
    reader.setAutoTransform(True)
    if bytes(reader.format()) not in (b"jpeg", b"png", b"webp"):
        raise ValueError("Choose a JPEG, PNG, or WebP photo")
    size = reader.size()
    if not size.isValid() or size.width() * size.height() > 25_000_000:
        raise ValueError("Photo exceeds the 25 megapixel limit")
    if max(size.width(), size.height()) > 1920:
        reader.setScaledSize(size.scaled(QSize(1920, 1920), Qt.AspectRatioMode.KeepAspectRatio))
    photo = reader.read()
    if photo.isNull():
        raise ValueError("Could not decode photo")
    encoded = image_bytes(photo)
    digest = sha256(encoded).hexdigest()
    directory.mkdir(mode=0o700, exist_ok=True)
    path = directory / (digest + ".jpg")
    if not path.exists():
        if sum(item.stat().st_size for item in directory.glob("*.jpg")) + len(encoded) > 64 * 1024 * 1024:
            raise ValueError("The background photo store is full")
        atomic_write(path, encoded)
    return digest

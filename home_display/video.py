"""Frame freshness and worker lifecycle shared by the compositor and diagnostics."""
from datetime import datetime, timezone
from dataclasses import dataclass


@dataclass
class Feed:
    frame: object = None
    last: float | None = None
    wall: datetime | None = None
    offline: float | None = None

    def receive(self, frame, now):
        self.frame = frame
        self.last = now
        self.wall = datetime.now(timezone.utc)
        self.offline = None

    def fail(self, now):
        if self.offline is None:
            self.offline = now

    def check(self, now, timeout):
        if self.last is None or now - self.last >= timeout:
            self.fail(now)

    def clear(self):
        self.frame = self.last = self.wall = self.offline = None


class NoVideo:
    """Inert video view for configurations without an active camera module."""
    feeds = {}

    def clear(self):
        pass

    def tick(self, wanted, now):
        pass

    def key(self, tile):
        return tile.source


@dataclass(frozen=True)
class Pixels:
    data: bytes
    width: int
    height: int
    stride: int




class VideoSlot:
    """Keep a stable runtime reference when a config replaces the provider."""
    def __init__(self):
        self.provider = NoVideo()

    def __getattr__(self, name):
        return getattr(self.provider, name)

    def configure(self, config, credentials):
        self.provider.clear()
        self.provider = NoVideo()
        if "camera" not in config.display.enabled or not config.sources:
            return
        try:
            import gi
            gi.require_version("Gst", "1.0")
            gi.require_version("GstVideo", "1.0")
            from gi.repository import Gst
            Gst.init(None)
            if not all(Gst.ElementFactory.find(name) for name in ("rtspsrc", "decodebin", "appsink")):
                raise ValueError("Missing GStreamer RTSP plugins")
            from .gstreamer import Video, load_credentials
            provider = Video(config.sources, load_credentials(credentials), config.release_delay,
                             quality=config.camera_quality)
            if config.keep_camera_streams_loaded:
                provider.retained_keys = {
                    provider.key(tile)
                    for page, tiles in config.display.pages.items() if page != config.display.lock_page
                    for tile in tiles if tile.kind == "camera"
                } - {None}
            self.provider = provider
        except (ImportError, ValueError, OSError):
            config.display.module_failures["camera"] = "Check GStreamer bindings, plugins and credential file"

"""Video-only GStreamer decode, isolated from the Qt event loop."""
from pathlib import Path
from queue import Empty, Full, Queue
import json
import stat
from threading import Event, Thread
from time import monotonic

from .video import Feed, Pixels


def load_credentials(path):
    if path is None:
        return {}
    path = Path(path)
    with path.open() as handle:
        import os
        info = os.fstat(handle.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_mode & 0o077 or info.st_uid != os.getuid():
            raise ValueError("Credentials must be a user-owned private file")
        credentials = json.load(handle)
    if not isinstance(credentials, dict) or any(
        not isinstance(pair, list) or len(pair) != 2
        or not all(isinstance(value, str) for value in pair)
        for pair in credentials.values()
    ):
        raise ValueError("Expected source IDs mapped to username and password pairs")
    return credentials


class Worker:
    def __init__(self, location, login):
        self.location = location
        self.login = login
        self.stop = Event()
        self.dropped = 0
        self.fps = 0
        self.interval_start = monotonic()
        self.frames = 0
        self.mailbox = Queue(1)
        self.reconnects = 0
        self.decoder = None
        self.thread = Thread(target=self.run, daemon=True)
        self.thread.start()

    def publish(self, frame):
        if self.stop.is_set():
            return
        try:
            self.mailbox.put_nowait(frame)
        except Full:
            self.dropped += 1
            self.poll()
            self.mailbox.put_nowait(frame)
        if self.stop.is_set():
            self.poll()

    def poll(self):
        try:
            return self.mailbox.get_nowait()
        except Empty:
            return None

    def run(self):
        try:
            import gi
            gi.require_version("Gst", "1.0")
            gi.require_version("GstVideo", "1.0")
            from gi.repository import Gst, GstVideo
            Gst.init(None)
        except (ImportError, ValueError):
            self.publish(("failed", None))
            return
        delay = 1
        while not self.stop.is_set():
            try:
                played = self.stream(Gst, GstVideo)
            except Exception:
                # Upstream exceptions may include stream addresses or credentials.
                played = False
            self.publish(("failed", None))
            if played:
                delay = 1
            if self.stop.wait(delay):
                break
            self.reconnects += 1
            delay = min(30, delay * 2)

    def stream(self, Gst, GstVideo):
        pipeline = Gst.parse_launch(
            "rtspsrc name=source protocols=tcp latency=200 ! application/x-rtp,media=video "
            "! decodebin name=decoder ! videoconvert ! video/x-raw,format=RGB "
            "! appsink name=sink sync=false max-buffers=1 drop=true wait-on-eos=false"
        )
        source = pipeline.get_by_name("source")
        source.set_property("location", self.location)
        if self.login:
            source.set_property("user-id", self.login[0])
            source.set_property("user-pw", self.login[1])

        def decoder_added(_bin, element):
            factory = element.get_factory()
            if factory and factory.list_is_type(Gst.ELEMENT_FACTORY_TYPE_DECODER):
                self.decoder = factory.get_name()

        pipeline.get_by_name("decoder").connect("element-added", decoder_added)
        sink = pipeline.get_by_name("sink")
        bus = pipeline.get_bus()
        delivered = False
        last = monotonic()
        try:
            pipeline.set_state(Gst.State.PLAYING)
            while not self.stop.is_set():
                sample = sink.emit("try-pull-sample", 100 * Gst.MSECOND)
                if bus.pop_filtered(Gst.MessageType.ERROR | Gst.MessageType.EOS):
                    break
                if sample is None:
                    if monotonic() - last >= (5 if delivered else 12):
                        break
                    continue
                info = GstVideo.VideoInfo.new_from_caps(sample.get_caps())
                buffer = sample.get_buffer()
                meta = GstVideo.buffer_get_video_meta(buffer)
                stride, offset = (meta.stride[0], meta.offset[0]) if meta else (info.stride[0], info.offset[0])
                data = buffer.extract_dup(offset, stride * info.height)
                last = monotonic()
                self.frames += 1
                interval = last - self.interval_start
                if interval >= 2:
                    self.fps = round(self.frames / interval, 1)
                    self.frames, self.interval_start = 0, last
                self.publish(("frame", (Pixels(data, info.width, info.height, stride), last)))
                delivered = True
        finally:
            pipeline.set_state(Gst.State.NULL)
        return delivered


class Video:
    def __init__(self, sources, credentials, release_delay, *, quality="widget"):
        self.sources = sources
        self.credentials = credentials
        self.release_delay = release_delay
        self.quality = quality
        self.retained_keys = set()
        self.feeds = {}
        self.workers = {}
        self.last_used = {}
        self.retiring = []

    def key(self, tile):
        streams = self.sources[tile.source]
        if self.quality != "widget":
            return (tile.source, self.quality) if self.quality in streams else None
        quality = tile.quality
        if quality == "auto":
            quality = "sub" if tile.rect[2] * tile.rect[3] <= .5 else "main"
        if quality not in streams:
            quality = "main"
        return tile.source, quality

    def clear(self):
        for worker in self.workers.values():
            worker.stop.set()
            while worker.poll() is not None:
                pass
            self.retiring.append(worker)
        self.workers.clear()
        self.feeds.clear()
        self.last_used.clear()

    def tick(self, wanted, now):
        self.retiring = [worker for worker in self.retiring if worker.thread.is_alive()]
        wanted = (set(wanted) | self.retained_keys) - {None}
        for key in wanted:
            self.last_used[key] = now
            if key not in self.workers:
                source, quality = key
                streams = self.sources[source]
                credential_id = streams.get("credential_id", source)
                self.workers[key] = Worker(streams[quality], self.credentials.get(credential_id))
                self.feeds[key] = Feed()
        for key, worker in tuple(self.workers.items()):
            if now - self.last_used[key] > self.release_delay and key not in wanted:
                worker.stop.set()
                self.retiring.append(worker)
                del self.last_used[key], self.workers[key], self.feeds[key]
                continue
            feed = self.feeds[key]
            update = worker.poll()
            if update:
                kind, payload = update
                if kind == "frame" and now - payload[1] < 5:
                    feed.receive(*payload)
                elif kind == "failed":
                    feed.fail(now)
            if feed.last is not None:
                feed.check(now, 5)

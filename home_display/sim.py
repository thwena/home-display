"""Deterministic demo sources and controls. No production configuration is read."""
from .model import Display, Tile
from .video import Feed


def demo_display(count):
    sources = [f"cam{i + 1}" for i in range(count)]
    columns = min(count, 3)
    rows = (count + columns - 1) // columns
    pages = {
        "overview": tuple(
            Tile(source, "camera", (i % columns / columns, i // columns / rows,
                                   1 / columns, 1 / rows), source, f"Camera {i + 1}")
            for i, source in enumerate(sources)
        ),
        "clock": (Tile("clock", "clock", (0, 0, 1, 1)),),
    }
    pages.update({source: (Tile(source, "camera", (0, 0, 1, 1),
                                source, f"Camera {i + 1}", "main"),)
                  for i, source in enumerate(sources)})
    return Display(pages, "overview", "clock"), SimVideo(sources)


class SimVideo:
    def __init__(self, sources):
        self.feeds = {source: Feed() for source in sources}
        self.modes = dict.fromkeys(sources, "live")

    def clear(self):
        for feed in self.feeds.values():
            feed.clear()

    def cycle(self, source):
        modes = ("live", "disconnect", "freeze")
        self.modes[source] = modes[(modes.index(self.modes[source]) + 1) % len(modes)]

    def tick(self, wanted, now):
        for key, feed in self.feeds.items():
            if key not in wanted:
                continue
            mode = self.modes[key]
            if mode == "live":
                feed.receive(now, now)
            elif mode == "disconnect":
                feed.fail(now)
            else:
                feed.check(now, 2)

    def key(self, tile):
        return tile.source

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

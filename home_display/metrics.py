"""Best-effort Linux metrics used by the diagnostics widget."""
from pathlib import Path
import shutil
from time import monotonic


class Metrics:
    def __init__(self, proc=Path("/proc"), sys=Path("/sys"), filesystem=Path("/")):
        self.proc = proc
        self.sys = sys
        self.filesystem = filesystem
        self.previous = None
        self.updated = 0
        self.cache = {}

    @staticmethod
    def read(function):
        try:
            return function()
        except (OSError, IndexError, KeyError, ValueError, ZeroDivisionError):
            return None

    def cpu(self):
        counters = list(map(int, (self.proc / "stat").read_text().splitlines()[0].split()[1:9]))
        total, idle = sum(counters), counters[3] + counters[4]
        previous = self.previous
        self.previous = total, idle
        if previous:
            return round(100 * (1 - (idle - previous[1]) / (total - previous[0])))
        return None

    def memory(self):
        values = {key: int(value.split()[0]) for key, value in
                  (line.split(":", 1) for line in (self.proc / "meminfo").read_text().splitlines())}
        return round(100 * (1 - values["MemAvailable"] / values["MemTotal"]))

    def temperature(self):
        values = [self.read(lambda path=path: int(path.read_text()) / 1000)
                  for path in self.sys.glob("class/thermal/thermal_zone*/temp")]
        return max((value for value in values if value is not None), default=None)

    def network(self):
        lines = (self.proc / "net/dev").read_text().splitlines()[2:]
        interfaces = {name.strip(): fields.split()
                      for name, fields in (line.split(":", 1) for line in lines)}
        return sum(int(fields[0]) + int(fields[8])
                   for name, fields in interfaces.items() if name != "lo")

    def sample(self):
        now = monotonic()
        if now - self.updated >= 2 or not self.cache:
            self.cache = {name: self.read(fn) for name, fn in {
                "cpu": self.cpu,
                "ram": self.memory,
                "temperature": self.temperature,
                "network": self.network,
                "storage": lambda: round(100 * shutil.disk_usage(self.filesystem).used /
                                          shutil.disk_usage(self.filesystem).total),
            }.items()}
            self.updated = now
        return self.cache

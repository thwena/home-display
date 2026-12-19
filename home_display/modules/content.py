"""Transient display content driven by a monotonic clock."""
from dataclasses import dataclass
from math import ceil, isfinite
from time import monotonic


def duration(value, maximum=86400):
    if type(value) not in (float, int) or not isfinite(value) or not 0 < value <= maximum:
        raise ValueError("Invalid duration")
    return value


@dataclass
class Countdown:
    seconds: float = 0
    deadline: float | None = None
    paused: float | None = None
    expired: bool = False
    return_layout: str | None = None
    hide_on_expiry: bool = False

    def start(self, seconds, now):
        self.seconds = duration(seconds)
        self.deadline, self.paused, self.expired = now + seconds, None, False

    def remaining(self, now):
        if self.deadline is not None:
            return max(0, self.deadline - now)
        return self.paused if self.paused is not None else 0

    def text(self, now):
        minutes, seconds = divmod(ceil(self.remaining(now)), 60)
        hours, minutes = divmod(minutes, 60)
        return f"{hours}:{minutes:02}:{seconds:02}" if hours else f"{minutes:02}:{seconds:02}"


class Content:
    def __init__(self, clock=monotonic):
        self.clock = clock
        self.timers = {}
        self.messages = {}

    def action(self, action, target, *, seconds=None, text=None, expires=None,
               return_layout=None, hide_on_expiry=False):
        now = self.clock()
        if action.startswith("announcement."):
            if action == "announcement.clear":
                self.messages.pop(target, None)
                return
            if action != "announcement.show" or not isinstance(text, str) or not 1 <= len(text) <= 4096:
                raise ValueError("Invalid announcement")
            expiry = now + duration(expires) if expires is not None else None
            self.messages[target] = text, expiry
            return
        timer = self.timers.setdefault(target, Countdown())
        if action == "countdown.start":
            timer.start(seconds, now)
            timer.return_layout = return_layout
            timer.hide_on_expiry = hide_on_expiry
        elif action == "countdown.pause" and timer.deadline is not None and timer.remaining(now) > 0:
            timer.paused, timer.deadline = timer.remaining(now), None
        elif action == "countdown.resume" and timer.paused is not None:
            timer.deadline, timer.paused = now + timer.paused, None
        elif action == "countdown.reset" and timer.seconds:
            timer.start(timer.seconds, now)
        elif action == "countdown.stop":
            timer.deadline, timer.paused, timer.expired = None, None, False

    def tick(self, on_expire, on_countdown_finished=None):
        now = self.clock()
        for target, (_, expires) in tuple(self.messages.items()):
            if expires is not None and expires <= now:
                del self.messages[target]
        finished = [(target, timer) for target, timer in self.timers.items()
                    if timer.deadline is not None and timer.deadline <= now]
        for target, timer in finished:
            if timer.deadline is None or timer.deadline > now:
                continue
            timer.deadline, timer.expired = None, True
            if timer.return_layout:
                on_expire(target, timer.return_layout)
            if on_countdown_finished is not None:
                on_countdown_finished(target)

    def countdown_visible(self, target):
        timer = self.timers.get(target)
        return timer is not None and (
            timer.deadline is not None or timer.paused is not None
            or (timer.expired and not timer.hide_on_expiry)
        )

    def text(self, target, fallback):
        return self.messages.get(target, (fallback, None))[0]

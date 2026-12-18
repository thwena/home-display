"""Local keypad state and a reconnecting Stream Deck adapter."""
from queue import Empty, Full, Queue
from threading import Event, Lock, Thread
from time import monotonic

from .modules import DECK_MODELS


class Keypad:
    def __init__(self, verifier, unlock, timeout=20, clock=monotonic):
        self.verifier = verifier
        self.unlock = unlock
        self.timeout = timeout
        self.clock = clock
        self.length = 0
        self.value = ""
        self.started = None
        self.expires = 0

    def clear(self):
        self.value = ""
        self.started = None

    def refresh(self):
        if self.clock() >= self.expires:
            self.clear()

    def key(self, index, pressed, when):
        self.refresh()
        if not 0 <= index < 6:
            return
        if pressed:
            self.started = (index, when)
            self.expires = self.clock() + self.timeout
        elif self.started and self.started[0] == index:
            if when - self.started[1] >= .8:
                self.clear()
                return
            self.started = None
            self.value += str(index + 1)
            if len(self.value) == self.length:
                value = self.value
                self.clear()
                self.unlock(lambda: self.verifier(value))


class Deck:
    def __init__(self, rows, columns):
        self.layout = (rows, columns)
        self.halt = Event()
        self.input = Queue(32)
        self.lock = Lock()
        self.generation = 0
        self.labels = ()
        self.thread = Thread(target=self.run, daemon=True)
        self.thread.start()

    def set_labels(self, labels):
        with self.lock:
            if labels != self.labels:
                self.generation += 1
                self.labels = labels

    def run(self):
        from PIL import ImageDraw, ImageFont
        from StreamDeck.DeviceManager import DeviceManager
        from StreamDeck.ImageHelpers import PILHelper

        while not self.halt.is_set():
            deck = None
            try:
                deck = next((device for device in DeviceManager().enumerate()
                             if device.is_visual() and tuple(device.key_layout()) == self.layout), None)
                if deck is None:
                    self.halt.wait(2)
                    continue
                deck.open()
                deck.reset()

                def input_event(_, index, pressed):
                    with self.lock:
                        event = (self.generation, index, pressed, monotonic())
                    try:
                        self.input.put_nowait(event)
                    except Full:
                        pass

                deck.set_key_callback(input_event)
                rendered = None
                while deck.connected() and not self.halt.wait(.1):
                    with self.lock:
                        labels = self.labels
                    if rendered == labels:
                        continue
                    for index in range(deck.key_count()):
                        image = PILHelper.create_key_image(deck, background="#10141c")
                        text = labels[index] if index < len(labels) else ""
                        ImageDraw.Draw(image).text((image.width / 2, image.height / 2), text,
                                                   font=ImageFont.load_default(),
                                                   fill="#f2f5f8", anchor="mm")
                        deck.set_key_image(index, PILHelper.to_native_key_format(deck, image))
                    rendered = labels
            except Exception:
                # Device enumeration and I/O can both fail during USB disconnect.
                self.halt.wait(2)
            finally:
                if deck is not None:
                    try:
                        deck.reset()
                        deck.close()
                    except Exception:
                        pass
                with self.lock:
                    self.generation += 1

    def close(self):
        self.halt.set()
        self.thread.join(timeout=1)

    def drain(self, callback):
        for _ in range(32):
            try:
                generation, index, pressed, when = self.input.get_nowait()
            except Empty:
                break
            with self.lock:
                current = self.generation
            if current == generation:
                callback(index, pressed, when)


def attach(window, verify):
    display = window.display
    keypad = Keypad(verify, lambda check: (display.unlock_local(check), window.refresh()))
    keypad.length = verify.record().get("length", 0)
    _, rows, columns = DECK_MODELS[display.deck_model]
    key_count = rows * columns
    deck = Deck(rows, columns)
    clear = keypad.clear
    display.on_lock(clear)

    def deck_event(index, pressed, when):
        if display.locked:
            if keypad.length:
                keypad.key(index, pressed, when)
        elif pressed and index < min(len(window.actions), key_count):
            window.actions[index][1]()

    def deck_tick():
        keypad.refresh()
        if display.locked:
            if keypad.length:
                labels = tuple(str(index) if index != 6 else f"6  [{len(keypad.value)}]"
                               for index in range(1, 7))
            else:
                labels = ("PIN setup",)
        else:
            labels = tuple(title for title, _ in window.actions[:key_count])
        deck.set_labels(labels)
        deck.drain(deck_event)

    window.canvas.timer.timeout.connect(deck_tick)
    def detach():
        window.canvas.timer.timeout.disconnect(deck_tick)
        display.remove_lock_callback(clear)
        keypad.clear()
        deck.close()

    return detach

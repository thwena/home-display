"""Local keypad state and a reconnecting Stream Deck adapter."""
from io import BytesIO
from queue import Empty, Full, Queue
from threading import Event, Lock, Thread
from time import monotonic

from .modules import DECK_MODELS


class Keypad:
    def __init__(self, verifier, unlock, timeout=20, clock=monotonic, key_count=6):
        self.verifier = verifier
        self.unlock = unlock
        self.timeout = timeout
        self.clock = clock
        self.clear_key = min(6, key_count - 1)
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
        if not 0 <= index <= self.clear_key:
            return
        if pressed:
            self.started = (index, when)
            self.expires = self.clock() + self.timeout
        elif self.started and self.started[0] == index:
            held = when - self.started[1] >= .8
            # The Mini shares its last key with digit 6 for existing PINs.
            shared_six = self.clear_key == 5 and index == self.clear_key and held
            if not shared_six and (index == self.clear_key or held):
                self.clear()
                return
            self.started = None
            self.value += str(index + 1)
            if len(self.value) == self.length:
                value = self.value
                self.clear()
                self.unlock(lambda: self.verifier(value))


class Deck:
    def __init__(self, rows, columns, plus=False):
        self.layout = (rows, columns)
        self.plus = plus
        self.strip = ()
        self.halt = Event()
        self.input = Queue(32)
        self.lock = Lock()
        self.generation = 0
        self.input_context = None
        self.labels = ()
        self.thread = Thread(target=self.run, daemon=True)
        self.thread.start()

    def set_labels(self, labels, strip=(), *, input_context=None):
        with self.lock:
            if input_context != self.input_context:
                self.generation += 1
                self.input_context = input_context
            self.labels = labels
            self.strip = strip

    def run(self):
        from PIL import Image, ImageDraw, ImageFont
        from StreamDeck.DeviceManager import DeviceManager
        from StreamDeck.ImageHelpers import PILHelper

        while not self.halt.is_set():
            deck = None
            try:
                deck = next((device for device in DeviceManager().enumerate()
                             if device.is_visual() and tuple(device.key_layout()) == self.layout
                             and (not self.plus or device.deck_type() == "Stream Deck +")), None)
                if deck is None:
                    self.halt.wait(2)
                    continue
                deck.open()
                deck.reset()

                def enqueue(kind, index, value):
                    with self.lock:
                        event = (self.generation, kind, index, value, monotonic())
                    try:
                        self.input.put_nowait(event)
                    except Full:
                        pass

                deck.set_key_callback(lambda _, index, pressed: enqueue("key", index, pressed))
                if self.plus:
                    from StreamDeck.Devices.StreamDeck import DialEventType

                    def dial_event(_, index, kind, value):
                        if kind == DialEventType.TURN and value:
                            enqueue("dial", index, "right" if value > 0 else "left")
                        elif kind == DialEventType.PUSH and value:
                            enqueue("dial", index, "press")

                    deck.set_dial_callback(dial_event)
                rendered = None
                while deck.connected() and not self.halt.wait(.1):
                    with self.lock:
                        labels, strip = self.labels, self.strip
                    if rendered == (labels, strip):
                        continue
                    for index in range(deck.key_count()):
                        label = labels[index] if index < len(labels) else ""
                        if isinstance(label, tuple):
                            text, foreground, background, size = label
                            font = ImageFont.load_default(size=size)
                        else:
                            text, foreground, background = label, "#f2f5f8", "#10141c"
                            font = ImageFont.load_default()
                        image = PILHelper.create_key_image(deck, background=background)
                        ImageDraw.Draw(image).text((image.width / 2, image.height / 2), text,
                                                   font=font, fill=foreground, anchor="mm")
                        deck.set_key_image(index, PILHelper.to_native_key_format(deck, image))
                    if self.plus:
                        width, height = deck.touchscreen_image_format()["size"]
                        image = Image.new("RGB", (width, height), "#10141c")
                        draw = ImageDraw.Draw(image)
                        for index, title in enumerate(strip):
                            draw.text(((index + .5) * width / 4, height / 2), title,
                                      font=ImageFont.load_default(), fill="#f2f5f8", anchor="mm")
                        with BytesIO() as data:
                            image.save(data, format="JPEG")
                            deck.set_touchscreen_image(data.getvalue(), 0, 0, width, height)
                    rendered = (labels, strip)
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
                generation, kind, index, value, when = self.input.get_nowait()
            except Empty:
                break
            with self.lock:
                current = self.generation
            if current == generation and callback(kind, index, value, when) is False:
                break


def attach(window, verify):
    display = window.display
    _, rows, columns = DECK_MODELS[display.deck_model]
    key_count = rows * columns
    keypad = Keypad(verify, lambda check: (display.unlock_local(check), window.refresh()),
                    key_count=key_count)
    keypad.length = verify.record().get("length", 0)
    deck = Deck(rows, columns, plus=display.deck_model == "plus")
    clear = keypad.clear
    display.on_lock(clear)

    def deck_event(kind, index, pressed, when):
        if display.sleeping:
            if kind == "key" and index == 0 and pressed:
                display.enable_display()
            return
        if kind == "dial":
            if not display.locked and not display.sleeping:
                dial = display.deck_dials.get(window.control_page, {}).get(str(index + 1), {})
                if pressed in dial:
                    window.run_key(dial[pressed])
            return
        if display.locked:
            if keypad.length:
                keypad.key(index, pressed, when)
        elif pressed and index < min(len(window.actions), key_count):
            window.actions[index][1]()

    def input_context():
        if display.locked or display.sleeping:
            return display.locked, display.sleeping
        return window.control_page, id(window.control_pages), window.more

    def deck_tick():
        keypad.refresh()
        if display.sleeping:
            labels = ("Enable display",)
        elif display.locked:
            if keypad.length:
                digits = tuple((str(index), "#f2f5f8", "#10141c", 30)
                               for index in range(1, keypad.clear_key + 1))
                clear_label = f"Clear [{len(keypad.value)}]" if keypad.value else "Clear"
                labels = (*digits, (clear_label, "#f2f5f8", "#10141c", 30))
            else:
                labels = ("PIN setup",)
        else:
            specs = (window.control_pages or {}).get(window.control_page)
            if specs:
                labels = tuple((spec["label"], spec.get("foreground", "#f2f5f8"),
                                spec.get("background", "#10141c"), spec.get("font_size", 18))
                               for spec in specs[:key_count])
            else:
                labels = tuple(title for title, _ in window.actions[:key_count])
        dials = {} if display.locked or display.sleeping else display.deck_dials.get(window.control_page, {})
        strip = tuple(dials.get(str(index), {}).get("label", "") for index in range(1, 5))
        context = input_context()
        deck.set_labels(labels, strip if deck.plus else (), input_context=context)

        def dispatch(kind, index, pressed, when):
            deck_event(kind, index, pressed, when)
            return input_context() == context

        deck.drain(dispatch)

    window.canvas.timer.timeout.connect(deck_tick)
    def detach():
        window.canvas.timer.timeout.disconnect(deck_tick)
        display.remove_lock_callback(clear)
        keypad.clear()
        deck.close()

    return detach

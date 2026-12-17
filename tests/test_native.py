import importlib.util
import os
import unittest

from home_display.sim import demo_display
from home_display.widgets import builtins

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


@unittest.skipUnless(importlib.util.find_spec("PySide6"), "PySide6 unavailable")
class NativeTest(unittest.TestCase):
    def test_composited_frames_change_failure_and_lock(self):
        from PySide6.QtWidgets import QApplication
        from home_display.renderer import Canvas

        app = QApplication.instance() or QApplication([])
        display, video = demo_display(2)
        canvas = Canvas(display, builtins(), video, 8)
        canvas.resize(640, 360)
        canvas.show()
        app.processEvents()
        locked = canvas.grab().toImage()
        display.unlock_local(lambda: True)
        canvas.tick()
        first = canvas.grab().toImage()
        self.assertNotEqual(locked.pixelColor(200, 60), first.pixelColor(200, 60))
        self.assertNotEqual(locked.pixelColor(500, 60), first.pixelColor(500, 60))
        video.feeds["cam1"].receive(canvas.now + 1, canvas.now + 1)
        self.assertNotEqual(first, canvas.grab().toImage())
        display.select("focus", "cam1")
        canvas.tick()
        focus = canvas.grab().toImage()
        self.assertNotEqual(first, focus)
        video.modes["cam1"] = "disconnect"
        canvas.tick()
        offline = canvas.grab().toImage()
        self.assertNotEqual(focus, offline)
        video.modes["cam1"] = "live"
        canvas.tick()
        self.assertNotEqual(offline, canvas.grab().toImage())
        display.lock()
        self.assertEqual(locked.pixelColor(200, 60), canvas.grab().toImage().pixelColor(200, 60))
        canvas.close()

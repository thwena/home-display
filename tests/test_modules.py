"""The minimal clock and module actions operate without camera dependencies."""
import importlib.util
import os
from pathlib import Path
import subprocess
import sys
from datetime import datetime, timezone
import unittest

from home_display.capabilities import apply_content, capabilities
from home_display.config import load, parse
from home_display.modules import MODULES
from home_display.modules.clock import formatted
from home_display.modules.content import Content
from home_display.outputs import Output
from home_display.video import VideoSlot
from home_display.widgets import builtins


class ModulesTest(unittest.TestCase):
    def test_countdown_announcement_and_lock_screen_overlay(self):
        cfg = parse("""
version: 1
default: home
lock_page: privacy
pages:
  privacy: [{id: private-clock, kind: clock, rect: [0,0,1,1]}]
  home:
    - id: timer
      kind: countdown
      rect: [0,0,1,1]
      settings: {duration: 2, expiry_announcement: done, expiry_text: Finished, expiry_seconds: 3}
    - {id: done, kind: text, rect: [0,0,1,1], settings: {all_pages: true}}
    - id: visible-alert
      kind: text
      rect: [0,0,1,1]
      settings: {all_pages: true, show_when_locked: true}
  other: [{id: local-clock, kind: clock, rect: [0,0,1,1]}]
""")
        display = cfg.display
        now = [0]
        display.content.clock = lambda: now[0]
        registry = builtins(cfg.disabled)
        display.unlock_local(lambda: True)
        apply_content(display, "countdown.start", "timer", None, None, None)
        display.select("test", "other")
        now[0] = 2
        display.content.tick(lambda *_: None, display.announce_countdown_expiry)
        self.assertEqual(display.content.text("done", ""), "Finished")
        self.assertEqual([tile.id for tile in display.visible(registry)], ["local-clock", "done"])
        display.lock()
        apply_content(display, "announcement.show", "visible-alert", None, "Public alert", 3)
        self.assertEqual([tile.id for tile in display.visible(registry)], ["private-clock", "visible-alert"])
        display.sleeping = True
        self.assertEqual(display.visible(registry), ())
        display.sleeping = False
        now[0] = 5
        display.content.tick(lambda *_: None, display.announce_countdown_expiry)
        self.assertEqual([tile.id for tile in display.visible(registry)], ["private-clock"])
        self.assertEqual(display.content.messages, {})

    def test_countdown_return_persists_and_respects_new_navigation(self):
        display = load("examples/clock-and-countdown.yaml").display
        now = [0]
        display.clock = display.content.clock = lambda: now[0]
        display.unlock_local(lambda: True)
        display.select("local-manual", "countdown", duration=None)
        apply_content(display, "countdown.start", "main-timer", 2, None, None)
        now[0] = 2
        display.tick_content()
        now[0] = 40
        self.assertEqual(display.page(), "clock")

        display.requests.pop("local-manual")
        display.select("local-manual", "countdown", duration=None)
        apply_content(display, "countdown.start", "main-timer", 2, None, None)
        display.select("later", "countdown", duration=None)
        now[0] = 42
        display.tick_content()
        self.assertEqual(display.page(), "countdown")

    def test_triggered_countdown_overlay_visibility(self):
        config = parse("""
version: 1
default: home
lock_page: privacy
pages:
  privacy: [{id: lock-clock, kind: clock, rect: [0,0,1,1]}]
  home:
    - {id: timer, kind: countdown, rect: [0,0,1,1], settings: {duration: 2, all_pages: true, on_expiry: hide}}
    - {id: public-timer, kind: countdown, rect: [0,0,1,1], settings: {duration: 2, all_pages: true, show_when_locked: true}}
  other: []
""")
        display = config.display
        now = [0]
        display.clock = display.content.clock = lambda: now[0]
        registry = builtins(config.disabled)

        def visible_ids():
            return [tile.id for tile in display.visible(registry)]

        display.unlock_local(lambda: True)
        self.assertEqual(visible_ids(), [])
        for target in ("timer", "public-timer"):
            apply_content(display, "countdown.start", target, None, None, None)
        display.select("test", "other")
        self.assertEqual(visible_ids(), ["timer", "public-timer"])
        display.lock()
        self.assertEqual(visible_ids(), ["lock-clock", "public-timer"])
        display.sleeping = True
        self.assertEqual(visible_ids(), [])
        display.sleeping = False
        display.unlock_local(lambda: True)
        now[0] = 2
        display.tick_content()
        self.assertEqual(visible_ids(), ["public-timer"])
        apply_content(display, "countdown.stop", "public-timer", None, None, None)
        self.assertEqual(visible_ids(), [])

    def test_global_announcement_visibility(self):
        document = """
version: 1
default: home
lock_page: privacy
pages:
  privacy: [{id: private-clock, kind: clock, rect: [0,0,1,1]}]
  home:
    - {id: alert, kind: text, layer: -10, rect: [0,0,1,1], settings: {all_pages: true, text: Hidden}}
    - {id: greeting, kind: text, rect: [0,0,1,1]}
  other: [{id: today, kind: date, layer: 999, rect: [0,0,1,1]}]
"""
        cfg = parse(document)
        display = cfg.display
        now = [0]
        display.content.clock = lambda: now[0]
        def visible():
            return [tile.id for tile in display.visible(builtins(cfg.disabled))]
        display.unlock_local(lambda: True)
        self.assertEqual(visible(), ["greeting"])
        apply_content(display, "announcement.show", "alert", None, "Doorbell", 10)
        self.assertEqual(visible(), ["greeting", "alert"])
        display.select("test", "other")
        self.assertEqual(visible(), ["today", "alert"])
        display.lock()
        self.assertEqual(visible(), ["private-clock"])
        display.unlock_local(lambda: True)
        self.assertEqual(visible(), ["today", "alert"])
        display.sleeping = True
        self.assertEqual(visible(), [])
        display.sleeping = False
        now[0] = 11
        display.content.tick(lambda *_: None)
        self.assertEqual(visible(), ["today"])
        apply_content(display, "announcement.show", "alert", None, "Hello", None)
        apply_content(display, "announcement.clear", "alert", None, None, None)
        self.assertEqual(visible(), ["today"])
        for invalid in (document.replace("true", "1"), document.replace("private-clock", "alert"),
                        document.replace("lock_page: privacy", "lock_page: home").replace("default: home", "default: other")):
            with self.assertRaises(ValueError):
                parse(invalid, allow_legacy_ids=True)

    def test_date_and_digital_components(self):
        from home_display.modules.clock import date_parts, digital_parts, validate
        now = datetime(2026, 12, 4, 1, 2, 3, tzinfo=timezone.utc)
        settings = {"timezone": "America/Chicago", "date_format": "ddd • MM/DD/YY"}
        validate(settings)
        self.assertEqual(date_parts(settings, now), [
            ("Thu", "weekday_color"), (" • ", "separator_color"), ("12", "month_color"),
            ("/", "separator_color"), ("03", "day_color"), ("/", "separator_color"), ("26", "year_color")])
        settings.pop("date_format")
        self.assertEqual("".join(t for t, _ in date_parts(settings, now)), "Thursday, December 3, 2026")
        self.assertEqual(digital_parts("7:02:03 PM"), [
            ("7", "digital_hour_color"), (":", "separator_color"), ("02", "digital_minute_color"),
            (":", "separator_color"), ("03", "digital_second_color"), (" PM", "period_color")])
        self.assertEqual(len(digital_parts("00:00")), 3)
        for bad in ({"date_format": "yyyy"}, {"date_format": "-"}, {"date_format": "M"*78+"x"},
                    {"digital_hour_color": "red"}, {"weekday_color": "#abc"}):
            with self.assertRaises(ValueError):
                validate(bad)
        cfg = parse("version: 1\ndefault: main\npages: {main: [{id: today, kind: date, rect: [0,0,1,1]}]}")
        self.assertEqual(cfg.display.visible(builtins(cfg.disabled))[0].kind, "date")

    def test_analog_hand_dimensions(self):
        from home_display.modules.clock import hand_dimensions, validate
        self.assertEqual(hand_dimensions({}), ((.5, .045), (.72, .028), (.84, .012)))
        self.assertEqual(hand_dimensions({"face": "classic"}), ((.49, .075), (.72, .045), (.79, .018)))
        settings = {"hour_length_percent": 40, "minute_thickness_percent": 150,
                    "second_length_percent": 90, "second_thickness_percent": 25}
        validate(settings)
        self.assertEqual(hand_dimensions(settings), ((.4, .045), (.72, .042), (.9, .003)))
        for bad in (True, 9, 91, "50", float("nan")):
            with self.assertRaises(ValueError):
                validate({"hour_length_percent": bad})
        for bad in (24, 201):
            with self.assertRaises(ValueError):
                validate({"minute_thickness_percent": bad})


    def test_clock_profile_never_imports_camera_backend(self):
        result = subprocess.run([sys.executable, "-c", """
from home_display.config import load
from home_display.video import VideoSlot
from home_display.capabilities import capabilities
import sys
config = load("examples/clock-only.yaml")
video = VideoSlot()
video.configure(config, "missing-camera-file.json")
assert not config.display.locked
assert not config.display.privacy
assert "lock" not in capabilities(config.display)["actions"]
assert not video.feeds
assert "gi" not in sys.modules and "home_display.gstreamer" not in sys.modules
"""], check=False)
        self.assertEqual(result.returncode, 0)

    def test_clock_rendering_without_video(self):
        if importlib.util.find_spec("PySide6") is None:
            self.skipTest("PySide6 unavailable")
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6.QtWidgets import QApplication
        from home_display.renderer import Canvas

        app = QApplication.instance() or QApplication([])
        cfg = load("examples/clock-only.yaml")
        canvas = Canvas(cfg.display, builtins(cfg.disabled), VideoSlot(), 0)
        canvas.resize(400, 240)
        canvas.show()
        app.processEvents()
        pixels = canvas.grab().toImage()
        self.assertFalse(pixels.isNull())
        self.assertFalse(cfg.display.module_failures)
        self.assertNotIn("home_display.modules.camera", sys.modules)
        canvas.close()

    def test_camera_disabled_preserves_config_and_privacy(self):
        cfg = parse(Path("examples/display.yaml").read_text() + "\nmodules: [clock]\n")
        self.assertIn("camera_a", cfg.sources)
        self.assertTrue(cfg.display.locked)
        self.assertEqual([tile.kind for tile in cfg.display.visible(builtins(cfg.disabled))], ["clock"])
        self.assertNotIn("camera", cfg.display.enabled)
        self.assertTrue(MODULES["camera"].packages)

    def test_missing_camera_bindings_leave_core_running(self):
        from unittest.mock import patch
        cfg = load("examples/display.yaml")
        with patch.dict(sys.modules, {"gi": None}):
            video = VideoSlot()
            video.configure(cfg, None)
        self.assertIn("camera", cfg.display.module_failures)
        self.assertEqual(video.feeds, {})
        self.assertEqual(cfg.display.page(), "clock")

    def test_timezone_and_display_settings(self):
        now = datetime(2026, 12, 17, 22, 3, 5, tzinfo=timezone.utc)
        self.assertEqual(formatted({"timezone": "America/Chicago", "format": 12,
                                    "seconds": True, "date": False}, now), ("4:03:05 PM", ""))
        with self.assertRaises(ValueError):
            Output(kind="ndi", fps=0)

    def test_countdown_pause_resume_return_and_announcement_expiry(self):
        cfg = load("examples/clock-and-countdown.yaml")
        display = cfg.display
        now = 10
        display.content = Content(lambda: now)
        self.assertIn("countdown.start", capabilities(display)["actions"])
        apply_content(display, "countdown.start", "main-timer", 5, None, None)
        timer = display.content.timers["main-timer"]
        now = 12
        apply_content(display, "countdown.pause", "main-timer", None, None, None)
        now = 20
        self.assertEqual(timer.remaining(now), 3)
        apply_content(display, "countdown.resume", "main-timer", None, None, None)
        apply_content(display, "announcement.show", "message", None, "Hello", 2)
        now = 23
        exits = []
        display.content.tick(lambda *args: exits.append(args))
        self.assertEqual(exits, [("main-timer", "clock")])
        self.assertEqual(display.content.text("message", ""), "")
        with self.assertRaises(ValueError):
            apply_content(display, "countdown.start", "absent", 5, None, None)

    def test_ndi_canvas_works_with_no_monitor_and_rejects_physical_switch(self):
        if importlib.util.find_spec("PySide6") is None:
            self.skipTest("PySide6 unavailable")
        from unittest.mock import patch

        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6.QtWidgets import QApplication
        from home_display.outputs import OutputController
        from home_display.renderer import Window

        app = QApplication.instance() or QApplication([])
        cfg = load("examples/clock-only.yaml")
        window = Window(cfg.display, builtins(cfg.disabled), VideoSlot(), 0)
        controller = OutputController(window, True)
        try:
            with patch("home_display.outputs.NdiSender") as mock:
                controller.apply(Output("ndi", "Test", 320, 200, 10))
                app.processEvents()
                controller.publish()
                self.assertIsNone(controller.error)
                frames = mock.return_value.send.call_args_list
                self.assertGreaterEqual(len(frames), 2)
                self.assertEqual(len(frames[-1].args[0]), 320 * 200 * 4)
                with self.assertRaisesRegex(ValueError, "graphical kiosk"):
                    controller.apply(Output("hdmi"))
                self.assertEqual(controller.status()["active"]["kind"], "ndi")
        finally:
            controller.close()
            window.close()

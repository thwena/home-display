import importlib.util
from pathlib import Path
import tempfile
import unittest

from home_display.auth import Store
from home_display.config import load, save
from home_display.gstreamer import Video, load_credentials
from home_display.model import Tile
from home_display.sim import demo_display
from home_display.widgets import builtins


class SimulationTest(unittest.TestCase):
    def setUp(self):
        self.now = 0
        self.display, self.video = demo_display(2)
        self.display.clock = lambda: self.now
        self.display.on_lock(self.video.clear)
        self.registry = builtins()

    def test_lock_failure_recovery_and_layout(self):
        display, video = self.display, self.video
        self.assertEqual([tile.kind for tile in display.visible(self.registry)], ["clock"])
        self.assertTrue(display.unlock_local(lambda: True))
        self.assertEqual(len(display.visible(self.registry)), 2)
        video.tick({"cam1", "cam2"}, 1)
        video.tick({"cam1", "cam2"}, 2)
        self.assertEqual(video.feeds["cam1"].frame, 2)
        self.assertEqual(video.feeds["cam2"].frame, 2)
        video.cycle("cam1")
        video.tick({"cam1", "cam2"}, 3)
        self.assertEqual(video.feeds["cam1"].offline, 3)
        self.assertEqual(video.feeds["cam1"].frame, 2)
        video.cycle("cam1")
        video.tick({"cam1", "cam2"}, 4)
        self.assertEqual(video.feeds["cam1"].offline, 3)
        video.cycle("cam1")
        video.tick({"cam1", "cam2"}, 5)
        self.assertIsNone(video.feeds["cam1"].offline)
        self.assertEqual(video.feeds["cam1"].frame, 5)
        display.select("focus", "cam1")
        self.assertEqual([tile.source for tile in display.visible(self.registry)], ["cam1"])
        display.lock()
        self.assertTrue(all(feed.frame is None for feed in video.feeds.values()))
        self.assertEqual(display.status()["layout"], "clock")
        self.assertIsNone(display.status()["trigger"])

    def test_display_disable_locks_after_delay_and_wake_preserves_lock(self):
        display = self.display
        display.sleep_lock_seconds = 10
        display.unlock_local(lambda: True)
        power = []
        display.on_display_power = power.append

        display.disable_display()
        self.assertEqual(display.visible(self.registry), ())
        self.now = 9
        display.enable_display()
        self.assertFalse(display.locked)
        self.assertFalse(display.sleeping)

        display.disable_display()
        self.now = 18
        display.disable_display()
        self.assertFalse(display.locked)
        self.now = 19
        display.tick_content()
        self.assertTrue(display.locked)
        self.assertTrue(display.sleeping)
        display.enable_display()
        self.assertFalse(display.sleeping)
        self.assertTrue(display.locked)
        self.assertEqual(power, [False, True, False, False, True])

    def test_wake_checks_elapsed_disable_time_before_revealing_content(self):
        display = self.display
        display.sleep_lock_seconds = 5
        display.unlock_local(lambda: True)
        display.disable_display()
        self.now = 5
        display.enable_display()
        self.assertTrue(display.locked)
        self.assertEqual(display.visible(self.registry)[0].kind, "clock")

    def test_frozen_delivery_differs_from_identical_frames(self):
        video = self.video
        video.feeds["cam1"].receive(b"still", 0)
        video.feeds["cam1"].receive(b"still", 2)
        video.feeds["cam1"].check(3, 2)
        self.assertIsNone(video.feeds["cam1"].offline)
        video.modes["cam1"] = "freeze"
        video.tick({"cam1"}, 4)
        self.assertEqual(video.feeds["cam1"].offline, 4)
        video.modes["cam1"] = "live"
        video.tick({"cam1"}, 5)
        self.assertIsNone(video.feeds["cam1"].offline)

    def test_arbitration_independent_expiry_and_duplicate(self):
        display = self.display
        display.select("door", "cam1", "event", 15)
        display.select("temporary", "cam2", "manual", 6)
        display.select("pin", "overview", "pinned")
        display.select("alarm", "cam2", "emergency", 5)
        self.assertFalse(display.select("alarm", "cam1", "emergency", 100))
        self.assertEqual(display.page(), "clock")
        display.unlock_local(lambda: True)
        self.assertEqual(display.active().trigger, "alarm")
        self.now = 5
        self.assertEqual(display.active().trigger, "pin")
        display.resume()
        self.assertEqual(display.active().trigger, "door")
        self.now = 15
        self.assertIsNone(display.active())
        self.assertEqual(display.page(), "overview")

    def test_disabled_unknown_and_wake(self):
        self.assertFalse(self.registry.allows("unknown", False))
        self.assertFalse(builtins(["camera"]).allows("camera", False))
        self.display.unlock_local(lambda: True)
        self.display.sleeping = True
        self.assertEqual(self.display.visible(self.registry), ())
        self.display.wake()
        self.assertTrue(self.display.locked)


class StorageTest(unittest.TestCase):
    def test_access_scopes_and_revocation(self):
        with tempfile.TemporaryDirectory() as path:
            store = Store(path)
            token, csrf = store.issue("integration", "read", 100)
            self.assertIsNone(csrf)
            self.assertEqual(store.access(token), ("integration", "read", None))
            self.assertNotIn(token.encode(), store.path.read_bytes())
            store.revoke(token)
            self.assertIsNone(store.access(token))

    def test_credentials_require_private_permissions(self):
        with tempfile.TemporaryDirectory() as path:
            secret = Path(path) / "credentials.json"
            secret.write_text('{"camera": ["user", "pass"]}')
            secret.chmod(0o644)
            with self.assertRaises(ValueError):
                load_credentials(secret)
            secret.chmod(0o600)
            self.assertEqual(load_credentials(secret)["camera"], ["user", "pass"])

    @unittest.skipUnless(importlib.util.find_spec("yaml"), "PyYAML unavailable")
    def test_widget_ids_across_pages(self):
        from home_display.config import parse
        document = Path("examples/display.yaml").read_text()
        duplicate = document.replace("id: focus-camera", "id: left")
        parse(duplicate, allow_legacy_ids=True)
        with self.assertRaises(ValueError):
            parse(duplicate)
        for bad in (" ", " extra", "x"*121):
            with self.assertRaises(ValueError):
                parse(document.replace("id: focus-camera", f"id: '{bad}'"))
        parse(document.replace("id: focus-camera", "id: 'Kitchen timer 1'"))

    @unittest.skipUnless(importlib.util.find_spec("yaml"), "PyYAML unavailable")
    def test_invalid_edit_keeps_config_and_backup(self):
        document = Path("examples/display.yaml").read_text()
        with tempfile.TemporaryDirectory() as path:
            target = Path(path) / "display.yaml"
            save(target, document)
            save(target, document.replace("gap: 8", "gap: 4"))
            with self.assertRaises(ValueError):
                save(target, document.replace("rtsp://", "rtsp://user:password@"))
            self.assertEqual(load(target).gap, 4)
            self.assertEqual(load(target.with_suffix(".yaml.bak")).gap, 8)

    def test_stream_selection_keys_share_decoders(self):
        video = Video({"a": {"main": "rtsp://example/a", "sub": "rtsp://example/a_sub"}}, {}, 0)
        small = Tile("a", "camera", (0, 0, .5, .5), "a")
        another_small = Tile("b", "camera", (.5, 0, .5, .5), "a")
        focus = Tile("c", "camera", (0, 0, 1, 1), "a")
        self.assertEqual(video.key(small), video.key(another_small))
        self.assertEqual(video.key(small), ("a", "sub"))
        self.assertEqual(video.key(focus), ("a", "main"))


class KeypadTest(unittest.TestCase):
    def test_entry_hold_and_timeout(self):
        from home_display.deck import Keypad

        now = 0
        entered = []
        keypad = Keypad(lambda value: entered.append(value) or True,
                        lambda check: check(), clock=lambda: now)
        keypad.length = 8
        keypad.key(0, True, now)
        keypad.key(0, False, now + .9)
        self.assertEqual(keypad.value, "")
        keypad.key(0, True, now)
        keypad.key(0, False, now + .1)
        self.assertEqual(keypad.value, "1")
        now = 21
        keypad.refresh()
        self.assertEqual(keypad.value, "")
        for _ in range(8):
            keypad.key(5, True, now)
            keypad.key(5, False, now + .1)
        self.assertEqual(entered, ["66666666"])


@unittest.skipUnless(importlib.util.find_spec("argon2"), "Argon2 unavailable")
class PinStorageTest(unittest.TestCase):
    def test_pin_enrollment_and_delay(self):
        from home_display.auth import PinVerifier, enroll_pin

        with tempfile.TemporaryDirectory() as directory:
            enroll_pin(directory, "12345612")
            now = 0
            verify = PinVerifier(directory, clock=lambda: now)
            self.assertEqual(verify.record()["keys"], 6)
            self.assertNotIn("12345612", (Path(directory) / "pin").read_text())
            self.assertFalse(verify("66666666"))
            self.assertFalse(verify("12345612"))
            now = 2
            self.assertTrue(verify("12345612"))
            with self.assertRaises(ValueError):
                enroll_pin(directory, "66666666")

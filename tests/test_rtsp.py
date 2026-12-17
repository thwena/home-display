import os
from pathlib import Path
import subprocess
import sys
from time import monotonic, sleep
import unittest

from home_display.gstreamer import Video


@unittest.skipUnless(os.environ.get("HOME_DISPLAY_RTSP_TEST") == "1", "optional Linux RTSP fixture")
class RtspTest(unittest.TestCase):
    def test_playback_disconnect_and_recovery(self):
        key = ("fixture", "main")
        video = Video({"fixture": {"main": "rtsp://127.0.0.1:18554/moving"}}, {}, 0)

        def fixture():
            return subprocess.Popen([sys.executable, str(Path(__file__).with_name("rtsp_fixture.py"))])

        def wait_for(condition, timeout=35):
            deadline = monotonic() + timeout
            while monotonic() < deadline:
                video.tick({key}, monotonic())
                feed = video.feeds[key]
                if condition(feed):
                    return feed
                sleep(.05)
            self.fail("RTSP fixture did not reach expected state")

        server = fixture()
        try:
            feed = wait_for(lambda feed: feed.frame is not None)
            self.assertEqual(feed.frame.width, 320)
            first = feed.last
            server.terminate()
            server.wait(timeout=5)
            feed = wait_for(lambda feed: feed.offline is not None)
            self.assertIsNotNone(feed.frame)
            server = fixture()
            wait_for(lambda feed: feed.offline is None and feed.last > first)
        finally:
            video.clear()
            if server.poll() is None:
                server.terminate()
                server.wait(timeout=5)

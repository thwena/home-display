import importlib.util
from tempfile import TemporaryDirectory
from threading import Event, Thread
import unittest

from home_display.auth import Store
from home_display.sim import demo_display


@unittest.skipUnless(all(importlib.util.find_spec(name) for name in ("fastapi", "httpx", "argon2")),
                     "management dependencies unavailable")
class ManagementTest(unittest.TestCase):
    def test_scope_revocation_session_and_lock(self):
        from fastapi.testclient import TestClient
        from home_display.management import Bridge, create_app

        with TemporaryDirectory() as directory:
            store = Store(directory)
            store.enroll("test-admin", "a development password")
            read, _ = store.issue("reader", "read", 60)
            control, _ = store.issue("controller", "control", 60)
            display, video = demo_display(2)
            bridge = Bridge()
            halt = Event()

            def pump():
                while not halt.wait(.01):
                    bridge.drain()

            thread = Thread(target=pump, daemon=True)
            thread.start()
            try:
                with TestClient(create_app(display, video, bridge, store)) as client:
                    self.assertEqual(client.get("/v1/status").status_code, 401)
                    headers = {"Authorization": f"Bearer {read}"}
                    self.assertEqual(client.get("/v1/status", headers=headers).json()["layout"], "clock")
                    self.assertEqual(client.post("/v1/actions", headers=headers,
                                                 json={"action": "lock"}).status_code, 403)
                    headers = {"Authorization": f"Bearer {control}"}
                    self.assertEqual(client.post("/v1/actions", headers=headers,
                                                 json={"action": "unlock"}).status_code, 403)
                    self.assertEqual(client.post("/v1/actions", headers=headers,
                                                 json={"action": "select", "layout": "cam1",
                                                       "mode": "emergency"}).status_code, 403)
                    store.revoke(control)
                    self.assertEqual(client.get("/v1/status", headers=headers).status_code, 401)
                with TestClient(create_app(display, video, bridge, store),
                                base_url="https://testserver") as client:
                    response = client.post("/v1/login", json={"username": "test-admin",
                                                            "password": "a development password"})
                    self.assertEqual(response.status_code, 200)
                    self.assertIn("Secure", response.headers["set-cookie"])
                    self.assertEqual(client.post("/v1/actions", json={"action": "lock"}).status_code, 403)
                    csrf = {"X-CSRF-Token": response.json()["csrf"]}
                    self.assertEqual(client.post("/v1/actions", headers=csrf,
                                                 json={"action": "lock"}).status_code, 200)
                    self.assertEqual(client.post("/v1/logout", headers=csrf).status_code, 200)
                    self.assertEqual(client.get("/v1/status").status_code, 401)
            finally:
                halt.set()
                thread.join()

    def test_editor_requires_admin_and_unlock_and_detects_revision_conflict(self):
        from pathlib import Path

        from fastapi.testclient import TestClient
        from home_display.management import Bridge, create_app

        with TemporaryDirectory() as directory:
            store = Store(directory)
            admin, admin_csrf = store.issue("admin", "browser-admin", 60)
            viewer, _ = store.issue("viewer", "browser-viewer", 60)
            display, video = demo_display(2)
            file = Path(directory) / "layout.yaml"
            file.write_text(Path("examples/display.yaml").read_text())
            bridge = Bridge()
            halt = Event()

            def pump():
                while not halt.wait(.01):
                    bridge.drain()

            thread = Thread(target=pump, daemon=True)
            thread.start()
            try:
                with TestClient(create_app(display, video, bridge, store, config_path=file),
                                base_url="https://testserver") as client:
                    client.cookies.set("display_session", viewer)
                    self.assertEqual(client.get("/v1/editor").status_code, 403)
                    client.cookies.set("display_session", admin)
                    self.assertEqual(client.get("/v1/editor").status_code, 423)
                    display.unlock_local(lambda: True)
                    state = client.get("/v1/editor").json()
                    headers = {"X-CSRF-Token": admin_csrf}
                    wrong = state | {"revision": "stale"}
                    self.assertEqual(client.put("/v1/editor", headers=headers, json=wrong).status_code, 409)
                    invalid = {**state, "layout": state["layout"] | {"version": 0}}
                    self.assertEqual(client.put("/v1/editor", headers=headers, json=invalid).status_code, 400)
                    self.assertFalse(file.with_suffix(".yaml.bak").exists())
                    state["layout"]["gap"] = 2
                    self.assertEqual(client.put("/v1/editor", headers=headers, json=state).status_code, 200)
                    self.assertTrue(file.with_suffix(".yaml.bak").exists())
            finally:
                halt.set()
                thread.join()

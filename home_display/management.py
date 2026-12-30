"""Loopback management server whose commands run on the compositor thread."""
from datetime import date
import asyncio
from dataclasses import asdict
import json
from concurrent.futures import Future
from hashlib import sha256
from queue import Empty, Full, Queue
import secrets
import socket
from threading import Thread
from time import monotonic

from fastapi import FastAPI, HTTPException, Request, Response, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse, RedirectResponse
from pydantic import BaseModel, Field

from .capabilities import DISPLAY_ACTIONS, apply_content, apply_display_action, apply_tv_action, capabilities
from .web_theme import WEB_THEME
from .backgrounds import PHOTO_BYTES, PHOTO_ID, store_photo
from .modules.tv_cec import CecError, TV_ACTIONS
from .config import atomic_write
from .modules import status as module_status
from .modules.content import duration as valid_duration
from .outputs import Output


class Bridge:
    def __init__(self):
        self.output = None
        self.note_editor_save = None
        self.snapshot = None
        self.preview = None
        self.queue = Queue(32)

    async def call(self, command):
        future = Future()
        try:
            self.queue.put_nowait((future, command))
        except Full:
            raise HTTPException(503, "Display busy") from None
        try:
            return await asyncio.wait_for(asyncio.wrap_future(future), 2)
        except TimeoutError:
            raise HTTPException(503, "Display unavailable") from None
        except ValueError:
            raise HTTPException(400, "Invalid display request") from None

    def drain(self):
        for _ in range(8):
            try:
                future, command = self.queue.get_nowait()
            except Empty:
                break
            if future.set_running_or_notify_cancel():
                try:
                    future.set_result(command())
                except Exception as error:
                    future.set_exception(error)


class Login(BaseModel):
    username: str = Field(max_length=80)
    password: str = Field(max_length=512)


class Action(BaseModel):
    action: str
    layout: str = ""
    trigger: str = Field(default="", max_length=80)
    mode: str = "manual"
    duration: int = Field(default=30, ge=1, le=86400)
    priority: int = Field(default=0, ge=0, le=100)
    target: str = Field(default="", max_length=241)
    seconds: float | None = None
    text: str | None = Field(default=None, max_length=4096)
    expires: float | None = None


class ActionSequence(BaseModel):
    steps: list[Action] = Field(min_length=1, max_length=8)


class ForecastDay(BaseModel):
    day: date
    condition: str = Field(max_length=40)
    high: str = Field(max_length=24)
    low: str = Field(default="", max_length=24)


class EntityStates(BaseModel):
    states: dict[str, str]
    temperatures: dict[str, str] = Field(default_factory=dict)
    forecasts: dict[str, list[ForecastDay]] = Field(default_factory=dict)


def create_app(display, video, bridge, store, secure=True, config_path=None, oidc=None, output_path=None):
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    next_login = 0.0
    started = monotonic()

    def authorize(request, write=False, entity_publish=False, display_unlock=False):
        bearer = request.headers.get("authorization", "")
        browser = not bearer
        token = request.cookies.get("display_session", "") if browser else bearer.removeprefix("Bearer ")
        row = store.access(token) if token and (browser or bearer.startswith("Bearer ")) else None
        if not row or row[1].startswith("browser") != browser:
            raise HTTPException(401, "Authentication required")
        actor, scope, csrf = row
        if (scope == "entity_status") != entity_publish or (scope == "display_unlock") != display_unlock:
            raise HTTPException(403, "Credential scope is not allowed for this endpoint")
        if write and (scope == "read" or browser and not secrets.compare_digest(
            csrf, request.headers.get("x-csrf-token", "")
        )):
            raise HTTPException(403, "Action denied")
        return actor, scope, token, csrf

    def status():
        state = display.status()
        state["live_preview"] = display.web_editor and display.live_preview
        state["capabilities"] = capabilities(display)
        state["uptime_seconds"] = int(monotonic() - started)
        state["modules"] = module_status(display.enabled, display.module_failures)
        state["output"] = bridge.output.status() if bridge.output else None
        state["countdowns"] = {name: {"remaining": timer.remaining(display.content.clock()),
                                      "paused": timer.paused is not None, "expired": timer.expired}
                               for name, timer in display.content.timers.items()}

        if not state["locked"] and not state["sleeping"]:
            state["streams"] = {("/".join(key) if isinstance(key, tuple) else key): {
                "state": "offline" if feed.offline is not None else "live" if feed.last else "connecting",
                "last_frame": feed.wall.isoformat() if feed.wall else None,
            } for key, feed in video.feeds.items()}
        else:
            state["streams"] = {}
        return state

    def web_features():
        return {"web_editor": display.web_editor, "control_api": display.control_api,
                "live_preview": display.web_editor and display.live_preview}

    def require_control_api():
        if not display.control_api:
            raise HTTPException(404, "Control API disabled")

    @app.get("/", response_class=HTMLResponse)
    async def index():
        if not (display.web_editor or display.control_api):
            raise HTTPException(404, "Browser interface disabled")
        page = PAGE
        if oidc is not None:
            page = page.replace('<form id="login">', '<a id="sso" href="/v1/oidc/login">Sign in with SSO</a>'
                                + ('<form id="login" hidden>' if oidc.console_only_recovery else '<form id="login">'))
        return HTMLResponse(page, headers={
            "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "default-src 'self'; script-src 'unsafe-inline'; "
                                       "style-src 'unsafe-inline'; img-src 'self' blob:; frame-ancestors 'none'",
        })

    @app.get("/v1/oidc/login")
    async def oidc_login():
        if oidc is None:
            raise HTTPException(404, "SSO unavailable")
        try:
            async with oidc.client() as client:
                destination, binding = await oidc.begin(client)
        except Exception:
            raise HTTPException(503, "SSO unavailable") from None
        response = RedirectResponse(destination)
        response.set_cookie("display_oidc", binding, max_age=300, httponly=True,
                            secure=True, samesite="lax", path="/v1/oidc/callback")
        return response

    @app.get("/v1/oidc/callback")
    async def oidc_callback(request: Request, state: str, code: str):
        if oidc is None:
            raise HTTPException(404, "SSO unavailable")
        try:
            async with oidc.client() as client:
                actor, role = await oidc.complete(client, state, code, request.cookies.get("display_oidc", ""))
        except Exception:
            store.audit("anonymous", "oidc-denied")
            raise HTTPException(401, "SSO sign-in denied") from None
        token, _ = store.issue(actor, f"browser-{role}", 8 * 3600)
        response = RedirectResponse("/")
        response.delete_cookie("display_oidc", path="/v1/oidc/callback")
        response.set_cookie("display_session", token, max_age=28800, httponly=True,
                            secure=True, samesite="strict")
        store.audit(actor, "oidc-login")
        return response

    @app.post("/v1/login")
    async def login(body: Login, response: Response):
        nonlocal next_login
        if oidc is not None and oidc.console_only_recovery:
            raise HTTPException(403, "Use the local console")
        now = monotonic()
        if now < next_login:
            raise HTTPException(429, "Try again shortly")
        next_login = now + 2
        issued = await asyncio.to_thread(store.login, body.username, body.password)
        if not issued:
            store.audit("anonymous", "login-failed")
            raise HTTPException(401, "Invalid credentials")
        token, csrf = issued
        response.set_cookie("display_session", token, max_age=28800, httponly=True,
                            secure=secure, samesite="strict")
        response.headers["Cache-Control"] = "no-store"
        store.audit(body.username, "login")
        return {"csrf": csrf, **web_features()}

    @app.get("/v1/session")
    async def session(request: Request, response: Response):
        _, scope, _, csrf = authorize(request)
        if not scope.startswith("browser"):
            raise HTTPException(403, "Browser session required")
        response.headers["Cache-Control"] = "no-store"
        return {"csrf": csrf, "role": scope.removeprefix("browser-") if scope != "browser" else "admin",
                **web_features()}

    @app.post("/v1/logout")
    async def logout(request: Request, response: Response):
        actor, _, token, _ = authorize(request, write=True)
        store.revoke(token)
        store.audit(actor, "logout")
        response.delete_cookie("display_session")

    @app.get("/v1/health")
    @app.get("/v1/status")
    async def get_status(request: Request, response: Response):
        require_control_api()
        authorize(request)
        response.headers["Cache-Control"] = "no-store"
        return await bridge.call(status)

    def validate_action(body, scope):
        if scope == "browser-viewer":
            raise HTTPException(403, "Viewer role cannot control the display")
        if body.action == "unlock":
            raise HTTPException(403, "Action denied")
        if body.mode == "emergency" and scope not in {"emergency", "browser", "browser-admin"}:
            raise HTTPException(403, "Emergency requests require a separate scope")

    def apply_action(body, actor):
        require_control_api()
        if body.action not in capabilities(display)["actions"]:
            raise HTTPException(403, "Action unavailable")
        if body.action in DISPLAY_ACTIONS:
            apply_display_action(display, body.action)
        elif body.action in TV_ACTIONS:
            try:
                apply_tv_action(display, body.action)
            except CecError as error:
                raise HTTPException(503, str(error)) from error
        elif "." in body.action:
            apply_content(display, body.action, body.target, body.seconds, body.text, body.expires)
        elif body.action == "blank":
            display.blank()
        elif body.action == "restore":
            display.wake()
        elif body.action == "lock":
            display.lock()
        elif body.action == "auto":
            display.resume()
        elif body.action == "diagnostics":
            display.diagnostics = not display.diagnostics
        else:
            mode = "pinned" if body.action == "pin" else body.mode
            if body.action == "select" and mode == "pinned":
                raise ValueError("Use the pin action")
            prefix = "pin" if mode == "pinned" else body.trigger or secrets.token_hex(8)
            trigger = f"{actor}/{prefix}"
            if mode == "pinned":
                display.pin(body.layout)
            else:
                display.select(trigger, body.layout, mode, body.duration, body.priority)

    @app.post("/v1/unlock")
    async def unlock_display(request: Request):
        require_control_api()
        actor, _, token, _ = authorize(request, write=True, display_unlock=True)

        def unlock():
            require_control_api()
            if not display.remote_unlock or not display.privacy:
                raise HTTPException(403, "Remote display unlock is disabled")
            credential = store.access(token)
            if not credential or credential[1] != "display_unlock":
                raise HTTPException(401, "Authentication required")
            if not display.unlock_remote():
                raise HTTPException(409, "Wake the display before unlocking")
            store.audit(actor, "display-unlock")
            return {"locked": display.locked}

        return await bridge.call(unlock)

    @app.post("/v1/actions")
    async def action(body: Action, request: Request):
        require_control_api()
        actor, scope, _, _ = authorize(request, write=True)
        validate_action(body, scope)

        def apply():
            apply_action(body, actor)
            return status()

        result = await bridge.call(apply)
        store.audit(actor, body.action)
        return result

    @app.post("/v1/actions/sequence")
    async def action_sequence(body: ActionSequence, request: Request):
        require_control_api()
        actor, scope, token, _ = authorize(request, write=True)
        for step in body.steps:
            validate_action(step, scope)
            if step.action == "wait":
                try:
                    valid_duration(step.seconds)
                except ValueError:
                    raise HTTPException(400, "Wait must be above 0 and at most 86400 seconds") from None

        steps = [{"action": step.action, "seconds": step.seconds, "body": step} for step in body.steps]

        def enqueue():
            require_control_api()
            actions = capabilities(display)["actions"]
            if any(step.action != "wait" and step.action not in actions for step in body.steps):
                raise HTTPException(403, "Action unavailable")

            def apply(step):
                if not store.access(token):
                    return False
                try:
                    apply_action(step["body"], actor)
                except (ValueError, HTTPException):
                    store.audit(actor, "action-sequence-failed")
                    return False
                store.audit(actor, step["action"])
                return True

            display.start_sequence(("api", secrets.token_hex(8)), steps, apply)
            return {"accepted": True}

        return await bridge.call(enqueue)

    @app.get("/v1/capabilities")
    async def discover(request: Request):
        require_control_api()
        authorize(request)
        return await bridge.call(lambda: capabilities(display))

    @app.get("/v1/entity-status")
    async def entity_targets(request: Request):
        authorize(request, entity_publish=True)

        def targets():
            if not {"entity_status", "weather", "weather_forecast"} & display.enabled:
                raise HTTPException(404, "Entity status module disabled")
            return {"entities": sorted(display.entity_ids()),
                    "forecast_entities": sorted(display.entity_ids(("weather_forecast",)))}

        return await bridge.call(targets)

    @app.put("/v1/entity-status")
    async def publish_entities(body: EntityStates, request: Request):
        authorize(request, entity_publish=True)
        if len(body.states) > 100 or any(
            len(key) > 255 or len(value) > 255 for key, value in body.states.items()
        ):
            raise HTTPException(400, "Too many entity states or a value is too long")

        if (body.temperatures.keys() - body.states.keys()
                or any(not key.startswith("weather.") or len(value) > 24
                       for key, value in body.temperatures.items())):
            raise HTTPException(400, "Invalid weather temperatures")

        if (body.forecasts.keys() - body.states.keys()
                or any(not key.startswith("weather.") or len(days) > 5 for key, days in body.forecasts.items())):
            raise HTTPException(400, "Invalid weather forecast")

        def publish():
            if not {"entity_status", "weather", "weather_forecast"} & display.enabled:
                raise HTTPException(404, "Entity status module disabled")
            accepted = display.entity_ids() & body.states.keys()
            expires = display.clock() + 60
            forecast_entities = display.entity_ids(("weather_forecast",))
            for entity_id in accepted:
                display.entity_states[entity_id] = body.states[entity_id], expires
                if entity_id in forecast_entities:
                    display.weather_forecasts[entity_id] = [
                        day.model_dump(mode="json") for day in body.forecasts.get(entity_id, ())
                    ]
                display.weather_temperatures.pop(entity_id, None)
                if "weather" in display.enabled and entity_id in body.temperatures:
                    display.weather_temperatures[entity_id] = body.temperatures[entity_id]
            return {"accepted": sorted(accepted)}

        return await bridge.call(publish)

    @app.post("/v1/output")
    async def select_output(body: dict, request: Request):
        require_control_api()
        actor, scope, _, _ = authorize(request, write=True)
        if scope not in {"browser", "browser-admin"} or output_path is None:
            raise HTTPException(403, "Output configuration requires the browser administrator")
        try:
            choice = Output(**body)
        except (TypeError, ValueError):
            raise HTTPException(400, "Invalid output configuration") from None

        def apply():
            controller = bridge.output
            if controller is None:
                raise HTTPException(503, "Output unavailable")
            if display.sleeping or controller.wayland_power_target:
                raise HTTPException(409, "Enable the display before changing output")
            previous = controller.current
            if display.privacy:
                display.lock()
            try:
                controller.apply(choice)
            except ValueError as error:
                raise HTTPException(409, str(error)) from None
            try:
                atomic_write(output_path, json.dumps(asdict(choice)).encode())
            except OSError:
                if previous:
                    controller.apply(previous)
                else:
                    controller.close()
                raise HTTPException(503, "Could not save output configuration") from None
            return controller.status()

        result = await bridge.call(apply)
        store.audit(actor, "output-configure")
        return result

    @app.get("/editor", response_class=HTMLResponse)
    async def editor(request: Request):
        if not display.web_editor:
            raise HTTPException(404, "Web editor disabled")
        from .editor import EDITOR
        _, scope, _, _ = authorize(request)
        if scope not in {"browser", "browser-admin"}:
            raise HTTPException(403, "Browser session required")
        return HTMLResponse(EDITOR, headers={
            "Cache-Control": "no-store",
            "Content-Security-Policy": "default-src 'self'; script-src 'unsafe-inline'; "
                                       "style-src 'unsafe-inline'; img-src 'self' blob:; frame-ancestors 'none'",
        })

    async def editor_access(request, write=False):
        if not display.web_editor:
            raise HTTPException(404, "Web editor disabled")
        actor, scope, _, _ = authorize(request, write=write)
        if scope not in {"browser", "browser-admin"} or config_path is None:
            raise HTTPException(403, "Editor unavailable")
        if await bridge.call(lambda: display.locked or display.sleeping):
            raise HTTPException(423, "Display locked")
        return actor

    @app.get("/v1/editor")
    async def read_layout(request: Request, response: Response):
        import yaml
        await editor_access(request)
        from .config import parse

        def read():
            if display.locked or display.sleeping:
                raise HTTPException(423, "Display locked")
            document = config_path.read_bytes()
            config = parse(document, allow_legacy_ids=True)
            controller = bridge.output
            layout_size = (controller.layout_size() if controller and controller.current
                           else config.output.oriented_size)
            return {"layout": yaml.safe_load(document), "yaml": document.decode(),
                    "revision": sha256(document).hexdigest(), "layout_size": layout_size}

        response.headers["Cache-Control"] = "no-store"
        return await bridge.call(read)

    @app.get("/v1/editor/live")
    async def live_output(request: Request):
        _, scope, _, _ = authorize(request)
        if scope not in {"browser", "browser-admin"}:
            raise HTTPException(403, "Browser administrator required")

        def capture():
            if not display.web_editor or not display.live_preview:
                raise HTTPException(403, "Live output is disabled")
            if bridge.snapshot is None:
                raise HTTPException(503, "Display unavailable")
            return bridge.snapshot()

        return Response(await bridge.call(capture), media_type="image/jpeg",
                        headers={"Cache-Control": "no-store"})

    @app.get("/v1/editor/photo/{image}")
    async def read_photo(image: str, request: Request):
        await editor_access(request)
        if not PHOTO_ID.fullmatch(image):
            raise HTTPException(404, "Photo not found")

        def read():
            if display.locked or display.sleeping:
                raise HTTPException(423, "Display locked")
            try:
                return (config_path.parent / "backgrounds" / (image + ".jpg")).read_bytes()
            except FileNotFoundError:
                raise HTTPException(404, "Photo not found") from None

        return Response(await bridge.call(read), media_type="image/jpeg",
                        headers={"Cache-Control": "no-store"})

    @app.post("/v1/editor/photo")
    async def upload_background(request: Request):
        await editor_access(request, write=True)
        content = bytearray()
        async for chunk in request.stream():
            if len(content) + len(chunk) > PHOTO_BYTES:
                raise HTTPException(413, "Photos must be 8 MB or smaller")
            content.extend(chunk)

        def save_photo():
            if display.locked or display.sleeping:
                raise HTTPException(423, "Display locked")
            try:
                return store_photo(config_path.parent / "backgrounds", content)
            except ValueError as error:
                raise HTTPException(400, str(error)) from None
            except OSError as error:
                raise HTTPException(503, "Could not save the background photo") from error

        return {"image": await bridge.call(save_photo)}

    @app.post("/v1/editor/preview")
    async def preview_layout(body: dict, request: Request):
        import yaml
        from .config import LayoutValidationError, parse

        await editor_access(request, write=True)
        try:
            document = yaml.safe_dump(body["layout"], sort_keys=False)
            if len(document.encode()) > 262144:
                raise HTTPException(413, "Layout is too large")
            config = parse(document, allow_legacy_ids=True)
            page = body["page"]
            if not isinstance(page, str) or page not in config.display.pages:
                raise HTTPException(400, "Unknown layout page")
        except LayoutValidationError as error:
            raise HTTPException(400, error.detail) from None
        except (KeyError, TypeError, ValueError):
            raise HTTPException(400, "Invalid layout document") from None

        def capture():
            if display.locked or display.sleeping:
                raise HTTPException(423, "Display locked")
            if bridge.preview is None:
                raise HTTPException(503, "Display unavailable")
            return bridge.preview(config, page)

        return Response(await bridge.call(capture), media_type="image/jpeg",
                        headers={"Cache-Control": "no-store"})

    @app.post("/v1/editor/{operation}")
    async def translate_layout(operation: str, body: dict, request: Request):
        import yaml
        from .config import LayoutValidationError, parse
        await editor_access(request, write=True)
        try:
            if operation == "parse":
                document = body["yaml"]
                if not isinstance(document, str) or len(document) > 262144:
                    raise ValueError
                parse(document)
                return {"layout": yaml.safe_load(document)}
            if operation == "format":
                document = yaml.safe_dump(body["layout"], sort_keys=False)
                parse(document, allow_legacy_ids=True)
                return {"yaml": document}
        except LayoutValidationError as error:
            raise HTTPException(400, error.detail) from None
        except (KeyError, TypeError, ValueError):
            raise HTTPException(400, "Invalid layout document") from None
        raise HTTPException(404, "Unknown editor operation")

    @app.put("/v1/editor")
    async def write_layout(body: dict, request: Request):
        import yaml
        from .config import LayoutValidationError, save
        actor = await editor_access(request, write=True)
        def write():
            if display.locked or display.sleeping:
                raise HTTPException(423, "Display locked")
            if body.get("revision") != sha256(config_path.read_bytes()).hexdigest():
                raise HTTPException(409, "Layout changed on disk")
            try:
                document = yaml.safe_dump(body["layout"], sort_keys=False)
                save(config_path, document)
                if bridge.note_editor_save is not None:
                    bridge.note_editor_save(document)
            except LayoutValidationError as error:
                raise HTTPException(400, error.detail) from None
            except (KeyError, ValueError):
                raise HTTPException(400, "Invalid layout document") from None
            return {"saved": True}

        result = await bridge.call(write)
        store.audit(actor, "layout-save")
        return result

    @app.websocket("/v1/status/ws")
    async def websocket(socket: WebSocket):
        # WebSockets use bearer credentials only, avoiding cookie-based cross-origin access.
        header = socket.headers.get("authorization", "")
        if not header.startswith("Bearer "):
            await socket.close(code=1008)
            return
        token = header.removeprefix("Bearer ")
        row = store.access(token)
        if not display.control_api or not row or row[1] not in {"read", "control", "emergency"}:
            await socket.close(code=1008)
            return
        await socket.accept()
        try:
            while display.control_api and store.access(token):
                await socket.send_json(await bridge.call(status))
                await asyncio.sleep(1)
            await socket.close(code=1008)
        except (WebSocketDisconnect, OSError):
            pass
        except HTTPException:
            await socket.close(code=1011)

    return app


def start(app, port, cert, key, lan_ip=None):
    import uvicorn

    config = uvicorn.Config(app, host="127.0.0.1", port=port, access_log=False,
                            ssl_certfile=cert, ssl_keyfile=key)
    server = uvicorn.Server(config)
    listeners = []
    try:
        for address in dict.fromkeys(("127.0.0.1", lan_ip or "127.0.0.1")):
            listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            listeners.append(listener)
            listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            listener.bind((address, port))
        thread = Thread(target=server.run, kwargs={"sockets": listeners}, daemon=True)
        thread.start()
    except (OSError, RuntimeError):
        for listener in listeners:
            listener.close()
        raise
    return server


PAGE = """<!doctype html>
<html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>Home Display</title>
<style>
__WEB_THEME__
#account{width:min(100%,28rem)}
#login label,#output label{display:grid;gap:.35rem;min-width:0}
#login label{margin-bottom:.8rem}
#login button,#sso,#editor-link,#output button{background:var(--primary);color:#1d142d;border-color:#d1a7f4}
#sso,#editor-link{display:inline-flex;align-items:center;text-decoration:none;border-radius:.55rem;padding:.6rem .8rem;font-weight:650}
#sso{margin-bottom:.85rem}
#management{display:grid;gap:1rem}
#controls{display:flex;flex-wrap:wrap;align-items:center;gap:.55rem}
#controls label{display:flex;align-items:center;gap:.45rem}
#output-fields,#custom-resolution{display:flex;gap:.75rem;flex-wrap:wrap;align-items:end}
#display-state{margin:0;color:var(--accent);font-weight:650}
#notice{color:#ffddb5;margin:0 0 1rem}
#notice:empty{display:none}
#status{white-space:pre-wrap;overflow-wrap:anywhere}
#live-image{display:block;max-width:100%;max-height:75vh;margin-inline:auto}
@media(max-width:550px){.shell{width:calc(100% - 1rem)}}
</style>
<body>
<header><div class="shell header-inner"><a class="brand" href="/">Home Display</a></div></header>
<main class="shell">
<p id="notice" role="status"></p>
<section id="account" class="panel" aria-label="Sign in">
<form id="login"><label>Username <input name="username" required autocomplete="username"></label>
<label>Password <input name="password" type="password" required autocomplete="current-password"></label>
<button>Sign in</button></form>
</section>
<div id="management" hidden>
<section id="controls" class="panel"><a id="editor-link" href="/editor">Layout editor</a>
<label>Layout <input id="layout"></label>
<button data-action="select">Select</button><button data-action="pin">Pin</button>
<button data-action="auto">Auto</button><button data-action="lock">Lock</button>
<button data-action="diagnostics">Diagnostics</button>
<button data-action="display.enable" id="wake" hidden>Wake display</button>
<button id="live-output" type="button" hidden>View live output</button>
<button id="logout">Sign out</button></section>
<section id="live-panel" class="panel" hidden aria-label="Live output">
<div class="toolbar"><button id="refresh-live" type="button">Refresh snapshot</button>
<button id="close-live" type="button">Close</button></div>
<p id="live-captured"></p>
<img id="live-image" alt="Current Home Display output">
</section>
<p id="display-state" hidden></p>
<form id="output" class="panel" hidden>
<h2>Display output</h2>
<div id="output-fields">
<label>Output <select name="kind"><option value="hdmi">HDMI</option>
<option value="displaylink">DisplayLink</option><option value="ndi">NDI</option></select></label>
<label>Screen or NDI sender name <input name="target" list="screens" maxlength="120"></label>
<datalist id="screens"></datalist>
<label>Orientation <select name="orientation"><option value="auto">Automatic</option>
<option value="landscape">Landscape</option><option value="portrait">Portrait</option></select></label>
<label>Resolution <select id="resolution">
<option value="854x480">480p (854 × 480)</option>
<option value="1280x720" selected>720p (1280 × 720)</option>
<option value="1920x1080">1080p (1920 × 1080)</option>
<option value="2560x1440">1440p (2560 × 1440)</option>
<option value="3840x2160">4K UHD (3840 × 2160)</option>
<option value="custom">Custom</option>
</select></label>
<span id="custom-resolution" hidden>
<label>Width <input name="width" type="number" min="320" max="3840" value="1280" required disabled></label>
<label>Height <input name="height" type="number" min="200" max="2160" value="720" required disabled></label>
</span>
<label>FPS <input name="fps" type="number" min="1" max="30" value="15"></label>
<button>Apply output</button></div></form>
<details id="status-panel" hidden><summary>Display status details</summary><pre id="status"></pre></details>
</div>
</main>
<script>
const form = document.querySelector("#login"), controls = document.querySelector("#controls");
const status = document.querySelector("#status"), layout = document.querySelector("#layout");
const displayState = document.querySelector("#display-state");
const notice = document.querySelector("#notice");
const wake = document.querySelector("#wake");
const liveButton = document.querySelector("#live-output");
const livePanel = document.querySelector("#live-panel");
const liveImage = document.querySelector("#live-image");
let liveUrl = "";
let canEdit = false;
function closeLive() {
  livePanel.hidden = true;
  liveImage.removeAttribute("src");
  if (liveUrl) URL.revokeObjectURL(liveUrl);
  liveUrl = "";
}
async function viewLive() {
  const refresh = document.querySelector("#refresh-live");
  refresh.disabled = true;
  liveButton.disabled = true;
  try {
    const response = await fetch("/v1/editor/live", {cache:"no-store"});
    if (!response.ok) throw Error("Live output unavailable (" + response.status + ").");
    const image = await response.blob();
    closeLive();
    liveUrl = URL.createObjectURL(image);
    liveImage.src = liveUrl;
    document.querySelector("#live-captured").textContent = "Captured " + new Date().toLocaleTimeString();
    livePanel.hidden = false;
    notice.textContent = "";
  } catch (error) { notice.textContent = error.message; }
  finally { refresh.disabled = false; liveButton.disabled = false; }
}
liveButton.onclick = viewLive;
document.querySelector("#refresh-live").onclick = viewLive;
document.querySelector("#close-live").onclick = closeLive;
let canControl = false;
function showStatus(data) {
  status.textContent = JSON.stringify(data, null, 2);
  displayState.textContent = data.sleeping ? "Display asleep. Wake it before editing." :
    data.locked ? "Display locked. Unlock it before opening the editor." : "Active layout: " + data.layout;
  wake.hidden = !canControl || !data.sleeping;
  liveButton.hidden = !canEdit || !data.live_preview;
  if (liveButton.hidden && !livePanel.hidden) closeLive();
}
let csrf, outputReady = false, controlEnabled = false;
const outputForm = document.querySelector("#output");
const resolution = document.querySelector("#resolution");
const customResolution = document.querySelector("#custom-resolution");
function updateResolutionFields() {
  const custom = resolution.value === "custom";
  customResolution.hidden = !custom;
  outputForm.elements.width.disabled = !custom;
  outputForm.elements.height.disabled = !custom;
}
resolution.onchange = updateResolutionFields;
async function call(path, body) {
  const res = await fetch("/v1/" + path, body === undefined ? {} : {
    method: "POST", headers: {"Content-Type":"application/json", "X-CSRF-Token":csrf || ""},
    body: JSON.stringify(body)
  });
  if (!res.ok) {
    const error = await res.json().catch(() => ({}));
    throw Error(typeof error.detail === "string" ? error.detail : "Request returned " + res.status);
  }
  return await res.json();
}
async function refresh() {
  try {
    const data = await call("status");
    showStatus(data);
    if (data.output) {
      document.querySelector("#screens").replaceChildren(...data.output.screens.map(name => new Option(name)));
      if (!outputReady && data.output.active) {
        const active = data.output.active;
        for (const [key, value] of Object.entries(active)) outputForm.elements[key].value = value;
        const savedSize = active.width + "x" + active.height;
        resolution.value = [...resolution.options].some(option => option.value === savedSize) ? savedSize : "custom";
        updateResolutionFields();
        outputReady = true;
      }
    }
  }
  catch (error) { displayState.textContent = error.message; }
}
function signedIn(session) {
  csrf = session.csrf;
  document.querySelector("#account").hidden = true;
  document.querySelector("#management").hidden = false;
  notice.textContent = "";
  controlEnabled = session.control_api !== false;
  canControl = controlEnabled && session.role !== "viewer";
  displayState.hidden = !controlEnabled;
  document.querySelector("#status-panel").hidden = !controlEnabled;
  outputForm.hidden = !controlEnabled || Boolean(session.role && session.role !== "admin");
  if (document.querySelector("#sso")) document.querySelector("#sso").hidden = true;
  canEdit = session.web_editor !== false && (!session.role || session.role === "admin");
  liveButton.hidden = !canEdit || !session.live_preview;
  controls.querySelector("a").hidden = !canEdit;
  if (!controlEnabled || session.role === "viewer") {
    controls.querySelectorAll("[data-action],label").forEach(element => element.hidden = true);
  }
  if (controlEnabled) refresh();
}
form.onsubmit = async event => {
  event.preventDefault();
  try { signedIn(await call("login", Object.fromEntries(new FormData(form)))); form.reset(); }
  catch (error) { notice.textContent = error.message; }
};
controls.onclick = async event => {
  const action = event.target.dataset.action;
  if (!action) return;
  try { showStatus(await call("actions", {action, layout:layout.value})); notice.textContent = ""; }
  catch (error) { notice.textContent = error.message; }
};
outputForm.onsubmit = async event => {
  event.preventDefault();
  const data = Object.fromEntries(new FormData(outputForm));
  if (resolution.value !== "custom") [data.width, data.height] = resolution.value.split("x");
  for (const key of ["width", "height", "fps"]) data[key] = Number(data[key]);
  try { await call("output", data); await refresh(); notice.textContent = ""; }
  catch (error) { notice.textContent = error.message; }
};
document.querySelector("#logout").onclick = async () => { await call("logout", {}); location.reload(); };
call("session").then(signedIn).catch(() => {});
setInterval(() => { if (csrf && controlEnabled) refresh(); }, 3000);
</script></body></html>""".replace("__WEB_THEME__", WEB_THEME)

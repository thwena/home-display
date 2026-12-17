"""Command-line entry point and console-only credential enrollment."""
import argparse
from getpass import getpass
import os
from pathlib import Path

from .config import atomic_write, load, save


def resolution(value):
    try:
        width, height = (int(part) for part in value.lower().split("x"))
        if width < 320 or height < 200:
            raise ValueError
        return width, height
    except ValueError:
        raise argparse.ArgumentTypeError("Use WIDTHxHEIGHT, at least 320x200") from None


def main(argv=None):
    parser = argparse.ArgumentParser(prog="home-display")
    parser.add_argument("--demo", action="store_true")
    parser.add_argument("--cameras", type=int, choices=range(1, 7), default=2)
    parser.add_argument("--streamdeck", choices=["none", "mini"], default="none")
    parser.add_argument("--resolution", type=resolution, default=(1280, 720))
    parser.add_argument("--usb-deck", action="store_true")
    parser.add_argument("--fullscreen", action="store_true")
    parser.add_argument("--config", type=Path)
    parser.add_argument("--credentials", type=Path)
    parser.add_argument("--state-dir", type=Path, default=Path(os.environ.get(
        "XDG_STATE_HOME", Path.home() / ".local/state")) / "home-display")
    parser.add_argument("--management-port", type=int)
    parser.add_argument("--tls-cert")
    parser.add_argument("--tls-key")
    parser.add_argument("--oidc", type=Path)
    actions = parser.add_subparsers(dest="command")
    validate = actions.add_parser("validate")
    validate.add_argument("file", type=Path)
    apply = actions.add_parser("apply")
    apply.add_argument("file", type=Path)
    apply.add_argument("target", type=Path)
    rollback = actions.add_parser("rollback")
    rollback.add_argument("file", type=Path)
    pin = actions.add_parser("enroll-pin")
    pin.add_argument("--replace", action="store_true")
    admin = actions.add_parser("enroll-admin")
    admin.add_argument("username")
    admin.add_argument("--replace", action="store_true")
    issue = actions.add_parser("issue-token")
    issue.add_argument("label")
    issue.add_argument("--scope", choices=["read", "control", "emergency"], default="read")
    issue.add_argument("--days", type=int, choices=range(1, 366), default=30, metavar="1–365")
    actions.add_parser("revoke-token")
    opts = parser.parse_args(argv)
    try:
        return execute(opts)
    except (OSError, ValueError, ImportError) as error:
        parser.exit(2, f"home-display: {error}\n")


def execute(opts):
    if opts.demo and (opts.command or opts.config or opts.credentials or opts.management_port
                      or opts.tls_cert or opts.tls_key or opts.usb_deck or opts.oidc):
        raise ValueError("Demo runs with isolated synthetic settings")
    if opts.command == "validate":
        load(opts.file)
        print("Configuration valid")
        return 0
    if opts.command == "apply":
        save(opts.target, opts.file.read_text())
        return 0
    if opts.command == "rollback":
        save(opts.file, opts.file.with_suffix(opts.file.suffix + ".bak").read_text())
        return 0

    from .auth import PinVerifier, Store, enroll_pin
    if opts.command in {"enroll-pin", "enroll-admin"}:
        secret = getpass("New credential: ")
        if secret != getpass("Confirm credential: "):
            raise ValueError("Credentials do not match")
        if opts.command == "enroll-pin":
            enroll_pin(opts.state_dir, secret, opts.replace)
        else:
            Store(opts.state_dir).enroll(opts.username, secret, opts.replace)
        return 0
    if opts.command == "issue-token":
        token, _ = Store(opts.state_dir).issue(opts.label, opts.scope, opts.days * 86400)
        print(token)
        return 0
    if opts.command == "revoke-token":
        Store(opts.state_dir).revoke(getpass("Token to revoke: "))
        return 0

    from .widgets import builtins
    from .renderer import run

    server = bridge = verify = None
    gap = 8
    controls = {}
    if opts.demo:
        from .sim import demo_display
        display, video = demo_display(opts.cameras)
        registry = builtins()
    else:
        from .gstreamer import Video, load_credentials
        if opts.config is None:
            raise ValueError("Specify --config or --demo")
        cfg = load(opts.config)
        controls = cfg.controls
        registry, display, gap = builtins(cfg.disabled), cfg.display, cfg.gap
        video = Video(cfg.sources, load_credentials(opts.credentials), cfg.release_delay)
        verify = PinVerifier(opts.state_dir)
        pin_path = opts.state_dir / "pinned-layout"

        def load_pin():
            return pin_path.read_text() if pin_path.exists() else None

        def save_pin(page):
            if page is None:
                pin_path.unlink(missing_ok=True)
            else:
                atomic_write(pin_path, page.encode())

        display.attach_pin_storage(load_pin, save_pin)
        if opts.management_port is not None:
            if not 1 <= opts.management_port <= 65535:
                raise ValueError("Invalid management port")
            if not opts.tls_cert or not opts.tls_key:
                raise ValueError("Management requires --tls-cert and --tls-key")
            from .management import Bridge, create_app, start
            bridge = Bridge()
            oidc = None
            if opts.oidc:
                from .oidc import OIDC
                oidc = OIDC(opts.oidc)
            app = create_app(display, video, bridge, Store(opts.state_dir),
                             config_path=opts.config, oidc=oidc)
            server = start(app, opts.management_port, opts.tls_cert, opts.tls_key)
    try:
        return run(display, registry, video, opts, gap, verify, bridge, controls)
    finally:
        if server:
            server.should_exit = True


if __name__ == "__main__":
    raise SystemExit(main())

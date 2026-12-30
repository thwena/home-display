"""Command-line entry point and console-only credential enrollment."""
import argparse
import json
from getpass import getpass
from ipaddress import IPv4Address
import os
import sys
import subprocess
from pathlib import Path

from .config import atomic_write, load, save
from .modules import LEGACY_WEB_MODULES, MODULES, status
from .outputs import ORIENTATIONS, Output, prepare_environment


def resolution(value):
    try:
        width, height = (int(part) for part in value.lower().split("x"))
        if width < 320 or height < 200:
            raise ValueError
        return width, height
    except ValueError:
        raise argparse.ArgumentTypeError("Use WIDTHxHEIGHT, at least 320x200") from None


def management_lan_ip(value):
    address = IPv4Address(value)
    if address.is_unspecified or address.is_multicast:
        raise ValueError("Expected a specific unicast IPv4 address")
    return str(address)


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
    parser.add_argument("--management-lan-ip", type=management_lan_ip)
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
    issue.add_argument("--scope", choices=["read", "control", "emergency", "entity_status", "display_unlock"], default="read")
    issue.add_argument("--days", type=int, choices=range(1, 366), default=30, metavar="1–365")
    actions.add_parser("revoke-token")
    actions.add_parser("sync-api-keys", help="Read the managed API key list as JSON from stdin")
    modules = actions.add_parser("modules")
    modules.add_argument("operation", choices=["list", "status", "packages", "install", "enable", "disable"])
    modules.add_argument("name", nargs="?", choices=sorted(MODULES))
    modules.add_argument("--selected", nargs="*", choices=sorted(MODULES))
    modules.add_argument("--layout-stdin", action="store_true")
    outputs = actions.add_parser("output")
    outputs.add_argument("kind", choices=["hdmi", "displaylink", "ndi"])
    outputs.add_argument("--target", default="")
    outputs.add_argument("--size", type=resolution, default=(1280, 720))
    outputs.add_argument("--fps", type=int, default=15)
    outputs.add_argument("--orientation", choices=ORIENTATIONS, default="auto")
    outputs.add_argument("--preserve-settings", action="store_true")
    opts = parser.parse_args(argv)
    try:
        return execute(opts)
    except (OSError, ValueError, ImportError) as error:
        parser.exit(2, f"home-display: {error}\n")


def execute(opts):
    if opts.demo and (opts.command or opts.config or opts.credentials or opts.management_port
                      or opts.management_lan_ip or opts.tls_cert or opts.tls_key or opts.usb_deck or opts.oidc):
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

    if opts.command == "modules":
        import yaml
        from .config import parse
        cfg = parse(sys.stdin.read()) if opts.layout_stdin else load(opts.config) if opts.config else None
        enabled = cfg.display.enabled if cfg else frozenset(opts.selected or ())
        if opts.operation == "install":
            if not opts.name or os.geteuid() != 0:
                raise ValueError("Specify a module and run installation as root")
            packages = MODULES[opts.name].packages
            if packages:
                return subprocess.run(["apt-get", "install", "--no-install-recommends", *packages],
                                      check=False).returncode
            return 0
        if opts.operation == "packages":
            print("\n".join(sorted({pkg for name in enabled for pkg in MODULES[name].packages})))
            return 0
        if opts.operation in {"enable", "disable"}:
            if not cfg or not opts.name:
                raise ValueError("Specify --config and a module name")
            document = yaml.safe_load(opts.config.read_text())
            enabled = set(enabled)
            if opts.operation == "enable":
                enabled.add(opts.name)
            else:
                enabled.discard(opts.name)
            document["modules"] = sorted(enabled)
            disabled = [item for item in document.get("disabled_modules", []) if item != opts.name]
            if opts.operation == "disable" and opts.name in LEGACY_WEB_MODULES:
                disabled.append(opts.name)
            document["disabled_modules"] = disabled
            save(opts.config, yaml.safe_dump(document, sort_keys=False))
            return 0
        print(json.dumps(status(enabled), indent=2))
        return 0
    if opts.command == "output":
        from dataclasses import asdict
        from .auth import private_directory
        path = private_directory(opts.state_dir) / "output.json"
        output = Output(opts.kind, opts.target, *opts.size, opts.fps, orientation=opts.orientation)
        if opts.preserve_settings:
            saved = Output(**json.loads(path.read_text())) if path.exists() else None
            configured = load(opts.config).output if opts.config else None
            output = next((candidate for candidate in (saved, configured)
                           if candidate and candidate.kind == opts.kind), output)
        atomic_write(path, json.dumps(asdict(output)).encode())
        return 0

    from .auth import PinVerifier, Store, enroll_pin
    if opts.command in {"enroll-pin", "enroll-admin"}:
        secret = getpass("New credential: ")
        if secret != getpass("Confirm credential: "):
            raise ValueError("Credentials do not match")
        if opts.command == "enroll-pin":
            enroll_pin(opts.state_dir, secret, opts.replace)
            print(f"PIN enrolled successfully in {opts.state_dir}")
        else:
            Store(opts.state_dir).enroll(opts.username, secret, opts.replace)
        return 0
    if opts.command == "issue-token":
        token, _ = Store(opts.state_dir).issue(opts.label, opts.scope, opts.days * 86400)
        print(token)
        return 0
    if opts.command == "sync-api-keys":
        try:
            entries = json.load(sys.stdin)
        except json.JSONDecodeError:
            raise ValueError("Managed API keys must be valid JSON") from None
        changed = Store(opts.state_dir).sync_api_keys(entries)
        print("changed" if changed else "unchanged")
        return 0
    if opts.command == "revoke-token":
        Store(opts.state_dir).revoke(getpass("Token to revoke: "))
        return 0

    from .widgets import builtins

    server = bridge = verify = None
    gap = 8
    controls = {}
    output = None
    if opts.demo:
        from .sim import demo_display
        display, video = demo_display(opts.cameras)
        registry = builtins()
    else:
        from .video import VideoSlot
        if opts.config is None:
            raise ValueError("Specify --config or --demo")
        cfg = load(opts.config, allow_legacy_ids=True)
        controls = cfg.controls
        registry, display, gap = builtins(cfg.disabled), cfg.display, cfg.gap
        video = VideoSlot()
        video.configure(cfg, opts.credentials)
        output_path = opts.state_dir / "output.json"
        output = Output(**json.loads(output_path.read_text())) if output_path.exists() else cfg.output
        prepare_environment(output)
        if opts.usb_deck and "streamdeck" not in display.enabled:
            raise ValueError("--usb-deck requires the streamdeck module in the layout")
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
                             config_path=opts.config, oidc=oidc, output_path=output_path)
            server = start(app, opts.management_port, opts.tls_cert, opts.tls_key, opts.management_lan_ip)
    from .renderer import run
    try:
        return run(display, registry, video, opts, gap, verify, bridge, controls, output)
    finally:
        if server:
            server.should_exit = True


if __name__ == "__main__":
    raise SystemExit(main())

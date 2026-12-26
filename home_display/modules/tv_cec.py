"""HDMI-CEC actions using the Linux CEC adapter."""
import re
import subprocess
from time import monotonic


TV_ACTIONS = ("tv.wake", "tv.standby", "tv.show_display")


class CecError(ValueError):
    pass


def send(action, device):
    if action not in TV_ACTIONS:
        raise CecError("Unknown HDMI-CEC action")
    deadline = monotonic() + 1.7

    def command(*options):
        try:
            result = subprocess.run(
                ["cec-ctl", "-d", device, *options],
                capture_output=True, text=True, check=True,
                timeout=max(0.001, deadline - monotonic()),
            )
        except FileNotFoundError as error:
            raise CecError("Install v4l-utils for HDMI-CEC") from error
        except subprocess.TimeoutExpired as error:
            raise CecError("HDMI-CEC command timed out") from error
        except (OSError, subprocess.CalledProcessError) as error:
            raise CecError("Cannot use the configured HDMI-CEC adapter") from error
        if re.search(r"Tx,.*(?:not acknowledged|error|timeout|arbitration lost)",
                     result.stdout, re.IGNORECASE):
            raise CecError("HDMI-CEC transmission failed")
        return result.stdout

    info = command()
    physical = re.search(r"Physical Address\s*:\s*([0-9a-f](?:\.[0-9a-f]){3})", info, re.IGNORECASE)
    if not physical or physical[1].lower() == "f.f.f.f":
        raise CecError("The HDMI-CEC adapter has no connected output")
    if re.search(r"Logical Address Mask\s*:\s*0x0+\b", info):
        command("--playback")
    if action == "tv.standby":
        command("--to", "0", "--standby")
    else:
        command("--to", "0", "--image-view-on")
        if action == "tv.show_display":
            command("--to", "0", "--active-source", f"phys-addr={physical[1]}")

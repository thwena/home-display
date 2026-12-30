# Home Display

Home Display is a native Linux camera viewer. A single Qt compositor draws
camera, clock and diagnostics widgets. The process starts on the privacy clock
and starts decoders after a successful local unlock. Management and Home
Assistant can lock the display and request layouts through the API.

## Run the simulator

Use Python 3.11 or newer in a virtual environment.

```bash
python3 -m venv .venv
. .venv/bin/activate
pip install -e '.[qt,management]'
home-display --demo --cameras 2 --streamdeck mini --resolution 1920x1080
```

Click **Unlock demo** to show the two moving synthetic sources. Choose
**Camera 1**, **Camera 2** or **Overview** to switch layouts. Open **More**
to show diagnostics, lock, toggle fullscreen or cycle a synthetic source
through disconnect, frozen delivery and recovery. Frozen delivery is detected
after two seconds. The simulator uses memory-only settings and supports
`--fullscreen` and up to six sources.

## Native Linux setup

Debian 13 publishes `python3-pyside6.qtwidgets` for ARM64 and x86-64.
On Debian 13 or Raspberry Pi OS Trixie 64-bit, check the device's repositories
with `apt-cache policy python3-pyside6.qtwidgets python3-gi gir1.2-gst-plugins-base-1.0`.
Use the distro Python so Qt and GObject introspection load the distro libraries.

```bash
sudo apt install python3-pyside6.qtwidgets python3-gi python3-yaml python3-argon2 \
  gir1.2-gstreamer-1.0 gir1.2-gst-plugins-base-1.0 \
  gstreamer1.0-plugins-base gstreamer1.0-plugins-good gstreamer1.0-libav
/usr/bin/python3 -m home_display.cli validate examples/display.yaml
/usr/bin/python3 -m home_display.cli enroll-pin
/usr/bin/python3 -m home_display.cli --config examples/display.yaml
```

Copy the example to a local location and replace the documentation endpoints with
RTSP restreams. When the server requires credentials, put them in an owner-only
JSON file with credential IDs mapped to username/password pairs and pass
`--credentials /path/to/rtsp.json`. Keep the credentials file at mode 0600.
Set **Credential ID** in the Cameras tab (`credential_id` in YAML) to reuse
one entry across multiple camera sources. Omit it to look up credentials by
source ID, as in existing layouts. Main and substreams share the same
credentials. Audio is excluded at the
GStreamer source. Decoders are shared by source and selected quality, and
inactive decoders stop after the configured grace period. Diagnostics show
the decoder elements reported by GStreamer.

For a physical Stream Deck enable the `streamdeck` module, select its physical
model in the layout editor (or set `deck_model: mini`, `standard`, `plus`, or `xl` at
the top level of the YAML), and install the optional
`deck` dependencies in the environment used to run the app. The Linux user
session needs access to the device via your distribution's HID rules.
The local PIN uses four to 32 presses on keys 1–6. The keypad shows the
number of entered digits, discards partial entry after 20 seconds and supports
holding a key to clear. Use the on-screen PIN prompt when no Deck is attached.
Use `enroll-pin --replace` as the display account from a trusted local console
for recovery.

For systemd, use the example under `packaging/`. The session must activate
`graphical-session.target` and pass its graphical environment to the user
manager. Start at 1080p. The first production boot displays the clock while
credentials, network and video availability are independently provisioned.

## Change layouts

Coordinates are fractional `[x, y, width, height]` in top-left order.
The camera quality defaults to `auto`, selecting the substream for tiles
covering at most half the display when it is configured. Use `main` to
override this selection. The renderer polls the active file and applies
valid changes on its own thread. Saving in the web editor keeps an unlocked
display unlocked unless the edit enables privacy. Changes made directly to the
YAML still follow the normal reload lock behavior.
Invalid edits leave the running configuration in place.

```bash
home-display validate edit.yaml
home-display apply edit.yaml display.yaml
home-display rollback display.yaml
```

In **Layouts**, select a page or create one with **New page**. Choose a type
and click **Add widget**. The first widget fills an empty page. Additional
widgets use free space or ask before arranging the page into a grid.
Select a widget on the board or in the list to edit, rename, duplicate or
delete it. **Rename label** keeps the control ID stable.
**Change ID** sets a case-sensitive ID unique across all pages (1–120
characters). The editor trims outer whitespace and updates matching
countdown and announcement buttons. Update external API clients separately.
Older layouts with shared IDs can open for repair. Rename duplicates before
saving. A shared control keeps targeting the remaining original ID.
Camera widgets require an enabled camera module and configured sources.

Use **Set as startup** to change the default page. The lock page remains
separate. Page renames update layout buttons and countdown return pages.
External API callers must update renamed page targets separately.
The editor protects the startup page, lock page and referenced controls
against accidental deletion. Changes take effect after **Save**.

The local browser editor supports geometry preview, drag and resize on a 5%
grid, numeric geometry, an even grid preset, undo and redo, and YAML editing.
Use **Use YAML** to parse direct YAML changes before saving. Saving checks
the document revision and preserves a backup. The editor uses diagram
previews without camera images.

The optional `controls` map defines button pages sized to the selected model, beginning
with `main`. A button has a `label` and `action`. Use a `target` layout for
`select` or another control page for `page`. Other actions are `auto`, `pin`,
`lock`, `diagnostics` and `fullscreen`. The display replaces all controls with
the local unlock prompt while locked.

## Management API

Install the `management` extra, run `home-display enroll-admin admin`
from the local console, and start the display with `--management-port 8443
--tls-cert /path/to/cert.pem --tls-key /path/to/key.pem`. The server listens
on 127.0.0.1. For LAN clients, provision a trusted TLS reverse proxy with a
verified upstream TLS connection. Run `home-display issue-token automation
--scope control` to create an automation credential. Store the returned value
privately. Use `read` for clients only reading state and `emergency` only
for explicitly authorized emergency requests. Revoke a token with
`home-display revoke-token` from the local console.

| Route | Access | Purpose |
| --- | --- | --- |
| GET /v1/health, /v1/status | Read or higher | Layout, mode, lock, trigger, remaining time and permitted stream health |
| WS /v1/status/ws | Bearer token | Status updates, with continued token validity checks |
| POST /v1/actions | Control or higher | Select, pin, auto, diagnostics and lock |
| POST /v1/login, /v1/logout | Local admin account | Browser session lifecycle |
| GET /editor | Local admin session | Browser layout editor |

Example action payload for the REST API:

```json
{"action":"select","layout":"focus","mode":"event","trigger":"entry-door","duration":30,"priority":20}
```

Send the API token in the `Authorization: Bearer` header. An active request
with the same caller and trigger is deduplicated. Privacy lock takes
precedence over every request. When unlocked, the display chooses emergency,
pinned, manual, event, then default. Pinned layouts persist across restarts,
but each restart begins locked. The browser uses a secure HttpOnly session
cookie and a CSRF token for writes. Browser login and API actions have no
display unlock capability.

## Optional OpenID Connect

Pass `--oidc /path/to/oidc.json` to management with an owner-only settings file.
Set `issuer`, `client_id`, `client_secret`, and `redirect_uri` for your
provider. The external HTTPS redirect URI ends in `/v1/oidc/callback`.
Set `role_claim` to the ID token claim that carries trusted groups
(default `groups`) and `roles` to a mapping of provider group names to
`admin`, `operator` or `viewer`. Register a confidential authorization-code
client using the client-secret Basic token endpoint authentication method.
Set `console_only_recovery` to true to disable browser password login
while SSO is configured. Administrators can edit layouts, operators can
control the display and viewers can inspect state. All roles remain subject
to the local privacy lock.

## Validation

```bash
QT_QPA_PLATFORM=offscreen python -m unittest discover -s tests -v
```

For a real synthetic RTSP test, install `gir1.2-gst-rtsp-server-1.0` and
`gstreamer1.0-plugins-ugly` in addition to the native GStreamer dependencies.

```bash
HOME_DISPLAY_RTSP_TEST=1 /usr/bin/python3 -m unittest discover -s tests -p test_rtsp.py -v
```

The test creates a loopback-only moving H.264 RTSP fixture on TCP port 18554.
It verifies first-frame delivery, retained imagery after process loss and
automatic recovery when the fixture restarts. CI has separate jobs for
the Qt simulator and Linux RTSP fixture.

For hardware validation, verify boot and unclean restart start on the clock,
HDMI hotplug, sleep/wake, RTSP stall and reconnect, USB loss/reconnect and
Deck PIN enrollment/recovery. Measure sustained CPU, RAM, dropped frames,
temperature and network throughput with two and six feeds, using main and
substream combinations. Record 1080p and 4K results separately.

Remaining work includes Git-backed layout editing, Deck-to-HA calls, hardware-specific diagnostics, hardware power management, and desktop FIDO2 integration.

## Standalone Debian installation and module selection

On a dedicated Debian 13 or Raspberry Pi OS Lite Trixie 64-bit machine,
check out a reviewed release and run the installer:

```bash
sudo ./install.sh hdmi examples/clock-only.yaml
# Or use displaylink or ndi as the first argument.
```

The clock-only configuration has no camera sources, GStreamer, PIN, or
management server. A layout can place several clock widgets with independent
`settings` for timezone, format, seconds, date, colors, font and brightness.
The installer retains an existing `/var/lib/home-display/display.yaml`
and the service account's state. Use `clock-and-countdown.yaml` for examples
of local control buttons and expiration handling. For the private Homelab,
pass the same module names and a pinned archive to the Ansible role.

The config's `modules` list selects `clock`, `date`, `camera`, `streamdeck`,
`countdown`, `announcements` and `diagnostics`. Legacy layouts infer modules
from their widgets and stream settings. A legacy `lock_page` preserves locked
startup. A clock-only layout can omit it. Layouts with camera widgets remain
private even when no dedicated lock page is configured. Disabled widgets
remain in the layout and are skipped at runtime. A layout reload attaches or detaches the physical Stream Deck when its
module selection changes.

```bash
home-display --config display.yaml modules status
sudo home-display modules install camera
home-display --config display.yaml modules enable camera
home-display --config display.yaml modules disable camera
home-display --config display.yaml modules packages
```

The installer and Ansible use the same package catalog. Install and enable are
separate operations. Disabling a module retains dependencies and configuration.

## Output selection

`output` accepts `kind` (`hdmi`, `displaylink`, or `ndi`), `target`, `width`,
`height`, and `fps`. For physical outputs, leave `target` empty for the
default monitor or use the screen name reported in management. For NDI,
`target` is the sender name. The standalone NDI service runs offscreen
without greetd, a monitor or a desktop session. Install a compatible NDI
runtime and GStreamer's `gst-plugin-ndi` independently, then check
`gst-inspect-1.0 ndisink` before running the installer. The installer does
not fetch or redistribute the NDI runtime or DisplayLink drivers. DisplayLink
must already be recognized as a screen by the guest compositor.

An administrator can select the output through the web UI. It saves a
separate `output.json` override in the application state directory so
layout edits do not change the selected output. An unavailable physical
target or NDI plugin is rejected before replacing the current output.
An offscreen-only service cannot create a physical login session. To switch a
standalone host from that service to a physical kiosk, rerun the installer with
`hdmi` or `displaylink`. For CLI reconfiguration within the same service
type:

```bash
home-display --state-dir /path/to/state output ndi --target "Main display"
```

Standalone management is optional. Before rerunning the installer, create
`/etc/home-display/management.env` with `HOME_DISPLAY_MANAGEMENT_PORT`,
`HOME_DISPLAY_TLS_CERT` and `HOME_DISPLAY_TLS_KEY`, and provision a key
readable by the display account. Enroll credentials with the CLI using
`--state-dir /var/lib/home-display`. Management remains loopback-only.
One active output is supported. Physical DisplayLink and NDI receiver
interoperability require hardware validation.

## Countdown and announcements API

Authenticated `GET /v1/capabilities` lists layout IDs, supported actions,
and widget targets. `GET /v1/status` and the status stream include output and
module health and timer state. Countdown actions use the widget ID as
`target`:

```json
{"action":"countdown.start","target":"main-timer","seconds":300}
```

`countdown.pause`, `countdown.resume`, `countdown.stop` and `countdown.reset`
use the same target. Countdown time is monotonic. Use `on_expiry: hide` to
hide the widget at zero and `return_layout` to stay on a follow-up layout
until the next selection. A newer layout selection takes precedence over
a pending countdown return.

Use **Countdown overlay (all unlocked pages)** in the widget menu to show
a timer across layouts after a countdown action starts it. The overlay
defaults to hiding at expiry. Enable **Include lock screen** if it should
also appear while locked. Sleep hides the overlay.
Timers and announcements are transient and clear at process restart.
Announcement actions accept `target`, `text`, and an optional `expires`
duration in seconds. `announcement.clear` restores the configured text.
`blank` and `restore` keep the process running and preserve camera privacy.

### Clock sizing and analog faces

Use **Add widget → Date** for a standalone date. Choose a preset or type
a pattern like `ddd, MMM D • YYYY` or `DD/MM/YYYY` in **Format**. The
sample illustrates the pattern. The display uses its local time zone unless
you set `timezone` in YAML. Weekdays use `dddd` or `ddd`, months use
`MMMM`, `MMM`, `MM` or `M`, days use `DD` or `D`, and years use `YYYY` or `YY`.
Each component and the separators can have their own color.

Digital clocks support individual hour, minute, second, colon and AM/PM
colors. **Use main color for all parts** clears color overrides for a date
or digital clock. Analog hands retain their own settings.

For analog clocks, adjust each hand independently in the layout editor.
Length is 10–90% of the dial radius. Thickness is 25–200% of the original
hand width. Clear a field to restore the face default. Enable seconds to
show the second hand controls. In YAML, use `hour_length_percent: 45` or
`minute_thickness_percent: 120` under `settings`. Both options accept
the prefixes `hour`, `minute`, and `second`.

Set `size_percent` from 1 to 100 inside a clock widget's `settings`.
For a digital clock it targets the width, with a height limit to keep the
text inside the box. For analog it targets the height available to the face,
with a width limit to keep the face round and inside the box. An enabled
date reserves space below the clock. At 100 the renderer leaves a small
margin. Existing pixel-based `size` values still work when `size_percent`
is omitted.

```yaml
settings:
  style: analog
  size_percent: 100
  face: numbers
  seconds: false
  date: false
```

Analog faces are `ticks` (default), `numbers` (1–12), `railway` (minute
marks), `minimal` (four marks without an outer ring), and `classic`
(numerals, minute marks, rounded hands, and a red second hand).

Analog hour and minute hands accept `hand_style: bars` (default), `spade`,
or `diamond`. The optional thin second hand keeps its shape. Set
`hour_color`, `minute_color`, and `second_color` independently with six-digit
hex colors, or leave them unset to use the face defaults.

Use `face: quarter-numbers` to replace the four quarter-hour marks with
12, 3, 6, and 9. Use `face: quarter-diamonds` for elongated diamond marks
at those same positions. Both retain the other eight hour ticks.

### Announcements across pages

Use **Announcement overlay (all unlocked pages)** to add a banner without rearranging the page. Alternatively, create one Announcement on a regular page. Set its ID and rectangle, then
enable **All unlocked pages** (`settings.all_pages: true`). Manage it on
that original page. Deleting the page also removes its announcements.
The widget stays hidden, including its background, until a trigger arrives.
Send this body to the authenticated `POST /v1/actions` endpoint:

```json
{"action":"announcement.show","target":"alert","text":"Doorbell","expires":15}
```

The message follows page changes without switching layouts. It draws above
normal widgets and diagnostics. Layer orders simultaneous global messages.
Locking or sleeping hides the overlay. An unexpired message can reappear
after unlocking. Omit `expires` to keep it until `announcement.clear` is
sent to the same target. Existing page-local announcements are unchanged.

### Stream Deck + dials

Select Stream Deck + in the visual editor and enable the `streamdeck`
module. Each button page has eight keys and four optional dial mappings.
Set a label for the touch strip and assign an existing control action to
turn left, turn right, or press. Dial actions are ignored while the display
is locked or asleep. The touch strip shows labels.

The equivalent YAML uses a top-level map keyed by button page and dial
position. The button page must also exist under `controls`.

```yaml
deck_model: plus
deck_dials:
  main:
    "1":
      label: Layout
      left: {action: select, target: overview}
      right: {action: select, target: clock}
      press: {action: auto}
```

### Stream Deck key appearance and action order

Open the **Stream Deck** view in the editor and select a key. Set its label,
font size, text color, and background. Use **Add action** to append steps.
**Apply key** records the changes in the editor and **Save** writes the
layout. Steps run in order on one press. Locking or blanking stops the
sequence. The other keys and dials keep their own mappings.

```yaml
controls:
  main:
    - label: Overview
      action: select
      target: overview
      font_size: 20
      foreground: "#ffffff"
      background: "#214666"
      then:
        - action: pin
```

### Countdown expiry and lock-screen announcements

In a Countdown widget, select an **Expiry announcement** that is configured
for all unlocked pages. Optionally set the message and visibility duration.
If no message is set, Home Display uses the target's configured text or
`Countdown complete`. The default duration is 15 seconds. Any configured
return layout still takes effect.

Use **Announcement overlay (including lock screen)** when the triggered
message may be seen while locked. It has the same API actions as other
announcements, and it stays hidden until triggered. A sleeping display
hides all announcements. Countdown expiry announcements use unlocked-only
targets.

### Wait between actions

Use **Wait** in Stream Deck key and Plus dial sequences or in countdown expiry
actions. The next step runs after the configured delay. The display and other
controls continue to run during the wait.

API clients can post an ordered sequence to `/v1/actions/sequence` using a token
with control access. The endpoint returns when the sequence is accepted.
For example:

```json
{"steps":[{"action":"camera.show","target":"door-overlay"},{"action":"wait","seconds":10},{"action":"camera.hide","target":"door-overlay"}]}
```

## Home Assistant features and web access

The HTTPS listener can serve three independent modules:

- `web_editor`: browser sign-in and layout editing.
- `control_api`: display status and control for Home Assistant or other API clients.
- `entity_status`: a dedicated entity-state endpoint and HA entity status widgets.

Existing layouts keep the web editor and control API enabled for compatibility.
To opt out of either, list it under `disabled_modules` or use the CLI's
`modules disable` command. For an editor-only display, disable `control_api`
and leave `entity_status` off. The browser can still sign in and edit layouts.

Add an **HA entity status** widget to an unlocked layout and enter the full HA
entity ID, such as `cover.garage_door` or `lock.front_door`. Adding the widget in
the editor enables the module. In widget settings, set **Label** to identify
the device, such as Front Door or Garage Door. **Icon** defaults to Automatic,
which picks a padlock, light bulb, or power icon for locks, lights, and
switches. Cover and binary sensor IDs containing garage, door, window, or gate
as a separate word also get matching icons. Choose any of the seven icon types
explicitly or use text only. A shared question mark appears when an icon has no
confirmed binary state. Turn off **Show state text** to show only the icon and
label. When editing YAML with an explicit module list,
include `entity_status`. Issue a dedicated token with
`home-display --state-dir PATH issue-token ha-states --scope entity_status`.
This token only works at `/v1/entity-status`. Home Display only accepts entity
IDs assigned to widgets and shows `unavailable` after 60 seconds without updates.

## Layout backgrounds and previews

Open **Page background** in the layout editor to choose a solid color or upload
a JPEG, PNG, or WebP photo. Choose Fill or Fit and set the dim level. Backgrounds
belong to individual layouts, including the lock page. **Preview layout** renders
the selected draft at the display's aspect ratio without changing its output.
Camera tiles in draft previews are placeholders.

To enable snapshots of the active display, turn on **Allow live output snapshots
for signed-in admins** in the editor and save. Then use **View live output** on
the management page. Refresh requests a new image. The snapshot uses the current
lock state when it is captured and shows a black canvas while the display sleeps.
This setting defaults to off. Draft previews and uploads follow the regular
unlocked-editor access policy.

Photo uploads are limited to 8 MB and 25 megapixels and are resized to a
maximum of 1920 pixels on the longest side. The private photo store is in
the `backgrounds/` directory next to the layout file. Include it in layout
backups and retain it when moving the layout to a new device.

## Current weather and forecast

Add **Current weather** or **Weather forecast** in the layout editor and enter
the same Home Assistant weather entity ID, such as `weather.home`. Current
weather shows a condition icon, temperature, and condition text. The forecast
shows up to five days with condition icons and provider-supplied high and low
temperatures. Both can be placed on the lock page.

Enable entity publishing in the Home Display HA integration and select the
weather entity there. Use an integration release that sends temperatures and
daily forecasts. The weather provider must support daily forecasts for the
forecast widget. The two weather modules can run independently of each other
and the generic entity status widget. Where Ansible manages the module list,
include `weather` for current conditions and `weather_forecast` for the forecast.
The display falls back to Unavailable when its HA feed expires.

## Display orientation and editor grid

In **Display output**, set **Orientation** to Automatic, Landscape, or Portrait
and apply the output. The equivalent YAML key is `output.orientation`, and the
local `output` command accepts `--orientation`. Automatic follows the current
screen shape or configured NDI dimensions. For physical outputs, Home Display
rotates its rendered content by 90° clockwise when the requested shape differs
from the screen. NDI publishes frames in the requested shape. Reload the layout
editor to preview the active output aspect ratio.

The **Grid snap** dropdown applies to dragging and resizing. Choose Off, 0.25%,
0.5%, 1%, 2.5%, 5%, or 10%. Each increment is a percentage of the display width
or height. The numeric geometry fields also accept exact normalized coordinates.

## Remote unlock for Home Control

Set `remote_unlock: true` at the top level of the layout YAML to enable
`POST /v1/unlock`. Privacy and the control API must also be enabled. Issue a
dedicated credential on the display host:

```bash
home-display --state-dir /var/lib/home-display issue-token home-control --scope display_unlock
```

Store the credential on the Home Control server and send it as a bearer token
over HTTPS. This credential is scoped to this endpoint. A successful request
returns `{"locked":false}`. If the display is asleep, wake it separately
before unlocking. Use the Home Control room's PIN to authorize the request.

## HDMI-CEC TV controls

Add `tv_cec` to the enabled modules and set `cec_device` at the top level
of the layout if the connected output uses an adapter other than `/dev/cec0`.
Use `cec-ctl --list-devices` and the adapter's physical address to identify it.
Home Display reads the current physical address for each command. The module
catalog installs Debian's `v4l-utils` package when selected during provisioning.
The service user needs access to the adapter. On a host where the adapter is
owned by `root:video`, add the service account to `video` and restart the kiosk
session so it picks up the group membership.

Send one of these actions to `POST /v1/actions` with a control credential:

| Action | CEC command |
| --- | --- |
| `tv.wake` | Image View On |
| `tv.standby` | Standby |
| `tv.show_display` | Image View On followed by Active Source |

The actions also work in API sequences and Stream Deck controls. Use
`tv.show_display` before a camera or announcement action to request the
input switch first. A successful CEC send does not confirm the TV completed
the switch. The TV controls are independent of the display privacy lock and
the `display.enable` and `display.disable` actions.

## Display standby and auto-lock

Assign **Disable display** to a Stream Deck key, or send a control-authorized
`POST /v1/actions` with `{"action":"display.disable"}`. The first Stream Deck
key becomes **Enable display** while the output is disabled. An API client can
wake it with `{"action":"display.enable"}` on the same endpoint. These actions
also work in action sequences and countdown expiry actions.

Set **Lock after display disable (seconds)** in the layout editor, or set
`sleep_lock_seconds` at the top level of the layout YAML. The default is 300
seconds. Use 0 to lock immediately when privacy is enabled. Waking before the
delay preserves the existing lock state. Waking after it requires the local PIN
when the display has one configured. Existing `blank` and `restore` actions
retain their immediate-lock behavior.

On Wayland, install `wlopm` and use a compositor that exposes
`zwlr_output_power_manager_v1`, such as Labwc. On X11, the kiosk uses `xset` and requires DPMS
support. Unsupported monitor control falls back to a black output and reports
the reason in `output.power_error` in the status response. NDI sends black
frames while disabled.

## Optional Labwc kiosk

Cage is the default for standalone console installs. To select Labwc, run:

```sh
sudo ./install.sh hdmi examples/clock-only.yaml --compositor labwc
```

Run the installer again with `--compositor cage` to switch back. Use the same
output kind when only changing the compositor. The installer keeps the saved
layout, credentials, PIN, tokens and output target. It starts just one kiosk
session via greetd. Previously installed compositor packages are left in place
so other sessions and rollback can still use them. Headless NDI installs use
neither compositor. The same packages are available on Debian 13 ARM64 and
x86-64.

Home Display runs fullscreen with its existing blank-cursor handling. Use the
display's existing HDMI or DisplayLink output target to select a monitor, for
example:

```yaml
output:
  kind: hdmi
  target: HDMI-A-2
```

For an installed system with a saved output override, choose the monitor in
the management output settings or update the override with the `output` CLI.
Use the connector name the running session reports. The layout still targets
one physical monitor. Labwc can host other native Wayland windows in the same
session, including on another monitor. The bundled profile starts only Home
Display and provides Alt+Tab for switching between deliberately launched
windows. It has no terminal shortcut or desktop menu.

To add a companion app, copy the bundled `packaging/labwc` directory to
`/etc/home-display/labwc` as root and add the app to its `autostart` script.
For example, with an already installed native Wayland app:

```sh
#!/bin/sh
/usr/local/bin/companion-app &
```

To place a companion on another output, add a Labwc window rule matching its
Wayland app ID. Put `MoveToOutput` before any fullscreen action:

```xml
<windowRules>
  <windowRule identifier="org.example.Companion">
    <action name="MoveToOutput" output="HDMI-A-1" />
    <action name="ToggleFullscreen" />
  </windowRule>
</windowRules>
```

Leave the profile root-owned and readable by the kiosk account. Keep the
explicit key and mouse bindings if you want to avoid Labwc's default desktop
shortcuts. The installer preserves the custom profile during switches. Apps
in this session share a Linux account, and the session ends when the Home
Display client exits. Console login and SSH remain available for maintenance.

If the kiosk comes up blank, check `journalctl -u greetd -b`, confirm the
selected compositor package is installed, and check that the configured
monitor exists in the active Wayland session. If you use a custom profile,
check its XML and file permissions, then restart greetd over SSH. The physical
monitor assignment, cursor visibility, USB Stream Deck, and appliance reboot
should be checked on the target hardware.

## On-screen controls

In the layout editor, clear **Show on-screen controls** and save to hide the
bottom button bar on every layout. This also hides the on-screen wake button.
The change takes effect when the display reloads the saved layout. In YAML,
set `show_on_screen_controls: false` at the top level. It defaults to `true`.

## Photo slideshow

Create an unlocked layout in the editor and add a **Slideshow** widget. Select
**Add photos** to upload JPEG, PNG, or WebP images. Use the thumbnails and move
buttons to order the photos, then choose **Seconds per photo** and a fit mode.
**Contain** shows the whole photo and **Cover** fills the widget. The slideshow
loops when its layout is visible and hides when the display locks or sleeps.
The widget uses the same private photo store and upload limits as backgrounds.

For the living-room music setup, name the layout **Music** and set
`music_layout: Music` in the existing Home Assistant playback automation.
The automation can then select the slideshow layout when
`media_player.living_room` starts playing.

#!/bin/sh
# Install a reviewed Home Display checkout on a dedicated Debian-based host.
set -eu

if [ "$(id -u)" -ne 0 ]; then
    echo "Run with sudo: ./install.sh hdmi|displaylink|ndi [config.yaml]" >&2
    exit 2
fi
case "${1:-}" in
    hdmi|displaylink|ndi) output=$1 ;;
    *) echo "Select hdmi, displaylink or ndi." >&2; exit 2 ;;
esac
root=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd)
cd "$root"
config=/var/lib/home-display/display.yaml
input=${2:-$root/examples/clock-only.yaml}
if [ -f "$config" ]; then
    input=$config
fi
if [ ! -f "$input" ]; then
    if [ "$input" != "$config" ]; then
        echo "Config file does not exist: $input" >&2
        exit 2
    fi
fi

apt-get update
apt-get install -y --no-install-recommends python3 python3-yaml python3-argon2 python3-pyside6.qtwidgets
/usr/bin/python3 -m home_display.cli validate "$input"
packages=$(/usr/bin/python3 -m home_display.cli --config "$input" modules packages)
if [ -n "$packages" ]; then
    # The module catalog emits one trusted package name per line.
    printf '%s\n' "$packages" | xargs apt-get install -y --no-install-recommends
fi
if [ -r /etc/home-display/management.env ]; then
    apt-get install -y --no-install-recommends python3-fastapi python3-uvicorn
fi
if [ "$output" = ndi ]; then
    apt-get install -y --no-install-recommends python3-gi gir1.2-gstreamer-1.0 gstreamer1.0-tools
    if ! gst-inspect-1.0 ndisink >/dev/null 2>&1; then
        echo "Install the compatible NDI runtime and gst-plugin-ndi, then rerun." >&2
        exit 2
    fi
else
    apt-get install -y --no-install-recommends cage libpam-systemd qt6-wayland
    DEBIAN_FRONTEND=noninteractive apt-get install -y greetd
fi

getent passwd home-display >/dev/null || useradd --create-home --shell /bin/sh home-display
install -d -m 0755 /opt/home-display/releases
install -d -m 0750 -o root -g home-display /etc/home-display
install -d -m 0700 -o home-display -g home-display /var/lib/home-display
if [ ! -e "$config" ]; then
    install -m 0660 -o home-display -g home-display "$input" "$config"
fi
# Stage each source tree separately, then switch the current release symlink.
archive=$(mktemp)
stage=
trap 'rm -f "$archive"; if [ -n "$stage" ]; then rm -rf "$stage"; fi' EXIT
tar --sort=name --mtime=@0 --owner=0 --group=0 --numeric-owner     --exclude=__pycache__ -cf "$archive" home_display packaging
release="/opt/home-display/releases/$(sha256sum "$archive" | cut -d ' ' -f 1)"
if [ ! -d "$release" ]; then
    stage=$(mktemp -d /opt/home-display/releases/release.XXXXXXXX)
    chmod 0755 "$stage"
    tar -xf "$archive" -C "$stage"
    chmod 0755 "$stage/packaging/run-display"
    mv -T "$stage" "$release"
    stage=
fi
link=/opt/home-display/.current.$$
ln -s "$release" "$link"
mv -Tf "$link" /opt/home-display/current
runuser -u home-display -- /usr/bin/python3 -m home_display.cli     --state-dir /var/lib/home-display --config "$config" output "$output" --preserve-settings

if [ "$output" = ndi ]; then
    if [ -f /etc/home-display/greetd-managed ]; then
        systemctl disable --now greetd.service
    fi
    install -m 0644 packaging/home-display-ndi.service /etc/systemd/system/
    systemctl daemon-reload
    systemctl enable home-display-ndi.service
    systemctl restart home-display-ndi.service
else
    if [ -e /etc/systemd/system/home-display-ndi.service ]; then
        systemctl disable --now home-display-ndi.service
    fi
    if [ ! -e /etc/home-display/greetd-managed ] && [ -e /etc/greetd/config.toml ]; then
        cp -p /etc/greetd/config.toml /etc/greetd/config.toml.before-home-display
    fi
    install -m 0644 packaging/greetd.toml /etc/greetd/config.toml
    touch /etc/home-display/greetd-managed
    systemctl enable greetd.service
    systemctl restart greetd.service
fi

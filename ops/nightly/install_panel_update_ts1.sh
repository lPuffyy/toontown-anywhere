#!/bin/sh
# Run as root on ts1, from a folder holding nightly_update.py and panel_update.py: lets the moderator panel start updates.
set -e
ROOT=/opt/ot-live
WORK=$ROOT/nightly
ARGS="$(sed -n 's/^ExecStart=.*nightly_update.py //p' /etc/systemd/system/ot-nightly.service)"
[ -n "$ARGS" ] || { echo "no arguments found in ot-nightly.service"; exit 1; }
cp -p "$WORK/nightly_update.py" "$WORK/nightly_update.py.before-panel"
install -m 755 nightly_update.py panel_update.py "$WORK/"
cat > /etc/systemd/system/ot-panel-update.service <<UNIT
[Unit]
Description=Update asked for in the moderator panel
After=docker.service

[Service]
Type=oneshot
TimeoutStartSec=4000
ExecStart=/usr/bin/python3 $WORK/panel_update.py --root $ROOT -- $ARGS
UNIT
cat > /etc/systemd/system/ot-panel-update.path <<UNIT
[Unit]
Description=Watch for an update asked for in the moderator panel

[Path]
PathExists=$ROOT/data/mod/update_request.json

[Install]
WantedBy=multi-user.target
UNIT
systemctl daemon-reload
systemctl enable --now ot-panel-update.path
echo '{"installed": true}' > "$ROOT/data/mod/update_runner.json"
echo "installed"

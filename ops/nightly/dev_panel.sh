#!/bin/sh
# Dev: run an update asked for in the moderator panel. Called by dev_poll.sh while it holds poll.lock, so two updates never overlap.
ROOT=/DATA/AppData/ot-test
WORK=$ROOT/nightly
[ -f "$ROOT/data/mod/update_request.json" ] || exit 0
export DOCKER_CONFIG=/tmp/dc
mkdir -p /tmp/dc
echo "$(date '+%F %T') update asked for in the moderator panel" >> "$WORK/poll.log"
python3 "$WORK/panel_update.py" --root "$ROOT" --full-cmd "sh $WORK/dev_full.sh" -- \
    --root "$ROOT" --container ot-test --port 7381 --fork-branch Testing --web-branch Testing --web --label Dev \
    --updates-webhook-file "$WORK/updates_webhook" --image ghcr.io/lpuffyy/open-toontown-anywhere --recreate-cmd "sh $WORK/dev_recreate.sh" \
    >> "$WORK/poll.log" 2>&1
rc=$?
echo "$(date '+%F %T') panel update finished with exit code $rc" >> "$WORK/poll.log"

#!/bin/sh
# Dev: the full update asked for in the moderator panel. The same run as dev_poll.sh, but it restarts even when nothing changed.
ROOT=/DATA/AppData/ot-test
WORK=$ROOT/nightly
export DOCKER_CONFIG=/tmp/dc
mkdir -p /tmp/dc
exec python3 "$WORK/nightly_update.py" --root "$ROOT" --container ot-test --port 7381 --fork-branch Testing --web-branch Testing --web \
    --label Dev --updates-webhook-file "$WORK/updates_webhook" --image ghcr.io/lpuffyy/open-toontown-anywhere \
    --recreate-cmd "sh $WORK/dev_recreate.sh" \
    --carry "$ROOT/src/party_data:/ot/src/party_data,$ROOT/src/holiday_data:/ot/src/holiday_data"

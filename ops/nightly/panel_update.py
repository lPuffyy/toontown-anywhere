#!/usr/bin/env python3
"""Runs an update that an admin asked for in the moderator panel (/mod/, Server tab).

The panel runs inside the game container and cannot touch Docker. It only writes data/mod/update_request.json. On the
host, ot-panel-update.path sees that file and starts this script, which accepts two fixed words and nothing else:
  packs  rebuild and publish the player downloads, no restart (nightly_update.py --packs-only)
  full   the same run as 04:00, with its restart (systemctl start ot-nightly.service)
The result goes to data/mod/update_status.json, which the panel shows.

Usage: panel_update.py --root /opt/ot-live [--full-cmd "..."] -- <the arguments ot-nightly.service gives nightly_update.py>
"""
import json
import os
import subprocess
import sys
import time


def main():
    cut = sys.argv.index("--")
    mine, nightly = sys.argv[1:cut], sys.argv[cut + 1:]
    opts = dict(zip(mine[::2], mine[1::2]))
    mod = os.path.join(opts["--root"], "data", "mod")
    request = os.path.join(mod, "update_request.json")
    try:
        with open(request) as f:
            req = json.load(f)
    except (OSError, ValueError):
        req = {}
    finally:
        if os.path.exists(request):
            os.remove(request)                      # first of all: the path unit starts us again for as long as it exists
    kind = req.get("kind")
    if kind not in ("packs", "full") or abs(time.time() - req.get("time", 0)) > 600:
        sys.exit("no usable request")
    status = {"state": "running", "kind": kind, "by": str(req.get("by", "")), "started": int(time.time())}

    def save():
        with open(os.path.join(mod, "update_status.json.new"), "w") as f:
            json.dump(status, f)
        os.replace(os.path.join(mod, "update_status.json.new"), os.path.join(mod, "update_status.json"))

    save()
    if kind == "full":
        cmd = opts.get("--full-cmd", "systemctl start ot-nightly.service").split()
    else:
        cmd = [sys.executable, os.path.join(os.path.dirname(os.path.abspath(__file__)), "nightly_update.py")] + nightly + ["--packs-only"]
    try:
        r = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=3900)
        code, out = r.returncode, r.stdout.decode("utf-8", "replace")
    except Exception as e:
        code, out = 1, str(e)
    status.update(state="done" if code == 0 else "failed", finished=int(time.time()), log=out.strip().splitlines()[-12:])
    save()
    return code


if __name__ == "__main__":
    sys.exit(main())

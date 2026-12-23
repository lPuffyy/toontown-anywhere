"""Post a Discord alert when a district or the UberDOG crashes.

A dead district or UberDOG makes run.sh exit, so Docker restarts the whole server and the logs are emptied. This keeps the
last lines of each game log in memory and, when the server restarts without warning, posts them as one text file. A planned
restart (the nightly update) moves the logs to *.log.prev first, which is how the two are told apart. Player IP addresses
are removed.

The webhook address is read from /cfg/log_webhook (one line). It is a secret and is not in this repository.

    python3 log_forwarder.py            (run in the ot-logs container, see docs/OPERATIONS.md)
"""
import collections
import json
import os
import re
import time
import urllib.request

LOGS = os.environ.get("LOGS_DIR", "/logs")
WEBHOOK_FILE = os.environ.get("WEBHOOK_FILE", "/cfg/log_webhook")
UD = "ud"                                              # emptied first at every start, so it marks a restart
SERVERS = (("ai1", "Toon Valley"), ("ai2", "Giggle Grove"), ("ai3", "Silly Meadow"), (UD, "UberDOG"))
KEEP = 120                     # last lines held from each log
POLL = float(os.environ.get("POLL_SECONDS", "1"))
QUIET = float(os.environ.get("QUIET_SECONDS", "900"))  # a server that keeps crashing gets one post in this long
IP4 = re.compile(r"\b\d{1,3}(?:\.\d{1,3}){3}\b")
IP6 = re.compile(r"\b(?:[0-9a-fA-F]{1,4}:){3,7}[0-9a-fA-F]{1,4}\b")


def scrub(text):
    return IP6.sub("[ip]", IP4.sub("[ip]", text))


class Tail:
    def __init__(self, name):
        self.path = os.path.join(LOGS, name + ".log")
        self.pos = None
        self.ino = None
        self.recent = collections.deque(maxlen=KEEP)

    def read(self):
        """Take in the new lines. Returns None, or "planned"/"crash" when the log has been started afresh."""
        try:
            st = os.stat(self.path)
        except OSError:
            return None
        restarted = None
        if self.pos is None:
            self.pos, self.ino = max(0, st.st_size - 65536), st.st_ino
        elif st.st_ino != self.ino or st.st_size < self.pos:
            try:
                moved = os.stat(self.path + ".prev").st_ino == self.ino
            except OSError:
                moved = False
            restarted = "planned" if moved else "crash"
            self.last_run = list(self.recent)
            self.recent.clear()
            self.pos, self.ino = 0, st.st_ino
        with open(self.path, "rb") as f:
            f.seek(self.pos)
            data = f.read(4 * 1024 * 1024)
        end = data.rfind(b"\n")
        if end >= 0:
            self.pos += end + 1
            self.recent.extend(data[:end].decode("utf-8", "replace").splitlines())
        return restarted


def report(logs):
    """logs: {name: last lines}. Returns (the message, the attached text)."""
    failed, blocks = [], []
    for name, title in SERVERS:
        lines = logs.get(name, [])
        starts = [i for i, line in enumerate(lines) if line.startswith("Traceback (most recent call last)")]
        if starts:
            failed.append(title)
            blocks += ["", "=" * 72, "TRACEBACK in %s (%s.log)" % (title, name)] + lines[starts[-1]:]
    for name, title in SERVERS:
        blocks += ["", "=" * 72, "Last lines of %s (%s.log)" % (title, name)] + logs.get(name, [])
    what = ("Traceback in: **%s**." % ", ".join(failed) if failed else
            "No traceback was written: the process was killed (memory?), or someone restarted it by hand.")
    message = "**Server crash**: the game server restarted without warning at <t:%d:f>. %s" % (time.time(), what)
    return message, scrub("\n".join(blocks).strip())


def post_file(url, message, filename, text):
    """Post a short message with a text file attached (multipart/form-data)."""
    boundary = "----logfwd%d" % int(time.time())
    crlf = "\r\n"
    meta = json.dumps({"content": message[:1900], "allowed_mentions": {"parse": []}})
    parts = [("--" + boundary + crlf + 'Content-Disposition: form-data; name="payload_json"' + crlf +
              "Content-Type: application/json" + crlf + crlf + meta + crlf).encode()]
    if text is not None:
        parts.append(("--" + boundary + crlf + 'Content-Disposition: form-data; name="files[0]"; filename="' + filename + '"' + crlf +
                      "Content-Type: text/plain" + crlf + crlf).encode() + text.encode("utf-8", "replace") + crlf.encode())
    parts.append(("--" + boundary + "--" + crlf).encode())
    req = urllib.request.Request(url, data=b"".join(parts), method="POST", headers={
        "Content-Type": "multipart/form-data; boundary=" + boundary, "User-Agent": "ToontownAnywhere-Logs (1.0)"})
    try:
        urllib.request.urlopen(req, timeout=60).read()
        return True
    except Exception as e:
        print("post failed", e, flush=True)
        return False


def main():
    tails = {name: Tail(name) for name, _ in SERVERS}      # UberDOG last: read the districts before judging
    print("crash watcher started", flush=True)
    quiet_until, missed = 0, 0
    while True:
        try:
            state = None
            for name, tail in tails.items():
                result = tail.read()
                if name == UD:
                    state = result
            if state == "crash":
                if time.time() < quiet_until:
                    missed += 1
                else:
                    # districts have not been emptied yet (they start later); use the previous run if one already was
                    logs = {n: (t.last_run if n == UD else list(t.recent)) for n, t in tails.items()}
                    message, body = report(logs)
                    if missed:
                        message += " (%d more restarts since the last alert.)" % missed
                    try:
                        url = open(WEBHOOK_FILE).read().strip()
                    except OSError:
                        url = ""
                    print(message, flush=True)
                    if url and post_file(url, message, time.strftime("crash-%Y%m%d-%H%M.txt"), body[-7 * 1024 * 1024:]):
                        quiet_until, missed = time.time() + QUIET, 0
        except Exception as e:
            print("crash watcher error:", e, flush=True)
        time.sleep(POLL)


if __name__ == "__main__":
    main()

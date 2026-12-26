"""Passes the game's crashes on to the crash dashboard (https://github.com/DarthMDev/tt-anywhere-triage).

It follows two kinds of log and changes neither:

    client.log                     lines the web page sends as "CRASH| {json}", one whole crash each (sendCrash in web/tta-ui.js)
    ai1, ai2, ai3 and ud .log      Python tracebacks printed by the districts and the UberDOG

Player addresses are never sent, and neither is anything else from those logs: only the traceback and, for a player's crash, the
browser, the screen size and the game version. Runs in its own container on the dashboard's network (see docs/OPERATIONS.md).

    LOGS_DIR     the log folder, read only (default /logs)
    STATE_FILE   where it remembers how far it has read (default /state/state.json)
    TRIAGE_URL   the dashboard's address (default http://app:3001)
    KEY_FILE     a file with the dashboard's INGEST_API_KEY, one line (default /state/ingest_key). A secret: not in this repository
"""
import collections
import json
import os
import re
import time
import urllib.error
import urllib.request

LOGS = os.environ.get("LOGS_DIR", "/logs")
STATE_FILE = os.environ.get("STATE_FILE", "/state/state.json")
URL = os.environ.get("TRIAGE_URL", "http://app:3001").rstrip("/") + "/api/reports"
KEY_FILE = os.environ.get("KEY_FILE", "/state/ingest_key")
POLL = float(os.environ.get("POLL_SECONDS", "2"))
GAP = float(os.environ.get("SEND_GAP_SECONDS", "1.2"))      # the dashboard takes 60 reports a minute
SERVERS = {"ai1": "Toon Valley", "ai2": "Giggle Grove", "ai3": "Silly Meadow", "ud": "UberDOG"}
PER_HOUR = 60                  # crashes taken from one address, or one server log, in an hour (anyone can send lines to client.log)
MAX_WAITING = 500              # reports held while the dashboard is away; the oldest are dropped first
CHUNK = 1024 * 1024
HEADER = "Traceback (most recent call last):"
IP4 = re.compile(r"\b\d{1,3}(?:\.\d{1,3}){3}\b")
IP6 = re.compile(r"\b(?:[0-9a-fA-F]{1,4}:){3,7}[0-9a-fA-F]{1,4}\b")
SYSTEMS = (("iOS", r"(?:iPhone|CPU) OS (\d+(?:_\d+)*)"), ("Android", r"Android (\d+(?:\.\d+)*)"),
           ("Windows", r"Windows NT (\d+(?:\.\d+)*)"), ("macOS", r"Mac OS X (\d+(?:[._]\d+)*)"), ("ChromeOS", r"CrOS()"), ("Linux", r"Linux()"))


def clean(text):
    """Without addresses, and without characters the dashboard's database refuses."""
    return IP6.sub("[ip]", IP4.sub("[ip]", text)).replace("\0", "").encode("utf-8", "replace").decode()


class Tail:
    """The new whole lines of a log. The file is kept open, so the end of a log that is moved aside is still read."""

    def __init__(self, path, place):
        self.path, self.f, self.rest = path, None, b""
        self.place = place                                  # [inode, position] from the last run, or None

    def open(self):
        try:
            f = open(self.path, "rb")
        except OSError:
            self.place = self.place or [0, 0]               # a log that appears later is read from its start
            return False
        st = os.fstat(f.fileno())
        if self.place is None:
            f.seek(0, os.SEEK_END)                          # the first run ever: only what happens from now on
        elif self.place[0] == st.st_ino and self.place[1] <= st.st_size:
            f.seek(self.place[1])
        self.f, self.ino, self.rest = f, st.st_ino, b""
        self.note()
        return True

    def note(self):
        self.place = [self.ino, self.f.tell() - len(self.rest)]

    def lines(self):
        """Returns (lines, whether the log was started afresh before them)."""
        fresh = False
        if self.f is None and not self.open():
            return [], False
        if os.fstat(self.f.fileno()).st_size < self.f.tell():        # emptied in place, as a restart of the game does
            self.f.seek(0)
            self.rest, fresh = b"", True
        data = self.f.read(CHUNK)
        if not data:
            try:
                moved = os.stat(self.path).st_ino != self.ino
            except OSError:
                moved = False
            if moved:                                                # the old file is read to its end: go on to the new one
                self.f.close()
                self.place = [0, 0]
                if not self.open():
                    self.f = None
                    return [], False
                fresh, data = True, self.f.read(CHUNK)
        *whole, self.rest = (self.rest + data).split(b"\n")
        if len(self.rest) > CHUNK:
            self.rest = b""
        self.note()
        return [x.decode("utf-8", "replace").rstrip("\r") for x in whole], fresh


class Tracebacks:
    """Picks the tracebacks out of a server log. Each ends with the error itself, the first line that is not indented."""

    def __init__(self):
        self.held = None

    def feed(self, line):
        if HEADER in line:
            self.held = [HEADER]
        elif self.held is not None and line.strip():
            self.held.append(line)
            if not line[0].isspace() or len(self.held) > 400:
                done, self.held = self.held, None
                return "\n".join(done)
        return None


def server_report(name, traceback):
    # no game version is written in these logs, so the dashboard cannot tell a fixed server crash that came back
    return {"rawTraceback": clean(traceback), "clientVersion": "server", "osInfo": "Game server", "browserInfo": "None",
            "districtOrZone": SERVERS[name]}


def client_report(line):
    """The report for one line of client.log, or None. What is in it came from a player's browser, so nothing in it is trusted."""
    parts = line.split(" ", 3)                              # date, time, address, text
    if len(parts) < 4 or not parts[3].startswith("CRASH| "):
        return None
    try:
        c = json.loads(parts[3][7:])
    except ValueError:
        return None
    if not isinstance(c, dict) or not isinstance(c.get("tb"), str) or not c["tb"].strip():
        return None

    def match(key, pattern):
        v = c.get(key)
        return v if isinstance(v, str) and re.fullmatch(pattern, v) else "unknown"

    ua = match("ua", r"[ -~]{1,256}")                       # not cleaned of addresses: a browser's version (140.0.0.0) looks like one
    system = "Unknown"
    for name, pattern in SYSTEMS:
        m = re.search(pattern, ua)
        if m:
            system = (name + " " + m.group(1).replace("_", ".")).strip()
            break
    return {"rawTraceback": clean(c["tb"][:20000]), "clientVersion": match("v", r"\d{4}\.\d\d\.\d\d-\d{4}"), "osInfo": system,
            "browserInfo": ua, "viewport": match("s", r"\d{1,5}x\d{1,5}")}


class Limit:
    """No more than PER_HOUR crashes from one address or server log in an hour. The addresses are only held in memory."""

    def __init__(self):
        self.hour, self.counts = 0, collections.Counter()

    def ok(self, address):
        hour = int(time.time() // 3600)
        if hour != self.hour:
            self.hour, self.counts = hour, collections.Counter()
        self.counts[address] += 1
        return self.counts[address] <= PER_HOUR


def send(report, key, tries):
    """True when the report is finished with, False to try it again later. tries: how often this one has failed already."""
    req = urllib.request.Request(URL, data=json.dumps(report).encode(), method="POST",
                                 headers={"Content-Type": "application/json", "X-Ingest-Key": key})
    try:
        urllib.request.urlopen(req, timeout=15).read()
        return True
    except urllib.error.HTTPError as e:
        print("the dashboard answered", e.code, flush=True)
        # a bad report is never taken, and one that keeps causing a fault must not hold up the rest; a wrong key or a full minute may pass
        return e.code in (400, 413, 422) or (e.code == 500 and tries >= 4)
    except OSError as e:
        print("the dashboard cannot be reached:", type(e).__name__, flush=True)
        return False


def load_state():
    try:
        s = json.load(open(STATE_FILE))
        return s["places"], s["waiting"]
    except (OSError, ValueError, KeyError, TypeError):
        return {}, []


def save_state(tails, waiting):
    tmp = STATE_FILE + ".new"
    with open(tmp, "w") as f:
        json.dump({"places": {n: t.place for n, t in tails.items() if t.place}, "waiting": list(waiting)}, f)
    os.replace(tmp, STATE_FILE)


def main():
    places, waiting = load_state()
    waiting = collections.deque(waiting, MAX_WAITING)
    tails = {n: Tail(os.path.join(LOGS, n + ".log"), places.get(n)) for n in ["client"] + list(SERVERS)}
    finders = {n: Tracebacks() for n in SERVERS}
    limit = Limit()
    saved, next_send, wait, tries = None, 0, GAP, 0
    print("crash sender started", flush=True)
    while True:
        try:
            for name, tail in tails.items():
                lines, fresh = tail.lines()
                if fresh and name in finders:
                    finders[name] = Tracebacks()
                for line in lines:
                    if name == "client":
                        r = client_report(line)
                        r = r if r and limit.ok(line.split(" ", 3)[2]) else None
                    else:
                        tb = finders[name].feed(line)
                        r = server_report(name, tb) if tb and limit.ok(name) else None
                    if r:
                        waiting.append(r)
            if waiting and time.time() >= next_send:
                key = open(KEY_FILE).read().strip()
                if send(waiting[0], key, tries):
                    waiting.popleft()
                    wait, tries = GAP, 0
                else:
                    tries += 1
                    wait = min(300, max(10, wait * 2))
                next_send = time.time() + wait
            state = ({n: t.place for n, t in tails.items()}, len(waiting))
            if state != saved:
                save_state(tails, waiting)
                saved = state
        except Exception as e:
            print("crash sender error:", type(e).__name__, e, flush=True)
            time.sleep(10)
        time.sleep(min(POLL, GAP) if waiting else POLL)


if __name__ == "__main__":
    main()

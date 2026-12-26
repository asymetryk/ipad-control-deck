"""Cards from Airtable: records that need the person, such as a task an agent opened when it handed them a browser.

The deck only reads. It asks Airtable every few minutes for the open records of each source in the config, keeps
one inbox card per record, and takes a card off once its record is done or gone. When Airtable or the token is
unavailable it keeps the cards it has, says so once in the log, and tries again later.
"""
import json
import os
import re
import stat
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from .inbox import LINK_RE, STATES

API = "https://api.airtable.com/v0/"
WEB = "https://airtable.com/"
EVERY, LEAST = 300, 60          # seconds between polls of one source: the default, and the shortest allowed
TICK = 15                       # how often the poller wakes to see whether a source is due
TOKEN = "~/.config/control-deck/airtable-token"
PAGES = 10                      # at most 1,000 open records a source; more than that and nothing is cleared
WAIT = 20                       # seconds for one request
DEADLINE = 90                   # seconds for a whole poll of one source
SHOWN = 20                      # cards one source may have on the inbox, so it never crowds out the others
BASE_RE = re.compile(r"^app[A-Za-z0-9]{14}$")
TABLE_RE = re.compile(r"^tbl[A-Za-z0-9]{14}$")
FIELD_RE = re.compile(r"^fld[A-Za-z0-9]{14}$")
RECORD_RE = re.compile(r"^rec[A-Za-z0-9]{14}$")
NAME_RE = re.compile(r"^[a-z0-9]{1,12}$")
WORD_RE = re.compile(r"^[^'\"\\{}\x00-\x1f]{0,60}$")     # safe inside a formula's quotes
TOKEN_RE = re.compile(r"^[A-Za-z0-9._-]{10,400}$")
KEYS = {"name", "enabled", "base", "table", "key", "keyPrefix", "status", "done", "title", "detail", "link",
        "formula", "fallbackDetail", "tokenFile", "every", "state"}


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """The token goes to Airtable only: a redirect elsewhere is a failed poll, not a second request."""

    def redirect_request(self, *args, **kwargs):
        return None


OPEN = urllib.request.build_opener(_NoRedirect).open


class Problem(Exception):
    """Why a poll found nothing it could trust. The message goes to the log, so it never holds the token."""


def check(sources):
    """'' if the "airtable" part of the config is good, else what is wrong with it."""
    if not isinstance(sources, list) or len(sources) > 10:
        return "airtable must be a list of up to 10 sources"
    names = set()
    for n, s in enumerate(sources, 1):
        if not isinstance(s, dict):
            return "airtable source %d must be an object" % n
        name = s.get("name")
        if not (isinstance(name, str) and NAME_RE.match(name)) or name in names:
            return "airtable source %d: name must be 1-12 lowercase letters or digits, different for each source" % n
        names.add(name)
        where = "airtable source %r" % name
        unknown = set(s) - KEYS
        if unknown:
            return "%s: unknown setting %s" % (where, ", ".join(sorted(unknown)))
        if not isinstance(s.get("enabled", True), bool):
            return where + ": enabled must be true or false"
        if not (isinstance(s.get("base"), str) and BASE_RE.match(s["base"])):
            return where + ": base must be a base ID such as appXXXXXXXXXXXXXX"
        if not (isinstance(s.get("table"), str) and TABLE_RE.match(s["table"])):
            return where + ": table must be a table ID such as tblXXXXXXXXXXXXXX"
        for f in ("key", "title"):
            if not (isinstance(s.get(f), str) and FIELD_RE.match(s[f])):
                return "%s: %s must be a field ID such as fldXXXXXXXXXXXXXX" % (where, f)
        for f in ("status", "detail", "link"):
            if f in s and not (isinstance(s[f], str) and FIELD_RE.match(s[f])):
                return "%s: %s must be a field ID such as fldXXXXXXXXXXXXXX" % (where, f)
        done = s.get("done", ["Done"])
        if not (isinstance(done, list) and len(done) <= 10 and all(isinstance(d, str) and d and WORD_RE.match(d) for d in done)):
            return where + ": done must be a list of status names"
        for f in ("keyPrefix", "fallbackDetail"):
            if not (isinstance(s.get(f, ""), str) and WORD_RE.match(s.get(f, ""))):
                return "%s: %s must be short plain text without quotes or braces" % (where, f)
        formula = s.get("formula", "")
        if not (isinstance(formula, str) and len(formula) <= 2000 and not re.search(r"[\x00-\x08\x0b-\x1f]", formula)):
            return where + ": formula must be an Airtable formula of up to 2,000 characters"
        token = s.get("tokenFile", TOKEN)
        if not (isinstance(token, str) and 1 < len(token) <= 300 and token[0] in "/~"):
            return where + ": tokenFile must be a full path such as ~/.config/control-deck/airtable-token"
        every = s.get("every", EVERY)
        if not (type(every) is int and LEAST <= every <= 86400):
            return "%s: every must be %d to 86400 seconds" % (where, LEAST)
        if s.get("state", "waiting") not in STATES:
            return where + ": state must be waiting or done"
    return ""


def _quote(text):
    return "'" + text + "'"


def formula(source):
    """Which records to ask for: the configured formula, or "the key starts with the prefix and the status is not done"."""
    if source.get("formula"):
        return source["formula"]
    parts = []
    prefix = source.get("keyPrefix", "")
    if prefix:
        parts.append("LEFT({%s}, %d) = %s" % (source["key"], len(prefix), _quote(prefix)))
    else:
        parts.append("{%s} != ''" % source["key"])
    if source.get("status"):
        parts += ["{%s} != %s" % (source["status"], _quote(d)) for d in source.get("done", ["Done"])]
    return parts[0] if len(parts) == 1 else "AND(" + ", ".join(parts) + ")"


def read_token(source):
    path = Path(source.get("tokenFile", TOKEN)).expanduser()
    try:
        info = path.stat()
        if not stat.S_ISREG(info.st_mode):
            raise Problem("the token file %s is not a file" % path)
        if info.st_uid != os.getuid():
            raise Problem("the token file %s belongs to someone else" % path)
        if info.st_mode & 0o077:
            raise Problem("the token file %s can be read by others; run chmod 600 on it" % path)
        token = path.read_text("utf-8").strip()
    except FileNotFoundError:
        raise Problem("no token yet at %s" % path)
    except (OSError, UnicodeError) as e:
        raise Problem("could not read the token file %s (%s)" % (path, type(e).__name__))
    if not TOKEN_RE.match(token):
        raise Problem("the token file %s does not hold a token" % path)
    return token


def fetch(source, token, opener=OPEN, clock=time.monotonic):
    """Every record the source's formula lets through, only the fields it uses, keyed by field ID."""
    fields = [source[f] for f in ("key", "status", "title", "detail", "link") if source.get(f)]
    query = [("returnFieldsByFieldId", "true"), ("pageSize", "100"), ("filterByFormula", formula(source))]
    query += [("fields[]", f) for f in fields]
    url = API + source["base"] + "/" + source["table"] + "?"
    records, offset, start = [], "", clock()
    for _ in range(PAGES):
        if clock() - start > DEADLINE:
            raise Problem("Airtable took over %d seconds; nothing was changed" % DEADLINE)
        request = urllib.request.Request(url + urllib.parse.urlencode(query + ([("offset", offset)] if offset else [])),
                                         headers={"Authorization": "Bearer " + token, "User-Agent": "control-deck"})
        try:
            with opener(request, timeout=WAIT) as reply:
                data = json.loads(reply.read(5_000_000))
        except urllib.error.HTTPError as e:
            raise Problem("Airtable said HTTP %d%s" % (e.code, {301: " (a redirect, not followed)", 302: " (a redirect, not followed)",
                                                               307: " (a redirect, not followed)", 308: " (a redirect, not followed)",401: " (the token is wrong or expired)",
                                                               403: " (the token may not read this base or table)",
                                                               404: " (no such base or table for this token)",
                                                               422: " (check the field IDs and the formula)",
                                                               429: " (too many requests; it will try again)"}.get(e.code, "")))
        except (urllib.error.URLError, OSError) as e:
            raise Problem("could not reach Airtable (%s)" % (getattr(e, "reason", None) or type(e).__name__))
        except ValueError:
            raise Problem("Airtable sent a reply that is not JSON")
        if not isinstance(data, dict) or not isinstance(data.get("records", []), list):
            raise Problem("Airtable sent a reply without records")
        records += [r for r in data.get("records", []) if isinstance(r, dict)]
        offset = data.get("offset")
        if not offset:
            return records
        if not isinstance(offset, str):
            raise Problem("Airtable sent a bad page offset")
    raise Problem("more than %d open records; nothing was changed" % (PAGES * 100))


def _text(value):
    """Plain text from a cell: text, a select or button's name, or the first of a list."""
    if isinstance(value, list):
        value = value[0] if value else ""
    if isinstance(value, dict):
        value = value.get("name") or value.get("url") or value.get("label") or ""
    return value if isinstance(value, str) else "" if value is None else str(value)


def _first_line(text):
    for line in str(text or "").splitlines():
        line = re.sub(r"[*_`#>]+", "", line).strip()
        if line:
            return line
    return ""


def cards(source, records):
    """{card key: (title, detail, link)} for the records that are still open."""
    out, prefix = {}, source.get("keyPrefix", "")
    done = set(source.get("done", ["Done"]))
    for r in records:
        f = r.get("fields") if isinstance(r.get("fields"), dict) else {}
        key = _text(f.get(source["key"])).strip()
        if not key or not key.startswith(prefix):
            continue
        if source.get("status") and _text(f.get(source["status"])) in done:
            continue
        link = _text(f.get(source["link"])).strip() if source.get("link") else ""
        if not (link.startswith("https://") and LINK_RE.match(link)):
            rid = r.get("id")
            link = WEB + "%s/%s/%s" % (source["base"], source["table"], rid) if isinstance(rid, str) and RECORD_RE.match(rid) else ""
        detail = _first_line(f.get(source["detail"])) if source.get("detail") else ""
        out[source["name"] + "-" + key] = (_text(f.get(source["title"])).strip() or key,
                                           detail or source.get("fallbackDetail") or "Needs you", link)
    return out


class Feeds:
    """Polls each enabled source when it is due and keeps its cards in step. Never raises out of a poll."""

    def __init__(self, store, inbox, fetch=fetch, token=read_token, clock=time.time, log=None):
        self.store, self.inbox, self.fetch, self.token, self.clock = store, inbox, fetch, token, clock
        self.log = log or (lambda text: print("control-deck: " + text, flush=True))
        self.due, self.said = {}, {}

    def sources(self):
        return [s for s in self.store.get().get("airtable", []) if s.get("enabled", True)]

    def poll(self, force=False):
        """Checks the sources that are due (all of them if force). Returns {name: number of open cards, or the problem}."""
        now, out = self.clock(), {}
        for s in self.sources():
            if force or now >= self.due.get(s["name"], 0):
                self.due[s["name"]] = now + s.get("every", EVERY)
                out[s["name"]] = self.check(s)
        return out

    def check(self, source):
        name = source["name"]
        try:
            found = cards(source, self.fetch(source, self.token(source)))
            shown = dict(list(found.items())[:SHOWN])
            self.inbox.sync(name, shown, source.get("state", "waiting"))
        except Problem as e:
            return self._say(name, str(e))
        except Exception as e:      # a bug here must not stop the deck; the cards stay as they were
            return self._say(name, "failed: %s" % type(e).__name__)
        if len(found) > len(shown):
            self._say(name, "%d open; the inbox shows the first %d" % (len(found), SHOWN))
        else:
            self._say(name, "", len(found))
        return len(found)

    def _say(self, name, problem, count=0):
        """Logs a problem once, and the first good poll after a start or a problem."""
        before = self.said.get(name)
        if problem != before:
            self.log("airtable %s: %s" % (name, problem or ("%s, %d open" % ("working again" if before else "polling", count))))
        self.said[name] = problem
        return problem

    def run(self, stop):
        """The poller thread: once at start, then whenever a source is due, until stop is set."""
        while True:
            try:
                self.poll()
            except Exception as e:          # a config that cannot be read, say: try again on the next tick
                self._say("*", "failed: %s" % type(e).__name__)
            if stop.wait(TICK):
                return

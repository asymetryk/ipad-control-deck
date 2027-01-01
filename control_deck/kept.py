"""Copies the sticky notes to a Kept server (a self-hosted notes app), so they can be read in other places.
One way only: the deck writes to Kept, and never reads notes back from it."""
import http.client
import json
import re
import secrets
import sys
import threading
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

URL_RE = re.compile(r"^https://[A-Za-z0-9.-]{1,200}(:[0-9]{1,5})?\Z")     # HTTPS only, and no path: the token goes there
HUES = {"yellow": "#f4c84a", "green": "#6fdca4", "blue": "#6fb4ff", "pink": "#ff8fb3", "purple": "#b89cff", "gray": "#9aa5b1"}
RETRY = 300
BUSY = (401, 403, 408, 425, 429, 500, 502, 503, 504)          # answers that may be different next time


class KeptError(Exception):
    """Kept could not be reached, or cannot be used as set up. Worth trying again later."""


class Refused(KeptError):
    """Kept answered, and said no to this one note. Trying it again unchanged will not help."""


def _id(value):
    return value if type(value) is int and value > 0 else None


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):     # a redirect would carry the token to another address
        return None


def _html(text):
    text = text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;").replace("'", "&#39;")
    return text.replace("\n", "<br>")


class Kept:
    def __init__(self, url, token_file, label="Control Deck", timeout=8):
        self.url, self.token_file, self.label_name, self.timeout = url, token_file, label, timeout
        self.opener = urllib.request.build_opener(_NoRedirect)

    @classmethod
    def from_config(cls, cfg):
        """The "kept" setting, if it is there and sound: {"url": "https://...", "tokenFile": "~/...", "label": "..."}."""
        k = cfg.get("kept") if isinstance(cfg, dict) else None
        if not isinstance(k, dict) or not isinstance(k.get("url"), str) or not isinstance(k.get("tokenFile"), str):
            return None
        label = k.get("label", "Control Deck")
        if not URL_RE.match(k["url"]) or not isinstance(label, str) or not 0 < len(label) <= 60:
            return None
        return cls(k["url"], k["tokenFile"], label)

    def call(self, method, path, body=None):
        """Returns (status, parsed answer or None). The token is read at each call and never put in an error."""
        try:
            where = Path(self.token_file).expanduser()
            if not where.is_file():
                raise OSError
            with open(where) as f:
                token = f.read(4097).strip()
        except (OSError, RuntimeError, ValueError):
            raise KeptError("the token file cannot be read")
        if len(token) > 4096:
            raise KeptError("the token file is too long")
        if not token or re.search(r"\s", token):
            raise KeptError("the token file is empty or not a single line")
        req = urllib.request.Request(self.url + path, method=method, data=None if body is None else json.dumps(body).encode(),
                                     headers={"Authorization": "Bearer " + token, "Accept": "application/json",
                                              "Content-Type": "application/json", "User-Agent": "control-deck"})
        try:
            with self.opener.open(req, timeout=self.timeout) as r:
                raw = r.read(1_000_000)
                status = r.status
        except urllib.error.HTTPError as e:
            return e.code, None
        except (urllib.error.URLError, http.client.HTTPException, OSError, ValueError) as e:
            raise KeptError("no answer from Kept (%s)" % type(e).__name__)
        try:
            return status, json.loads(raw) if raw else None
        except ValueError:
            return status, None

    def _label(self):
        status, found = self.call("POST", "/api/labels/find-or-create", {"name": self.label_name})
        if status >= 300 or not isinstance(found, dict) or "id" not in found:
            raise (KeptError if status in BUSY else Refused)("Kept refused the label (%d)" % status)
        return [{"id": found["id"], "name": found.get("name", self.label_name), "added": True}]

    def _mine(self, kept_id, note_id):
        """The Kept note with this ID, if it is the copy of this deck note. Never another note that has the same number."""
        if _id(kept_id) is None:
            return None
        status, found = self.call("GET", "/api/notes/%d" % kept_id)
        if status in BUSY:
            raise KeptError("Kept is not ready (%d)" % status)
        mark = "control-deck-" + note_id
        ok = status < 300 and isinstance(found, dict) and (found.get("syncId") == mark or str(found.get("syncId", "")).startswith(mark + "-"))
        return found if ok else None

    def _find(self, note_id, title):
        """Looks for a copy made earlier whose ID was never written down, for example after a crash."""
        status, found = self.call("GET", "/api/notes/search?q=" + urllib.parse.quote(title[:60], safe=""))
        items = found.get("notes") if isinstance(found, dict) else found
        for item in (items if status < 300 and isinstance(items, list) else [])[:10]:
            kid = _id(item.get("id")) if isinstance(item, dict) else None
            mine = self._mine(kid, note_id)                  # the search gives no mark, so each hit is read
            if mine and mine.get("syncId") == "control-deck-" + note_id:
                return kid
        return None

    def push(self, note, kept_id=None):
        """Writes one note to Kept and returns its ID there. A note that is gone from Kept is made again."""
        title, _, rest = note["text"].partition("\n")
        title, rest = title.strip(), rest.strip()
        if len(title) > 200:                               # a long first line: keep all of it, in the body
            title, rest = title[:200], note["text"].strip()
        title = title.replace("<", "\u2039").replace(">", "\u203a")        # a title is plain text wherever it is shown
        body = {"noteTitle": title, "noteBody": _html(rest), "bgColor": HUES.get(note.get("color"), HUES["yellow"])}
        mark = "control-deck-" + note["id"]
        if not self._mine(kept_id, note["id"]):
            kept_id = None
        for attempt in (mark, None, mark + "-" + secrets.token_hex(3)):
            if kept_id is None and attempt is None:
                kept_id = self._find(note["id"], title)
                continue
            if kept_id is not None:
                status, _ = self.call("PATCH", "/api/notes/%d" % kept_id, dict(body, trashed=False))
                if status < 300:
                    return kept_id
                raise (KeptError if status in BUSY else Refused)("Kept refused the change (%d)" % status)
            status, made = self.call("POST", "/api/notes", dict(body, syncId=attempt, labels=self._label()))
            if status == 409:
                continue                                   # a copy with this mark exists: find it, or make one beside it
            if status >= 300 or not isinstance(made, dict) or _id(made.get("id")) is None:
                raise (KeptError if status in BUSY else Refused)("Kept refused the note (%d)" % status)
            return made["id"]
        raise Refused("Kept refused the note (409)")

    def trash(self, kept_id, note_id):
        """Moves this deck note's copy to Kept's trash, where it can still be brought back."""
        if not self._mine(kept_id, note_id):
            return
        status, _ = self.call("PATCH", "/api/notes/%d" % kept_id, {"trashed": True, "archived": False})
        if status >= 300 and status != 404:
            raise (KeptError if status in BUSY else Refused)("Kept refused the removal (%d)" % status)


class Sync:
    """Sends what changed, in the background. Anything that fails is tried again later; the notes never wait for it."""

    def __init__(self, notes, store, make=Kept.from_config, log=None):
        self.notes, self.store, self.make = notes, store, make
        self.log = log or (lambda text: print("kept:", text, file=sys.stderr, flush=True))
        self.wake, self.thread, self.lock, self.stuck = threading.Event(), None, threading.Lock(), set()

    def kick(self):
        """Never raises: a note is saved whether or not its copy can be sent."""
        try:
            if not self.make(self.store.get()):
                return
            with self.lock:
                if not (self.thread and self.thread.is_alive()):
                    self.thread = threading.Thread(target=self._loop, daemon=True)
                    self.thread.start()
            self.wake.set()
        except Exception as e:
            self.log("not started (%s)" % type(e).__name__)

    def _loop(self):
        while True:
            self.wake.wait(RETRY)
            self.wake.clear()
            try:
                self.once()
            except Exception as e:
                self.log("a pass failed (%s)" % type(e).__name__)

    def once(self):
        """One pass. Returns how many notes are still waiting to be sent."""
        kept = self.make(self.store.get())
        if not kept:
            return 0
        left = 0
        for job in self.notes.unsent():
            key = (job["id"], job.get("changed"), bool(job.get("gone")))
            if key in self.stuck:
                left += 1
                continue
            try:
                if job.get("gone"):
                    kept.trash(job.get("kept"), job["id"])
                    self.notes.forget(job["id"])
                else:
                    kid = kept.push(job, job.get("kept"))
                    if not self.notes.sent(job["id"], kid, job.get("changed")):
                        kept.trash(kid, job["id"])          # deleted on the deck while it was being sent
            except Refused as e:
                left += 1
                self.stuck.add(key)                         # not again until the note changes or the helper restarts
                self.log("%s; left as it is" % e)
            except KeptError as e:
                left += 1
                self.log("%s; will try again" % e)
                break          # Kept is not answering: leave the rest for the next pass
            except Exception as e:     # never let one odd note stop the others, or the helper
                left += 1
                self.stuck.add(key)
                self.log("skipped a note (%s)" % type(e).__name__)
        return left

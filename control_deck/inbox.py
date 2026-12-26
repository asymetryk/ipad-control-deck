"""Things waiting for the person: agent sessions that finished or stopped to ask. Any local tool can add one."""
import fcntl
import hashlib
import json
import os
import re
import time
from pathlib import Path

from .auth import write_private

STATES = ("waiting", "done")
KEEP = 7 * 24 * 3600      # an item nobody opened is dropped after a week
MOST = 60
BUNDLE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9.-]{1,120}$")
LINK_RE = re.compile(r"^(?!file:)[a-z][a-z0-9+.-]{1,30}://[!-~]{1,400}$")     # a web or app link, never a file
TTY_RE = re.compile(r"^/dev/ttys?[0-9]{1,5}$")
EDITORS = ("vscode", "cursor", "windsurf")     # TERM_PROGRAM of editors whose terminal sits inside a folder's window
DESKTOP_RE = re.compile(r"^local_[A-Za-z0-9-]{1,64}$")
DESKTOP_SESSIONS = "~/Library/Application Support/Claude/claude-code-sessions"


def item_id(text):
    """A short, URL-safe name for whatever the sender uses to tell its threads apart."""
    text = str(text)
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return slug if slug and len(slug) <= 40 and slug == text.lower() else hashlib.sha256(text.encode()).hexdigest()[:20]


def _line(text, most):
    text = " ".join(re.sub(r"[\x00-\x1f\x7f]", " ", str(text or "")).split())
    return text if len(text) <= most else text[:most - 1].rstrip() + "\u2026"


def _live(item, now):
    """Kept: pinned, or newer than a week. A card a source still reports counts from the last time it did."""
    return item.get("pinned") or now - max(item.get("since", now), item.get("fresh", 0)) < KEEP


def _place(items, item, now, stay=False):
    """items with item put in, replacing the one with its ID, and anything expired left out.
    A new item goes last; with stay, one that was there keeps its place, so updating it pushes nothing else out."""
    old = next((i for i in items if i["id"] == item["id"]), None)
    if old and old.get("state") == item["state"]:     # the same news again: still as old, and still looked at
        item["since"] = old.get("since", now)
        if old.get("seen"):
            item["seen"] = old["seen"]
    if old and old.get("pinned"):
        item["pinned"] = True
    if old and stay:
        return [item if i is old else i for i in items if i is old or _live(i, now)]
    return [i for i in items if i["id"] != item["id"] and _live(i, now)] + [item]


class Inbox:
    def __init__(self, home, clock=time.time):
        self.path, self.clock = Path(home) / "inbox.json", clock

    def _change(self, fn):
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        fd = os.open(str(self.path) + ".lock", os.O_WRONLY | os.O_CREAT, 0o600)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX)
            before = self._read()
            after = fn([dict(i) for i in before])
            if after != before:
                write_private(self.path, after)
        finally:
            os.close(fd)

    def _read(self):
        try:
            data = json.loads(self.path.read_text())
        except (OSError, ValueError):
            return []
        return [i for i in data if isinstance(i, dict) and isinstance(i.get("id"), str)] if isinstance(data, list) else []

    def _item(self, key, state, title, detail="", app="", link="", tty="", folder=""):
        if state not in STATES:
            raise ValueError("state must be one of " + ", ".join(STATES))
        return {"id": item_id(key), "state": state, "title": _line(title, 40) or "Untitled", "detail": _line(detail, 120),
                "app": app if BUNDLE_RE.match(app or "") else "",
                "link": link if LINK_RE.match(link or "") else "",
                "tty": tty if TTY_RE.match(tty or "") else "",
                "folder": folder if str(folder or "").startswith("/") and len(folder) < 500 else "", "since": self.clock()}

    def put(self, key, state, title, detail="", app="", link="", tty="", folder=""):
        item = self._item(key, state, title, detail, app, link, tty, folder)
        self._change(lambda items: _place(items, item, item["since"])[-MOST:])
        return item["id"]

    def sync(self, source, cards, state="waiting"):
        """Makes one source's cards match what it has open now. cards is {key: (title, detail, link)}.
        New ones are added, the rest updated; the source's cards that are not in cards are cleared."""
        now = self.clock()
        fresh = [dict(self._item(k, state, c[0], c[1], link=c[2]), source=source, fresh=now) for k, c in cards.items()]
        keep = {i["id"] for i in fresh}

        def change(items):
            theirs = {i["id"] for i in items if i.get("source") != source}
            for item in fresh:
                if item["id"] not in theirs:      # never take over a card another sender posted
                    items = _place(items, item, now, stay=True)
            return [dict(i, seen=i.get("seen") or now) if i.get("pinned") and i["id"] not in keep and i.get("source") == source else i
                    for i in items if i.get("source") != source or i["id"] in keep or i.get("pinned")][-MOST:]
        self._change(change)

    def clear(self, key=None, iid=None, force=False):
        """Takes an item off the list. A pinned one stays, as looked at, unless the person themself removes it."""
        iid, now = iid or item_id(key), self.clock()

        def change(items):
            if force:
                return [i for i in items if i["id"] != iid]
            return [dict(i, seen=i.get("seen") or now) if i["id"] == iid else i
                    for i in items if i["id"] != iid or i.get("pinned")]
        self._change(change)

    def pin(self, iid):
        """Pins or unpins an item, and says which it is now. None if it is gone."""
        out = []

        def change(items):
            for i in items:
                if i["id"] == iid:
                    i["pinned"] = not i.get("pinned")
                    if i["pinned"]:
                        i["seen"] = i.get("seen") or self.clock()     # pinning it is having looked at it
                    out.append(i["pinned"])
            return items
        self._change(change)
        return out[0] if out else None

    def seen(self, iid):
        """Marks an item as looked at. It stays on the list, as a bookmark, until it is cleared."""
        now = self.clock()
        self._change(lambda items: [dict(i, seen=i.get("seen") or now) if i["id"] == iid else i for i in items])

    def get(self, iid):
        return next((i for i in self._read() if i["id"] == iid), None)

    def items(self):
        """New ones first, then those already opened, and pinned ones last; within each, needing an answer, then oldest."""
        now = self.clock()
        live = [i for i in self._read() if i.get("state") in STATES and _live(i, now)]
        return sorted(live, key=lambda i: (bool(i.get("pinned")), bool(i.get("seen")), STATES.index(i["state"]), i.get("since", 0)))

    def public(self):
        """What the iPad may see: no bundle IDs and no links."""
        now = self.clock()
        return [{"id": i["id"], "state": i["state"], "title": i["title"], "detail": i.get("detail", ""), "seen": bool(i.get("seen")), "pinned": bool(i.get("pinned")),
                 "minutes": max(0, int((now - i.get("since", now)) // 60))} for i in self.items()]


def where(event, env, tty=""):
    """Where a command-line session lives, so a tap can go back to it: a Terminal tab, or an editor's folder window."""
    program = str(env.get("TERM_PROGRAM") or "").lower()
    if program == "apple_terminal" and TTY_RE.match(tty or ""):
        return {"tty": tty}
    if program in EDITORS and isinstance(event, dict) and str(event.get("cwd") or "").startswith("/"):
        return {"folder": str(event["cwd"])}
    return {}


def desktop_session(env, root=DESKTOP_SESSIONS):
    """For a session the Claude desktop app runs: (a link that opens that session, the app's title for it)."""
    sid = str(env.get("CLAUDE_CODE_HOST_SESSION_ID") or "")
    if not DESKTOP_RE.match(sid):
        return "", ""
    title = ""
    try:
        for path in Path(root).expanduser().glob("*/*/" + sid + ".json"):
            title = str(json.loads(path.read_text()).get("title") or "")
            break
    except (OSError, ValueError, AttributeError):
        pass
    return "claude://code/continue?session=" + sid + "&source=desktop_action", title


def from_claude_code(event, env, root=DESKTOP_SESSIONS):
    """Turns one Claude Code hook event into (action, key, title, detail, link). action is waiting, done, clear or None."""
    if not isinstance(event, dict) or not event.get("session_id"):
        return None, "", "", "", ""
    key, name = "claude-" + str(event["session_id"]), event.get("hook_event_name")
    link, named = desktop_session(env, root)
    title = (event.get("session_title") or named
             or os.path.basename(str(event.get("cwd", "")).rstrip("/")) or "Claude Code")
    if name == "UserPromptSubmit":
        return "clear", key, title, "", link
    if name == "Notification":
        if event.get("notification_type") in ("permission_prompt", "elicitation_dialog"):
            return "waiting", key, title, event.get("message", ""), link
        return None, key, title, "", link
    if name == "Stop":
        if event.get("background_tasks") or event.get("session_crons"):
            return None, key, title, "", link          # paused, and it will wake itself up
        text = str(event.get("last_assistant_message") or "").strip()
        asks = text.rstrip("*_ \n").endswith("?")
        return ("waiting" if asks else "done"), key, title, (text.splitlines() or [""])[-1 if asks else 0], link
    return None, key, title, "", link

"""Decides what a tap does. All macOS work goes through the backend."""
import threading
import time
from urllib.parse import urlsplit

from .config import parse_keys
from .mac import EDGE, MacError

EDGE_APP = {"type": "app", "bundleId": EDGE}


def url_matches(url, prefix):
    """Same site, and a path under the prefix. example.com never matches example.com.evil."""
    try:
        u, p = urlsplit(url), urlsplit(prefix)
        if (u.scheme, u.hostname, u.port) != (p.scheme, p.hostname, p.port):
            return False
    except ValueError:
        return False
    base = p.path.rstrip("/")
    if u.path != base and not u.path.startswith(base + "/"):
        return False
    if p.query and u.query != p.query:
        return False
    return not p.fragment or u.fragment.startswith(p.fragment)


def pick_display(displays, pref):
    """Returns (display, warning)."""
    main = next((d for d in displays if d["main"]), displays[0])
    warning = ""
    if pref.get("prefer") == "main":
        return main, warning
    if pref.get("prefer") == "name":
        for d in displays:
            if d["name"] == pref["name"]:
                return d, warning
        warning = "Preferred display is not connected"
    if len(displays) >= 3:
        ordered = sorted(displays, key=lambda d: d["x"] + d["w"] / 2)
        return ordered[len(ordered) // 2], warning
    return main, warning


def screen_at(displays, where):
    """The display that sits `where` around the main one, or None. The nearest one wins."""
    main = next((d for d in displays if d["main"]), displays[0])
    if where == "main":
        return main

    def side(d):
        cx, cy = d["x"] + d["w"] / 2, d["y"] + d["h"] / 2
        v = "upper" if cy < main["y"] else "lower" if cy >= main["y"] + main["h"] else ""
        h = "left" if cx < main["x"] else "right" if cx >= main["x"] + main["w"] else ""
        return "-".join(p for p in (v, h) if p)

    def gap(d):
        return (abs(d["x"] + d["w"] / 2 - main["x"] - main["w"] / 2)
                + abs(d["y"] + d["h"] / 2 - main["y"] - main["h"] / 2))

    found = sorted((d for d in displays if d is not main and side(d) == where), key=gap)
    return found[0] if found else None


class Runner:
    REPEAT = 1.0          # taps on the same button inside this window count as one
    REMEMBER = 600        # how long a redirected tab is still treated as "ours"

    def __init__(self, store, mac, clock=time.monotonic, sleep=time.sleep):
        self.store, self.mac, self.clock, self.sleep = store, mac, clock, sleep
        self.guard = threading.Lock()
        self.work = threading.Lock()
        self.busy = set()
        self.last = {}
        self.opened = {}

    def tap(self, bid):
        button = self.store.button(bid) if isinstance(bid, str) else None
        if not button:
            return {"ok": False, "code": "unknown_action", "message": "Unknown button"}
        if not (button.get("enabled") and button.get("target")):
            return {"ok": False, "code": "not_set_up", "message": button["label"] + " is not set up yet"}
        with self.guard:
            if bid in self.busy or self.clock() - self.last.get(bid, -1e9) < self.REPEAT:
                return {"ok": True, "code": "repeat", "message": button["label"]}
            self.busy.add(bid)
        try:
            with self.work:
                return self._go(button)
        except MacError as e:
            return {"ok": False, "code": e.code, "message": str(e)}
        except Exception as e:  # the iPad gets a plain message; details stay in the Mac log
            print("control-deck: %s failed: %r" % (bid, e), flush=True)
            return {"ok": False, "code": "error", "message": "Something went wrong on the Mac"}
        finally:
            with self.guard:
                self.busy.discard(bid)
                self.last[bid] = self.clock()

    def open_item(self, inbox, iid):
        """Opens the thread an inbox item came from (or brings its app forward) and keeps the item, marked as looked at."""
        item = inbox.get(iid) if isinstance(iid, str) else None
        if not item:
            return {"ok": False, "code": "gone", "message": "That one is no longer waiting"}
        code = ""
        try:
            with self.work:
                if item.get("link"):
                    self.mac.open_link(item["link"])
                elif item.get("tty") and self.mac.terminal_tab(item["tty"]):
                    code = "opened"
                elif item.get("folder") and item.get("app"):
                    self.mac.open_in(item["app"], item["folder"])
                    code = "opened"
                elif item.get("app"):
                    self._app({"type": "app", "bundleId": item["app"]}, item["app"])
        except MacError as e:
            return {"ok": False, "code": e.code, "message": str(e)}
        inbox.seen(iid)
        code = code or ("opened" if item.get("link") else "focused" if item.get("app") else "cleared")
        return {"ok": True, "code": code, "message": item["title"],
                "warning": "" if code != "cleared" else "It did not say where it came from"}

    def clear_item(self, inbox, iid):
        if not isinstance(iid, str) or not inbox.get(iid):
            return {"ok": False, "code": "gone", "message": "That one is no longer waiting"}
        inbox.clear(iid=iid, force=True)
        return {"ok": True, "code": "cleared", "message": "Cleared", "warning": ""}

    def pin_item(self, inbox, iid):
        pinned = inbox.pin(iid) if isinstance(iid, str) else None
        if pinned is None:
            return {"ok": False, "code": "gone", "message": "That one is no longer waiting"}
        return {"ok": True, "code": "pinned" if pinned else "unpinned", "message": "Pinned" if pinned else "Unpinned", "warning": ""}

    def _go(self, button):
        target = button["target"]
        if target["type"] == "window":
            warning = self._window(target["action"], target.get("screen"))
            return {"ok": True, "code": "moved", "message": button["label"], "warning": warning}
        if target["type"] == "keys":
            mods, key = parse_keys(target["keys"])
            self.mac.keys(mods, key, target.get("presses", 1))
            return {"ok": True, "code": "sent", "message": button["label"], "warning": ""}
        if target["type"] == "folder":
            self.mac.open_folder(target["path"])
            return {"ok": True, "code": "opened", "message": button["label"], "warning": ""}
        if target["type"] == "edge-profile":
            return {"ok": True, "code": self._edge_profile(target), "message": button["label"], "warning": ""}
        if target["type"] == "edge-tab":
            code, bundle = self._edge_tab(button["id"], target), EDGE
        else:
            bundle = self.mac.bundle_id(target)
            code = self._app(target, bundle)
        warning = ""
        if target.get("window", "follow") == "bring" and code != "limited":
            warning = self._bring(bundle)
        if code == "limited":
            warning = "Opened. Allow Accessibility on the Mac for full control"
        return {"ok": True, "code": code, "message": button["label"], "warning": warning}

    def _wait(self, test, seconds):
        end = self.clock() + seconds
        while True:
            value = test()
            if value or self.clock() >= end:
                return value
            self.sleep(0.25)

    def _app(self, target, bundle):
        try:
            s = self.mac.state(bundle)
        except MacError as e:
            if e.code != "permission":
                raise
            self.mac.launch(target)      # works without permissions, but cannot restore or move
            return "limited"
        if not s["running"]:
            self.mac.launch(target)
            self._wait(lambda: self.mac.state(bundle)["windows"], 8)
            return "launched"
        open_windows = [w for w in s["windows"] if not w["minimized"]]
        if s["frontmost"] and s["visible"] and open_windows:
            return "already"
        # Focus before 'open': a window on another Space must not look like "no windows".
        self.mac.focus(bundle)
        s = self._wait(lambda: self._with_windows(bundle), 1.5) or self.mac.state(bundle)
        if any(not w["minimized"] for w in s["windows"]):
            return "focused"
        if s["windows"] and self.mac.unminimize(bundle):
            return "restored"
        self.mac.launch(target)
        return "reopened"

    def _with_windows(self, bundle):
        s = self.mac.state(bundle)
        return s if s["windows"] else None

    def _find(self, bid, target, tabs):
        for prefix in [target["url"]] + target.get("match", []):
            for t in tabs:
                if url_matches(t["url"], prefix):
                    return t
        tab, when = self.opened.get(bid, (None, 0))
        if tab and self.clock() - when < self.REMEMBER:
            return next((t for t in tabs if t["tab"] == tab), None)
        return None

    def _edge_tab(self, bid, target):
        listing = self.mac.edge_tabs()
        if not listing["running"]:
            # Let Edge restore its last session first; the tab may already be in it.
            self.mac.launch(EDGE_APP)
            listing = self._settled_tabs()
        found = self._find(bid, target, listing["tabs"])
        if found and self.mac.edge_select(found["window"], found["tab"]):
            self.mac.focus(EDGE)
            return "tab_focused"
        before = {t["tab"] for t in listing["tabs"]}
        self.mac.open_edge(target["url"], target.get("profile", ""))
        new = self._wait(lambda: [t for t in self.mac.edge_tabs()["tabs"] if t["tab"] not in before], 6)
        if new:
            self.opened[bid] = (new[-1]["tab"], self.clock())
        self.mac.focus(EDGE)
        return "tab_opened"

    def _edge_profile(self, target):
        """Brings forward the most recent Edge window of one profile. Edge names the profile in the window title."""
        if self.mac.edge_profile(target["name"]):
            return "focused"
        if not target.get("profile"):
            raise MacError("no_window", "No Edge window is open for " + target["name"])
        self.mac.open_edge_profile(target["profile"])
        return "launched"

    def _settled_tabs(self):
        last, end = -1, self.clock() + 10
        while True:
            listing = self.mac.edge_tabs()
            n = len(listing["tabs"])
            if (n and n == last) or self.clock() >= end:
                return listing
            last = n
            self.sleep(0.5)

    def _window(self, action, screen=None):
        """Moves the front window of whatever app is in front on the Mac."""
        front = self.mac.front()
        w = front.get("window")
        if not front.get("bundleId") or not w:
            raise MacError("no_window", "No window is in front on the Mac")
        if w["fullscreen"]:
            raise MacError("fullscreen", "Full-screen windows cannot be moved")
        displays = self.mac.displays()
        warning = ""
        if action == "screen":
            d = screen_at(displays, screen)
            if not d:
                raise MacError("no_display", "No display is connected at " + screen.replace("-", " "))
            box = dict(x=d["x"], y=d["y"], w=d["w"], h=d["h"])
        elif action == "center":
            d, warning = pick_display(displays, self.store.get().get("display", {"prefer": "center"}))
            nw, nh = min(w["w"], d["w"]), min(w["h"], d["h"])
            box = dict(x=d["x"] + (d["w"] - nw) / 2, y=d["y"] + (d["h"] - nh) / 2, w=nw, h=nh)
        else:
            cx, cy = w["x"] + w["w"] / 2, w["y"] + w["h"] / 2
            d = next((d for d in displays if d["x"] <= cx < d["x"] + d["w"] and d["y"] <= cy < d["y"] + d["h"]),
                     next((d for d in displays if d["main"]), displays[0]))
            half = d["w"] // 2
            box = dict(x=d["x"], y=d["y"], w=d["w"], h=d["h"])
            if action == "left":
                box["w"] = half
            elif action == "right":
                box.update(x=d["x"] + d["w"] - half, w=half)
        self.mac.move(front["bundleId"], **{k: int(v) for k, v in box.items()})
        return warning

    def _bring(self, bundle):
        ws = [w for w in self.mac.state(bundle)["windows"] if not w["minimized"]]
        if not ws:
            return ""
        w = ws[0]
        if w["fullscreen"]:
            return "Full-screen window left where it is"
        d, warning = pick_display(self.mac.displays(), self.store.get().get("display", {"prefer": "center"}))
        cx, cy = w["x"] + w["w"] / 2, w["y"] + w["h"] / 2
        if d["x"] <= cx < d["x"] + d["w"] and d["y"] <= cy < d["y"] + d["h"]:
            return warning
        nw, nh = min(w["w"], d["w"]), min(w["h"], d["h"])
        self.mac.move(bundle, x=int(d["x"] + (d["w"] - nw) / 2), y=int(d["y"] + (d["h"] - nh) / 2),
                      w=int(nw), h=int(nh))
        return warning

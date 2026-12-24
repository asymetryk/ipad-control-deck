"""A pretend Mac for tests and --demo. It behaves like mac.Mac but touches nothing."""
from .mac import EDGE, MacError


class FakeMac:
    simulated = True

    def __init__(self):
        self.apps = {}
        self.tabs = []
        self.calls = []
        self.missing = set()
        self.denied = False
        self.redirect = {}
        self.restore = []
        self.profiles = set()
        self.next_id = 1
        self.screens = [dict(name="Left", main=False, x=-1920, y=0, w=1920, h=1055),
                        dict(name="Center", main=True, x=0, y=25, w=2560, h=1390),
                        dict(name="Right", main=False, x=2560, y=0, w=1920, h=1055)]

    def window(self, **kw):
        return dict(dict(minimized=False, fullscreen=False, x=-1800, y=100, w=1200, h=800), **kw)

    def add(self, bid, frontmost=False, visible=True, windows=None, elsewhere=None):
        self.apps[bid] = dict(running=True, frontmost=frontmost, visible=visible,
                              windows=[self.window()] if windows is None else windows, elsewhere=elsewhere or [])

    def _gate(self):
        if self.denied:
            raise MacError("permission", "Mac needs permission: Privacy & Security > Accessibility")

    def bundle_id(self, t):
        key = t.get("bundleId") or t["path"]
        if key in self.missing:
            raise MacError("invalid_target", "App not found on the Mac. Check its path")
        return EDGE if key.endswith("Microsoft Edge.app") else key

    def _front(self, bid):
        for k, a in self.apps.items():
            a["frontmost"] = k == bid
        a = self.apps[bid]
        a["visible"] = True
        a["windows"] += a["elsewhere"]
        a["elsewhere"] = []

    def launch(self, t):
        bid = self.bundle_id(t)
        self.calls.append(("launch", bid))
        if bid not in self.apps:
            self.add(bid)
            if bid == EDGE:
                self.tabs += self.restore
        elif not self.apps[bid]["windows"] and not self.apps[bid]["elsewhere"]:
            self.apps[bid]["windows"].append(self.window())
        self._front(bid)

    def state(self, bid):
        self._gate()
        a = self.apps.get(bid)
        if not a:
            return dict(running=False, frontmost=False, visible=False, windows=[])
        return dict(a, windows=[dict(w) for w in a["windows"]])

    def focus(self, bid):
        self._gate()
        self.calls.append(("focus", bid))
        if bid not in self.apps:
            return False
        self._front(bid)
        return True

    def unminimize(self, bid):
        self.calls.append(("unminimize", bid))
        for w in self.apps[bid]["windows"]:
            if w["minimized"]:
                w["minimized"] = False
                return True
        return False

    def move(self, bid, **box):
        self.calls.append(("move", bid))
        self.apps[bid]["windows"][0].update(box)
        return True

    def front(self):
        self._gate()
        for bid, a in self.apps.items():
            if a["frontmost"]:
                ws = [w for w in a["windows"] if not w["minimized"]]
                return dict(bundleId=bid, window=dict(ws[0]) if ws else None)
        return dict(bundleId=None, window=None)

    def open_folder(self, path):
        if path in self.missing:
            raise MacError("invalid_target", "Folder not found on the Mac. Check its path")
        self.calls.append(("folder", path))

    def terminal_tab(self, tty):
        self._gate()
        self.calls.append(("tty", tty))
        return tty in getattr(self, "ttys", ())

    def open_in(self, bid, folder):
        self.calls.append(("open_in", bid, folder))

    def open_link(self, link):
        self._gate()
        self.calls.append(("link", link))

    def edge_profile(self, name):
        self._gate()
        self.calls.append(("profile", name))
        return name in self.profiles

    def open_edge_profile(self, profile):
        self.calls.append(("open_profile", profile))

    def keys(self, mods, key, presses=1):
        self._gate()
        self.calls.append(("keys", [m[0] for m in mods], key, presses))
        return True

    def icon(self, target, size=256):
        return None

    def displays(self):
        return self.screens

    def edge_tabs(self):
        self._gate()
        return dict(running=EDGE in self.apps, tabs=[dict(t) for t in self.tabs])

    def edge_select(self, window, tab):
        self.calls.append(("select", window, tab))
        return any(t["tab"] == tab and t["window"] == window for t in self.tabs)

    def open_edge(self, url, profile=""):
        self.calls.append(("open", url, profile))
        if EDGE not in self.apps:
            self.add(EDGE)
        self.tabs.append(dict(window="w1", tab="new%d" % self.next_id, url=self.redirect.get(url, url)))
        self.next_id += 1

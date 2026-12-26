"""Load and validate the deck config. Bad edits never replace a working config."""
import hashlib
import json
import os
import re
import threading
from pathlib import Path
from urllib.parse import urlsplit

from .airtable import check as check_sources

HOME = Path(os.environ.get("CONTROL_DECK_HOME", "~/.config/control-deck")).expanduser()
SAMPLE = Path(__file__).resolve().parent.parent / "config.sample.json"
GRID = {"columns": 6, "rows": 4}
TYPES = ("app", "webapp", "edge-tab", "edge-profile", "folder", "window", "keys")
WINDOW_ACTIONS = ("left", "right", "maximize", "center", "screen")
# Where a display sits around the main one, as arranged in System Settings.
SCREENS = ("main", "left", "right", "upper", "lower", "upper-left", "upper-right", "lower-left", "lower-right")
ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,39}$")
PROFILE_RE = re.compile(r"^[A-Za-z0-9 _.]{1,60}$")
IMAGE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,60}\.png$")
BUNDLE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9.-]{1,200}$")
COLOR_RE = re.compile(r"^#[0-9a-fA-F]{6}$")
# macOS virtual key codes (ANSI layout). Modifiers also carry their event flag.
MODIFIERS = {"cmd": (55, 0x100000), "shift": (56, 0x20000), "option": (58, 0x80000),
             "ctrl": (59, 0x40000), "fn": (63, 0x800000)}
KEYS = {"a": 0, "s": 1, "d": 2, "f": 3, "h": 4, "g": 5, "z": 6, "x": 7, "c": 8, "v": 9, "b": 11, "q": 12,
        "w": 13, "e": 14, "r": 15, "y": 16, "t": 17, "1": 18, "2": 19, "3": 20, "4": 21, "6": 22, "5": 23,
        "=": 24, "9": 25, "7": 26, "-": 27, "8": 28, "0": 29, "]": 30, "o": 31, "u": 32, "[": 33, "i": 34,
        "p": 35, "return": 36, "l": 37, "j": 38, "'": 39, "k": 40, ";": 41, "\\": 42, ",": 43, "/": 44,
        "n": 45, "m": 46, ".": 47, "tab": 48, "space": 49, "`": 50, "delete": 51, "escape": 53,
        "f1": 122, "f2": 120, "f3": 99, "f4": 118, "f5": 96, "f6": 97, "f7": 98, "f8": 100, "f9": 101,
        "f10": 109, "f11": 103, "f12": 111, "left": 123, "right": 124, "down": 125, "up": 126}


class ConfigError(ValueError):
    pass


def _need(ok, msg):
    if not ok:
        raise ConfigError(msg)


def http_url(value):
    if not isinstance(value, str) or re.search(r"[\s\x00-\x1f]", value):
        return False
    try:
        u = urlsplit(value)
        return u.scheme in ("http", "https") and bool(u.hostname)
    except ValueError:
        return False


def parse_keys(text):
    """'cmd+space' -> ([[55, 0x100000]], 49). A lone modifier such as 'fn' -> ([[63, 0x800000]], None)."""
    _need(isinstance(text, str) and 0 < len(text) <= 40, "keys must be text such as cmd+space")
    names = ["+" if n == "" else n for n in text.lower().replace("++", "+plus").split("+")]
    names = ["=" if n == "plus" else {"command": "cmd", "alt": "option", "opt": "option", "control": "ctrl",
                                      "esc": "escape", "enter": "return"}.get(n, n) for n in names]
    mods = [n for n in names if n in MODIFIERS]
    rest = [n for n in names if n not in MODIFIERS]
    _need(len(set(mods)) == len(mods), "keys: a modifier is listed twice")
    _need(len(rest) <= 1, "keys: only one key besides the modifiers")
    _need(not rest or rest[0] in KEYS, "keys: unknown key %r" % (rest[0] if rest else ""))
    _need(rest or len(mods) == 1, "keys: give a key, or one modifier on its own")
    return [list(MODIFIERS[m]) for m in mods], (KEYS[rest[0]] if rest else None)


def check_target(target, where):
    _need(isinstance(target, dict), f"{where}: target must be an object")
    kind = target.get("type")
    _need(kind in TYPES, f"{where}: type must be one of {', '.join(TYPES)}")
    if kind == "window":
        _need(target.get("action") in WINDOW_ACTIONS,
              f"{where}: action must be one of {', '.join(WINDOW_ACTIONS)}")
        if target["action"] == "screen":
            _need(target.get("screen") in SCREENS, f"{where}: screen must be one of {', '.join(SCREENS)}")
        return
    if kind == "folder":
        path = target.get("path")
        _need(isinstance(path, str) and 1 < len(path) <= 300 and path[0] in "/~" and not re.search(r"[\x00-\x1f]", path),
              f"{where}: path must be a full folder path such as ~/Downloads")
        return
    if kind == "edge-profile":
        name, profile = target.get("name"), target.get("profile", "")
        _need(isinstance(name, str) and PROFILE_RE.match(name),
              f"{where}: name must be the profile name Edge shows at the end of its window titles")
        _need(profile == "" or (isinstance(profile, str) and PROFILE_RE.match(profile)),
              f"{where}: profile must be an Edge profile folder name such as 'Profile 1'")
        return
    if kind == "keys":
        try:
            parse_keys(target.get("keys"))
        except ConfigError as e:
            raise ConfigError(f"{where}: {e}")
        presses = target.get("presses", 1)
        _need(type(presses) is int and 1 <= presses <= 3, f"{where}: presses must be 1, 2 or 3")
        return
    if kind == "edge-tab":
        _need(http_url(target.get("url")), f"{where}: edge-tab needs an http(s) url")
        match = target.get("match", [])
        _need(isinstance(match, list) and all(http_url(m) for m in match),
              f"{where}: match must be a list of http(s) url prefixes")
        profile = target.get("profile", "")
        _need(profile == "" or (isinstance(profile, str) and PROFILE_RE.match(profile)),
              f"{where}: profile must be an Edge profile folder name such as 'Profile 1'")
    else:
        path, bundle = target.get("path"), target.get("bundleId")
        _need(bool(path) != bool(bundle), f"{where}: give either path or bundleId")
        if path:
            _need(isinstance(path, str) and path.endswith(".app") and path[0] in "/~",
                  f"{where}: path must be a full path ending in .app")
        else:
            _need(isinstance(bundle, str) and BUNDLE_RE.match(bundle), f"{where}: bad bundleId")
    _need(target.get("window", "follow") in ("follow", "bring"),
          f"{where}: window must be 'follow' or 'bring'")


def validate(cfg):
    _need(isinstance(cfg, dict), "config must be a JSON object")
    port = cfg.get("port", 8787)
    _need(type(port) is int and 1024 <= port <= 65535, "port must be 1024-65535")
    _need(isinstance(cfg.get("listen", "127.0.0.1"), str), "listen must be an address")
    ts_port = cfg.get("tailscalePort", 8443)
    _need(type(ts_port) is int and 1 <= ts_port <= 65535, "tailscalePort must be 1-65535")
    origins = cfg.get("origins", [])
    _need(isinstance(origins, list), "origins must be a list")
    for o in origins:
        _need(http_url(o) and urlsplit(o).path == "" and "*" not in o,
              f"origin {o!r} must look like https://name:port with no path")
    _need(isinstance(cfg.get("keepAwake", True), bool), "keepAwake must be true or false")
    problem = check_sources(cfg.get("airtable", []))
    _need(not problem, problem)
    display = cfg.get("display", {"prefer": "center"})
    _need(isinstance(display, dict) and display.get("prefer") in ("center", "main", "name"),
          "display.prefer must be center, main or name")
    _need(display["prefer"] != "name" or display.get("name"), "display.name is missing")
    grid = cfg.get("grid", GRID)
    _need(isinstance(grid, dict) and type(grid.get("columns")) is int and type(grid.get("rows")) is int
          and 2 <= grid["columns"] <= 8 and 2 <= grid["rows"] <= 6, "grid needs columns 2-8 and rows 2-6")
    slots = grid["columns"] * grid["rows"]
    buttons = cfg.get("buttons")
    _need(isinstance(buttons, list) and len(buttons) == slots,
          f"buttons must have exactly {slots} entries ({grid['columns']} x {grid['rows']} grid)")
    extra = cfg.get("pages", [])
    _need(isinstance(extra, list) and len(extra) <= 24, "pages must be a list of up to 24 pages")
    _need(isinstance(cfg.get("name", "Home"), str) and 0 < len(cfg.get("name", "Home")) <= 24, "name must be 1-24 characters")
    places, everything = {(0, 0)}, list(buttons)
    for n, page in enumerate(extra, 1):
        _need(isinstance(page, dict), f"page {n} must be an object")
        name, at, more = page.get("name"), page.get("at"), page.get("buttons", [])
        _need(isinstance(name, str) and 0 < len(name) <= 24, f"page {n}: name must be 1-24 characters")
        _need(isinstance(at, list) and len(at) == 2 and all(type(v) is int and -4 <= v <= 4 for v in at),
              f"page {name!r}: at must be [across, down] from the first page, each -4 to 4")
        _need(tuple(at) not in places, f"page {name!r}: another page is already at {at}")
        places.add(tuple(at))
        _need(isinstance(more, list) and len(more) <= slots, f"page {name!r}: at most {slots} buttons")
        _need(page.get("feed") in (None, "inbox", "notes"), f"page {name!r}: feed can only be 'inbox' or 'notes'")
        _need(not (page.get("feed") and more), f"page {name!r}: a feed page fills itself and takes no buttons")
        everything += more
    seen = set()
    for i, b in enumerate(everything, 1):
        _need(isinstance(b, dict), f"button {i} must be an object")
        bid = b.get("id")
        _need(isinstance(bid, str) and ID_RE.match(bid), f"button {i}: bad id")
        _need(bid not in seen, f"button {i}: id {bid!r} is used twice")
        seen.add(bid)
        label = b.get("label")
        _need(isinstance(label, str) and 0 < len(label) <= 24, f"{bid}: label must be 1-24 characters")
        _need(isinstance(b.get("enabled", False), bool), f"{bid}: enabled must be true or false")
        color = b.get("color", "")
        _need(color == "" or (isinstance(color, str) and COLOR_RE.match(color)), f"{bid}: color must look like #7fb8ff")
        image = b.get("image", "")
        _need(image == "" or (isinstance(image, str) and IMAGE_RE.match(image)),
              f"{bid}: image must be a .png file name in the icons folder")
        if b.get("target") is not None:
            check_target(b["target"], bid)
        _need(not b.get("enabled") or b.get("target"), f"{bid}: enabled but has no target")
    return cfg


class ConfigStore:
    """Re-reads the file when it changes; keeps the last good version on error."""

    def __init__(self, path=None):
        self.path = Path(path) if path else HOME / "config.json"
        self.lock = threading.Lock()
        self.stamp = None
        self.error = None
        self.data = validate(json.loads(self.path.read_text("utf-8")))
        self.stamp = self._stat()

    def _stat(self):
        try:
            s = self.path.stat()
            return (s.st_mtime_ns, s.st_size)
        except OSError:
            return None

    def get(self):
        with self.lock:
            now = self._stat()
            if now != self.stamp:
                self.stamp = now
                try:
                    self.data = validate(json.loads(self.path.read_text("utf-8")))
                    self.error = None
                except (OSError, ValueError) as e:
                    self.error = str(e)
            return self.data

    def reorder(self, ids):
        """Puts the buttons in a new order. The list must hold every current ID exactly once."""
        with self.lock:
            try:
                cfg = validate(json.loads(self.path.read_text("utf-8")))
            except (OSError, ValueError):
                return False
            if not isinstance(ids, list) or not all(isinstance(i, str) for i in ids):
                return False
            # The list names one page: the page that holds exactly these buttons. Empty places are written out.
            for n, page in enumerate(pages(cfg)):
                by_id = {b["id"]: b for b in page["buttons"]}
                if len(ids) == len(by_id) and set(ids) == set(by_id):
                    (cfg if n == 0 else cfg["pages"][n - 1])["buttons"] = [by_id[i] for i in ids]
                    break
            else:
                return False
            tmp = self.path.with_name(self.path.name + ".tmp")
            tmp.write_text(json.dumps(cfg, indent=2, ensure_ascii=False) + "\n", "utf-8")
            os.chmod(tmp, 0o600)
            os.replace(tmp, self.path)
            self.data, self.error, self.stamp = cfg, None, self._stat()
            return True

    def button(self, bid):
        for page in pages(self.get()):
            for b in page["buttons"]:
                if b["id"] == bid:
                    return b
        return None


def pages(cfg):
    """Every page, the first one included, each filled up to the grid size with empty places."""
    grid = cfg.get("grid", GRID)
    slots = grid["columns"] * grid["rows"]
    out = [{"name": cfg.get("name", "Home"), "at": [0, 0], "buttons": cfg["buttons"]}]
    used = {b["id"] for b in cfg["buttons"]} | {b["id"] for p in cfg.get("pages", []) for b in p.get("buttons", [])}
    for n, page in enumerate(cfg.get("pages", []), 2):
        buttons, k = list(page.get("buttons", [])), 0
        while len(buttons) < slots:
            k += 1
            bid = "p%d-empty-%d" % (n, k)
            if bid not in used:
                used.add(bid)
                buttons.append({"id": bid, "label": "Empty", "enabled": False, "target": None})
        if page.get("feed"):
            out.append({"name": page["name"], "at": page["at"], "buttons": [], "feed": page["feed"]})
            continue
        out.append({"name": page["name"], "at": page["at"], "buttons": buttons})
    return out


def layout(cfg, buttons=None):
    """What the iPad may see: no paths, URLs or bundle IDs."""
    return [{"id": b["id"], "label": b["label"], "icon": b.get("icon", "square"),
             "color": b.get("color", ""), "ready": bool(b.get("enabled") and b.get("target")),
             "image": image_stamp(b)}
            for b in (cfg["buttons"] if buttons is None else buttons)]


def image_source(b):
    """What a button's picture comes from: its own image file, else its app. '' means a drawn icon."""
    if b.get("image"):
        return "file:" + b["image"]
    t = b.get("target") or {}
    if t.get("type") in ("app", "webapp") and b.get("appIcon", True):
        return "app:" + (t.get("path") or t.get("bundleId"))
    if t.get("type") == "folder" and b.get("appIcon", True):
        return "app:" + t["path"]
    if t.get("type") == "edge-profile" and b.get("appIcon", True):
        return "app:com.microsoft.edgemac"
    return ""


def image_stamp(b):
    """A short tag that changes when the picture's source does. It gives nothing away about the source."""
    src = image_source(b)
    return hashlib.sha256(src.encode()).hexdigest()[:10] if src else ""

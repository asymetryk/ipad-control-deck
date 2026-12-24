"""Load and validate the deck config. Bad edits never replace a working config."""
import hashlib
import json
import os
import re
import threading
from pathlib import Path
from urllib.parse import urlsplit

HOME = Path(os.environ.get("CONTROL_DECK_HOME", "~/.config/control-deck")).expanduser()
SAMPLE = Path(__file__).resolve().parent.parent / "config.sample.json"
SLOTS = 24
TYPES = ("app", "webapp", "edge-tab", "window")
WINDOW_ACTIONS = ("left", "right", "maximize", "center")
ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,39}$")
PROFILE_RE = re.compile(r"^[A-Za-z0-9 _.]{1,60}$")
IMAGE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,60}\.png$")
BUNDLE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9.-]{1,200}$")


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


def check_target(target, where):
    _need(isinstance(target, dict), f"{where}: target must be an object")
    kind = target.get("type")
    _need(kind in TYPES, f"{where}: type must be one of {', '.join(TYPES)}")
    if kind == "window":
        _need(target.get("action") in WINDOW_ACTIONS,
              f"{where}: action must be one of {', '.join(WINDOW_ACTIONS)}")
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
    display = cfg.get("display", {"prefer": "center"})
    _need(isinstance(display, dict) and display.get("prefer") in ("center", "main", "name"),
          "display.prefer must be center, main or name")
    _need(display["prefer"] != "name" or display.get("name"), "display.name is missing")
    buttons = cfg.get("buttons")
    _need(isinstance(buttons, list) and len(buttons) == SLOTS, f"buttons must have exactly {SLOTS} entries")
    seen = set()
    for i, b in enumerate(buttons, 1):
        _need(isinstance(b, dict), f"button {i} must be an object")
        bid = b.get("id")
        _need(isinstance(bid, str) and ID_RE.match(bid), f"button {i}: bad id")
        _need(bid not in seen, f"button {i}: id {bid!r} is used twice")
        seen.add(bid)
        label = b.get("label")
        _need(isinstance(label, str) and 0 < len(label) <= 24, f"{bid}: label must be 1-24 characters")
        _need(isinstance(b.get("enabled", False), bool), f"{bid}: enabled must be true or false")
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
            by_id = {b["id"]: b for b in cfg["buttons"]}
            if (not isinstance(ids, list) or len(ids) != len(by_id)
                    or not all(isinstance(i, str) for i in ids) or set(ids) != set(by_id)):
                return False
            cfg["buttons"] = [by_id[i] for i in ids]
            tmp = self.path.with_name(self.path.name + ".tmp")
            tmp.write_text(json.dumps(cfg, indent=2, ensure_ascii=False) + "\n", "utf-8")
            os.chmod(tmp, 0o600)
            os.replace(tmp, self.path)
            self.data, self.error, self.stamp = cfg, None, self._stat()
            return True

    def button(self, bid):
        for b in self.get()["buttons"]:
            if b["id"] == bid:
                return b
        return None


def layout(cfg):
    """What the iPad may see: no paths, URLs or bundle IDs."""
    return [{"id": b["id"], "label": b["label"], "icon": b.get("icon", "square"),
             "color": b.get("color", ""), "ready": bool(b.get("enabled") and b.get("target")),
             "image": image_stamp(b)}
            for b in cfg["buttons"]]


def image_source(b):
    """What a button's picture comes from: its own image file, else its app. '' means a drawn icon."""
    if b.get("image"):
        return "file:" + b["image"]
    t = b.get("target") or {}
    if t.get("type") in ("app", "webapp") and b.get("appIcon", True):
        return "app:" + (t.get("path") or t.get("bundleId"))
    return ""


def image_stamp(b):
    """A short tag that changes when the picture's source does. It gives nothing away about the source."""
    src = image_source(b)
    return hashlib.sha256(src.encode()).hexdigest()[:10] if src else ""

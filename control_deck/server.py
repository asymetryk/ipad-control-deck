"""HTTP service. Serves the web app and accepts only paired, same-origin button taps."""
import json
import re
import threading
from http.cookies import SimpleCookie, CookieError
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

from . import __version__
from .config import GRID, image_source, layout, pages
from .inbox import Inbox
from .kept import Sync
from .notes import Notes

WEB = Path(__file__).resolve().parent.parent / "web"
FILES = {"/": ("index.html", "text/html; charset=utf-8"),
         "/app.js": ("app.js", "text/javascript; charset=utf-8"),
         "/icons.js": ("icons.js", "text/javascript; charset=utf-8"),
         "/style.css": ("style.css", "text/css; charset=utf-8"),
         "/sw.js": ("sw.js", "text/javascript; charset=utf-8"),
         "/manifest.webmanifest": ("manifest.webmanifest", "application/manifest+json"),
         "/icon-180.png": ("icon-180.png", "image/png"),
         "/icon-512.png": ("icon-512.png", "image/png")}
CSP = ("default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; connect-src 'self'; "
       "manifest-src 'self'; worker-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'")
ICON_RE = re.compile(r"^/icon/([a-z0-9][a-z0-9-]{0,39})\.png$")
COOKIE = "deck"
MAX_BODY = 2048
MAX_NOTE = 20000     # a note is longer than a tap


def allowed_origins(cfg):
    port = cfg.get("port", 8787)
    return set(cfg.get("origins", [])) | {"http://localhost:%d" % port, "http://127.0.0.1:%d" % port}


class Icons:
    """Button pictures: a PNG from the icons folder, or the app's own icon. Kept in memory."""

    def __init__(self, store, mac):
        self.store, self.mac, self.lock, self.cache = store, mac, threading.Lock(), {}

    def get(self, button):
        src = image_source(button)
        if not src:
            return None
        with self.lock:
            if src in self.cache:
                return self.cache[src]
        data = self._load(src, button)        # outside the lock: one slow app icon must not hold up the rest
        with self.lock:
            if len(self.cache) > 200:
                self.cache.clear()
            self.cache[src] = data
        return data

    def _load(self, src, button):
        if src.startswith("file:"):
            try:
                data = (self.store.path.parent / "icons" / button["image"]).read_bytes()
            except OSError:
                return None
            return data if data[:8] == b"\x89PNG\r\n\x1a\n" and len(data) <= 2_000_000 else None
        app = src[4:]
        return self.mac.icon({"path": app} if app[0] in "/~" else {"bundleId": app})


def make_server(store, auth, runner, port=None, inbox=None, notes=None):
    icons = Icons(store, runner.mac)
    inbox = inbox or Inbox(store.path.parent)
    notes = notes or Notes(store.path.parent)
    sync = Sync(notes, store)
    sync.kick()

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"
        server_version = "ControlDeck"
        sys_version = ""
        timeout = 30

        def log_message(self, fmt, *args):
            pass

        def reply(self, status, body, ctype="application/json", extra=()):
            if not isinstance(body, bytes):
                body = json.dumps(body).encode()
            self.send_response(status)
            for k, v in (("Content-Type", ctype), ("Content-Length", str(len(body))), ("Cache-Control", "no-cache"),
                         ("Content-Security-Policy", CSP), ("X-Content-Type-Options", "nosniff"),
                         ("Referrer-Policy", "no-referrer")) + tuple(extra):
                self.send_header(k, v)
            if status >= 400:
                self.send_header("Connection", "close")
                self.close_connection = True
            self.end_headers()
            self.wfile.write(body)

        def refuse(self, status, code):
            self.reply(status, {"ok": False, "code": code})

        def host_ok(self):
            host = self.headers.get("Host", "")
            return host in {urlsplit(o).netloc for o in self.origins()}

        def origins(self):
            ok = allowed_origins(store.get())
            live = self.server.server_address[1]
            return ok | {"http://127.0.0.1:%d" % live, "http://localhost:%d" % live}

        def device(self):
            try:
                c = SimpleCookie(self.headers.get("Cookie", ""))
            except CookieError:
                return None
            return auth.check(c[COOKIE].value) if COOKIE in c else None

        def do_GET(self):
            if not self.host_ok():
                return self.refuse(403, "bad_host")
            path = urlsplit(self.path).path
            if path in FILES:
                name, ctype = FILES[path]
                return self.reply(200, (WEB / name).read_bytes(), ctype)
            if path == "/api/state":
                if not self.device():
                    return self.refuse(401, "not_paired")
                cfg = store.get()
                return self.reply(200, {"ok": True, "version": __version__, "buttons": layout(cfg), "grid": cfg.get("grid", GRID),
                                        "pages": [dict({"name": p["name"], "at": p["at"], "buttons": layout(cfg, p["buttons"])},
                                                       **({"feed": p["feed"]} if p.get("feed") else {}))
                                                  for p in pages(cfg)],
                                        "inbox": inbox.public(), "notes": notes.all(),
                                        "keepAwake": cfg.get("keepAwake", True),
                                        "demo": runner.mac.simulated, "configError": bool(store.error)})
            found = ICON_RE.match(path)
            if found:
                if not self.device():
                    return self.refuse(401, "not_paired")
                button = store.button(found.group(1))
                data = icons.get(button) if button else None
                if data:
                    return self.reply(200, data, "image/png")
            self.refuse(404, "not_found")

        def do_POST(self):
            if not self.host_ok():
                return self.refuse(403, "bad_host")
            origin = self.headers.get("Origin", "")
            if origin not in self.origins() or self.headers.get("X-Control-Deck") != "1":
                return self.refuse(403, "bad_origin")
            path = urlsplit(self.path).path
            if path not in ("/api/pair", "/api/tap", "/api/order", "/api/inbox", "/api/inbox/clear", "/api/inbox/pin",
                            "/api/note", "/api/note/delete"):
                return self.refuse(404, "not_found")
            device = self.device()
            if path != "/api/pair" and not device:
                return self.refuse(401, "not_paired")
            try:
                size = int(self.headers.get("Content-Length", ""))
                if not 0 < size <= (MAX_NOTE if path == "/api/note" else MAX_BODY):
                    return self.refuse(413, "bad_size")
                body = json.loads(self.rfile.read(size))
                if not isinstance(body, dict):
                    raise ValueError
            except ValueError:
                return self.refuse(400, "bad_request")
            if path == "/api/pair":
                token = auth.pair(body.get("code", ""), "iPad")
                if not token:
                    return self.refuse(403, "bad_code")
                cookie = "%s=%s; Path=/; HttpOnly; SameSite=Strict; Max-Age=31536000" % (COOKIE, token)
                if origin.startswith("https://"):
                    cookie += "; Secure"
                return self.reply(200, {"ok": True}, extra=(("Set-Cookie", cookie),))
            if path == "/api/order":
                if set(body) != {"ids"} or not store.reorder(body["ids"]):
                    return self.refuse(400, "bad_request")
                return self.reply(200, {"ok": True})
            if path == "/api/note":
                if not {"text"} <= set(body) <= {"text", "color", "id"} or not isinstance(body["text"], str):
                    return self.refuse(400, "bad_request")
                nid = notes.save(body["text"], body.get("color"), body.get("id"))
                sync.kick()
                return self.reply(200, {"ok": bool(nid) or not body["text"].strip(), "id": nid})
            if set(body) != {"id"}:
                return self.refuse(400, "bad_request")
            if path == "/api/note/delete":
                notes.delete(body["id"])
                sync.kick()
                return self.reply(200, {"ok": True})
            if path == "/api/inbox/pin":
                return self.reply(200, runner.pin_item(inbox, body["id"]))
            if path == "/api/inbox/clear":
                return self.reply(200, runner.clear_item(inbox, body["id"]))
            if path == "/api/inbox":
                return self.reply(200, runner.open_item(inbox, body["id"]))
            result = runner.tap(body["id"])
            self.reply(404 if result["code"] == "unknown_action" else 200, result)

    class Server(ThreadingHTTPServer):
        daemon_threads = True
        allow_reuse_address = True

    cfg = store.get()
    return Server((cfg.get("listen", "127.0.0.1"), cfg.get("port", 8787) if port is None else port), Handler)

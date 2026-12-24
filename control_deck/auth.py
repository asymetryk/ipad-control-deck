"""Pairing codes and device tokens. Only hashes are written to disk."""
import hashlib
import hmac
import json
import os
import secrets
import threading
import time
from pathlib import Path

CODE_LIFE = 300
MAX_TRIES = 5
ALPHABET = "23456789ABCDEFGHJKMNPQRSTUVWXYZ"


def _hash(text):
    return hashlib.sha256(text.encode()).hexdigest()


def write_private(path, data):
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    tmp = path.with_name(path.name + "." + secrets.token_hex(4))
    fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump(data, f, indent=2)
    os.replace(str(tmp), str(path))


def _read(path, default):
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return default


class Auth:
    def __init__(self, home, clock=time.time):
        self.pair_file = Path(home) / "pairing.json"
        self.dev_file = Path(home) / "devices.json"
        self.clock = clock
        self.lock = threading.Lock()

    def new_code(self):
        code = "".join(secrets.choice(ALPHABET) for _ in range(8))
        with self.lock:
            write_private(self.pair_file, {"hash": _hash(code), "expires": self.clock() + CODE_LIFE, "tries": 0})
        return code

    def pair(self, code, name="iPad"):
        """Returns a device token, or None. A code works once, for five minutes."""
        code = "".join(c for c in str(code).upper() if c.isalnum())
        with self.lock:
            p = _read(self.pair_file, None)
            if not p or p["expires"] < self.clock() or p["tries"] >= MAX_TRIES:
                return None
            if not hmac.compare_digest(p["hash"], _hash(code)):
                p["tries"] += 1
                write_private(self.pair_file, p)
                return None
            self.pair_file.unlink()
            token = secrets.token_urlsafe(32)
            devices = _read(self.dev_file, [])
            devices.append({"id": secrets.token_hex(3), "name": str(name)[:40], "hash": _hash(token),
                            "paired": int(self.clock())})
            write_private(self.dev_file, devices)
            return token

    def check(self, token):
        if not token:
            return None
        h = _hash(token)
        for d in _read(self.dev_file, []):
            if hmac.compare_digest(d["hash"], h):
                return d
        return None

    def devices(self):
        return _read(self.dev_file, [])

    def revoke(self, device_id):
        with self.lock:
            old = _read(self.dev_file, [])
            new = [d for d in old if device_id != "all" and d["id"] != device_id]
            write_private(self.dev_file, new)
            return len(old) - len(new)

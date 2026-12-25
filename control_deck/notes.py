"""Sticky notes for a notes page: short texts the person writes on the iPad, kept in a private file on the Mac."""
import fcntl
import os
import re
import secrets
import time
from pathlib import Path

from .auth import _read, write_private

COLORS = ("yellow", "green", "blue", "pink", "purple", "gray")
MOST = 19          # one board: a five by four grid, less the tile that adds a note
LONGEST = 4000
ID_RE = re.compile(r"^[a-f0-9]{10}$")


def _clean(text):
    text = re.sub(r"[\x00-\x08\x0b-\x1f\x7f]", "", str(text or "").replace("\r\n", "\n").replace("\r", "\n"))
    return text.strip()[:LONGEST]


class Notes:
    def __init__(self, home, clock=time.time):
        self.path, self.clock = Path(home) / "notes.json", clock

    def all(self):
        """Newest first. Only what the page needs."""
        data = _read(self.path, [])
        notes = [n for n in data if isinstance(n, dict) and ID_RE.match(str(n.get("id", "")))] if isinstance(data, list) else []
        return [{"id": n["id"], "text": str(n.get("text", "")), "color": n.get("color") if n.get("color") in COLORS else COLORS[0]}
                for n in sorted(notes, key=lambda n: -n.get("made", 0))]

    def _change(self, fn):
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        fd = os.open(str(self.path) + ".lock", os.O_WRONLY | os.O_CREAT, 0o600)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX)
            data = _read(self.path, [])
            before = [n for n in data if isinstance(n, dict)] if isinstance(data, list) else []
            after = fn([dict(n) for n in before])
            if after != before:
                write_private(self.path, after)
        finally:
            os.close(fd)

    def save(self, text, color=None, nid=None):
        """Writes a new note, or changes one. Returns its ID, or None: no room, no such note, or nothing to keep.
        A note saved with no text is thrown away."""
        text, now, out = _clean(text), self.clock(), []
        if nid is not None and not (isinstance(nid, str) and ID_RE.match(nid)):
            return None

        def change(notes):
            old = next((n for n in notes if n.get("id") == nid), None) if nid else None
            if nid and not old:
                return notes
            if not text:
                return [n for n in notes if n is not old]
            if old:
                old.update(text=text, color=color if color in COLORS else old.get("color", COLORS[0]), changed=now)
                out.append(nid)
            elif len(notes) < MOST:
                new = secrets.token_hex(5)
                notes.append({"id": new, "text": text, "color": color if color in COLORS else COLORS[0], "made": now, "changed": now})
                out.append(new)
            return notes
        self._change(change)
        return out[0] if out else None

    def delete(self, nid):
        self._change(lambda notes: [n for n in notes if n.get("id") != nid])

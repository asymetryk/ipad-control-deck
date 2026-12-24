"""The only module that touches macOS. Fixed commands, argument lists, no shell."""
import json
import plistlib
import os
import subprocess
import tempfile
from pathlib import Path

HELPER = Path(__file__).with_name("helper.js")
EDGE = "com.microsoft.edgemac"


class MacError(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


def explain(stderr):
    if "-1743" in stderr:
        return MacError("permission", "Mac needs permission: Privacy & Security > Automation")
    if "-25211" in stderr or "-1719" in stderr or "assistive" in stderr:
        return MacError("permission", "Mac needs permission: Privacy & Security > Accessibility")
    if "-600" in stderr:
        return MacError("not_running", "The app quit before it could be focused")
    return MacError("script", "The Mac could not control that app")


class Mac:
    simulated = False

    def _script(self, op, timeout=12, **args):
        cmd = ["/usr/bin/osascript", "-l", "JavaScript", str(HELPER), json.dumps(dict(args, op=op))]
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        except subprocess.TimeoutExpired:
            raise MacError("timeout", "No answer. Look for a permission prompt on the Mac")
        if r.returncode:
            raise explain(r.stderr)
        return json.loads(r.stdout)

    def _open(self, *args):
        r = subprocess.run(["/usr/bin/open", *args], capture_output=True, text=True, timeout=20)
        if r.returncode:
            raise MacError("invalid_target", "The Mac could not open that app")

    def bundle_id(self, target):
        if target.get("bundleId"):
            return target["bundleId"]
        info = Path(target["path"]).expanduser() / "Contents" / "Info.plist"
        try:
            with open(info, "rb") as f:
                return plistlib.load(f)["CFBundleIdentifier"]
        except (OSError, KeyError, plistlib.InvalidFileException):
            raise MacError("invalid_target", "App not found on the Mac. Check its path")

    def launch(self, target):
        """Launches, or activates and sends 'reopen' if it is already running."""
        if target.get("path"):
            self._open("-a", str(Path(target["path"]).expanduser()))
        else:
            self._open("-b", target["bundleId"])

    def open_edge(self, url, profile=""):
        if profile:
            self._open("-n", "-b", EDGE, "--args", "--profile-directory=" + profile, url)
        else:
            self._open("-b", EDGE, url)

    def open_folder(self, path):
        """Shows a folder in Finder. Anything that is not a folder is refused, so this never runs a file."""
        full = Path(path).expanduser()
        if not full.is_dir():
            raise MacError("invalid_target", "Folder not found on the Mac. Check its path")
        self._open(str(full))

    def open_link(self, link):
        """Hands a web or app link to macOS, which opens it in whatever app owns it."""
        self._open(link)

    def terminal_tab(self, tty): return self._script("terminalTab", tty=tty)["ok"]

    def open_in(self, bid, folder):
        """Has an app open a folder; an editor that already has it open brings that window forward."""
        if not Path(folder).is_dir():
            raise MacError("invalid_target", "That folder is no longer on the Mac")
        self._open("-b", bid, folder)

    def open_edge_profile(self, profile):
        self._open("-n", "-b", EDGE, "--args", "--profile-directory=" + profile)

    def icon(self, target, size=256):
        """The app's own icon as PNG bytes, or None."""
        fd, out = tempfile.mkstemp(suffix=".png")
        os.close(fd)
        try:
            args = {"path": str(Path(target["path"]).expanduser())} if target.get("path") else {"bundleId": target["bundleId"]}
            r = self._script("icon", out=out, **args)
            if not r.get("ok"):
                return None
            if r.get("size", 0) > size:
                subprocess.run(["/usr/bin/sips", "-Z", str(size), out], capture_output=True, timeout=20)
            return Path(out).read_bytes() or None
        except (MacError, OSError, subprocess.SubprocessError):
            return None
        finally:
            try:
                os.unlink(out)
            except OSError:
                pass

    def state(self, bid): return self._script("state", bundleId=bid)
    def focus(self, bid): return self._script("focus", bundleId=bid)["ok"]
    def unminimize(self, bid): return self._script("unminimize", bundleId=bid)["ok"]
    def move(self, bid, **box): return self._script("move", bundleId=bid, **box)["ok"]
    def front(self): return self._script("front")
    def keys(self, mods, key, presses=1): return self._script("keys", mods=mods, key=key, presses=presses)["ok"]
    def displays(self): return self._script("displays")
    def edge_tabs(self): return self._script("edgeTabs")
    def edge_profile(self, name): return self._script("edgeProfile", name=name)["ok"]
    def edge_select(self, window, tab): return self._script("edgeSelect", window=window, tab=tab)["ok"]

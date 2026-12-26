"""Simulated tests. They use a pretend Mac and never prove real macOS behavior."""
import copy, http.client, json, os, sys, tempfile, threading, time, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from control_deck.actions import Runner, pick_display, url_matches
from control_deck import airtable
from control_deck.airtable import Feeds
from control_deck.auth import Auth
from control_deck.config import SAMPLE, ConfigError, ConfigStore, pages, parse_keys, validate
from control_deck.fake import FakeMac
from control_deck.notes import LONGEST, MOST, Notes
from control_deck.inbox import Inbox, from_claude_code, item_id, where
from control_deck.mac import EDGE, explain
from control_deck.server import make_server

SAFARI, GPT = "/Applications/Safari.app", "/Applications/ChatGPT.app"


class Clock:
    def __init__(self): self.t = 1000.0
    def __call__(self): return self.t
    def sleep(self, s): self.t += s


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.home = Path(self.dir.name)
        self.cfg = json.loads(SAMPLE.read_text())
        self.write()
        self.store = ConfigStore(self.home / "config.json")
        self.mac, self.clock = FakeMac(), Clock()
        self.run_ = Runner(self.store, self.mac, self.clock, self.clock.sleep)

    def write(self):
        (self.home / "config.json").write_text(json.dumps(self.cfg))

    def set(self, bid, **kw):
        next(b for b in self.cfg["buttons"] if b["id"] == bid).update(kw)
        self.write()

    def tap(self, bid, wait=5):
        self.clock.t += wait
        return self.run_.tap(bid)

    def did(self, name): return [c for c in self.mac.calls if c[0] == name]


class Config(Base):
    def bad(self, change):
        c = copy.deepcopy(self.cfg); change(c)
        with self.assertRaises(ConfigError): validate(c)

    def test_sample(self):
        ready = [b["id"] for b in self.cfg["buttons"] if b["enabled"]]
        self.assertEqual(sorted(ready), ["chatgpt", "edge", "safari"])

    def test_rejects(self):
        b = lambda c: c["buttons"][0]
        self.bad(lambda c: c["buttons"].pop())
        self.bad(lambda c: b(c).update(id="edge"))
        self.bad(lambda c: b(c).update(target=None))
        self.bad(lambda c: b(c).update(target={"type": "shell", "command": "x"}))
        self.bad(lambda c: b(c).update(target={"type": "edge-tab", "url": "javascript:alert(1)"}))
        self.bad(lambda c: b(c).update(target={"type": "edge-tab", "url": "https://a.com", "profile": "x --y"}))
        self.bad(lambda c: b(c).update(target={"type": "app", "path": "--evil.app"}))
        self.bad(lambda c: c.update(origins=["https://a.com/path"]))
        self.bad(lambda c: c.update(origins=["*"]))

    def test_reload_and_keep_last_good(self):
        self.set("safari", label="Renamed")
        self.assertEqual(self.store.button("safari")["label"], "Renamed")
        (self.home / "config.json").write_text("{ broken")
        self.assertEqual(self.store.button("safari")["label"], "Renamed")
        self.assertTrue(self.store.error)


class Grid(Base):
    def test_other_sizes(self):
        c = copy.deepcopy(self.cfg)
        c["grid"] = {"columns": 7, "rows": 5}
        with self.assertRaises(ConfigError): validate(c)          # 24 buttons do not fill 35 places
        c["buttons"] += [{"id": "spare-%d" % i, "label": "Spare", "enabled": False, "target": None} for i in range(11)]
        validate(c)
        for bad in ({"columns": 9, "rows": 4}, {"columns": 6}, {"columns": "6", "rows": 4}, [6, 4]):
            c["grid"] = bad
            with self.assertRaises(ConfigError): validate(c)

    def test_colour_must_be_hex(self):
        for bad in ("red", "#12345", "#12345g", 7, "url(x)"):
            c = copy.deepcopy(self.cfg); c["buttons"][0]["color"] = bad
            with self.assertRaises(ConfigError): validate(c)


class Pages(Base):
    def setUp(self):
        super().setUp()
        self.cfg["pages"] = [{"name": "Right", "at": [1, 0], "buttons": [
            {"id": "far", "label": "Far", "enabled": True, "target": {"type": "keys", "keys": "cmd+m"}}]}]
        self.write()

    def test_button_on_another_page_works(self):
        self.assertEqual(self.tap("far")["code"], "sent")

    def test_rejects(self):
        def bad(**kw):
            c = copy.deepcopy(self.cfg); c["pages"][0].update(kw)
            with self.assertRaises(ConfigError, msg=str(kw)): validate(c)
        bad(at=[0, 0]); bad(at=[9, 0]); bad(at="right"); bad(name=""); bad(buttons=[{}] * 25)
        bad(buttons=[dict(self.cfg["buttons"][0])])                       # an ID from the first page
        c = copy.deepcopy(self.cfg); c["pages"].append(dict(c["pages"][0], buttons=[]))
        with self.assertRaises(ConfigError): validate(c)                  # two pages in one place

    def test_reorder_one_page_fills_its_empty_places(self):
        from control_deck.config import pages
        ids = [b["id"] for b in pages(self.store.get())[1]["buttons"]]
        self.assertEqual((len(ids), ids[0]), (24, "far"))
        self.assertFalse(self.store.reorder(ids[:-1]))
        self.assertTrue(self.store.reorder(ids[1:] + ids[:1]))
        saved = json.loads((self.home / "config.json").read_text())
        self.assertEqual(saved["pages"][0]["buttons"][-1]["id"], "far")
        self.assertEqual(len(saved["buttons"]), 24)
        self.assertEqual([b["id"] for b in pages(self.store.get())[1]["buttons"]], ids[1:] + ids[:1])
        self.assertEqual(self.tap("far")["code"], "sent")


class Keys(Base):
    def keys(self, **target):
        self.set("spotlight", enabled=True, target=dict({"type": "keys"}, **target))
        return self.tap("spotlight")

    def test_combination_and_lone_modifier(self):
        self.assertEqual(self.keys(keys="cmd+space")["code"], "sent")
        self.assertEqual(self.mac.calls[-1], ("keys", [55], 49, 1))
        self.assertEqual(self.keys(keys="fn", presses=2)["code"], "sent")
        self.assertEqual(self.mac.calls[-1], ("keys", [63], None, 2))
        self.assertEqual(parse_keys("Ctrl+Option+Left"), ([[59, 0x40000], [58, 0x80000]], 123))

    def test_bad_keys_are_refused(self):
        for bad in ({"keys": "cmd+space+a"}, {"keys": "cmd+shift"}, {"keys": "hyper+a"}, {"keys": ""}, {"keys": 49},
                    {"keys": "cmd+cmd+a"}, {"keys": "fn", "presses": 9}, {}):
            c = copy.deepcopy(self.cfg)
            c["buttons"][0]["target"] = dict({"type": "keys"}, **bad)
            with self.assertRaises(ConfigError, msg=str(bad)): validate(c)

    def test_needs_permission(self):
        self.mac.denied = True
        r = self.keys(keys="cmd+space")
        self.assertEqual((r["ok"], r["code"]), (False, "permission"))


class Apps(Base):
    def test_launch_then_already(self):
        self.assertEqual(self.tap("safari")["code"], "launched")
        self.assertEqual(self.tap("safari")["code"], "already")
        self.assertEqual(len(self.mac.apps[SAFARI]["windows"]), 1)
        self.assertEqual(len(self.did("launch")), 1)

    def test_behind_and_hidden(self):
        self.mac.add(GPT, visible=False)
        self.assertEqual(self.tap("chatgpt")["code"], "focused")
        self.assertTrue(self.mac.apps[GPT]["visible"] and self.mac.apps[GPT]["frontmost"])

    def test_minimized(self):
        for front in (True, False):
            self.mac.add(GPT, frontmost=front, windows=[self.mac.window(minimized=True)])
            self.assertEqual(self.tap("chatgpt")["code"], "restored")
            self.assertEqual(len(self.mac.apps[GPT]["windows"]), 1)

    def test_other_space_makes_no_new_window(self):
        self.mac.add(GPT, windows=[], elsewhere=[self.mac.window()])
        self.assertEqual(self.tap("chatgpt")["code"], "focused")
        self.assertEqual(len(self.mac.apps[GPT]["windows"]), 1)
        self.assertFalse(self.did("launch"))

    def test_running_without_windows(self):
        self.mac.add(GPT, windows=[])
        self.assertEqual(self.tap("chatgpt")["code"], "reopened")

    def test_repeat_taps(self):
        self.tap("safari")
        self.assertEqual(self.run_.tap("safari")["code"], "repeat")
        self.assertEqual(len(self.did("launch")), 1)

    def test_parallel_taps(self):
        real, slow = Runner(self.store, self.mac), self.mac.launch
        self.mac.launch = lambda t: (time.sleep(.2), slow(t))
        out = []
        ts = [threading.Thread(target=lambda: out.append(real.tap("safari")["code"])) for _ in range(12)]
        [t.start() for t in ts]; [t.join() for t in ts]
        self.assertEqual(sorted(out), ["launched"] + ["repeat"] * 11)

    def test_refusals(self):
        for bad in ("nope", "", None, 7, ["safari"], "../x"):
            self.assertEqual(self.tap(bad)["code"], "unknown_action")
        self.assertEqual(self.tap("claude")["code"], "not_set_up")
        self.mac.missing.add(SAFARI)
        self.assertEqual(self.tap("safari")["code"], "invalid_target")
        self.assertFalse(self.mac.calls)

    def test_permission_denied_still_opens(self):
        self.mac.denied = True
        r = self.tap("safari")
        self.assertEqual((r["ok"], r["code"]), (True, "limited"))
        self.assertIn("Accessibility", r["warning"])

    def test_error_text(self):
        self.assertEqual(explain("error (-1743)").code, "permission")
        self.assertEqual(explain("not allowed assistive access (-25211)").code, "permission")


class Tabs(Base):
    URL = "https://mail.example.com/inbox"

    def setUp(self):
        super().setUp()
        self.set("gmail", enabled=True, target={"type": "edge-tab", "url": self.URL})

    def test_match(self):
        self.assertTrue(url_matches(self.URL + "/42?x=1", self.URL))
        self.assertTrue(url_matches("https://a.com/x", "https://a.com"))
        for u in ("https://mail.example.com.evil/inbox", "http://mail.example.com/inbox",
                  "https://mail.example.com/inbox2", "about:blank", "https://[bad"):
            self.assertFalse(url_matches(u, self.URL), u)

    def test_reuse_across_windows(self):
        self.mac.add(EDGE)
        self.mac.tabs = [dict(window="w1", tab="1", url="https://a.com/"), dict(window="w2", tab="2", url=self.URL + "/9")]
        self.assertEqual(self.tap("gmail")["code"], "tab_focused")
        self.assertEqual(self.did("select"), [("select", "w2", "2")])
        self.assertFalse(self.did("open"))

    def test_missing_opens_once(self):
        self.mac.add(EDGE)
        self.assertEqual(self.tap("gmail")["code"], "tab_opened")
        self.assertEqual(self.tap("gmail")["code"], "tab_focused")
        self.assertEqual(len(self.mac.tabs), 1)

    def test_login_redirect_opens_once(self):
        self.mac.add(EDGE)
        self.mac.redirect[self.URL] = "https://login.example.net/"
        self.tap("gmail"); self.tap("gmail")
        self.assertEqual(len(self.mac.tabs), 1)

    def test_closed_edge_restores_first(self):
        self.mac.restore = [dict(window="w1", tab="5", url=self.URL)]
        self.assertEqual(self.tap("gmail")["code"], "tab_focused")
        self.assertFalse(self.did("open"))

    def test_profile_is_passed(self):
        self.mac.add(EDGE)
        self.set("gmail", target={"type": "edge-tab", "url": self.URL, "profile": "Profile 2"})
        self.tap("gmail")
        self.assertEqual(self.did("open"), [("open", self.URL, "Profile 2")])


class Profiles(Base):
    def go(self, **target):
        self.set("edge", target=dict({"type": "edge-profile"}, **target))
        return self.tap("edge")

    def test_focus_open_or_refuse(self):
        self.mac.profiles = {"Work"}
        self.assertEqual(self.go(name="Work")["code"], "focused")
        r = self.go(name="Personal")
        self.assertEqual((r["ok"], r["code"]), (False, "no_window"))
        self.assertEqual(self.go(name="Personal", profile="Profile 1")["code"], "launched")
        self.assertEqual(self.mac.calls[-1], ("open_profile", "Profile 1"))

    def test_bad_names(self):
        for bad in ({}, {"name": ""}, {"name": "a/b"}, {"name": "Work", "profile": "../x"}, {"name": 3}):
            c = copy.deepcopy(self.cfg)
            c["buttons"][0]["target"] = dict({"type": "edge-profile"}, **bad)
            with self.assertRaises(ConfigError, msg=str(bad)): validate(c)


class Folders(Base):
    def test_open_missing_and_bad(self):
        self.set("files", enabled=True, target={"type": "folder", "path": "~/Downloads"})
        self.assertEqual(self.tap("files")["code"], "opened")
        self.assertEqual(self.mac.calls[-1], ("folder", "~/Downloads"))
        self.mac.missing.add("~/Downloads")
        self.assertEqual(self.tap("files")["code"], "invalid_target")
        for bad in ({}, {"path": "Downloads"}, {"path": "~"}, {"path": 3}, {"path": "/x\ny"}):
            c = copy.deepcopy(self.cfg)
            c["buttons"][0]["target"] = dict({"type": "folder"}, **bad)
            with self.assertRaises(ConfigError, msg=str(bad)): validate(c)


class Displays(Base):
    def bring(self, **win):
        self.set("chatgpt", target={"type": "app", "path": GPT, "window": "bring"})
        self.mac.add(GPT, windows=[self.mac.window(**win)])
        return self.tap("chatgpt"), self.mac.apps[GPT]["windows"][0]

    def test_bring(self):
        _, w = self.bring()
        self.assertTrue(0 <= w["x"] and w["x"] + w["w"] <= 2560)

    def test_fullscreen_stays(self):
        r, _ = self.bring(fullscreen=True)
        self.assertIn("Full-screen", r["warning"]); self.assertFalse(self.did("move"))

    def test_follow_never_moves(self):
        self.mac.add(GPT); self.tap("chatgpt")
        self.assertFalse(self.did("move"))

    def test_disconnected(self):
        d, warn = pick_display(self.mac.screens[:1], {"prefer": "name", "name": "Center"})
        self.assertEqual(d["name"], "Left"); self.assertTrue(warn)


class Waiting(Base):
    def setUp(self):
        super().setUp()
        self.now = [1000.0]
        self.inbox = Inbox(self.home, clock=lambda: self.now[0])

    def test_put_replace_clear_and_order(self):
        self.inbox.put("b", "done", "Second")
        self.now[0] += 60
        self.inbox.put("a", "waiting", "First\nline", "x" * 300, "com.example.app")
        self.inbox.put("b", "done", "Second again")
        items = self.inbox.public()
        self.assertEqual([i["id"] for i in items], ["a", "b"])            # needs an answer comes first
        self.assertEqual(items[0]["title"], "First line")
        self.assertEqual(len(items[0]["detail"]), 120)
        self.assertEqual(items[1]["minutes"], 1)                          # same state keeps its first time
        self.assertNotIn("app", items[0])
        self.inbox.clear("a")
        self.assertEqual([i["id"] for i in self.inbox.public()], ["b"])
        self.now[0] += 8 * 24 * 3600
        self.assertEqual(self.inbox.public(), [])

    def test_odd_ids_and_states(self):
        self.assertRegex(item_id("My Thread / 7"), r"^[a-f0-9]{20}$")
        self.assertEqual(item_id("abc-123"), "abc-123")
        with self.assertRaises(ValueError):
            self.inbox.put("a", "urgent", "x")
        (self.home / "inbox.json").write_text("not json")
        self.assertEqual(self.inbox.public(), [])

    def test_claude_code_events(self):
        base = {"session_id": "s1", "cwd": "/work/my-project"}
        go = lambda **kw: from_claude_code(dict(base, **kw), {})
        self.assertEqual(go(hook_event_name="Stop", last_assistant_message="All done.\nDetails")[:4],
                         ("done", "claude-s1", "my-project", "All done."))
        self.assertEqual(go(hook_event_name="Stop", last_assistant_message="Did it.\n\nWant me to push?")[0::3],
                         ("waiting", "Want me to push?"))
        self.assertIsNone(go(hook_event_name="Stop", background_tasks=[{"id": "t"}])[0])
        self.assertEqual(go(hook_event_name="Notification", notification_type="permission_prompt", message="Needs OK")[0::3],
                         ("waiting", "Needs OK"))
        self.assertIsNone(go(hook_event_name="Notification", notification_type="idle_prompt")[0])
        self.assertEqual(go(hook_event_name="UserPromptSubmit", session_title="Named")[:3], ("clear", "claude-s1", "Named"))
        self.assertIsNone(from_claude_code({"hook_event_name": "Stop"}, {})[0])

    def test_opening_an_item_focuses_its_app_and_clears_it(self):
        self.mac.add("com.example.app")
        self.inbox.put("a", "waiting", "Thread", app="com.example.app")
        self.inbox.put("b", "done", "No app")
        r = self.run_.open_item(self.inbox, "a")
        self.assertEqual((r["ok"], r["code"]), (True, "focused"))
        self.assertTrue(self.mac.apps["com.example.app"]["frontmost"])
        self.assertEqual(self.run_.open_item(self.inbox, "b")["code"], "cleared")
        self.assertEqual([(i["id"], i["seen"]) for i in self.inbox.public()], [("a", True), ("b", True)])     # kept, as bookmarks
        self.inbox.put("c", "done", "New")
        self.inbox.put("a", "waiting", "Thread", app="com.example.app")     # the same news again: still looked at
        self.assertEqual([i["id"] for i in self.inbox.public()], ["c", "a", "b"])
        self.inbox.put("a", "done", "Thread", app="com.example.app")        # something new happened there
        self.assertEqual([(i["id"], i["seen"]) for i in self.inbox.public()], [("c", False), ("a", False), ("b", True)])
        self.assertEqual(self.run_.clear_item(self.inbox, "b")["code"], "cleared")
        self.assertEqual(self.run_.clear_item(self.inbox, "b")["code"], "gone")
        self.inbox.clear("a")
        self.assertEqual(self.run_.open_item(self.inbox, "a")["code"], "gone")

    def test_a_pinned_item_stays_until_the_person_removes_it(self):
        self.inbox.put("a", "waiting", "A")
        self.inbox.put("b", "done", "B")
        self.assertEqual(self.run_.pin_item(self.inbox, "a")["code"], "pinned")
        self.inbox.clear("a")                                   # a reply in the thread: looked at, but kept
        self.inbox.clear("b")
        self.assertEqual([(i["id"], i["seen"], i["pinned"]) for i in self.inbox.public()], [("a", True, True)])
        self.now[0] += 30 * 24 * 3600                           # and it does not expire
        self.inbox.put("c", "done", "C")
        self.run_.open_item(self.inbox, "c")
        self.inbox.put("a", "done", "A again")                  # news from it: new again, still pinned
        self.assertEqual([(i["id"], i["seen"], i["pinned"]) for i in self.inbox.public()], [("c", True, False), ("a", False, True)])
        self.run_.open_item(self.inbox, "a")
        self.assertEqual([i["id"] for i in self.inbox.public()], ["c", "a"])     # pinned ones come last
        self.assertEqual(self.run_.pin_item(self.inbox, "a")["code"], "unpinned")
        self.assertEqual(self.run_.pin_item(self.inbox, "zz")["code"], "gone")
        self.run_.pin_item(self.inbox, "c")
        self.assertEqual(self.run_.clear_item(self.inbox, "c")["code"], "cleared")
        self.assertEqual([i["id"] for i in self.inbox.public()], ["a"])

    def test_an_item_with_a_link_opens_that_thread(self):
        self.inbox.put("a", "done", "A", app="com.example.app", link="example://thread/42?x=1")
        self.inbox.put("b", "done", "B", link="file:///etc/hosts")
        self.inbox.put("c", "done", "C", link="example://has space")
        self.assertEqual([self.inbox.get(i)["link"] for i in "abc"], ["example://thread/42?x=1", "", ""])
        self.assertNotIn("link", self.inbox.public()[0])
        self.assertEqual(self.run_.open_item(self.inbox, "a")["code"], "opened")
        self.assertIn(("link", "example://thread/42?x=1"), self.mac.calls)

    def test_a_command_line_session_goes_back_to_its_tab_or_folder(self):
        event = {"session_id": "s1", "cwd": "/work/app"}
        self.assertEqual(where(event, {"TERM_PROGRAM": "Apple_Terminal"}, "/dev/ttys004"), {"tty": "/dev/ttys004"})
        self.assertEqual(where(event, {"TERM_PROGRAM": "Apple_Terminal"}, "/dev/../x"), {})
        self.assertEqual(where(event, {"TERM_PROGRAM": "vscode"}, "/dev/ttys004"), {"folder": "/work/app"})
        self.assertEqual(where(event, {}, "/dev/ttys004"), {})
        self.mac.ttys = ("/dev/ttys004",)
        self.inbox.put("a", "done", "A", app="com.example.term", tty="/dev/ttys004")
        self.inbox.put("b", "done", "B", app="com.example.app", tty="/dev/ttys009")
        self.inbox.put("c", "done", "C", app="com.example.editor", folder="/work/app")
        self.assertEqual(self.run_.open_item(self.inbox, "a")["code"], "opened")
        self.assertEqual(self.run_.open_item(self.inbox, "b")["code"], "focused")     # its tab is gone: the app at least
        self.assertEqual(self.run_.open_item(self.inbox, "c")["code"], "opened")
        self.assertIn(("open_in", "com.example.editor", "/work/app"), self.mac.calls)
        self.assertEqual(set(self.inbox.put("d", "done", "D") and self.inbox.public()[0]), {"id", "state", "title", "detail", "seen", "pinned", "minutes"})

    def test_a_desktop_session_gets_its_own_link_and_title(self):
        sid = "local_12ab-34cd"
        folder = self.home / "sessions" / "acct" / "org"
        folder.mkdir(parents=True)
        (folder / (sid + ".json")).write_text(json.dumps({"title": "Fix the importer"}))
        event = {"session_id": "s1", "cwd": "/work/app", "hook_event_name": "Stop", "last_assistant_message": "Done."}
        got = from_claude_code(event, {"CLAUDE_CODE_HOST_SESSION_ID": sid}, self.home / "sessions")
        self.assertEqual(got, ("done", "claude-s1", "Fix the importer", "Done.",
                               "claude://code/continue?session=" + sid + "&source=desktop_action"))
        self.assertEqual(from_claude_code(event, {"CLAUDE_CODE_HOST_SESSION_ID": "../x"}, self.home)[2:], ("app", "Done.", ""))
        self.assertEqual(from_claude_code(event, {}, self.home)[4], "")

    def test_feed_page(self):
        self.cfg["pages"] = [{"name": "Inbox", "at": [-1, 0], "feed": "inbox"}]
        self.assertEqual(pages(validate(self.cfg))[1], {"name": "Inbox", "at": [-1, 0], "buttons": [], "feed": "inbox"})
        self.cfg["pages"][0]["buttons"] = [{"id": "x", "label": "X", "enabled": False, "target": None}]
        with self.assertRaises(ConfigError):
            validate(self.cfg)


class Windows(Base):
    def setUp(self):
        super().setUp()
        for b in ("left", "right", "maximize", "center-monitor"):
            self.set(b, enabled=True)
        self.mac.add("app.one", frontmost=True)          # its window starts on the Left display

    def box(self):
        w = self.mac.apps["app.one"]["windows"][0]
        return w["x"], w["y"], w["w"], w["h"]

    def test_halves_and_maximize_stay_on_the_window_display(self):
        self.assertEqual(self.tap("left")["code"], "moved")
        self.assertEqual(self.box(), (-1920, 0, 960, 1055))
        self.tap("right")
        self.assertEqual(self.box(), (-960, 0, 960, 1055))
        self.tap("maximize")
        self.assertEqual(self.box(), (-1920, 0, 1920, 1055))

    def screen(self, where):
        self.set("left", target={"type": "window", "action": "screen", "screen": where})
        time.sleep(0.01)
        return self.tap("left")

    def test_screen_fills_the_display_at_that_position(self):
        self.mac.screens += [dict(name="Top A", main=False, x=-2000, y=-1440, w=3440, h=1415),
                             dict(name="Top B", main=False, x=1440, y=-1440, w=3440, h=1415)]
        self.assertEqual(self.screen("right")["code"], "moved")
        self.assertEqual(self.box(), (2560, 0, 1920, 1055))
        self.screen("upper-left")
        self.assertEqual(self.box(), (-2000, -1440, 3440, 1415))
        self.screen("upper-right")
        self.assertEqual(self.box(), (1440, -1440, 3440, 1415))
        self.screen("main")
        self.assertEqual(self.box(), (0, 25, 2560, 1390))

    def test_screen_that_is_not_connected_says_so(self):
        r = self.screen("lower")
        self.assertFalse(r["ok"])
        self.assertEqual(r["code"], "no_display")

    def test_screen_needs_a_known_position(self):
        self.cfg["buttons"][0]["target"] = {"type": "window", "action": "screen", "screen": "attic"}
        with self.assertRaises(ConfigError):
            validate(self.cfg)

    def test_center_moves_to_preferred_display_and_keeps_size(self):
        self.tap("center-monitor")
        self.assertEqual(self.box(), (680, 320, 1200, 800))

    def test_nothing_to_move(self):
        self.mac.apps["app.one"]["windows"][0]["fullscreen"] = True
        self.assertEqual(self.tap("left")["code"], "fullscreen")
        self.mac.apps["app.one"]["windows"] = []
        r = self.tap("left")
        self.assertEqual((r["ok"], r["code"]), (False, "no_window"))
        self.assertEqual(self.did("move"), [])

    def test_bad_action_rejected(self):
        c = copy.deepcopy(self.cfg)
        c["buttons"][-1]["target"] = {"type": "window", "action": "explode"}
        with self.assertRaises(ConfigError): validate(c)


class Http(Base):
    def setUp(self):
        super().setUp()
        self.auth = Auth(self.home)
        self.srv = make_server(self.store, self.auth, Runner(self.store, self.mac), port=0)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.port = self.srv.server_address[1]
        self.origin = "http://127.0.0.1:%d" % self.port
        self.addCleanup(lambda: (self.srv.shutdown(), self.srv.server_close()))

    def req(self, method, path, body=None, **over):
        h = {"Origin": self.origin, "X-Control-Deck": "1", **{k.replace("_", "-"): v for k, v in over.items()}}
        h = {k: v for k, v in h.items() if v is not None}
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        c.request(method, path, None if body is None else body if isinstance(body, str) else json.dumps(body), h)
        r = c.getresponse(); data = r.read(); c.close()
        return r.status, data, r

    def cookie(self):
        s, _, r = self.req("POST", "/api/pair", {"code": self.auth.new_code()})
        self.assertEqual(s, 200)
        raw = r.getheader("Set-Cookie")
        self.assertIn("HttpOnly", raw); self.assertIn("SameSite=Strict", raw)
        return raw.split(";")[0]

    def test_needs_pairing(self):
        self.assertEqual(self.req("GET", "/api/state")[0], 401)
        self.assertEqual(self.req("POST", "/api/tap", {"id": "safari"})[0], 401)
        self.assertEqual(self.req("POST", "/api/tap", {"id": "safari"}, Cookie="deck=wrong")[0], 401)
        self.assertFalse(self.mac.calls)

    def test_paired_tap(self):
        s, d, _ = self.req("POST", "/api/tap", {"id": "safari"}, Cookie=self.cookie())
        self.assertEqual((s, json.loads(d)["code"]), (200, "launched"))

    def test_origin_host_and_shape(self):
        c = self.cookie()
        t = lambda body={"id": "safari"}, **h: self.req("POST", "/api/tap", body, Cookie=c, **h)[0]
        self.assertEqual(t(Origin="https://evil.example"), 403)
        self.assertEqual(t(Origin=None), 403)
        self.assertEqual(t(X_Control_Deck=None), 403)
        self.assertEqual(t(Host="evil.example"), 403)
        self.assertEqual(t({"id": "safari", "command": "x"}), 400)
        self.assertEqual(t("not json"), 400)
        self.assertEqual(t({"id": "x" * 5000}), 413)
        self.assertEqual(t({"id": "rm-rf"}), 404)
        self.assertFalse(self.mac.calls)

    def test_notes_are_kept_changed_and_deleted_only_when_paired(self):
        self.assertEqual(self.req("POST", "/api/note", {"text": "x"})[0], 401)
        c = self.cookie()
        note = lambda body: json.loads(self.req("POST", "/api/note", body, Cookie=c)[1])
        listed = lambda: json.loads(self.req("GET", "/api/state", Cookie=c)[1])["notes"]
        first = note({"text": "  Groceries\r\nmilk\x00  ", "color": "blue"})["id"]
        second = note({"text": "Call back", "color": "puce"})["id"]
        self.assertEqual(listed(), [{"id": second, "text": "Call back", "color": "yellow"},
                                    {"id": first, "text": "Groceries\nmilk", "color": "blue"}])
        self.assertEqual(note({"text": "Groceries\nmilk\neggs", "id": first})["id"], first)
        self.assertEqual(listed()[1], {"id": first, "text": "Groceries\nmilk\neggs", "color": "blue"})
        self.assertFalse(note({"text": "x", "id": "0000000000"})["ok"])           # no such note
        self.assertEqual(self.req("POST", "/api/note", {"text": "x", "id": "../x"}, Cookie=c)[0], 200)
        self.assertEqual(self.req("POST", "/api/note", {"text": 5}, Cookie=c)[0], 400)
        self.assertEqual(self.req("POST", "/api/note", {"text": "x", "more": 1}, Cookie=c)[0], 400)
        self.assertEqual(self.req("POST", "/api/note", {"text": "x" * 30000}, Cookie=c)[0], 413)
        self.assertTrue(note({"text": "   ", "id": second})["ok"])               # emptied: thrown away
        self.assertEqual(self.req("POST", "/api/note/delete", {"id": first}, Cookie=c)[0], 200)
        self.assertEqual(listed(), [])
        store = Notes(self.home)
        ids = [store.save("n%d" % i) for i in range(MOST + 2)]
        self.assertEqual((sum(1 for i in ids if i), len(store.all())), (MOST, MOST))
        self.assertEqual(len(store.all()[0]["text"]), 3)
        self.assertEqual(len(Notes(self.home).save("y" * 9000, nid=ids[0]) and store.all()[-1]["text"]), LONGEST)
        self.assertEqual(oct((self.home / "notes.json").stat().st_mode & 0o777), "0o600")

    def test_code_once_expiry_and_lockout(self):
        code = self.auth.new_code()
        self.assertTrue(self.auth.pair(code[:4] + "-" + code[4:].lower()))
        self.assertIsNone(self.auth.pair(code))
        old = Auth(self.home, clock=lambda: time.time() - 301).new_code()
        self.assertIsNone(self.auth.pair(old))
        code = self.auth.new_code()
        for _ in range(5): self.assertIsNone(self.auth.pair("WRONG"))
        self.assertIsNone(self.auth.pair(code))

    def test_revoke_and_storage(self):
        c = self.cookie()
        f = self.home / "devices.json"
        self.assertNotIn(c.split("=", 1)[1], f.read_text())
        self.assertEqual(os.stat(f).st_mode & 0o777, 0o600)
        self.auth.revoke("all")
        self.assertEqual(self.req("GET", "/api/state", Cookie=c)[0], 401)

    def test_state_hides_targets_and_files(self):
        _, d, _ = self.req("GET", "/api/state", Cookie=self.cookie())
        self.assertEqual(len(json.loads(d)["buttons"]), 24)
        self.assertEqual(json.loads(d)["grid"], {"columns": 6, "rows": 4})
        self.assertEqual([(p["name"], p["at"], len(p["buttons"])) for p in json.loads(d)["pages"]], [("Home", [0, 0], 24)])
        self.assertNotIn(b"/Applications", d)
        for p in ("/../config.sample.json", "/config.json", "/%2e%2e/deck"):
            self.assertEqual(self.req("GET", p)[0], 404)

    def test_inbox_is_listed_and_opened_only_when_paired(self):
        Inbox(self.home).put("t1", "waiting", "Thread one", "Needs an answer", "com.secret.app")
        self.assertEqual(self.req("POST", "/api/inbox", {"id": "t1"})[0], 401)
        c = self.cookie()
        _, d, _ = self.req("GET", "/api/state", Cookie=c)
        self.assertEqual([(i["id"], i["state"], i["title"]) for i in json.loads(d)["inbox"]], [("t1", "waiting", "Thread one")])
        self.assertNotIn(b"com.secret.app", d)
        self.assertEqual(self.req("POST", "/api/inbox", {"id": "t1", "x": 1}, Cookie=c)[0], 400)
        s, d, _ = self.req("POST", "/api/inbox", {"id": "t1"}, Cookie=c)
        self.assertEqual((s, json.loads(d)["ok"]), (200, True))
        self.assertEqual([i["seen"] for i in json.loads(self.req("GET", "/api/state", Cookie=c)[1])["inbox"]], [True])
        self.assertEqual(self.req("POST", "/api/inbox/clear", {"id": "t1"})[0], 401)
        self.assertEqual(json.loads(self.req("POST", "/api/inbox/clear", {"id": "t1"}, Cookie=c)[1])["code"], "cleared")
        self.assertEqual(json.loads(self.req("GET", "/api/state", Cookie=c)[1])["inbox"], [])

    def test_reorder_needs_pairing_and_every_id_once(self):
        ids = [b["id"] for b in self.cfg["buttons"]]
        swapped = [ids[1], ids[0]] + ids[2:]
        self.assertEqual(self.req("POST", "/api/order", {"ids": swapped})[0], 401)
        c = self.cookie()
        for bad in (ids[:-1], ids[:-1] + ["nope"], ids[:-1] + [ids[0]], "x", [1] * 24):
            self.assertEqual(self.req("POST", "/api/order", {"ids": bad}, Cookie=c)[0], 400)
        self.assertEqual(self.req("POST", "/api/order", {"ids": swapped, "x": 1}, Cookie=c)[0], 400)
        self.assertEqual(self.req("POST", "/api/order", {"ids": swapped}, Cookie=c)[0], 200)
        saved = json.loads((self.home / "config.json").read_text())
        self.assertEqual([b["id"] for b in saved["buttons"]], swapped)
        self.assertEqual(saved["buttons"][0]["target"], self.cfg["buttons"][1]["target"])
        _, d, _ = self.req("GET", "/api/state", Cookie=c)
        self.assertEqual([b["id"] for b in json.loads(d)["buttons"]], swapped)

    def test_icons(self):
        png = b"\x89PNG\r\n\x1a\n" + b"x" * 20
        self.mac.icon = lambda target, size=256: png
        self.assertEqual(self.req("GET", "/icon/safari.png")[0], 401)
        c = self.cookie()
        s, d, r = self.req("GET", "/icon/safari.png", Cookie=c)
        self.assertEqual((s, d, r.getheader("Content-Type")), (200, png, "image/png"))
        self.assertEqual(self.req("GET", "/icon/gmail.png", Cookie=c)[0], 404)       # a tab has no app icon
        self.assertEqual(self.req("GET", "/icon/nope.png", Cookie=c)[0], 404)
        (self.home / "icons").mkdir()
        (self.home / "icons" / "mine.png").write_bytes(png + b"mine")
        (self.home / "icons" / "fake.png").write_bytes(b"not a png")
        self.set("gmail", image="mine.png"); self.set("calendar", image="fake.png")
        time.sleep(0.01)
        self.assertEqual(self.req("GET", "/icon/gmail.png", Cookie=c)[1], png + b"mine")
        self.assertEqual(self.req("GET", "/icon/calendar.png", Cookie=c)[0], 404)
        _, d, _ = self.req("GET", "/api/state", Cookie=c)
        marks = {b["id"]: b["image"] for b in json.loads(d)["buttons"]}
        self.assertTrue(marks["safari"] and marks["gmail"]); self.assertEqual(marks["left"], "")
        self.assertNotIn(b"mine.png", d)
        bad = copy.deepcopy(self.cfg); bad["buttons"][0]["image"] = "../x.png"
        with self.assertRaises(ConfigError): validate(bad)


class AirtableReply:
    def __init__(self, data): self.data = json.dumps(data).encode()
    def read(self, most=-1): return self.data
    def __enter__(self): return self
    def __exit__(self, *a): return False


class Airtable(Base):
    """Cards from Airtable sources. Airtable is never called: its replies are made up here."""
    B, T = "appAAAAAAAAAAAAAA", "tblBBBBBBBBBBBBBB"
    KEY, STATUS, TITLE, NOTES, LINK = ("fld" + c * 14 for c in "KSTNL")

    def setUp(self):
        super().setUp()
        self.now = [1000.0]
        self.inbox = Inbox(self.home, clock=lambda: self.now[0])
        self.source = {"name": "tk", "base": self.B, "table": self.T, "key": self.KEY, "keyPrefix": "handoff:",
                       "status": self.STATUS, "title": self.TITLE, "detail": self.NOTES, "link": self.LINK,
                       "fallbackDetail": "Agent handoff", "tokenFile": str(self.home / "token"), "every": 300}
        self.cfg["airtable"] = [self.source]
        self.write()
        self.records, self.logs, self.asked = [], [], []
        self.feeds = Feeds(self.store, self.inbox, fetch=self.fake_fetch, token=lambda s: "pat.test", clock=lambda: self.now[0],
                           log=self.logs.append)

    def fake_fetch(self, source, token):
        self.asked.append(source["name"])
        if isinstance(self.records, Exception):
            raise self.records
        return self.records

    def task(self, rid, key, title="Finish the sign-in in the shared browser for the nightly sync", status="To Do",
             notes="1. Open the browser: https://viewer.example.test\n2. Sign in", link="https://viewer.example.test"):
        f = {self.KEY: key, self.TITLE: title, self.STATUS: status, self.NOTES: notes, self.LINK: link}
        return {"id": rid, "fields": {k: v for k, v in f.items() if v is not None}}

    def cards(self):
        return [(i["title"], i["detail"], i["state"], self.inbox.get(i["id"])["link"]) for i in self.inbox.public()]

    def test_config(self):
        self.assertEqual(airtable.check([self.source]), "")
        for change in ({"base": "appX"}, {"key": "TaskId"}, {"name": "TK"}, {"every": 10}, {"done": "Done"},
                       {"keyPrefix": "x'"}, {"state": "urgent"}, {"tokenFile": "token"}, {"surprise": 1}, {"enabled": "yes"}):
            self.assertTrue(airtable.check([dict(self.source, **change)]), change)
        self.assertTrue(airtable.check([self.source, self.source]))           # two sources with one name
        bad = copy.deepcopy(self.cfg); bad["airtable"][0]["table"] = "Tasks"
        with self.assertRaises(ConfigError): validate(bad)
        self.assertEqual(airtable.formula(self.source),
                         "AND(LEFT({%s}, 8) = 'handoff:', {%s} != 'Done')" % (self.KEY, self.STATUS))
        self.assertEqual(airtable.formula(dict(self.source, formula="{fldX} = 1")), "{fldX} = 1")

    def test_open_tasks_become_cards_and_done_ones_go(self):
        self.records = [self.task("recAAAAAAAAAAAAAA", "handoff:browser:9b5fde89"),
                        self.task("recBBBBBBBBBBBBBB", "handoff:browser:4e8e7bea", title="Second", notes="", link="javascript:alert(1)"),
                        self.task("recCCCCCCCCCCCCCC", "handoff:browser:00000000", status="Done"),
                        self.task("recDDDDDDDDDDDDDD", "weekly:review")]
        self.assertEqual(self.feeds.poll(), {"tk": 2})
        self.assertEqual(self.cards(), [
            ("Finish the sign-in in the shared browse\u2026", "1. Open the browser: https://viewer.example.test", "waiting",
             "https://viewer.example.test"),
            ("Second", "Agent handoff", "waiting", "https://airtable.com/%s/%s/recBBBBBBBBBBBBBB" % (self.B, self.T))])
        first = self.inbox.public()[0]["id"]
        self.assertEqual(first, item_id("tk-handoff:browser:9b5fde89"))
        self.run_.open_item(self.inbox, first)                               # a tap opens the link and keeps the card
        self.assertIn(("link", "https://viewer.example.test"), self.mac.calls)
        self.now[0] += 60
        self.assertEqual(self.feeds.poll(), {})                              # not due yet
        self.now[0] += 300
        self.records[0] = self.task("recAAAAAAAAAAAAAA", "handoff:browser:9b5fde89", status="Done")
        self.assertEqual(self.feeds.poll(), {"tk": 1})                       # marked Done: its card goes
        self.assertEqual([c[0] for c in self.cards()], ["Second"])
        self.now[0] += 300
        self.records = []
        self.feeds.poll()                                                    # no longer found: gone too
        self.assertEqual(self.cards(), [])
        self.assertEqual(self.logs, ["airtable tk: polling, 2 open"])

    def test_other_cards_are_left_alone_and_a_pinned_one_stays(self):
        self.inbox.put("claude-s1", "done", "A thread")
        self.records = [self.task("recAAAAAAAAAAAAAA", "handoff:p:1"), self.task("recBBBBBBBBBBBBBB", "handoff:p:2")]
        self.feeds.poll()
        pinned = item_id("tk-handoff:p:2")
        self.run_.pin_item(self.inbox, pinned)
        self.records, self.now[0] = [], self.now[0] + 300
        self.feeds.poll()
        self.assertEqual([(i["title"], i["pinned"]) for i in self.inbox.public()], [("A thread", False), ("Finish the sign-in in the shared browse\u2026", True)])

    def test_failures_keep_the_cards_and_log_once(self):
        self.records = [self.task("recAAAAAAAAAAAAAA", "handoff:p:1")]
        self.feeds.poll()
        for _ in range(3):
            self.now[0] += 300
            self.records = airtable.Problem("Airtable said HTTP 401")
            self.assertEqual(self.feeds.poll(), {"tk": "Airtable said HTTP 401"})
        self.now[0] += 300
        self.records = KeyError("a bug")
        self.assertEqual(self.feeds.poll(), {"tk": "failed: KeyError"})
        self.assertEqual(len(self.inbox.public()), 1)                         # nothing was cleared
        self.now[0] += 300
        self.records = [self.task("recAAAAAAAAAAAAAA", "handoff:p:1")]
        self.feeds.poll()
        self.assertEqual(self.logs, ["airtable tk: polling, 1 open", "airtable tk: Airtable said HTTP 401",
                                     "airtable tk: failed: KeyError", "airtable tk: working again, 1 open"])
        self.feeds.token = lambda s: (_ for _ in ()).throw(airtable.Problem("no token yet"))
        self.assertEqual(self.feeds.poll(force=True), {"tk": "no token yet"})
        self.source["enabled"] = False
        self.write()
        time.sleep(0.01)
        self.assertEqual(self.feeds.poll(force=True), {})

    def test_an_open_task_outlasts_the_week_and_a_stale_one_does_not(self):
        self.records = [self.task("recAAAAAAAAAAAAAA", "handoff:p:1")]
        for _ in range(3):                                                    # 15 days, still open
            self.feeds.poll(force=True)
            self.now[0] += 5 * 24 * 3600
        self.feeds.poll(force=True)
        self.assertEqual(len(self.inbox.public()), 1)
        self.assertGreater(self.inbox.public()[0]["minutes"], 14 * 24 * 60)  # its age counts from the first poll
        self.cfg["airtable"] = []                                             # the source is taken out of the config
        self.write()
        time.sleep(0.01)
        self.now[0] += 8 * 24 * 3600
        self.feeds.poll(force=True)
        self.assertEqual(self.inbox.public(), [])

    def test_one_source_never_crowds_out_or_takes_over_other_cards(self):
        for n in range(30):
            self.inbox.put("claude-%d" % n, "done", "Thread %d" % n)
        self.run_.pin_item(self.inbox, "claude-0")
        self.inbox.put("tk-handoff:p:mine", "done", "Posted by hand")      # the same ID a task would get
        self.records = [self.task("rec%014d" % n, "handoff:p:%d" % n) for n in range(100)]
        self.records.append(self.task("recZZZZZZZZZZZZZZ", "handoff:p:mine", title="From Airtable"))
        for _ in range(3):
            self.assertEqual(self.feeds.poll(force=True), {"tk": 101})
        items = self.inbox.public()
        self.assertEqual(sum(i["title"].startswith("Thread") for i in items), 30)     # every other card is still there
        self.assertEqual(sum(i["state"] == "waiting" for i in items), airtable.SHOWN)
        self.assertEqual(self.inbox.get(item_id("tk-handoff:p:mine"))["title"], "Posted by hand")
        self.assertEqual(self.logs, ["airtable tk: 101 open; the inbox shows the first 20"])
        self.records = []
        self.feeds.poll(force=True)
        self.assertEqual(len(self.inbox.public()), 31)                     # its own went; the hand-posted one stayed

    def test_fetch_gives_up_on_a_slow_poll_and_never_follows_a_redirect(self):
        ticks = iter([0, 10, 100])
        pages = lambda r, timeout: AirtableReply({"records": [], "offset": "more"})
        with self.assertRaisesRegex(airtable.Problem, "took over"):
            airtable.fetch(self.source, "pat.test", pages, clock=lambda: next(ticks))
        self.assertIsNone(airtable._NoRedirect().redirect_request(None, None, 302, "Found", {}, "https://elsewhere.example/"))

    def test_fetch_asks_for_open_records_page_by_page(self):
        pages, seen = [{"records": [{"id": "recAAAAAAAAAAAAAA", "fields": {}}], "offset": "itr1"},
                       {"records": [{"id": "recBBBBBBBBBBBBBB", "fields": {}}]}], []

        def opener(request, timeout):
            seen.append(request)
            return AirtableReply(pages[len(seen) - 1])
        got = airtable.fetch(self.source, "pat.test", opener)
        self.assertEqual([r["id"] for r in got], ["recAAAAAAAAAAAAAA", "recBBBBBBBBBBBBBB"])
        self.assertEqual(seen[0].get_header("Authorization"), "Bearer pat.test")
        url = seen[0].full_url
        self.assertTrue(url.startswith("https://api.airtable.com/v0/%s/%s?" % (self.B, self.T)))
        self.assertIn("returnFieldsByFieldId=true", url)
        self.assertIn("filterByFormula=AND%28LEFT%28%7B" + self.KEY, url)
        self.assertIn("fields%5B%5D=" + self.LINK, url)
        self.assertNotIn("offset", url)
        self.assertIn("offset=itr1", seen[1].full_url)
        self.assertNotIn("pat.test", url)

    def test_fetch_failures_say_what_and_never_the_token(self):
        import urllib.error

        def failing(error):
            def opener(request, timeout): raise error
            return opener
        cases = [(urllib.error.HTTPError("u", 401, "no", {}, None), "HTTP 401"),
                 (urllib.error.URLError("offline"), "could not reach Airtable"),
                 (TimeoutError(), "could not reach Airtable")]
        for error, words in cases:
            with self.assertRaises(airtable.Problem) as e:
                airtable.fetch(self.source, "pat.secret", failing(error))
            self.assertIn(words, str(e.exception)); self.assertNotIn("pat.secret", str(e.exception))
        with self.assertRaises(airtable.Problem):
            airtable.fetch(self.source, "pat.test", lambda r, timeout: AirtableReply("not a dict"))
        endless = lambda r, timeout: AirtableReply({"records": [], "offset": "more"})
        with self.assertRaisesRegex(airtable.Problem, "nothing was changed"):
            airtable.fetch(self.source, "pat.test", endless)

    def test_token_file_must_be_private(self):
        path = self.home / "token"
        with self.assertRaisesRegex(airtable.Problem, "no token yet"):
            airtable.read_token(self.source)
        path.write_text("patABCDEFGHIJ.0123456789abcdef\n")
        os.chmod(path, 0o644)
        with self.assertRaisesRegex(airtable.Problem, "chmod 600"):
            airtable.read_token(self.source)
        os.chmod(path, 0o600)
        self.assertEqual(airtable.read_token(self.source), "patABCDEFGHIJ.0123456789abcdef")
        path.write_text("Bearer x\r\nX-Evil: 1")
        with self.assertRaisesRegex(airtable.Problem, "does not hold a token"):
            airtable.read_token(self.source)


if __name__ == "__main__":
    unittest.main()

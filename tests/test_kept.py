"""Tests for copying notes to Kept. Nothing here talks to a real server."""
import sys, tempfile, unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from control_deck.kept import Kept, KeptError, Sync, _html          # noqa: E402
from control_deck.notes import Notes                               # noqa: E402


class FakeKept(Kept):
    """A Kept whose server is a dictionary."""
    def __init__(self):
        super().__init__("https://kept.example", "/nonexistent")
        self.notes, self.next, self.down, self.calls, self.refuse = {}, 1, False, [], False

    def call(self, method, path, body=None):
        self.calls.append((method, path))
        if self.down:
            raise KeptError("no answer from Kept (URLError)")
        if path == "/api/labels/find-or-create":
            return 200, {"id": 7, "name": body["name"]}
        if path.startswith("/api/notes/search"):
            return 200, [{"id": i, "title": n["noteTitle"]} for i, n in self.notes.items()]
        if method == "POST" and path == "/api/notes":
            if any(n.get("syncId") == body["syncId"] for n in self.notes.values()):
                return 409, None
            if self.refuse:
                return 400, None
            nid, self.next = self.next, self.next + 1
            self.notes[nid] = dict(body)
            return 201, {"id": nid}
        nid = int(path.rsplit("/", 1)[1])
        if nid not in self.notes:
            return 404, None
        if method == "GET":
            return 200, dict(self.notes[nid])
        self.notes[nid].update(body)
        return 200, None


class Store:
    def __init__(self, cfg): self.cfg = cfg
    def get(self): return self.cfg


class KeptSync(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.notes, self.kept, self.log = Notes(self.dir.name), FakeKept(), []
        self.sync = Sync(self.notes, Store({}), make=lambda cfg: self.kept, log=self.log.append)

    def test_a_note_is_copied_once_with_title_body_colour_and_label(self):
        nid = self.notes.save("Call the vet\nAsk about <Rex> & the shots", "green")
        self.assertEqual(self.sync.once(), 0)
        made = self.kept.notes[1]
        self.assertEqual(made["noteTitle"], "Call the vet")
        self.assertEqual(made["noteBody"], "Ask about &lt;Rex&gt; &amp; the shots")
        self.assertEqual(made["syncId"], "control-deck-" + nid)
        self.assertEqual(made["labels"][0]["name"], "Control Deck")
        self.assertTrue(made["bgColor"].startswith("#"))
        before = len(self.kept.calls)
        self.sync.once()
        self.assertEqual(len(self.kept.calls), before)            # nothing changed, so nothing is sent
        self.assertEqual(len(self.notes.all()), 1)
        self.assertNotIn("kept", self.notes.all()[0])             # the page is not told about the copy

    def test_an_edit_changes_the_same_kept_note(self):
        nid = self.notes.save("One")
        self.sync.once()
        self.notes.save("Two\nmore", "blue", nid)
        self.sync.once()
        self.assertEqual(list(self.kept.notes), [1])
        self.assertEqual(self.kept.notes[1]["noteTitle"], "Two")

    def test_a_deleted_note_goes_to_kepts_trash_and_the_marker_is_dropped(self):
        nid = self.notes.save("Gone soon")
        self.sync.once()
        self.notes.delete(nid)
        self.assertEqual(self.notes.all(), [])
        self.sync.once()
        self.assertTrue(self.kept.notes[1]["trashed"])
        self.assertEqual(self.notes.unsent(), [])

    def test_a_note_that_was_never_copied_is_just_deleted(self):
        nid = self.notes.save("Local only")
        self.notes.delete(nid)
        self.assertEqual(self.notes.unsent(), [])

    def test_a_note_deleted_in_kept_is_made_again(self):
        nid = self.notes.save("Keep me")
        self.sync.once()
        del self.kept.notes[1]
        self.notes.save("Keep me, changed", None, nid)
        self.sync.once()
        self.assertEqual(self.kept.notes[2]["noteTitle"], "Keep me, changed")

    def test_a_copy_whose_id_was_never_written_down_is_found_not_doubled(self):
        nid = self.notes.save("Crash test")
        self.kept.push(self.notes.unsent()[0])               # as if the helper stopped before noting the ID
        self.sync.once()
        self.assertEqual(list(self.kept.notes), [1])
        self.assertEqual(self.notes.unsent(), [])

    def test_another_note_with_the_same_number_is_never_touched(self):
        nid = self.notes.save("Mine")
        self.sync.once()
        self.kept.notes[1] = {"noteTitle": "Someone else's", "syncId": "note-abc"}      # Kept was rebuilt
        self.notes.save("Mine, edited", None, nid)
        self.sync.once()
        self.assertEqual(self.kept.notes[1]["noteTitle"], "Someone else's")
        self.assertEqual(self.kept.notes[2]["noteTitle"], "Mine, edited")
        self.notes.delete(nid)
        self.kept.notes[2] = {"noteTitle": "Also not mine", "syncId": "note-def"}
        self.sync.once()
        self.assertNotIn("trashed", self.kept.notes[2])
        self.assertEqual(self.notes.unsent(), [])

    def test_one_refused_note_does_not_hold_up_the_others_or_repeat(self):
        self.kept.refuse = True
        self.notes.save("Refused")
        self.assertEqual(self.sync.once(), 1)
        self.kept.refuse = False
        calls = len(self.kept.calls)
        self.assertEqual(self.sync.once(), 1)                # left alone until it changes
        self.assertEqual(len(self.kept.calls), calls)
        self.notes.save("Fine")
        self.assertEqual(self.sync.once(), 1)
        self.assertEqual([n["noteTitle"] for n in self.kept.notes.values()], ["Fine"])

    def test_a_long_first_line_is_kept_whole(self):
        self.notes.save("x" * 300)
        self.sync.once()
        self.assertEqual(len(self.kept.notes[1]["noteTitle"]), 200)
        self.assertEqual(self.kept.notes[1]["noteBody"], "x" * 300)

    def test_a_bad_setting_never_stops_a_note_being_saved(self):
        sync = Sync(self.notes, Store({"kept": {"url": "https://kept.example", "tokenFile": "~nosuchuser/x"}}), log=self.log.append)
        self.notes.save("Still saved")
        sync.kick()
        self.assertEqual(sync.once(), 1)
        self.assertIn("token file cannot be read", self.log[-1])

    def test_when_kept_is_down_the_notes_still_work_and_are_sent_later(self):
        self.kept.down = True
        self.notes.save("Written offline")
        self.assertEqual(self.sync.once(), 1)
        self.assertEqual(len(self.notes.all()), 1)
        self.assertIn("will try again", self.log[0])
        self.kept.down = False
        self.assertEqual(self.sync.once(), 0)
        self.assertEqual(len(self.kept.notes), 1)

    def test_deleted_markers_do_not_count_against_the_board(self):
        ids = [self.notes.save("n%d" % i) for i in range(19)]
        self.sync.once()
        self.notes.delete(ids[0])
        self.assertIsNotNone(self.notes.save("fits again"))

    def test_the_setting_must_be_https_with_no_path(self):
        ok = {"kept": {"url": "https://kept.example.ts.net", "tokenFile": "~/t"}}
        self.assertIsNotNone(Kept.from_config(ok))
        for url in ("http://kept.example", "https://kept.example/x", "https://a@b", "file:///etc", 5):
            self.assertIsNone(Kept.from_config({"kept": {"url": url, "tokenFile": "~/t"}}))
        self.assertIsNone(Kept.from_config({}))
        self.assertIsNone(Kept.from_config({"kept": {"url": "https://kept.example"}}))

    def test_without_the_setting_nothing_runs(self):
        sync = Sync(self.notes, Store({}))
        self.notes.save("Stays here")
        sync.kick()
        self.assertIsNone(sync.thread)
        self.assertEqual(sync.once(), 0)

    def test_a_missing_token_file_is_an_error_that_names_no_secret(self):
        with self.assertRaises(KeptError) as e:
            Kept("https://kept.example", self.dir.name + "/none").call("GET", "/api/labels")
        self.assertEqual(str(e.exception), "the token file cannot be read")

    def test_the_token_is_read_and_the_request_goes_to_the_set_address(self):
        token = Path(self.dir.name) / "token"
        token.write_text("abc\n")
        k = Kept("https://kept.invalid", str(token), timeout=1)
        with self.assertRaises(KeptError) as e:             # no such host: reaches the network step, and fails there
            k.call("GET", "/api/labels")
        self.assertIn("no answer from Kept", str(e.exception))
        self.assertNotIn("abc", str(e.exception))

    def test_text_is_escaped(self):
        self.assertEqual(_html("a\n<b>'\""), "a<br>&lt;b&gt;&#39;&quot;")


if __name__ == "__main__":
    unittest.main()

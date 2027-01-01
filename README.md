# iPad Control Deck for Mac

A board of buttons on an iPad (or iPhone) that drives your Mac. One tap opens an app or brings it forward, jumps to
a browser tab, moves the front window to another display, or presses a keyboard shortcut.

- **Pages you swipe between**, each a grid of up to 8 by 6 buttons that you can rearrange on the iPad.
- **A notes page**: a board of sticky notes you write on the iPad.
- **An inbox page**: a card for every coding-agent thread that finished or is waiting on you. A tap takes you to
  that thread on the Mac.

No paid software, no App Store, no packages to install. It needs a Mac with Python 3.9 or later (it comes with
Apple's command-line tools) and [Tailscale](https://tailscale.com) on both devices, which keeps it private to you.

**Status: early.** It runs on one Mac and one iPad so far. Simulated tests pass, and part of the
[hardware checklist](docs/CHECKLIST.md) has been checked on real devices. See [test results](docs/TEST-RESULTS.md).

**Setting it up with a coding agent?** Point it at [docs/AGENT-SETUP.md](docs/AGENT-SETUP.md).

![The deck on an iPad in landscape](docs/screenshots/deck.png)

| Inbox page | Notes page |
|---|---|
| ![Inbox: active cards on top, pinned ones below](docs/screenshots/inbox.png) | ![Notes: a board of sticky notes](docs/screenshots/notes.png) |

The pictures show the suggested buttons switched on, in demo mode. The sample config itself turns on Safari,
ChatGPT and Edge; twenty more buttons have suggested targets and only need switching on. The rest say "Not set up".

## Set up

On the Mac, clone this repository somewhere that will stay put (the login item runs from it), then in that folder:

1. `./deck doctor` checks the setup. Approve the permission prompts, then run it again until the permission lines say `ok`.
2. `./deck tap safari` presses the button from the Mac. Try `chatgpt` and `edge` too.
3. `./deck tailscale` shares it privately over your tailnet and prints the iPad address. It uses port 8443.
   If another share already has that port, add `"tailscalePort": 8444` to the config and run it again.
4. `./deck install` starts it now and at every login.
5. `./deck pair` prints a one-time code. It lasts five minutes.

On the iPad, with Tailscale on:

1. Open the address in Safari or Chrome. Tap Share, then Add to Home Screen.
2. Open Control Deck **from the Home Screen** and enter the code there. Safari and the Home Screen app keep separate sign-ins.

To look at it without touching any apps, run `./deck start --demo`.

| Pairing | Portrait |
|---|---|
| ![Pairing screen](docs/screenshots/pair.png) | ![Portrait layout](docs/screenshots/portrait.png) |

### Permissions

macOS gives permission to the program that runs the helper. Terminal and the login item may each ask once,
and the login item may appear as `python3`. In System Settings > Privacy & Security:

- **Accessibility**: restore minimized windows, detect other Spaces, move windows
- **Automation**: System Events, and Microsoft Edge for tab buttons

Without them a tap still opens the app, and the iPad says that control is limited.

## Change the buttons

To rearrange them, tap **Edit** on the iPad, tap a button, then tap the place it should go. The two swap, and the Mac
saves the new order. Tap **Done** to finish.

For everything else, edit `~/.config/control-deck/config.json`. Changes appear within about five seconds.
If the file has a mistake, the last good version stays in use. Buttons with a suggested target only
need `"enabled": true`.

| Target | Example |
|---|---|
| App | `{"type": "app", "path": "/Applications/Claude.app"}` or `{"type": "app", "bundleId": "com.apple.finder"}` |
| Installed web app | `{"type": "webapp", "path": "~/Applications/Edge Apps.localized/Name.app"}` |
| Edge tab | `{"type": "edge-tab", "url": "https://airtable.com/", "match": [], "profile": "Profile 1"}` |
| Folder | `{"type": "folder", "path": "~/Downloads"}`. Shows the folder in Finder |
| Edge profile | `{"type": "edge-profile", "name": "Work"}`. Add `"profile": "Profile 1"` to open a window when none is open |
| Window | `{"type": "window", "action": "left"}`. Also `right`, `maximize` and `center` |
| Keys | `{"type": "keys", "keys": "cmd+space"}`. A lone modifier works too: `{"type": "keys", "keys": "fn", "presses": 2}` |

- `window`: `"follow"` goes to the window wherever it is. `"bring"` moves a normal window to the preferred display.
- Window buttons act on the front window of whatever app is in front on the Mac. `left`, `right` and `maximize`
  fill half or all of the display the window is on. `center` moves it to the preferred display at the same size.
  `{"type": "window", "action": "screen", "screen": "upper-left"}` sends it to one display and fills it. Displays
  are named by where they sit around the main one in System Settings: `main`, `left`, `right`, `upper`, `lower`,
  `upper-left`, `upper-right`, `lower-left` or `lower-right`.
- Key buttons press one fixed shortcut on the Mac, as the keyboard would, so they act on whatever is in front.
  Use `cmd`, `shift`, `option`, `ctrl` and `fn` with at most one other key: a letter, a digit, `space`, `return`,
  `tab`, `escape`, `delete`, an arrow or `f1` to `f12`. `presses` (1 to 3) repeats it, for double-press shortcuts.
  They need Accessibility.
- `grid` (top level): `{"columns": 7, "rows": 5}` changes the size, up to 8 by 6. The default is 6 by 4.
  `buttons` must hold exactly that many entries. A spare place is
  `{"id": "spare-1", "label": "Empty", "enabled": false, "target": null}`. In portrait the grid turns on its side.
- `pages` (top level): more grids around the first one. Swipe as on a Home Screen: the page follows your finger, so swiping right
  brings in the page on the left. From a side page, a swipe along the other axis cuts the corner, and a diagonal swipe crosses to the
  opposite page. The top of the deck shows a small map and the page's name. `at` is `[across, down]` from the first page, so `[1, 0]`
  is the page on its right and `[0, -1]` the one above. A page may list fewer buttons than the grid holds.
  `"pages": [{"name": "Media", "at": [1, 0], "buttons": [ ... ]}]`. `name` (top level) names the first page.
- `color`: a hex colour such as `"#6db5ff"` tints the button. Give a group of buttons the same one.
- Icons: app buttons show the app's own icon, read from the Mac. Add `"appIcon": false` to a button to keep the drawn one.
  For any button, `"image": "name.png"` uses a PNG you put in `~/.config/control-deck/icons/`.
- `keepAwake` (top level): the iPad screen stays on while the deck is showing. Set it to `false` to let it sleep.
  The top of the deck says "Screen stays on" when the browser agreed and "Screen may sleep" when it did not.
  Safari only allows this on recent iPadOS, and not in Low Power Mode. Otherwise set Auto-Lock to Never on the iPad.
- Edge profile buttons bring forward the Edge window you last used in that profile. `name` is what Edge shows at the
  end of its window titles, such as `Work` or `Personal`. They need Accessibility.
- `match`: extra address prefixes that count as the same page, for sites that redirect.
- `profile`: Edge's folder name, shown under "Profile path" at `edge://version`.
- `display` (top level): `{"prefer": "center"}`, `{"prefer": "main"}` or `{"prefer": "name", "name": "DELL U2723QE"}`.
  With two displays, center means the main one. If a named display is unplugged, it falls back and says so.

## Notes: a board of sticky notes

Give a page `"feed": "notes"` and it becomes a board of sticky notes in place of buttons. Tap **+** to write one;
its first line is the title on the tile. Tap a note to open it, change its text or colour, or delete it; **Done**
shrinks it back. A board holds 19 notes. They are kept in a private file beside the config on the Mac
(`notes.json`), so they survive restarts and stay on the Mac unless you turn on the copy below.

### Copy the notes to Kept

If you run Kept, a self-hosted notes app, the deck can copy each note
there, so you can read it in other places. It is one way: the deck writes to Kept and never reads notes back. Add this to
`config.json` and restart the helper:

```json
"kept": { "url": "https://kept.example.ts.net", "tokenFile": "~/.config/control-deck/kept-token", "label": "Control Deck" }
```

The address must be HTTPS with no path. The token file holds one line, the access token, and should be readable only by
you. A note's first line becomes the title in Kept, the rest the body, and each copy carries the label. Editing a note
changes the same Kept note; deleting one moves its copy to Kept's trash. When Kept cannot be reached the notes still work,
and the copy is tried again every five minutes.

## Inbox: what is waiting on you

One page can fill itself with threads that need you, such as coding-agent sessions that finished or stopped to
ask something. The header shows a count on every page; tapping a card takes you to that thread on the Mac
and keeps the card, dimmed, as opened. Tap the tick on a card when you are done with it. Replying in the
thread clears its card too. Tap the pin on a card you want to hold on to: a pinned card stays through replies,
never expires and has no tick until you unpin it. Pinned cards sit in the bottom rows, apart from the active
ones, and the header counts both ("2 waiting · 1 pinned"). Fresh news from an opened thread makes its card new again.

Add a page with `"feed": "inbox"` and no buttons:

```json
"pages": [{"name": "Waiting on me", "at": [-1, 0], "feed": "inbox"}]
```

Anything on the Mac can post to it:

```
./deck notify waiting build-42 "Release build" "Needs a signing password"
./deck notify done build-42 "Release build" "Finished in 4 min"
./deck notify waiting pr-7 "Review PR 7" --open https://example.com/pr/7
./deck notify clear build-42
./deck inbox
```

The ID is whatever tells your threads apart; posting the same ID again replaces the card. Cards nobody opens are
dropped after a week. With `--open LINK` (a web or app link) a tap opens that link on the Mac. Without one, a card
remembers the app that posted it (when macOS says which) and a tap brings that app forward.

To have another agent tool work out how to report here, hand it [docs/AGENT-BRIEFING.md](docs/AGENT-BRIEFING.md).

For Claude Code, add `./deck hook` as a command hook for `Stop`, `Notification` and `UserPromptSubmit` in
`~/.claude/settings.json`, using the full path to `deck`. A session that ends its turn shows as finished (or as
needing you, if its last line is a question), a permission prompt shows as needing you, and typing in the session
clears it. A session that runs in the Claude desktop app gets the app's title for it, and a tap opens that exact
session. One started in Terminal goes back to its own tab, and one started in an editor's terminal (VS Code,
Cursor, Windsurf) brings forward the window for that folder. Sessions that run somewhere else, such as in the cloud, do not run hooks on this Mac.

### Cards from Airtable

The deck can also keep a card for every open record of an Airtable table, such as the task an agent opens when it
needs you to finish a sign-in in a browser. It only reads. Every few minutes (and once at start) `./deck start`
asks Airtable for the open records, posts one card for each and takes a card off once its record is done or no
longer there. A tap opens the record's link field if it holds an `https://` link, else the record in Airtable.
While Airtable or the token is unavailable the cards stay as they are and the log says why, once.

1. Create an Airtable personal access token with only the `data.records:read` scope and only the one base.
2. Save it in a file only you can read, for example:
   `umask 077; pbpaste > ~/.config/control-deck/airtable-token` after copying the token.
3. Add a source to the config, with the IDs from your own base (the ones below are placeholders):

```json
"airtable": [{
  "name": "tasks",
  "base": "appXXXXXXXXXXXXXX", "table": "tblXXXXXXXXXXXXXX",
  "key": "fldXXXXXXXXXXXXXX", "keyPrefix": "handoff:",
  "status": "fldXXXXXXXXXXXXXX", "done": ["Done"],
  "title": "fldXXXXXXXXXXXXXX", "detail": "fldXXXXXXXXXXXXXX", "link": "fldXXXXXXXXXXXXXX",
  "fallbackDetail": "Agent handoff",
  "tokenFile": "~/.config/control-deck/airtable-token",
  "every": 300
}]
```

4. Run `./deck airtable` to check it now: it prints how many are open or what went wrong.

`key` tells the records apart (a card's ID is the source `name`, a dash and the key) and `keyPrefix` keeps only
keys that start with it. A record counts as open while its `status` is not one of `done`. `title` gives the card's
title, the first line of `detail` its second line (else `fallbackDetail`), and `link` what a tap opens. Only
`name`, `base`, `table`, `key` and `title` are required. For another rule, give `formula`: an Airtable formula,
which may name fields by ID such as `{fldXXXXXXXXXXXXXX}`. `"enabled": false` pauses a source, `"state": "done"`
posts its cards as finished rather than waiting, and `every` is in seconds (at least 60). A card ticked off on
the iPad while its record is still open comes back on the next poll. Up to ten sources can be listed.

## Limits

- **Spaces.** Apple has no public way to switch Spaces. Turn on System Settings > Desktop & Dock > Mission Control >
  "When switching to an application, switch to a Space with open windows for the application".
- **Full screen.** Full-screen windows can be focused but not moved.
- **Edge profiles.** Edge does not say which profile a tab belongs to. The profile is used when opening a new tab,
  but an existing match in another profile is accepted.
- **Edge private windows** are ignored.
- **Redirects.** A new tab that lands on another address is remembered for ten minutes. After that, add the address to `match`.

## Security

- The helper listens only on the Mac itself. Tailscale Serve adds HTTPS for your own tailnet. Never use Tailscale Funnel with it.
- Every tap needs a paired device, the right address and a button ID from the config. The iPad cannot send commands, paths, URLs or keys.
  The one thing it can write is the text and colour of a note.
  A key button only ever presses the shortcut written in the config on the Mac.
  Rearranging sends only the same button IDs in a new order.
- Device keys are stored on the Mac as hashes. `./deck devices` lists them and `./deck revoke ID` removes one.
- Taps are never saved up while the Mac is offline.

## Remove

`./deck uninstall --all` removes the login item, settings, pairings, log and private share. Then delete this folder,
delete the iPad icon, and remove the permissions in Privacy & Security.

## Tests

- `python3 -m unittest tests/test_deck.py` uses a pretend Mac, and made-up Airtable replies.
- `node tests/helper_mock.js` runs the macOS script against mock objects.
- `python3 tests/browser_check.py` walks through the web app in demo mode. It needs Playwright.

## License

MIT. See [LICENSE](LICENSE).

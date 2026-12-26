# Test results

## Simulated: passed
Run on Linux with a pretend Mac on 2026-12-23. The unit tests and the helper mock were run again on macOS on 2026-12-24.

| Check | Result |
|---|---|
| `python3 -m unittest tests/test_deck.py` | 70 of 70. Config, inbox and its page, cards from Airtable (mocked), grid sizes, pages, folders, Edge profiles, colours, launch, focus, restore, repeat and parallel taps, tab reuse, displays, window buttons, screen buttons, key buttons, permission denial, pairing, unauthorized taps |
| `node tests/helper_mock.js` | Passed. The macOS script against mock objects |
| `python3 tests/browser_check.py` | Passed in Chromium with touch at iPad size. Pairing, taps, offline, reload while offline, reconnect, landscape and portrait |

## Real devices: partly run, 2026-12-24
One Mac with five displays, and one iPad over Tailscale.

| Check | Result |
|---|---|
| `./deck doctor` | Found the three enabled apps and all five displays. Permission lines said `FIX` before Accessibility and Automation were granted and `ok` after |
| Taps without Accessibility | Each app opened and the reply was "Opened. Allow Accessibility on the Mac for full control" |
| Taps with permissions, from the Mac | Nine app buttons and three Edge tab buttons. Each time the right app, or Edge with the right tab, was in front afterwards. Apps that were closed were launched; an Edge tab that was already open was reused and a missing one was opened |
| Window buttons, from the Mac | Left, Right and Maximize filled half or all of the side display a Notes window was on. Center moved it to the display picked as preferred. With displays in two rows, `center` picked the built-in one, so a named display is the better setting there |
| App icons | Read from 16 real apps and shown on the buttons, checked in a headless browser paired to the running helper |
| Rearranging | Edit, tap two buttons: they swapped on screen and in the config file. Checked in the same headless browser, not on the iPad |
| Key buttons | A double press of `fn` sent through the running helper made a dictation app's overlay open, twice out of two tries. `cmd+space` was sent without error, but nobody watched the screen to see Spotlight open |
| 7 by 5 grid and colours | 35 buttons with five colour groups drew with no clipped labels in landscape and portrait, in the same headless browser, not on the iPad |
| Screen indicator | Said "Screen may sleep" in the headless browser, which refuses the wake lock. The "Screen stays on" state has not been seen |
| `./deck tailscale` | Refused to touch a port that another share was using. Worked on a second port set with `tailscalePort` |
| `./deck install` | Login item started and listened on the Mac only. A request to the Mac's LAN address was refused |
| Web app files over the tailnet address | Page, manifest, icons, service worker, scripts and stylesheet all returned 200 with the right content types |
| iPad | Added to the Home Screen, paired with a code and tapped buttons. Reported working by the owner; no item-by-item results yet |

Not checked yet: window counts, minimized and hidden windows, fast repeat taps, Spaces, full screen, `bring`,
Edge profiles and redirects, restart, Mac asleep and wake. Use [CHECKLIST.md](CHECKLIST.md).

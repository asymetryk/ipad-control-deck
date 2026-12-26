# Setting up the Control Deck for someone: a guide for coding agents

You are a coding agent helping a person put the Control Deck on their own Mac and iPad or iPhone. This page says
what to check, what you can do yourself, what only they can do, and how to know it worked. The
[README](../README.md) is the reference for every setting; read it too.

## What it is

A small Python program on the Mac serves a page of buttons. The person opens that page on their iPad, saves it to
the Home Screen, and taps buttons to open apps, move windows and press shortcuts on the Mac. The two devices talk
over the person's private Tailscale network. Nothing is installed from a package manager and nothing is public.

## Before you start

Check each of these and stop to tell the person about any that fail.

- **A Mac you are running on.** `sw_vers` should answer. This does not work on Windows or Linux.
- **Python 3.9 or later** at `/usr/bin/python3`. It comes with Apple's command-line tools; if it is missing,
  `xcode-select --install` opens the installer, which the person must approve.
- **Tailscale on the Mac**, signed in. `tailscale status` should list this Mac. If the command is not found, look in
  `/Applications/Tailscale.app/Contents/MacOS/Tailscale`. If Tailscale is not installed, ask the person to install it
  and sign in; do not create an account for them.
- **Tailscale on the iPad or iPhone**, signed in to the same account. Only the person can do this.
- **HTTPS turned on for the tailnet.** If it is off, `./deck tailscale` stops and prints Tailscale's own message,
  which says where the person turns it on in their Tailscale admin page.

## Who does what

| Step | You | The person |
|---|---|---|
| Clone the repository and run `./deck` commands | Yes | |
| Approve macOS permission prompts (Accessibility, Automation) | No | Yes, in System Settings |
| Write their button config | Yes, after asking what they want | Confirms |
| Open the address on the iPad and add it to the Home Screen | No | Yes |
| Type the pairing code on the iPad | No | Yes |
| Change settings in their other tools (hooks) | Only if they ask | Approves |

Never click a permission prompt for them, and never turn on Tailscale Funnel: the deck must stay private.

## Steps

1. **Clone it** somewhere that will stay put, because the login item runs from this folder:
   `git clone https://github.com/asymetryk/ipad-control-deck.git ~/control-deck`
2. **Run the tests** to see that the copy is sound: `python3 -m unittest tests/test_deck.py`. They use a pretend
   Mac and touch nothing.
3. **Run `./deck doctor`.** The first run copies the sample config to `~/.config/control-deck/config.json`. Lines
   marked `FIX` say what is wrong. The permission lines will say `FIX` until the person approves the prompts in
   System Settings > Privacy & Security; ask them to, then run it again.
4. **Make the buttons theirs.** See the next section. Do this before sharing, so the first thing they see is
   their own deck.
5. **Try it from the Mac:** `./deck tap ID` presses one button. Tap two or three harmless ones (an app that is
   fine to bring forward) and check the right thing happened. Do not tap anything that closes, quits or locks.
6. **Share it:** `./deck tailscale` prints the private address. If it says the port is taken, add
   `"tailscalePort": 8444` (or another free port) to the config and run it again.
7. **Start it at login:** `./deck install`. macOS may ask for the permissions once more for the login item, which
   can show up as `python3`.
8. **Pair:** run `./deck pair` and give the person the code and the address. The code works once and lasts five
   minutes. They open the address in the browser, add it to the Home Screen, open it **from the Home Screen** and
   type the code there. A browser tab and the Home Screen app keep separate sign-ins, so pairing in the tab does
   not pair the app.

## Making the buttons theirs

Ask before you write anything. Useful questions:

- Which apps and websites do you switch between all day? (Aim for the grid they want: 6 by 4 is the default, up
  to 8 by 6.)
- Any shortcuts you press constantly (dictation, screenshot, Spotlight)?
- How many displays, and do you want buttons that throw the front window to each one?
- Do you use Microsoft Edge with more than one profile? Tab and profile buttons are built for Edge; other browsers
  get plain app buttons.

Then edit `~/.config/control-deck/config.json`:

- **Find an app's path** with `ls /Applications ~/Applications` or
  `mdfind "kMDItemContentType == 'com.apple.application-bundle'" -name "Name"`. Prefer `path`; use `bundleId` only
  when the app has no fixed place.
- **Displays** are named by where they sit around the main one in System Settings > Displays > Arrange
  (`left`, `upper-right` and so on). `./deck doctor` lists the displays it sees; ask the person which sits where.
- **Keep `buttons` exactly as long as the grid.** Fill spare places with
  `{"id": "spare-1", "label": "Empty", "enabled": false, "target": null}`.
- **Extra pages** go in `pages`. Two fill themselves: `"feed": "notes"` is a board of sticky notes, and
  `"feed": "inbox"` lists agent threads that need the person (see "Inbox" in the README).
- **Do not hand-arrange for long.** The person can drag buttons around on the iPad with **Edit**.

The helper re-reads the config within about five seconds and keeps the last good one if the file has a mistake,
so check `./deck doctor` after each edit. It does not need restarting for config changes.

## It worked when

- `./deck doctor` shows no `FIX` lines the person cares about.
- `./deck devices` lists their device.
- The top of the deck on the iPad says "Mac connected".
- The person taps a button on the iPad and the right app comes forward on the Mac.

Tell the person plainly which of these you saw yourself and which you are taking their word for.

## When something is off

| What they see | Likely cause |
|---|---|
| The address will not load on the iPad | Tailscale is off on the iPad, or signed in to another account |
| "Mac offline" at the top | The Mac is asleep, or the login item is not running: `./deck install` |
| A tap opens the app but the deck says control is limited | Accessibility or Automation is not approved for what runs the helper |
| The code is refused | It expired, or it was typed in the browser tab and not the Home Screen app. Make a new one |
| "Screen may sleep" | The browser did not grant a screen lock. Set Auto-Lock to Never on the iPad |
| A new button does not appear | The config has a mistake; `./deck doctor` says where |

## Notes for you

- **Browsers.** Safari and Chrome both work on the iPad. Add to Home Screen from whichever the person uses.
- **iPhone.** It pairs and runs the same way. A large grid is small on a phone; a 4 by 3 grid or the notes and
  inbox pages suit it better.
- **Their config is private.** It lives outside this folder. Do not copy it, their pairing records or their notes
  into the repository or anywhere else.
- **Removing it:** `./deck uninstall --all`, then delete the folder and the Home Screen icon.

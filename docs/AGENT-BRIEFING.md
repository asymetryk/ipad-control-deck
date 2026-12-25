# Briefing: make your tool report to the Control Deck

You are an agent tool (a coding agent, a chat app with agent threads, an IDE assistant). The person you work for
runs many threads at once across several tools and loses track of which ones need them. The Control Deck is a
button board on their iPad that drives their Mac. One of its pages is an inbox: a card for every thread that
finished or is waiting on them. Tapping a card takes them to that thread on the Mac; the card stays as a bookmark until they
reply in the thread or tick it off.

Claude Code already reports to it. Your task is to work out how **your own tool** can do the same, wire it up on
this Mac, prove it works, and report back.

## What the deck gives you

Everything goes through one command in this repository. It works for any tool that can run a shell command.

```
./deck notify waiting ID "Title" "Detail" --open LINK    the thread needs the person
./deck notify done    ID "Title" "Detail" --open LINK    the thread finished
./deck notify clear   ID                                 the person is back in the thread
./deck inbox                                             list what is on the page now
```

- **ID** is whatever tells your threads apart. Use `yourtool-<thread id>`. Posting the same ID again replaces
  the card; `clear` removes it.
- **Title** is cut to 40 characters and **Detail** to 120. Use the name the person would recognise the thread
  by (the tool's own thread title if it has one, not a folder name or an internal ID).
- **`--open LINK`** is optional. It is the link a tap opens on the Mac, through the system `open` command. It
  must be `scheme://…`, printable ASCII with no spaces, at most 400 characters, and not `file:`. A web link or
  your app's own deep link both work.
- Without a link, a tap brings forward the app that posted the card. The deck learns which app from the
  `__CFBundleIdentifier` environment variable, which macOS sets for anything started from that app.
- Cards nobody opens are dropped after a week. The page holds 60.
- The command is quick, prints nothing on success, and stores cards in a private file on the Mac. Nothing leaves
  the machine.

Read `control_deck/inbox.py` and the `notify` and `hook` commands in `deck` to see exactly what happens. The
Claude Code adapter (`from_claude_code` and `./deck hook`) is the worked example.

## What done looks like

1. **A card when a thread finishes its turn.** State `done`, or `waiting` if it ended by asking the person
   something.
2. **A card when a thread stops to ask for permission or input.** State `waiting`.
3. **The card goes away when the person replies in that thread**, without them touching the iPad.
4. **A tap lands in the exact thread**, not just the app. Find your tool's deep link, URL or other way in. If
   there truly is none, say so and fall back to bringing the app forward.
5. **It keeps working** across restarts of your tool and of the Mac, for every thread, without the person doing
   anything per thread.

Partial results are useful. "Finished cards work, permission prompts cannot be detected, here is why" is a good
answer.

## How to find the way in

Look for the mechanism your tool already has for running something on an event, in roughly this order:

1. Hooks or lifecycle events (on stop, on prompt submit, on permission request, on notification).
2. A `notify` or "run this program when a turn ends" setting.
3. A plugin, extension or automation that can run a shell command.
4. A local log, socket or state file that another small program could watch. This is the last resort: say
   plainly how fragile it is.

Check your tool's own documentation and its files on this Mac before guessing. Look at what the event hands
you (thread ID, title, last message, working folder) and at what your app registers as a URL scheme.

## Rules

- **Never get in the way of the session.** Whatever you install must not print into the conversation, block
  the turn, or fail it when the deck is missing or broken. Run it in the background with a short timeout and
  swallow its errors.
- **Add, do not replace.** If your tool already has hooks or a notify command configured, keep them working
  and add yours alongside. Back up any settings file before you change it and say where the backup is.
- **Touch only your own tool's settings.** Leave other tools' configuration and the deck's private config
  (`~/.config/control-deck/`) alone.
- **Do not change the deck's code on `main`.** If your tool needs an adapter in this repository (for example a
  `./deck hook`-style command that reads your event format), put it on a branch named `inbox-<yourtool>`, add
  tests beside the existing ones in `tests/test_deck.py`, and leave it for review. Do not push.
- **This is a public repository.** No names of people, machines, networks, paths under a home folder, tokens
  or anything else personal in any file you add.
- **Do not start servers, containers or anything that listens on a port.**
- **Clean up after testing**: remove every test card (`./deck notify clear ID`) and close any window you opened.

## Prove it

Do not report success from reading documentation. Trigger the real event in your own tool and check
`./deck inbox`:

1. Finish a turn → a `done` card appears with a sensible title.
2. End a turn with a question, or hit a permission prompt → a `waiting` card.
3. Reply in the thread → the card is gone.
4. Run the card's link by hand (`open "LINK"`) from another app → the right thread comes to the front.

## Report back

Keep it short:

- **What you wired**: which events, which file you changed, the exact command each one runs.
- **What you tested and saw**, step by step against the four checks above.
- **What does not work and why**, with what would be needed to fix it.
- **The link format** for opening a thread, and how you found it.
- **Anything the deck should change** to serve your tool better (a field you needed, a state that is missing).

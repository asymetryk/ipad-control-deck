# Mac and iPad checklist

A ticked box was seen working on a real Mac or iPad. Details are in [TEST-RESULTS.md](TEST-RESULTS.md).

## Permissions
- [x] `./deck doctor` finds all three apps and lists the displays correctly
- [x] Accessibility and Automation work from Terminal
- [ ] They still work from the login item after `./deck install` and after a restart
- [ ] With Accessibility off, a tap opens the app and the iPad shows the warning

## Each enabled app (repeat for each)
- [ ] Closed: opens with one window
- [ ] Behind other windows: comes forward
- [ ] Hidden with Cmd-H: comes back
- [ ] Minimized: restores the same window
- [ ] Already in front: nothing changes
- [ ] Five fast taps: still one window
- [ ] Window closed but app running: opens one window

## Displays and Spaces
- [ ] Window on another Space: the Mac switches to it, with no extra window
- [ ] Full-screen window: the Mac switches to it
- [ ] `bring`: a window moves from each side display to the center one
- [ ] Preferred display unplugged: falls back and warns

## Edge tabs (turn on Gmail or Airtable)
- [ ] Finds a tab in a second window
- [ ] No match: opens one tab; a second tap reuses it
- [ ] Edge closed: restores the session before opening anything
- [ ] Signed out page that redirects: a second tap does not add a tab
- [ ] `profile`: the new tab opens in the right profile

## iPad
- [ ] Home Screen app opens full screen in landscape and stays paired after closing
- [ ] Mac asleep: shows "Mac offline"; a tap sends nothing
- [ ] Mac awake again: reconnects by itself
- [ ] Buttons are easy to hit from the normal seat; Auto-Lock is set as wanted

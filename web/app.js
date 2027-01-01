'use strict';
const $ = id => document.getElementById(id);
const deck = $('deck'), statusEl = $('status'), note = $('note'), pairForm = $('pair'), editBtn = $('edit'), awake = $('awake');
const POLL = 5000, STATE_WAIT = 3000, TAP_WAIT = 45000;
let state = 'connecting', drawn = '', noteTimer, pollTimer, polling = false;
let current = [], editing = false, picked = null, keepAwake = true, lock = null, shape = null;
let wide = false, folds = {};
try { folds = JSON.parse(localStorage.getItem('folds')); } catch { /* private mode */ }
if (!folds || typeof folds !== 'object' || Array.isArray(folds)) folds = {};
let pages = [], at = [0, 0], swipedAt = 0, inbox = [], notes = [], cur = null;
const editor = $('editor'), noteText = $('note-text'), NOTES_MOST = 19;
const HUES = { yellow: '#f4c84a', green: '#6fdca4', blue: '#6fb4ff', pink: '#ff8fb3', purple: '#b89cff', gray: '#9aa5b1' };
const inboxBtn = $('inbox');

const saved = {
  get() { try { return JSON.parse(localStorage.getItem('layout')); } catch { return null; } },
  set(v) { try { localStorage.setItem('layout', JSON.stringify(v)); } catch { /* private mode */ } }
};

async function call(path, body, wait) {
  const stop = new AbortController();
  const timer = setTimeout(() => stop.abort(), wait);
  try {
    const r = await fetch(path, {
      method: body ? 'POST' : 'GET', signal: stop.signal, cache: 'no-store', credentials: 'same-origin',
      headers: body ? { 'Content-Type': 'application/json', 'X-Control-Deck': '1' } : {},
      body: body ? JSON.stringify(body) : undefined
    });
    // A proxy error page is not an answer from the Mac helper.
    if (!(r.headers.get('Content-Type') || '').includes('application/json')) throw new Error('no helper');
    return { status: r.status, data: await r.json() };
  } finally { clearTimeout(timer); }
}

function setState(next, demo) {
  state = next;
  statusEl.dataset.state = next;
  statusEl.lastElementChild.textContent = {
    online: demo ? 'Demo mode' : 'Mac connected', offline: 'Mac offline',
    unpaired: 'Not paired', connecting: 'Connecting' }[next];
  document.body.classList.toggle('offline', next === 'offline');
  pairForm.hidden = next !== 'unpaired';
  const was = deck.hidden;
  deck.hidden = next === 'unpaired';
  if (was && !deck.hidden && onFeed()) { drawn = ''; show(); }     // the inbox measures the deck, which had no height while hidden
  editBtn.hidden = (next !== 'online' && !editing) || onFeed();
  showCount();
  showAwake();
}

function say(text, bad) {
  clearTimeout(noteTimer);
  note.textContent = text;
  note.classList.toggle('bad', !!bad);
  noteTimer = setTimeout(() => { note.textContent = ''; }, bad ? 7000 : 2500);
}

// The inbox page fills itself with whatever is waiting on the Mac: agent sessions that finished or stopped to ask.
function onFeed() { const p = here(); return !!(p && p.feed); }

function ago(minutes) {
  return minutes < 1 ? 'just now' : minutes < 60 ? minutes + ' min' : minutes < 1440 ? Math.floor(minutes / 60) + ' h' : Math.floor(minutes / 1440) + ' d';
}

// The notes page: a board of sticky notes. A tile shows a note's first line as its title; a tap opens it to write.
function drawNotes() {
  wide = false;
  delete deck.dataset.all;
  const key = 'notes:' + JSON.stringify(notes);
  deck.classList.add('feed');
  deck.dataset.feed = 'notes';
  if (key === drawn) return;
  drawn = key;
  current = [];
  picked = null;
  const tiles = notes.slice(0, NOTES_MOST).map(n => {
    const el = document.createElement('button'), title = document.createElement('b'), rest = document.createElement('span');
    const lines = n.text.split('\n');
    el.type = 'button';
    el.className = 'key sticky';
    el.style.setProperty('--hue', HUES[n.color] || HUES.yellow);
    title.textContent = lines[0];
    rest.textContent = lines.slice(1).join('\n').trim();
    el.append(title, rest);
    el.addEventListener('click', () => { if (Date.now() - swipedAt > 350) openNote(n); });
    return el;
  });
  if (notes.length < NOTES_MOST) {
    const add = document.createElement('button');
    add.type = 'button';
    add.className = 'key sticky add';
    add.textContent = '+';
    add.setAttribute('aria-label', 'New note');
    add.addEventListener('click', () => { if (Date.now() - swipedAt > 350) openNote({ id: null, text: '', color: 'yellow' }); });
    tiles.unshift(add);
  }
  deck.replaceChildren(...tiles);
}

function paint() {
  editor.style.setProperty('--hue', HUES[cur.color] || HUES.yellow);
  for (const s of $('swatches').children) s.setAttribute('aria-pressed', String(s.dataset.color === cur.color));
}

function openNote(n) {
  cur = { id: n.id, text: n.text, color: n.color, sure: false };
  noteText.value = n.text;
  $('note-delete').textContent = 'Delete';
  $('note-delete').hidden = !n.id;
  editor.hidden = false;
  paint();
  if (!n.id) noteText.focus();
}

// Done saves and shrinks the note back to a tile. If the Mac does not answer, the note stays up so nothing is lost.
async function closeNote() {
  if (!cur) return;
  const text = noteText.value, was = cur;
  if (text.trim() === was.text.trim() && (was.id ? notes.find(n => n.id === was.id) || {} : {}).color === was.color) {
    cur = null; editor.hidden = true; return;
  }
  if (!was.id && !text.trim()) { cur = null; editor.hidden = true; return; }
  try {
    const { status, data } = await call('/api/note', was.id ? { id: was.id, text, color: was.color } : { text, color: was.color }, STATE_WAIT * 2);
    if (status === 401) return setState('unpaired');
    if (!data.ok) return say(was.id ? 'That note is gone from the Mac' : 'The board is full. Delete a note first', true);
    cur = null; editor.hidden = true; noteText.blur();
    poll();
  } catch { say('Mac offline. The note is not saved yet', true); }
}

async function deleteNote() {
  if (!cur || !cur.id) return;
  if (!cur.sure) { cur.sure = true; $('note-delete').textContent = 'Tap again to delete'; return; }
  try {
    const { status } = await call('/api/note/delete', { id: cur.id }, STATE_WAIT * 2);
    if (status === 401) return setState('unpaired');
    cur = null; editor.hidden = true; noteText.blur();
    poll();
  } catch { say('Mac offline. Nothing was deleted', true); }
}

$('swatches').replaceChildren(...Object.keys(HUES).map(name => {
  const s = document.createElement('button');
  s.type = 'button';
  s.dataset.color = name;
  s.style.setProperty('--hue', HUES[name]);
  s.setAttribute('aria-label', name);
  s.addEventListener('click', () => { if (cur) { cur.color = name; paint(); } });
  return s;
}));
$('note-done').addEventListener('click', closeNote);
$('note-delete').addEventListener('click', deleteNote);
noteText.addEventListener('keydown', e => { if (e.key === 'Escape') closeNote(); });

function drawInbox() {
  const tall = matchMedia('(orientation: portrait)').matches, cols = tall ? 2 : 3, cells = tall ? 16 : 15;
  const key = 'inbox:' + cols + JSON.stringify(folds) + JSON.stringify(inbox);
  deck.classList.add('feed');
  delete deck.dataset.feed;
  if (key === drawn) return;
  drawn = key;
  current = [];
  picked = null;
  if (!inbox.length) {
    const calm = document.createElement('p');
    calm.className = 'calm';
    calm.textContent = 'Nothing is waiting on you';
    wide = false;
    delete deck.dataset.all;
    return deck.replaceChildren(calm);
  }
  const card = item => {
    const el = document.createElement('button'), wrap = document.createElement('div'), tick = document.createElement('button');
    const pin = document.createElement('button');
    el.type = tick.type = pin.type = 'button';
    pin.className = 'pin' + (item.pinned ? ' on' : '');
    pin.textContent = '\u{1F4CC}';
    pin.setAttribute('aria-label', (item.pinned ? 'Unpin ' : 'Pin ') + item.title);
    pin.setAttribute('aria-pressed', String(!!item.pinned));
    pin.addEventListener('click', () => { if (Date.now() - swipedAt > 350) pinItem(wrap, item); });
    tick.hidden = !!item.pinned;
    wrap.className = 'slot';
    el.className = 'key card ' + (item.state === 'waiting' ? 'waiting' : 'finished') + (item.seen ? ' kept' : '') + (item.pinned ? ' pinned' : '');
    tick.className = 'tick';
    tick.textContent = '\u2713';
    tick.setAttribute('aria-label', 'Done with ' + item.title);
    tick.addEventListener('click', () => { if (Date.now() - swipedAt > 350) clearItem(wrap, item); });
    const head = document.createElement('small'), title = document.createElement('b'), detail = document.createElement('span');
    head.textContent = (item.pinned ? 'Pinned \u00b7 ' : item.seen ? 'Opened \u00b7 ' : '') + (item.state === 'waiting' ? 'Needs you' : 'Finished') + ' \u00b7 ' + ago(item.minutes);
    title.textContent = item.title;
    detail.textContent = item.detail;
    el.append(head, title, detail);
    el.addEventListener('click', () => { if (Date.now() - swipedAt > 350) openItem(el, item); });
    wrap.append(el, pin, tick);
    return wrap;
  };
  // Three sections, each under a bar that folds it: new ones, ones already opened, and pinned ones.
  // Cards keep their usual height; when they do not all fit, the page scrolls up and down.
  const gap = parseFloat(getComputedStyle(deck).rowGap) || 0, rows = cells / cols;
  if (deck.clientHeight) deck.style.setProperty('--rowh', (deck.clientHeight - gap * (rows - 1)) / rows + 'px');
  const out = [];
  for (const [name, label, items] of [['new', 'New', inbox.filter(i => !i.pinned && !i.seen)],
    ['opened', 'Opened', inbox.filter(i => !i.pinned && i.seen)], ['pinned', 'Pinned', inbox.filter(i => i.pinned)]]) {
    if (!items.length) continue;
    const bar = document.createElement('button'), shut = !!folds[name];
    bar.type = 'button';
    bar.className = 'bar' + (items.some(i => !i.seen && i.state === 'waiting') ? ' urgent' : '');
    bar.textContent = (shut ? '\u25b8 ' : '\u25be ') + label + ' \u00b7 ' + items.length;
    bar.setAttribute('aria-expanded', String(!shut));
    bar.addEventListener('click', () => {
      if (Date.now() - swipedAt < 350) return;
      swipedAt = Date.now();          // a second quick tap must not land on a card that moves under the finger
      folds[name] = !shut;
      try { localStorage.setItem('folds', JSON.stringify(folds)); } catch { /* private mode */ }
      drawInbox();
    });
    out.push(bar);
    if (!shut) out.push(...items.map(card));
  }
  deck.replaceChildren(...out);
  fit();
}

// The inbox scrolls only when it has to, so that on a short list a swipe up or down still changes page.
function fit() {
  wide = deck.classList.contains('feed') && !deck.dataset.feed && deck.scrollHeight > deck.clientHeight + 2;
  if (wide) deck.dataset.all = '1'; else delete deck.dataset.all;
}

async function openItem(el, item) {
  if (el.classList.contains('busy')) return;
  if (state !== 'online') { flash(el, 'fail'); say('Mac offline. Nothing was sent', true); return poll(); }
  el.classList.add('busy');
  try {
    const { status, data } = await call('/api/inbox', { id: item.id }, TAP_WAIT);
    if (status === 401) { el.classList.remove('busy'); return setState('unpaired'); }
    flash(el, data.ok ? 'done' : 'fail');
    say(data.ok ? (data.warning || item.title) : (data.message || 'The Mac refused that tap'), !data.ok);
  } catch {
    flash(el, 'fail');
    say('No answer from the Mac', true);
  }
  poll();
}

// Takes a card off the page: the tick on it, for when the person is done with that thread.
async function clearItem(wrap, item) {
  if (wrap.classList.contains('going')) return;
  if (state !== 'online') { say('Mac offline. Nothing was sent', true); return poll(); }
  wrap.classList.add('going');
  try {
    const { status } = await call('/api/inbox/clear', { id: item.id }, TAP_WAIT);
    if (status === 401) return setState('unpaired');
    say('Cleared ' + item.title);
  } catch {
    wrap.classList.remove('going');
    say('No answer from the Mac', true);
  }
  poll();
}

// A pinned card stays through replies and has no tick: unpin it first to clear it.
async function pinItem(wrap, item) {
  if (state !== 'online') { say('Mac offline. Nothing was sent', true); return poll(); }
  try {
    const { status, data } = await call('/api/inbox/pin', { id: item.id }, TAP_WAIT);
    if (status === 401) return setState('unpaired');
    say(data.ok ? data.message + ' ' + item.title : data.message, !data.ok);
  } catch {
    say('No answer from the Mac', true);
  }
  poll();
}

function showCount() {
  const feed = pages.find(p => p.feed === 'inbox'), fresh = inbox.filter(i => !i.seen), n = fresh.length;
  inboxBtn.hidden = !feed || !inbox.length || state === 'unpaired';
  const pins = inbox.filter(i => i.pinned).length;
  inboxBtn.textContent = [n && n + ' waiting', pins && pins + ' pinned'].filter(Boolean).join(' \u00b7 ') || inbox.length + ' opened';
  inboxBtn.classList.toggle('urgent', fresh.some(i => i.state === 'waiting'));
}

function draw(buttons, grid) {
  wide = false;
  delete deck.dataset.all;
  deck.classList.remove('feed');
  delete deck.dataset.feed;
  if (grid && grid.columns > 0 && grid.rows > 0) {
    deck.style.setProperty('--cols', String(Math.floor(grid.columns)));
    deck.style.setProperty('--rows', String(Math.floor(grid.rows)));
  }
  const key = JSON.stringify(buttons);
  if (key === drawn) return;
  drawn = key;
  current = buttons;
  picked = null;
  deck.replaceChildren(...buttons.map(b => {
    const el = document.createElement('button');
    el.type = 'button';
    el.className = b.ready ? 'key' : 'key empty';
    el.dataset.id = b.id;
    if (/^#[0-9a-f]{6}$/i.test(b.color)) { el.style.setProperty('--hue', b.color); el.classList.add('tint'); }
    const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
    svg.setAttribute('viewBox', '0 0 24 24');
    svg.setAttribute('aria-hidden', 'true');
    svg.innerHTML = Object.hasOwn(ICONS, b.icon) ? ICONS[b.icon] : ICONS.square;
    let art = svg;
    if (b.image) {
      // The app's own icon, sent by the Mac. If it cannot load, the drawn icon takes its place.
      // A failed load (the Mac restarting, a network blip) is tried again, slower each time.
      const src = '/icon/' + b.id + '.png?v=' + encodeURIComponent(b.image);
      let tries = 0;
      art = document.createElement('img');
      art.alt = '';
      art.draggable = false;
      art.addEventListener('load', () => { if (svg.isConnected) svg.replaceWith(art); });
      art.addEventListener('error', () => {
        if (art.isConnected) art.replaceWith(svg);
        if (el.isConnected && tries < 6) setTimeout(() => { art.src = src + '&try=' + tries; }, 3000 * 2 ** tries++);
      });
      art.src = src;
    }
    const label = document.createElement('b');
    label.textContent = b.label;
    el.append(art, label);
    if (!b.ready) {
      const s = document.createElement('small');
      s.textContent = 'Not set up';
      el.append(s);
    }
    el.addEventListener('click', () => { if (Date.now() - swipedAt > 350) (editing ? pick(el, b) : tap(el, b)); });
    return el;
  }));
}

function flash(el, cls) {
  el.classList.remove('busy', 'done', 'fail');
  el.classList.add(cls);
  setTimeout(() => el.classList.remove(cls), 700);
}

async function tap(el, b) {
  if (el.classList.contains('busy')) return;
  if (!b.ready) return say(b.label + ' is not set up yet');
  // Never queue a tap: an app jumping forward minutes later would be worse than a miss.
  if (state !== 'online') { flash(el, 'fail'); say('Mac offline. Nothing was sent', true); return poll(); }
  el.classList.add('busy');
  try {
    const { status, data } = await call('/api/tap', { id: b.id }, TAP_WAIT);
    if (status === 401) { el.classList.remove('busy'); return setState('unpaired'); }
    flash(el, data.ok ? 'done' : 'fail');
    if (!data.ok) say(data.message || 'The Mac refused that tap', true);
    else if (data.warning) say(data.warning, true);
    else if (data.code !== 'repeat') say(b.label);
  } catch {
    flash(el, 'fail');
    say('No answer from the Mac', true);
    poll();
  }
}

// Rearranging: tap Edit, tap one button, then tap the place it should go. The two swap.
function setEditing(on) {
  editing = on;
  picked = null;
  document.body.classList.toggle('editing', on);
  editBtn.textContent = on ? 'Done' : 'Edit';
  editBtn.setAttribute('aria-pressed', String(on));
  deck.querySelectorAll('.picked').forEach(k => k.classList.remove('picked'));
  clearTimeout(noteTimer);
  note.classList.remove('bad');
  note.textContent = on ? 'Tap a button, then tap where it should go' : '';
  if (!on) setState(state, statusEl.lastElementChild.textContent === 'Demo mode');
}

async function pick(el, b) {
  if (picked === null) { picked = b.id; el.classList.add('picked'); return; }
  if (picked === b.id) { picked = null; el.classList.remove('picked'); return; }
  if (state !== 'online') { setEditing(false); return say('Mac offline. Nothing was moved', true); }
  const ids = current.map(x => x.id), i = ids.indexOf(picked), j = ids.indexOf(b.id);
  const before = current, next = current.slice();
  [next[i], next[j]] = [next[j], next[i]];
  const page = here();
  draw(next);
  try {
    const { data } = await call('/api/order', { ids: next.map(x => x.id) }, STATE_WAIT * 2);
    if (!data.ok) throw new Error('refused');
    if (page) page.buttons = next;
    saved.set({ pages, grid: shape });
    note.textContent = 'Moved. Tap another, or Done';
  } catch {
    draw(before);
    say('The Mac did not save that move', true);
  }
}

// Pages sit on a map around the first one. A swipe moves one page across or down; the header shows where you are.
function here() { return pages.find(p => p.at[0] === at[0] && p.at[1] === at[1]); }

function show(from) {
  let page = here();
  if (!page) { at = [0, 0]; page = here(); }
  if (!page) return;
  if (page.feed === 'inbox') drawInbox(); else if (page.feed === 'notes') drawNotes(); else draw(page.buttons, shape);
  editBtn.hidden = (state !== 'online' && !editing) || onFeed();
  showCount();
  const where = $('where'), map = $('map');
  where.hidden = pages.length < 2;
  $('page').textContent = page.name;
  const xs = pages.map(p => p.at[0]), ys = pages.map(p => p.at[1]), x0 = Math.min(...xs), y0 = Math.min(...ys);
  map.replaceChildren(...pages.map(p => {
    const dot = document.createElement('i');
    dot.style.gridColumn = String(p.at[0] - x0 + 1);
    dot.style.gridRow = String(p.at[1] - y0 + 1);
    dot.className = (p === page ? 'here' : '') + (p.feed === 'inbox' && inbox.length ? ' hot' : '');
    return dot;
  }));
  if (from) {
    const feed = deck.classList.contains('feed') ? 'feed ' : '';
    deck.className = feed;
    void deck.offsetWidth;          // restart the animation
    deck.className = feed + from;
  }
}

// A swipe goes to the page that lies in that direction. From a page off to one side, a swipe along the other
// axis cuts the corner (below -> right), and a diagonal one crosses to the opposite page (below -> above).
function find(x, y) { return pages.find(p => p.at[0] === x && p.at[1] === y); }

function move(dx, dy) {
  const [x, y] = at;
  let to = dx && dy ? (x === -dx && find(x + 2 * dx, y)) || (y === -dy && find(x, y + 2 * dy)) || null : null;
  to = to || find(x + dx, y + dy);
  if (!to && dx && !dy && y) to = find(x + dx, 0);
  if (!to && dy && !dx && x) to = find(0, y + dy);
  if (!to) {
    const feed = deck.classList.contains('feed') ? 'feed ' : '';
    deck.style.setProperty('--nx', dx * 10 + 'px');
    deck.style.setProperty('--ny', dy * 10 + 'px');
    deck.className = feed;
    void deck.offsetWidth;
    deck.className = feed + 'nudge';
    return;
  }
  const sx = Math.sign(to.at[0] - x), sy = Math.sign(to.at[1] - y);
  at = to.at.slice();
  if (editing) { picked = null; note.textContent = 'Tap a button, then tap where it should go'; }
  show(sx > 0 ? 'from-right' : sx < 0 ? 'from-left' : sy > 0 ? 'from-below' : 'from-above');
}

let touch = null;
deck.addEventListener('pointerdown', e => { touch = { id: e.pointerId, x: e.clientX, y: e.clientY }; });
addEventListener('pointercancel', () => { touch = null; });
addEventListener('pointerup', e => {
  if (!touch || touch.id !== e.pointerId) return;
  const dx = e.clientX - touch.x, dy = e.clientY - touch.y, far = Math.max(Math.abs(dx), Math.abs(dy));
  touch = null;
  if (far < 70 || deck.hidden || !editor.hidden) return;
  if (wide && Math.abs(dy) > Math.abs(dx)) { swipedAt = Date.now(); return; }     // the open list scrolls up and down
  swipedAt = Date.now();
  // As on a Home Screen, the page follows the finger: swiping right brings in the page on the left.
  const near = Math.min(Math.abs(dx), Math.abs(dy)) / far;
  if (near > 0.5) move(-Math.sign(dx), -Math.sign(dy));
  else if (Math.abs(dx) > Math.abs(dy)) move(-Math.sign(dx), 0); else move(0, -Math.sign(dy));
});
addEventListener('keydown', e => {
  const step = { ArrowRight: [1, 0], ArrowLeft: [-1, 0], ArrowDown: [0, 1], ArrowUp: [0, -1] }[e.key];
  if (step && e.target === document.body) move(step[0], step[1]);
});

// Says whether the browser agreed to keep the screen on, so nobody has to wait out the timer to know.
function showAwake() {
  awake.hidden = !keepAwake || state !== 'online';
  awake.textContent = lock ? 'Screen stays on' : 'Screen may sleep';
  awake.classList.toggle('no', !lock);
}

// Keeps the iPad screen on while the deck is showing. Safari drops the lock whenever the app is hidden.
async function stayAwake() {
  if (!keepAwake || lock || document.hidden || !('wakeLock' in navigator)) return showAwake();
  try {
    const got = await navigator.wakeLock.request('screen');
    got.addEventListener('release', () => { if (lock === got) lock = null; showAwake(); });
    lock = got;
  } catch { /* low power mode, or not allowed yet: the next tap tries again */ }
  showAwake();
}

async function poll() {
  if (polling) return;
  polling = true;
  clearTimeout(pollTimer);
  try {
    const { status, data } = await call('/api/state', null, STATE_WAIT);
    if (status === 401) setState('unpaired');
    else if (status !== 200) throw new Error('bad state');
    else {
      shape = data.grid || shape;
      pages = Array.isArray(data.pages) ? data.pages : [{ name: 'Home', at: [0, 0], buttons: data.buttons }];
      inbox = Array.isArray(data.inbox) ? data.inbox : [];
      notes = Array.isArray(data.notes) ? data.notes : [];
      show();
      saved.set({ pages, grid: shape });
      keepAwake = data.keepAwake !== false;
      setState('online', data.demo);
      if (keepAwake) stayAwake(); else if (lock) lock.release();
      if (data.configError) say('The Mac config has an error. Using the last good one', true);
    }
  } catch { setState('offline'); }
  polling = false;
  if (!document.hidden) pollTimer = setTimeout(poll, POLL);
}

pairForm.addEventListener('submit', async e => {
  e.preventDefault();
  $('pair-error').textContent = '';
  try {
    const { data } = await call('/api/pair', { code: $('code').value }, STATE_WAIT * 2);
    if (data.ok) { $('code').value = ''; $('code').blur(); return poll(); }
    $('pair-error').textContent = 'That code is wrong or has expired. Make a new one on the Mac.';
  } catch { $('pair-error').textContent = 'No answer from the Mac.'; }
});

matchMedia('(orientation: portrait)').addEventListener('change', () => show());
addEventListener('resize', () => { if (deck.classList.contains('feed') && !deck.dataset.feed) { drawn = ''; show(); } });
document.addEventListener('visibilitychange', () => { if (!document.hidden) { poll(); stayAwake(); } });
document.addEventListener('pointerdown', stayAwake);
editBtn.addEventListener('click', () => setEditing(!editing));
inboxBtn.addEventListener('click', () => {
  const feed = pages.find(p => p.feed === 'inbox');
  if (!feed || here() === feed) return;
  if (editing) setEditing(false);
  at = feed.at.slice();
  show('from-left');
});
addEventListener('online', poll);
addEventListener('offline', () => setState('offline'));
document.addEventListener('contextmenu', e => e.preventDefault());

const last = saved.get();
try {
  if (last && Array.isArray(last.pages)) { shape = last.grid || shape; pages = last.pages; show(); }
} catch { /* old layout */ }
poll();
if ('serviceWorker' in navigator && isSecureContext) navigator.serviceWorker.register('/sw.js').catch(() => {});

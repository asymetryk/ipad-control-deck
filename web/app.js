'use strict';
const $ = id => document.getElementById(id);
const deck = $('deck'), statusEl = $('status'), note = $('note'), pairForm = $('pair'), editBtn = $('edit'), awake = $('awake');
const POLL = 5000, STATE_WAIT = 3000, TAP_WAIT = 45000;
let state = 'connecting', drawn = '', noteTimer, pollTimer, polling = false;
let current = [], editing = false, picked = null, keepAwake = true, lock = null, shape = null;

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
  deck.hidden = next === 'unpaired';
  editBtn.hidden = next !== 'online' && !editing;
  showAwake();
}

function say(text, bad) {
  clearTimeout(noteTimer);
  note.textContent = text;
  note.classList.toggle('bad', !!bad);
  noteTimer = setTimeout(() => { note.textContent = ''; }, bad ? 7000 : 2500);
}

function draw(buttons, grid) {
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
    el.addEventListener('click', () => (editing ? pick(el, b) : tap(el, b)));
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
  draw(next);
  try {
    const { data } = await call('/api/order', { ids: next.map(x => x.id) }, STATE_WAIT * 2);
    if (!data.ok) throw new Error('refused');
    saved.set({ buttons: next, grid: shape });
    note.textContent = 'Moved. Tap another, or Done';
  } catch {
    draw(before);
    say('The Mac did not save that move', true);
  }
}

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
      draw(data.buttons, shape);
      saved.set({ buttons: data.buttons, grid: shape });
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

document.addEventListener('visibilitychange', () => { if (!document.hidden) { poll(); stayAwake(); } });
document.addEventListener('pointerdown', stayAwake);
editBtn.addEventListener('click', () => setEditing(!editing));
addEventListener('online', poll);
addEventListener('offline', () => setState('offline'));
document.addEventListener('contextmenu', e => e.preventDefault());

const last = saved.get();
try {
  if (Array.isArray(last)) draw(last);
  else if (last && Array.isArray(last.buttons)) { shape = last.grid || shape; draw(last.buttons, shape); }
} catch { /* old layout */ }
poll();
if ('serviceWorker' in navigator && isSecureContext) navigator.serviceWorker.register('/sw.js').catch(() => {});

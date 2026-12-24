'use strict';
const $ = id => document.getElementById(id);
const deck = $('deck'), statusEl = $('status'), note = $('note'), pairForm = $('pair');
const POLL = 5000, STATE_WAIT = 3000, TAP_WAIT = 45000;
let state = 'connecting', drawn = '', noteTimer, pollTimer, polling = false;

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
}

function say(text, bad) {
  clearTimeout(noteTimer);
  note.textContent = text;
  note.classList.toggle('bad', !!bad);
  noteTimer = setTimeout(() => { note.textContent = ''; }, bad ? 7000 : 2500);
}

function draw(buttons) {
  const key = JSON.stringify(buttons);
  if (key === drawn) return;
  drawn = key;
  deck.replaceChildren(...buttons.map(b => {
    const el = document.createElement('button');
    el.type = 'button';
    el.className = b.ready ? 'key' : 'key empty';
    el.dataset.id = b.id;
    if (/^#[0-9a-f]{6}$/i.test(b.color)) el.style.setProperty('--hue', b.color);
    const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
    svg.setAttribute('viewBox', '0 0 24 24');
    svg.setAttribute('aria-hidden', 'true');
    svg.innerHTML = Object.hasOwn(ICONS, b.icon) ? ICONS[b.icon] : ICONS.square;
    const label = document.createElement('b');
    label.textContent = b.label;
    el.append(svg, label);
    if (!b.ready) {
      const s = document.createElement('small');
      s.textContent = 'Not set up';
      el.append(s);
    }
    el.addEventListener('click', () => tap(el, b));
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

async function poll() {
  if (polling) return;
  polling = true;
  clearTimeout(pollTimer);
  try {
    const { status, data } = await call('/api/state', null, STATE_WAIT);
    if (status === 401) setState('unpaired');
    else if (status !== 200) throw new Error('bad state');
    else {
      draw(data.buttons);
      saved.set(data.buttons);
      setState('online', data.demo);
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

document.addEventListener('visibilitychange', () => { if (!document.hidden) poll(); });
addEventListener('online', poll);
addEventListener('offline', () => setState('offline'));
document.addEventListener('contextmenu', e => e.preventDefault());

const last = saved.get();
if (Array.isArray(last)) try { draw(last); } catch { /* old layout */ }
poll();
if ('serviceWorker' in navigator && isSecureContext) navigator.serviceWorker.register('/sw.js').catch(() => {});

// Runs control_deck/helper.js against pretend System Events and Edge objects. Not a macOS test.
const fs = require('fs'), path = require('path'), assert = require('assert');
const src = fs.readFileSync(path.join(__dirname, '../control_deck/helper.js'), 'utf8');
const attrs = o => ({ byName: n => ({ get value() { return Object.assign(() => o[n], {}); }, set value(v) { o[n] = v; } }) });
const win = o => ({ o, attributes: attrs(o), get position() { return () => o.pos; }, set position(v) { o.pos = v; },
  get size() { return () => o.size; }, set size(v) { o.size = v; } });
const w = win({ AXSubrole: 'AXStandardWindow', AXMinimized: true, AXFullScreen: false, pos: [5, 6], size: [700, 500] });
const p = { frontmost: () => false, visible: () => true, windows: () => [w] };
const many = (ids, urls) => ({ id: () => ids, url: () => urls });
const ew = [{ mode: () => 'normal', id: () => 10, tabs: many([1, 2], ['https://a.com/', 'https://b.com/']), minimized: () => true },
            { mode: () => 'incognito', id: () => 11, tabs: many([3], ['https://secret/']), minimized: () => false }];
const App = n => n === 'System Events' ? { applicationProcesses: { whose: q => () => q.bundleIdentifier === 'x' ? [p] : [] } }
  : { running: () => true, windows: () => ew };
const frame = (x, y, w, h) => ({ origin: { x, y }, size: { width: w, height: h } });
const screens = [{ frame: frame(0, 0, 1000, 800), visibleFrame: frame(0, 0, 1000, 775), localizedName: 'A' },
                 { frame: frame(1000, 100, 500, 600), visibleFrame: frame(1000, 100, 500, 575), localizedName: 'B' }];
const run = new Function('Application', 'ObjC', '$', 'delay', src + '; return run;')(App, { import() {}, unwrap: v => v },
  { NSScreen: { screens: { count: 2, objectAtIndex: i => screens[i] } } }, () => {});
const go = a => JSON.parse(run([JSON.stringify(a)]));
assert.equal(go({ op: 'state', bundleId: 'none' }).running, false);
assert.deepEqual(go({ op: 'state', bundleId: 'x' }).windows, [{ minimized: true, fullscreen: false, x: 5, y: 6, w: 700, h: 500 }]);
assert.equal(go({ op: 'move', bundleId: 'x', x: 1, y: 1, w: 1, h: 1 }).ok, false);
assert.equal(go({ op: 'unminimize', bundleId: 'x' }).ok, true);
assert.equal(go({ op: 'move', bundleId: 'x', x: 1, y: 2, w: 3, h: 4 }).ok, true);
assert.deepEqual([w.o.pos, w.o.size], [[1, 2], [3, 4]]);
assert.deepEqual(go({ op: 'displays' }).map(d => [d.name, d.main, d.x, d.y]), [['A', true, 0, 25], ['B', false, 1000, 125]]);
assert.deepEqual(go({ op: 'edgeTabs' }).tabs.map(t => t.tab), ['1', '2']);
assert.equal(go({ op: 'edgeSelect', window: '10', tab: '2' }).ok, true);
assert.equal(ew[0].activeTabIndex, 2);
assert.equal(go({ op: 'edgeSelect', window: '10', tab: '9' }).ok, false);
console.log('helper mock checks passed');

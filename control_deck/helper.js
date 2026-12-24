// JXA (osascript -l JavaScript). Takes one JSON argument, returns JSON.
// Every operation is fixed here; nothing from the iPad is ever run as code.
function run(argv) {
  var a = JSON.parse(argv[0]);
  return JSON.stringify(OPS[a.op](a));
}

function proc(id) {
  var ps = Application('System Events').applicationProcesses.whose({ bundleIdentifier: id })();
  return ps.length ? ps[0] : null;
}

function attr(w, name) {
  try { return w.attributes.byName(name).value(); } catch (e) { return null; }
}

function windowsOf(p) {
  return p.windows().filter(function (w) {
    var s = attr(w, 'AXSubrole');
    return s === 'AXStandardWindow' || s === null;
  });
}

var OPS = {
  state: function (a) {
    var p = proc(a.bundleId);
    if (!p) return { running: false, frontmost: false, visible: false, windows: [] };
    return {
      running: true, frontmost: p.frontmost(), visible: p.visible(),
      windows: windowsOf(p).map(function (w) {
        var pos = w.position(), size = w.size();
        return { minimized: attr(w, 'AXMinimized') === true, fullscreen: attr(w, 'AXFullScreen') === true,
                 x: pos[0], y: pos[1], w: size[0], h: size[1] };
      })
    };
  },

  focus: function (a) {
    var p = proc(a.bundleId);
    if (!p) return { ok: false };
    p.visible = true;
    p.frontmost = true;
    return { ok: true };
  },

  unminimize: function (a) {
    var p = proc(a.bundleId), ws = p ? windowsOf(p) : [];
    for (var i = 0; i < ws.length; i++) {
      if (attr(ws[i], 'AXMinimized') === true) {
        ws[i].attributes.byName('AXMinimized').value = false;
        return { ok: true };
      }
    }
    return { ok: false };
  },

  // The app in front on the Mac and its front, normal window. Used by the window buttons.
  front: function () {
    var ps = Application('System Events').applicationProcesses.whose({ frontmost: true })();
    if (!ps.length) return { bundleId: null, window: null };
    var ws = windowsOf(ps[0]).filter(function (w) { return attr(w, 'AXMinimized') !== true; });
    if (!ws.length) return { bundleId: ps[0].bundleIdentifier(), window: null };
    var pos = ws[0].position(), size = ws[0].size();
    return { bundleId: ps[0].bundleIdentifier(),
             window: { fullscreen: attr(ws[0], 'AXFullScreen') === true, x: pos[0], y: pos[1], w: size[0], h: size[1] } };
  },

  // Moves the front, normal window. Full-screen and minimized windows are left alone.
  move: function (a) {
    var p = proc(a.bundleId), ws = p ? windowsOf(p) : [];
    ws = ws.filter(function (w) { return attr(w, 'AXMinimized') !== true; });
    if (!ws.length || attr(ws[0], 'AXFullScreen') === true) return { ok: false };
    // Twice, with a pause: across displays some apps clip the first size or land a little short.
    for (var n = 0; n < 2; n++) {
      if (n) delay(0.15);
      ws[0].position = [a.x, a.y];
      delay(0.05);
      ws[0].size = [a.w, a.h];
    }
    return { ok: true };
  },

  // Presses one fixed key combination, as the keyboard would. mods are [keyCode, flag] pairs.
  // A lone modifier (key null) is pressed and let go by itself. Needs Accessibility.
  keys: function (a) {
    ObjC.import('CoreGraphics');
    function post(code, down, flags, isModifier) {
      var e = $.CGEventCreateKeyboardEvent($(), code, down);
      if (isModifier) $.CGEventSetType(e, 12);   // flags changed
      $.CGEventSetFlags(e, flags);
      $.CGEventPost(0, e);
      delay(0.03);
    }
    for (var n = 0; n < a.presses; n++) {
      var flags = 0, i;
      if (n) delay(0.09);
      for (i = 0; i < a.mods.length; i++) { flags += a.mods[i][1]; post(a.mods[i][0], true, flags, true); }
      if (a.key !== null) { post(a.key, true, flags, false); post(a.key, false, flags, false); }
      for (i = a.mods.length - 1; i >= 0; i--) { flags -= a.mods[i][1]; post(a.mods[i][0], false, flags, true); }
    }
    return { ok: true };
  },

  // Writes the app's own icon to a PNG file. Needs no permissions.
  icon: function (a) {
    ObjC.import('AppKit');
    var ws = $.NSWorkspace.sharedWorkspace, path = a.path;
    if (!path) {
      var u = ws.URLForApplicationWithBundleIdentifier(a.bundleId);
      if (!u || u.isNil()) return { ok: false };
      path = ObjC.unwrap(u.path);
    }
    var reps = $.NSBitmapImageRep.imageRepsWithData(ws.iconForFile(path).TIFFRepresentation), best = null;
    for (var i = 0; i < reps.count; i++) {
      var r = reps.objectAtIndex(i);
      if (!best || Number(r.pixelsWide) > Number(best.pixelsWide)) best = r;
    }
    if (!best) return { ok: false };
    var png = best.representationUsingTypeProperties($.NSBitmapImageFileTypePNG, $.NSDictionary.dictionary);
    return { ok: !!png.writeToFileAtomically(a.out, true), size: Number(best.pixelsWide) };
  },

  // AppKit measures from the bottom left of the main display; windows use top left.
  displays: function () {
    ObjC.import('AppKit');
    var s = $.NSScreen.screens, out = [], base = s.objectAtIndex(0).frame.size.height;
    for (var i = 0; i < s.count; i++) {
      var d = s.objectAtIndex(i), v = d.visibleFrame;
      out.push({ name: ObjC.unwrap(d.localizedName), main: i === 0, x: v.origin.x,
                 y: base - v.origin.y - v.size.height, w: v.size.width, h: v.size.height });
    }
    return out;
  },

  edgeTabs: function () {
    var app = Application('com.microsoft.edgemac');
    if (!app.running()) return { running: false, tabs: [] };
    var tabs = [];
    app.windows().forEach(function (w) {
      if (w.mode() !== 'normal') return;
      var ids = w.tabs.id(), urls = w.tabs.url(), win = w.id();
      ids.forEach(function (id, i) { tabs.push({ window: String(win), tab: String(id), url: urls[i] || '' }); });
    });
    return { running: true, tabs: tabs };
  },

  // Raises the front-most Edge window whose title ends with the profile name, as in "... - Microsoft Edge - Work".
  // Accessibility lists windows front to back, so the first match is the one used last.
  edgeProfile: function (a) {
    var p = proc('com.microsoft.edgemac'), ws = p ? windowsOf(p) : [], tail = ' - ' + a.name;
    for (var pass = 0; pass < 2; pass++) {       // open windows first, then minimized ones
      for (var i = 0; i < ws.length; i++) {
        var t = ws[i].title() || '', min = attr(ws[i], 'AXMinimized') === true;
        if (t.slice(-tail.length) !== tail || min !== (pass === 1)) continue;
        if (min) ws[i].attributes.byName('AXMinimized').value = false;
        ws[i].actions.byName('AXRaise').perform();
        p.visible = true;
        p.frontmost = true;
        return { ok: true };
      }
    }
    return { ok: false };
  },

  edgeSelect: function (a) {
    var ws = Application('com.microsoft.edgemac').windows();
    for (var i = 0; i < ws.length; i++) {
      if (String(ws[i].id()) !== a.window) continue;
      var n = ws[i].tabs.id().map(String).indexOf(a.tab);
      if (n < 0) return { ok: false };
      ws[i].activeTabIndex = n + 1;
      if (ws[i].minimized()) ws[i].minimized = false;
      ws[i].index = 1;
      return { ok: true };
    }
    return { ok: false };
  },

  // Shows the Terminal tab that runs on one tty, which is how a command-line session says where it lives.
  terminalTab: function (a) {
    var app = Application('com.apple.Terminal');
    if (!app.running()) return { ok: false };
    var ws = app.windows();
    for (var i = 0; i < ws.length; i++) {
      var ttys;
      try { ttys = ws[i].tabs.tty(); } catch (e) { continue; }
      var n = ttys.indexOf(a.tty);
      if (n < 0) continue;
      ws[i].tabs[n].selected = true;
      if (ws[i].miniaturized()) ws[i].miniaturized = false;
      ws[i].index = 1;
      app.activate();
      return { ok: true };
    }
    return { ok: false };
  }
};

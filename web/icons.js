'use strict';
// Simple original glyphs on a 24 x 24 grid. No app logos.
const ICONS = {
  bot: '<rect x="4" y="8" width="16" height="11" rx="3"/><path d="M12 8V4M9 13v1.5M15 13v1.5M2 12.5v3M22 12.5v3"/>',
  chat: '<path d="M4 5h16v11H11l-5 4v-4H4z"/><path d="M8 9h8M8 12h5"/>',
  globe: '<circle cx="12" cy="12" r="8.5"/><path d="M3.5 12h17M12 3.5c3 2.6 3 14.4 0 17M12 3.5c-3 2.6-3 14.4 0 17"/>',
  spark: '<path d="M12 3v5M12 16v5M3 12h5M16 12h5M6 6l3 3M15 15l3 3M18 6l-3 3M9 15l-3 3"/>',
  gem: '<path d="M7 4h10l4 6-9 10L3 10zM3 10h18M9 10l3 10 3-10-3-6z"/>',
  code: '<path d="M8 7l-5 5 5 5M16 7l5 5-5 5M13.5 5l-3 14"/>',
  binder: '<rect x="5" y="3.5" width="15" height="17" rx="2"/><path d="M9.5 3.5v17M3 8h4M3 12h4M3 16h4M13 8h4"/>',
  table: '<rect x="3.5" y="4.5" width="17" height="15" rx="2"/><path d="M3.5 9.5h17M3.5 14.5h17M9.5 9.5v10"/>',
  mail: '<rect x="3" y="5" width="18" height="14" rx="2"/><path d="M3.5 7l8.5 6 8.5-6"/>',
  calendar: '<rect x="3.5" y="5" width="17" height="15" rx="2"/><path d="M3.5 10h17M8 3v4M16 3v4M8 14h3"/>',
  folder: '<path d="M3 6.5C3 5.7 3.7 5 4.5 5H9l2 2.5h8.5c.8 0 1.5.7 1.5 1.500V18c0 .8-.7 1.500-1.500 1.500h-15C3.700 19.500 3 18.800 3 18z"/>',
  terminal: '<rect x="3" y="4.500" width="18" height="15" rx="2"/><path d="M7 9l3 3-3 3M12.500 15H17"/>',
  people: '<circle cx="9" cy="8.500" r="3.500"/><path d="M2.500 19c.5-3.500 3-5 6.500-5s6 1.500 6.500 5M15.500 5.500a3.200 3.200 0 010 6M18 14.500c2 .6 3.200 2 3.500 4.500"/>',
  note: '<path d="M5 3.500h14v11l-6 6H5zM13 20.500v-6h6M8.500 8h7M8.500 11.500h4"/>',
  music: '<circle cx="7" cy="17.500" r="2.500"/><circle cx="17" cy="15.500" r="2.500"/><path d="M9.500 17.500V6l10-2v11.500"/>',
  sliders: '<path d="M4 7h8M16 7h4M4 12h2M10 12h10M4 17h9M17 17h3"/><circle cx="14" cy="7" r="2"/><circle cx="8" cy="12" r="2"/><circle cx="15" cy="17" r="2"/>',
  keys: '<circle cx="7.500" cy="8" r="3.500"/><circle cx="7.500" cy="16" r="3.500"/><path d="M11 8h10v3M17 8v2.500M11 16h10v3M17 16v2.500"/>',
  triangle: '<path d="M4 19L14 4l6 15zM14 4l-3 15"/>',
  left: '<rect x="3" y="5" width="18" height="14" rx="2"/><path d="M12 5v14M9 9.500L6.500 12 9 14.500"/>',
  right: '<rect x="3" y="5" width="18" height="14" rx="2"/><path d="M12 5v14M15 9.500l2.500 2.500-2.500 2.500"/>',
  maximize: '<path d="M4 9V4h5M15 4h5v5M20 15v5h-5M9 20H4v-5"/>',
  monitor: '<rect x="3" y="4" width="18" height="12.500" rx="2"/><path d="M12 16.500V20M8 20h8"/><circle cx="12" cy="10.200" r="1.800"/>',
  grid: '<rect x="3.500" y="4" width="9" height="16" rx="1.500"/><rect x="15.500" y="4" width="5" height="6.500" rx="1.500"/><rect x="15.500" y="13.500" width="5" height="6.500" rx="1.500"/>',
  more: '<circle cx="5.500" cy="12" r="1.300"/><circle cx="12" cy="12" r="1.300"/><circle cx="18.500" cy="12" r="1.300"/>',
  square: '<rect x="4.500" y="4.500" width="15" height="15" rx="3"/>'
};

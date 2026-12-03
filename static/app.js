'use strict';
const POINTS_ZOOM = 6;      // at or above this zoom, also draw individual events
const REPORTS_SHOWN = 100;  // /api/events returns up to 1000, newest first
const LIVE_MS = 60e3;       // re-pull the view this often (server.py collects new data every 5 minutes)
// Every report has a topic (what happened) and an evidence level (how we know); both lists come from /api/meta.
const TOPIC_CHIP = { disaster: 'Hazards', conflict: 'Conflict', unrest: 'Unrest', crime: 'Crime', health: 'Health',
                     politics: 'Elections', mobility: 'Traffic', news: 'News' };

const icon = (name, cls = '') => {
  const s = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
  s.setAttribute('aria-hidden', 'true'); if (cls) s.setAttribute('class', cls);
  const u = document.createElementNS('http://www.w3.org/2000/svg', 'use');
  u.setAttribute('href', `#i-${name}`); s.append(u);
  return s;
};
const topicOf = id => id.split('.')[0];
const color = id => token(`--t-${topicOf(id)}`);

// ---- topic icons: one drawn SVG per topic, cached so every marker reuses the same icon object.
// Add one line per new topic; any category filed under that topic inherits it automatically.
// Every icon shares one viewBox, one stroke weight and one line style: clean, purposeful,
// handcrafted line art instead of system emoji.
const ICON_ASSETS = {
  disaster:   '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" xmlns="http://www.w3.org/2000/svg"><path d="M12 2 L4 22 L20 22 Z"/><path d="M12 6 L12 10 M10 8 L14 8 M11 7 L13 7"/></svg>',
  conflict:   '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" xmlns="http://www.w3.org/2000/svg"><path d="M12 2 L2 8 L2 22 L12 18 L22 22 L22 8 Z"/><path d="M12 8 L12 14 M10 10 L14 10"/></svg>',
  unrest:     '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" xmlns="http://www.w3.org/2000/svg"><path d="M18 14 L20 10 L16 8 L14 12 L12 8 L10 12 L8 14 L10 18 L14 18 Z"/><path d="M14 18 L14 22"/></svg>',
  crime:      '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" xmlns="http://www.w3.org/2000/svg"><circle cx="8" cy="12" r="2"/><circle cx="16" cy="12" r="2"/><path d="M10 10 L14 10 M10 14 L14 14"/><line x1="8" y1="8" x2="16" y2="8"/><line x1="8" y1="16" x2="16" y2="16"/></svg>',
  health:     '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" xmlns="http://www.w3.org/2000/svg"><circle cx="12" cy="12" r="4"/><path d="M12 8 L12 4 M12 16 L12 20 M8 12 L4 12 M16 12 L20 12"/></svg>',
  politics:   '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" xmlns="http://www.w3.org/2000/svg"><rect x="5" y="5" width="14" height="14" rx="1"/><polyline points="10,8 12,12 16,8"/></svg>',
  mobility:   '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" xmlns="http://www.w3.org/2000/svg"><rect x="10" y="4" width="4" height="16" rx="1"/><circle cx="12" cy="8" r="1.5"/><circle cx="12" cy="12" r="1.5"/><circle cx="12" cy="16" r="1.5"/></svg>',
  news:       '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" xmlns="http://www.w3.org/2000/svg"><rect x="6" y="4" width="12" height="16" rx="1"/><path d="M6 8 L18 8 M6 11 L18 11 M6 14 L14 14"/></svg>',
  social:     '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" xmlns="http://www.w3.org/2000/svg"><path d="M4 8 L16 8 L20 12 L16 16 L4 16 Z"/><path d="M8 12 L12 12 M10 10 L10 14 M14 10 L14 14"/></svg>',
};
const iconCache = new Map();  // topic -> L.divIcon (built once, reused for every marker)
const MAX_POINTS = 300;       // guard against flooding the DOM at city zoom
function topicIcon(topic) {
  let icon = iconCache.get(topic);
  if (!icon) {
    const markup = ICON_ASSETS[topic] || ICON_ASSETS.news;
    icon = L.divIcon({
      className: 'cat-icon cat-icon-' + topic,
      html: '<span class="icon-mark" style="color:var(--t-' + topic + ');">' + markup + '</span>',
      iconSize: [26, 26], iconAnchor: [13, 13], popupAnchor: [0, -13],
    });
    iconCache.set(topic, icon);
  }
  return icon;
}
const phone = matchMedia('(max-width: 640px)');
const labels = {}, evLabels = {};
let topics = [], evidence = [], counts = {};  // counts: category -> {evidence: n} in the selected range
let dataFirst = null;

// ---- zoom animation: in glides and settles softly, out eases at both ends. Durations match app.css.
const ZOOM_MS = { in: 450, out: 380 };
// Leaflet 1.9.4's _animateZoom, unchanged except that it ends after our longer CSS transition, not a fixed 250 ms.
L.Map.include({
  _animateZoom(center, zoom, startAnim, noUpdate) {
    if (!this._mapPane) return;
    if (startAnim) {
      this._animatingZoom = true;
      this._animateToCenter = center;
      this._animateToZoom = zoom;
      this._container.classList.toggle('zooming-out', zoom < this._zoom);
      L.DomUtil.addClass(this._mapPane, 'leaflet-zoom-anim');
    }
    this.fire('zoomanim', { center, zoom, noUpdate });
    if (!this._tempFireZoomEvent) this._tempFireZoomEvent = this._zoom !== this._animateToZoom;
    const ms = ZOOM_MS[this._container.classList.contains('zooming-out') ? 'out' : 'in'];
    this._move(this._animateToCenter, this._animateToZoom, undefined, true);
    setTimeout(() => this._onZoomTransitionEnd(), ms + 50);  // fallback for browsers that skip 'transitionend'
  },
});

// ---- map: satellite base, heat, then place labels above the heat, then dots
// The Philippines and its waters (region.py's area, with a margin): panning stops at the edges, and the map never
// zooms out past the level where the whole area fits.
const AREA = L.latLngBounds([0, 110], [28, 140]);
const map = L.map('map', { zoomControl: false, preferCanvas: true, maxBounds: AREA, maxBoundsViscosity: 1 });
map.fitBounds([[4.5, 116.5], [21, 127]]);
const fitArea = () => map.setMinZoom(map.getBoundsZoom(AREA));
fitArea();
map.on('resize', fitArea);
L.control.zoom({ position: 'topright' }).addTo(map);
const ESRI = 'https://server.arcgisonline.com/ArcGIS/rest/services/{style}/MapServer/tile/{z}/{y}/{x}';
const attribution = 'Basemap &copy; Esri, HERE, Garmin, &copy; OpenStreetMap contributors, and the GIS User Community';
const tiles = { maxZoom: 16, noWrap: true, bounds: AREA };
// a dark grey canvas: the heat and dots add light over it (screen blend in app.css)
L.tileLayer(ESRI, { ...tiles, style: 'Canvas/World_Dark_Gray_Base', attribution }).addTo(map);
map.createPane('labels').style.zIndex = 450;  // above the heat canvas (overlay pane, 400), below markers (600)
L.tileLayer(ESRI, { ...tiles, style: 'Canvas/World_Dark_Gray_Reference', pane: 'labels' }).addTo(map);

// The heat is drawn in six hard-edged bands, the same six as the scale strip.
$('scale').querySelector('.scale-bands').append(...BANDS.map(c => { const i = el('i'); i.style.background = c; return i; }));
// maxZoom 0 turns off leaflet.heat's zoom scaling: the server already aggregates per zoom.
// max 1.2: a typical cell scores ~0.2 of the busiest one; overlaps add up so dense clusters reach the top band.
const heat = L.heatLayer([], { radius: 16, blur: 12, maxZoom: 0, max: 1.2, minOpacity: 0.08, gradient: BAND_GRADIENT }).addTo(map);
const points = L.layerGroup().addTo(map);

// ---- the graticule: a chart's 5-degree grid, under the heat, so a place keeps its bearings at any zoom
map.createPane('graticule').style.zIndex = 250;  // over the tiles (200), under the heat (400)
const meridians = [], parallels = [];
for (let lng = 110; lng <= 140; lng += 5) meridians.push([[0, lng], [28, lng]]);
for (let lat = 0; lat <= 25; lat += 5) parallels.push([[lat, 110], [lat, 140]]);
L.polyline([...meridians, ...parallels], { pane: 'graticule', interactive: false, color: token('--ink-3'), weight: 1, opacity: .22 }).addTo(map);

// ---- the lamp: the report under the eye lights its place on the chart, and everything else on the map dims a step
map.createPane('lamp').style.zIndex = 430;  // over the heat, under the place names (450) and the dots and bubbles
const lamp = L.marker([0, 0], { pane: 'lamp', interactive: false, keyboard: false,
                                icon: L.divIcon({ className: 'lamp', html: '<i></i>', iconSize: [280, 280] }) });
let popupOpen = false;  // set by the popupopen/popupclose handlers below
const lampOn = at => { lamp.setLatLng(at).addTo(map); document.body.classList.add('lamp-on'); };
// with a popup open the lamp goes back to the popup's place (lamp.home) instead of out
const lampOff = () => { if (popupOpen) { lamp.setLatLng(lamp.home); return; } lamp.remove(); document.body.classList.remove('lamp-on'); };

// ---- count bubbles: real event counts per area, so a longer time range shows bigger numbers (the heat is relative)
const BUBBLE_PX = 90;  // heat cells within the same 90px screen square merge into one bubble
const BUBBLES_LABELLED = 10;  // the busiest areas in view that show their count
const bubbles = L.layerGroup().addTo(map);
const compact = new Intl.NumberFormat(undefined, { notation: 'compact', maximumFractionDigits: 1 });
function drawBubbles(cells) {
  bubbles.clearLayers();
  const z = map.getZoom(), bins = new Map();
  for (const [lat, lng, n] of cells) {
    // shortcut: fixed grid, so two bubbles either side of a square edge can overlap; switch to distance merging if that bothers
    const p = map.project([lat, lng], z), k = `${Math.floor(p.x / BUBBLE_PX)},${Math.floor(p.y / BUBBLE_PX)}`;
    if (!bins.has(k)) bins.set(k, { n: 0, x: 0, y: 0 });
    const b = bins.get(k);
    b.n += n; b.x += p.x * n; b.y += p.y * n;  // count-weighted centre: the bubble sits on the busiest part
  }
  // only the busiest areas get a number; the rest are small marks with the count on hover, so place names stay readable
  // areas under the desktop panel don't take one of the labels
  const box = map.getContainer().getBoundingClientRect(), panel = phone.matches ? null : $('panel').getBoundingClientRect();
  const hidden = at => {
    if (!panel) return false;
    const p = map.latLngToContainerPoint(at), x = box.left + p.x, y = box.top + p.y;
    return x >= panel.left && x <= panel.right && y >= panel.top && y <= panel.bottom;
  };
  let labelled = 0;
  [...bins.values()].sort((a, b) => b.n - a.n).forEach(b => {
    const at = map.unproject([b.x / b.n, b.y / b.n], z);
    const top = labelled < BUBBLES_LABELLED && !hidden(at);
    if (top) labelled++;
    const size = top ? Math.round(22 + 5 * Math.log10(b.n)) : 12;
    L.marker(at, { title: `${b.n.toLocaleString()} events. Select to zoom in.`, alt: `${b.n} events`, zIndexOffset: top ? 1000 : 0,
                   icon: L.divIcon({ className: top ? 'bubble num' : 'bubble minor', html: top ? compact.format(b.n) : '', iconSize: [size, size] }) })
      .on('click', () => map.setView(at, Math.min(z + 2, POINTS_ZOOM)))
      .addTo(bubbles);
  });
}

// ---- panel: sidebar on desktop (folds to its header); on phones a bottom sheet at three heights:
// peek (header and the newest report, the start), half (filters and feed), full (room to edit layers)
const SHEETS = ['peek', 'half', 'full'];
const sheet = () => $('panel').dataset.sheet;
function setSheet(s) {
  $('panel').dataset.sheet = document.body.dataset.sheet = s;
  $('toggle').setAttribute('aria-expanded', String(s !== 'peek'));
}
function setCollapsed(c) {
  if (phone.matches) return setSheet(c ? 'peek' : 'half');
  $('panel').classList.toggle('collapsed', c);
  $('toggle').setAttribute('aria-expanded', String(!c));
}
$('toggle').addEventListener('click', () =>
  setCollapsed(phone.matches ? sheet() !== 'peek' : !$('panel').classList.contains('collapsed')));
setCollapsed(phone.matches);
// crossing the phone width (a rotated tablet, a resized window): drop the other layout's fold, which would hide the feed
phone.addEventListener('change', () => { $('panel').classList.remove('collapsed'); setCollapsed(phone.matches); });
// swipe the sheet's header up or down to change its height; a short touch is left to the buttons in it
let dragFrom = null;
$('panel').querySelector('.bar').addEventListener('pointerdown', e => { if (phone.matches) dragFrom = e.clientY; });
addEventListener('pointerup', e => {
  if (dragFrom === null) return;
  const dy = e.clientY - dragFrom, i = SHEETS.indexOf(sheet());
  dragFrom = null;
  if (Math.abs(dy) > 40) setSheet(SHEETS[Math.max(0, Math.min(2, i + (dy < 0 ? 1 : -1)))]);
});
$('feed-title').addEventListener('click', () => { if (phone.matches && sheet() === 'peek') setSheet('half'); });
// keep the map's bottom controls and attribution above the sheet
new ResizeObserver(() => document.documentElement.style.setProperty('--sheet', `${$('panel').offsetHeight}px`)).observe($('panel'));

// ---- time range. The date inputs are days in this browser's time zone; the server is told the offset.
// days: 1, 7, 30, 'all', or 'custom' (the date inputs show only for custom).
// 1 is the last 24 hours: yesterday and today, cut to 24 h by the server (hours=24), so it is never "since midnight".
const startFor = (days, end) => day(new Date(end - Math.max(1, days - 1) * 864e5));
const rangeParams = () => {
  const q = { start: $('start').value, end: $('end').value, tz: tzParam() };
  const quick = document.querySelector('[data-days][aria-pressed="true"]');
  return quick && quick.dataset.days === '1' ? { ...q, hours: '24' } : q;
};
function syncDates(days) {
  $('end').min = $('start').value;
  $('start').max = $('end').value;
  document.querySelectorAll('[data-days]').forEach(b => b.setAttribute('aria-pressed', String(b.dataset.days === String(days))));
  $('dates').hidden = days !== 'custom';
  refresh();
}
function setRange(days) {
  const end = new Date();
  $('end').value = day(end);
  $('start').value = days !== 'all' ? startFor(days, end) : dataFirst ? day(utc(dataFirst)) : day(end);
  syncDates(days);
}

// ---- times: stored in UTC, shown in local time at the precision the source has
const fmtExact = new Intl.DateTimeFormat(undefined, { dateStyle: 'medium', timeStyle: 'short' });
const fmtDay = new Intl.DateTimeFormat(undefined, { dateStyle: 'medium' });
const KIND = { occurred: 'Happened', observed: 'Last observed', detected: 'Detected', issued: 'Issued',
               reported: 'Reported', published: 'Published', posted: 'Posted' };
const LOCATED = { point: 'Exact location from the source', area: 'Centre of the area the source gives',
                  name: 'Approximate: a city named in the text' };
function when(e) {
  const d = utc(e.event_time);
  if (e.time_precision === 'week') return `Week of ${fmtDay.format(d)}`;
  return e.time_precision === 'day' ? `${fmtDay.format(d)} (time not given)` : fmtExact.format(d);
}
const rel = new Intl.RelativeTimeFormat(undefined, { numeric: 'auto', style: 'short' });
function since(e) {
  const h = (utc(e.event_time) - Date.now()) / 36e5;
  if (e.time_precision !== 'exact') return Math.abs(h) < 24 * 30 ? rel.format(Math.round(h / 24), 'day') : fmtDay.format(utc(e.event_time));
  if (Math.abs(h) < 1) return rel.format(Math.round(h * 60), 'minute');
  if (Math.abs(h) < 24) return rel.format(Math.round(h), 'hour');
  return Math.abs(h) < 24 * 60 ? rel.format(Math.round(h / 24), 'day') : fmtDay.format(utc(e.event_time));
}

// ---- popups and the reports list. Built with textContent: every field comes from outside feeds.
function sourceLink(e) {
  if (!/^https?:\/\//.test(e.url || '')) return null;
  const label = { reported: 'Open the article', published: 'Open the article', posted: 'Open the post' }[e.time_kind]
                || `Open on ${sourceInfo(e.source)[0]}`;
  return el('a', { className: 'pop-link', href: e.url, target: '_blank', rel: 'noopener noreferrer' }, label, icon('external'));
}
function row(label, value, cls = '') {
  return value ? el('div', { className: `pop-row ${cls}` }, el('dt', { textContent: label }), el('dd', { textContent: value })) : null;
}
function popup(e) {
  const chips = el('div', { className: 'pop-chips' }, el('span', { className: 'chip cat', textContent: labels[e.category] }));
  chips.firstChild.style.setProperty('--c', color(e.category));
  chips.append(el('span', { className: 'chip', textContent: evLabels[e.evidence] || e.evidence }));
  if (e.severity) chips.append(el('span', { className: 'chip', textContent: e.severity }));
  if (e.deaths) chips.append(el('span', { className: 'chip danger', textContent: `${e.deaths.toLocaleString()} killed` }));
  if (e.located === 'name') chips.append(el('span', { className: 'chip muted', textContent: 'Approximate place' }));
  if (e.sources > 1) chips.append(el('span', { className: 'chip', textContent: `Carried by ${e.sources} sources` }));
  const where = [e.place, e.country && !(e.place || '').endsWith(e.country) ? e.country : null].filter(Boolean).join(', ');
  const rows = el('dl', { className: 'pop-rows' }, ...[
    row(KIND[e.time_kind] || 'Time', `${when(e)} · ${since(e)}`),
    e.reported_time && e.reported_time !== e.event_time ? row('Reported', fmtExact.format(utc(e.reported_time))) : null,
    row('Where', where),
    row('Involved', e.actors),
    row('Location', LOCATED[e.located]),
  ].filter(Boolean));
  const div = el('div', { className: 'pop' }, el('p', { className: 'pop-title', textContent: e.title || labels[e.category] }), chips, rows);
  if (e.detail) div.append(el('p', { className: 'pop-detail', textContent: e.detail }));
  div.append(el('p', { className: 'pop-meta' }, `${sourceName(e)} · `, el('span', { className: 'num', textContent: `${e.event_time} UTC` })));
  const link = sourceLink(e);
  if (link) div.append(link);
  return div;
}

// outlet feeds are stored as "rss-<key>"; the outlet's own name is in actors
const sourceName = e => e.source.startsWith('rss-') ? e.actors || 'News feed' : sourceInfo(e.source)[0];
// popups open clear of what covers the map: on desktop the rail and the reports sit beside it; on phones the filter
// strip and the reports sheet float over it
const popupOpts = () => phone.matches
  ? { maxHeight: Math.round(innerHeight * .4), autoPanPaddingTopLeft: [10, 110], autoPanPaddingBottomRight: [10, $('panel').offsetHeight + 10] }
  : { autoPanPaddingTopLeft: [24, 24], autoPanPaddingBottomRight: [24, 24] };
const zulu = e => e.time_precision === 'exact' ? `${e.event_time.slice(11, 16)}Z` : e.event_time.slice(5, 10).replace('-', '/');
const keyOf = e => e.url || `${e.title}${e.lat}${e.lng}`;
let shownKeys = new Set(), shownNewest = '';
function renderReports(all, live) {
  // one row per story (the server groups outlets carrying the same report), and GDELT often codes one article as
  // several events: list it once
  const seen = new Set();
  const evs = all.filter(e => {
    const k = keyOf(e), s = e.story ?? k;
    const fresh = !seen.has(k) && !seen.has(s);
    seen.add(k).add(s);
    return fresh;
  });
  // NEW = arrived since the previous live refresh; a filter or map change starts a fresh baseline
  const isNew = e => live && !shownKeys.has(keyOf(e)) && e.event_time > shownNewest;
  const list = $('reports');
  let arrived = false;
  list.replaceChildren();
  const n = Math.min(evs.length, REPORTS_SHOWN);
  // the server sends at most 1000 (before the article dedup above): a full answer means there are more
  $('reports-badge').textContent = evs.length ? (all.length >= 1000 ? '1k+' : evs.length.toLocaleString()) : '';
  $('reports-count').textContent = evs.length > n ? `Showing the newest ${n}.` : '';
  if (!evs.length) list.append(el('li', { className: 'empty-note', textContent: 'No reports in this view. Zoom out, widen the time range or turn on more layers.' }));
  for (const e of evs.slice(0, n)) {
    const kind = el('span', { className: 'kind', textContent: labels[e.category] });
    kind.style.setProperty('--c', color(e.category));
    const slug = el('span', { className: 'slug' }, el('span', { className: 'dateline', textContent: dateline(e) }), ' · ', kind);
    const line = el('span', { className: 'line' },
                    el('time', { className: 'num', textContent: `${zulu(e)} · ${since(e)}`, title: when(e) }),
                    el('span', { className: 'sourcing' }, evMark(e.evidence, color(e.category)), `${evLabels[e.evidence] || e.evidence} · ${sourceName(e)}`));
    if (isNew(e)) { slug.prepend(el('span', { className: 'tag new', textContent: 'New' })); arrived = true; }
    if (e.deaths) line.append(el('span', { className: 'tag danger', textContent: `${e.deaths} killed` }));
    if (e.sources > 1) line.append(el('span', { className: 'tag', textContent: `${e.sources} sources`, title: 'Outlets, posters or feeds carrying this story' }));
    if (e.located === 'name') line.append(el('span', { className: 'tag', textContent: 'Approx. place', title: LOCATED.name }));
    const b = el('button', { type: 'button', className: 'report' }, slug, el('b', { className: 'headline', textContent: e.title || labels[e.category] }), line);
    b.addEventListener('pointerenter', () => lampOn([e.lat, e.lng]));
    b.addEventListener('focus', () => lampOn([e.lat, e.lng]));
    b.addEventListener('pointerleave', lampOff);
    b.addEventListener('blur', lampOff);
    b.addEventListener('click', () => {
      if (phone.matches) setCollapsed(true);
      // open once the flight lands: auto-pan is skipped mid-flight, which left popups under the filter sheet
      map.once('moveend', () => L.popup(popupOpts()).setLatLng([e.lat, e.lng]).setContent(popup(e)).openOn(map));
      map.flyTo([e.lat, e.lng], Math.max(map.getZoom(), 10));
    });
    list.append(el('li', {}, b));
  }
  if (arrived) {  // restart the one-shot pulse on the Live chip
    $('live').classList.remove('arrived'); void $('live').offsetWidth; $('live').classList.add('arrived');
  }
  shownKeys = new Set(evs.map(keyOf));
  shownNewest = evs.length ? evs[0].event_time : shownNewest;
}

// ---- loading
let seq = 0, timer;
function refresh() { clearTimeout(timer); timer = setTimeout(load, 250); }  // debounce pans and clicks
const setStatus = (text, error = false) => { $('status').textContent = text; $('status').classList.toggle('error', error); };

// Layer counts follow the selected dates. Re-fetched when the range changes, and on every live tick.
let countsFor = '';
function updateCounts(force) {
  const q = new URLSearchParams(rangeParams());
  if (!force && String(q) === countsFor) return;
  countsFor = String(q);
  getJSON('/api/meta?' + q).then(m => {
    if (String(q) !== countsFor) return;  // the range changed again meanwhile
    for (const c of m.categories) counts[c.id] = c.evidence;
    updateSummary();
    if (m.last) showUpdated(m);
  }).catch(() => {});
}

async function load(live = false) {
  // the border's fitBounds can fire moveend before /api/meta built the layers: loading then flashed "No topics selected"
  if (!document.querySelector('#cats input')) return;
  const cats = [...document.querySelectorAll('#cats input:checked')].map(i => i.value), evs = evidenceOn();
  updateSummary();
  const id = ++seq;
  showHistory();
  updateCounts(live);
  if (!cats.length || !evs.length) {
    heat.setLatLngs([]); points.clearLayers(); bubbles.clearLayers();
    setStatus(cats.length ? 'No evidence level selected' : 'No topics selected'); $('hint').textContent = '';
    renderReports([], false);
    return;
  }
  const q = new URLSearchParams({ ...rangeParams(), categories: cats.join(','), evidence: evs.join(','),
                                  bbox: map.getBounds().toBBoxString(), zoom: Math.round(map.getZoom()) });  // mid-flight zooms are fractional; the server wants a whole level
  const showPoints = map.getZoom() >= POINTS_ZOOM;
  $('panel').classList.add('loading');
  try {
    const [cells, found] = await Promise.all([getJSON('/api/heatmap?' + q), getJSON('/api/events?' + q)]);
    if (id !== seq) return;  // a newer request superseded this one
    const max = Math.log1p(cells.reduce((m, c) => Math.max(m, c[2]), 1));
    heat.setLatLngs(cells.map(([lat, lng, n]) => [lat, lng, Math.log1p(n) / max]));
    drawBubbles(showPoints ? [] : cells);  // close in, single-event dots take over
    renderReports(found, live);
    points.clearLayers();
    let omitted = 0;
    for (const e of showPoints ? found : []) {
      if (points.getLayers().length >= MAX_POINTS) { omitted++; continue; }
      L.marker([e.lat, e.lng], { icon: topicIcon(topicOf(e.category)) })
        .bindPopup(() => popup(e), popupOpts())
        .on('mouseover', () => lampOn([e.lat, e.lng])).on('mouseout', lampOff).addTo(points);
    }
    const total = cells.reduce((s, c) => s + c[2], 0);
    setStatus(`${total.toLocaleString()} events in view`);
    $('hint').textContent = showPoints ? `${found.length.toLocaleString()} newest drawn as topic icons${omitted ? ' (' + omitted + ' more out of view)' : ''}. Select one for details.`
                                       : 'Numbers count events in the busiest areas; hover a small mark for its count. Zoom in to see single events.';
  } catch (err) {
    if (id === seq) setStatus(`Could not load data: ${err.message || err}. Is server.py running?`, true);
  } finally {
    if (id === seq) $('panel').classList.remove('loading');
  }
}


// ---- sources and history: what the server is collecting, from /api/status
const SOURCES = {
  usgs: ['USGS earthquakes', 'Earthquakes M2.5+ in and around the Philippines'],
  emsc: ['EMSC earthquakes', 'Quakes USGS does not list'],
  alerthub: ['IFRC Alert Hub', 'Severe and extreme official warnings, PAGASA among them'],
  acled: ['ACLED', 'Battles, explosions, violence against civilians, protests, riots (free account)'],
  eonet: ['NASA EONET', 'Wildfires, storms, floods, volcanoes'],
  firms: ['NASA FIRMS', 'Satellite fire hotspots, last 24 h'],
  gdacs: ['GDACS', 'UN/EU disaster alerts: typhoons, floods, volcanoes'],
  gvp: ['Smithsonian GVP', 'Weekly volcanic activity reports: Taal, Mayon, Kanlaon…'],
  gdelt: ['GDELT news events', 'Protests, clashes, assaults, arrests, coded from the news'],
  'google-news': ['Google News', 'Philippines edition: top stories, national news and crisis searches'],
  'news-feeds': ['Outlet RSS', 'Rappler, Inquirer, GMA, Philstar, Manila Times, MindaNews, Interaksyon, Bombo Radyo'],
  mastodon: ['Mastodon', 'Public posts tagged #earthquake, #protest, #shooting…'],
  bluesky: ['Bluesky', 'Post search'],
  reddit: ['Reddit', 'Post search (needs a free app id)'],
  telegram: ['Telegram', 'Public channels you list'],
  facebook: ['Facebook', 'Pages you list, as RSS feeds from a bridge'],
  instagram: ['Instagram', 'Accounts you list, as RSS feeds from a bridge'],
  'instagram-api': ['Instagram (Graph API)', 'Business and creator accounts you list'],
  collector: ['Collector', 'Background collection'],
};
const sourceInfo = name => SOURCES[name] || [name, ''];
const SOCIAL_JOBS = ['mastodon', 'bluesky', 'reddit', 'telegram', 'facebook', 'instagram', 'instagram-api'];
const jobEvidence = n => n === 'gdelt' ? 'coded' : ['google-news', 'news-feeds'].includes(n) ? 'headline'
  : SOCIAL_JOBS.includes(n) ? 'social' : 'official';
const HISTORY_LABELS = { usgs: 'earthquakes', eonet: 'NASA events', 'google-news': 'headlines', acled: 'ACLED conflict events' };
let acledCredited = false;  // ACLED's terms ask for a credit on the map itself
let status = null, historyDone = -1, lastHistoryRefresh = 0, wasPulling = false;

function renderSources(st) {
  if (!acledCredited && ((st.sources || {}).acled || {}).state === 'ok') {  // no sources when not collecting
    acledCredited = true;
    map.attributionControl.addAttribution('Conflict data: <a href="https://acleddata.com/">ACLED</a> (Armed Conflict Location &amp; Event Data)');
  }
  const list = $('sources');
  list.replaceChildren();
  if (!st.collecting) {
    $('sources-note').replaceChildren('The server is not collecting (started with --no-collect). Run ',
                                      el('code', { textContent: 'python ingest.py' }), ' to pull data.');
    $('sources-badge').textContent = 'off';
    $('sources-btn').dataset.state = 'off';
    $('sources-btn').setAttribute('aria-label', 'Sources: not collecting');
    return;
  }
  const live = st.live.running ? 'Pulling now.' : st.live.next_at ? `Next pull at ${st.live.next_at.slice(11, 16)} UTC.` : '';
  $('sources-note').textContent = `Sources are pulled every ${st.every_min} min while the server runs: earthquakes every 2 min, fire hotspots and volcano reports less often. Delay is the median time from event to map, for each source's newest pull. ${live}`;
  const names = [...new Set([...Object.keys(SOURCES).filter(n => n !== 'collector'), ...Object.keys(st.sources)])]
    .filter(n => n !== 'collector' || st.sources.collector.state === 'failed');
  const on = names.filter(n => (st.sources[n] || {}).state !== 'off');
  const ok = on.filter(n => (st.sources[n] || {}).state === 'ok').length;
  const failed = on.filter(n => (st.sources[n] || {}).state === 'failed').length;
  $('sources-badge').textContent = `${ok}/${on.length}`;
  $('sources-btn').dataset.state = failed ? 'failed' : 'ok';  // the header dot turns red when any source failed
  $('sources-btn').setAttribute('aria-label', `Sources: ${ok} of ${on.length} working${failed ? `, ${failed} failed` : ''}`);
  const evOrder = evidence.map(v => v.id);
  names.sort((a, b) => evOrder.indexOf(jobEvidence(a)) - evOrder.indexOf(jobEvidence(b)));  // stable: keeps the order within a level
  let heading = null;
  for (const name of names) {
    if (jobEvidence(name) !== heading) {
      heading = jobEvidence(name);
      list.append(el('li', { className: 'src-head', textContent: evLabels[heading] || heading }));
    }
    const s = st.sources[name] || { state: 'waiting' };
    const [label, what] = sourceInfo(name);
    const n = s.state === 'running' ? 'pulling…' : s.rows != null ? `${s.rows.toLocaleString()} events` : s.state === 'waiting' ? 'waiting' : '';
    const sub = s.state === 'failed' ? el('small', { className: 'err', textContent: s.error })
      : el('small', { textContent: s.state === 'off' ? `${what}. ${s.error}`
          : `${what}${s.at ? ` · ${s.at.slice(11, 16)} UTC` : ''}${s.delay_min != null ? ` · delay ${delayText(s.delay_min)}` : ''}` });
    const row = el('li', { className: 'src' }, el('span', { className: 'dot' }), el('b', { textContent: label }),
                   el('span', { className: 'n num', textContent: n }), sub);
    row.dataset.state = s.state;
    list.append(row);
  }
}

const delayText = m => m < 120 ? `${m} min` : m < 2880 ? `${Math.round(m / 60)} h` : `${Math.round(m / 1440)} d`;

function showHistory() {
  const box = $('history'), start = $('start').value;
  const old = Boolean(start) && start < day(new Date(Date.now() - 30 * 864e5));
  box.hidden = !old;
  if (!old) return;
  const h = status && status.history;
  const what = status && status.history_sources ? status.history_sources.map(n => HISTORY_LABELS[n] || n).join(', ')
                                                : 'earthquakes, NASA events, headlines';
  if (!status || !status.collecting) {
    $('history-bar').style.width = '0';
    $('history-text').replaceChildren('History is fetched by the server. Start it without --no-collect, or run ',
                                      el('code', { textContent: `python ingest.py --since ${start}` }));
  } else if (h.total && h.done < h.total) {
    $('history-bar').style.width = `${(100 * h.done / h.total).toFixed(1)}%`;
    $('history-text').replaceChildren(`Fetching ${what} back to ${h.since}: ${h.done} of ${h.total} months`,
                                      h.current ? ` · now ${h.current}` : '', '. The map fills in as months arrive.');
  } else {
    $('history-bar').style.width = '100%';
    $('history-text').replaceChildren(
      `History of ${what} is stored for this range${h.failed ? ` (${h.failed} months failed; they retry on the next request)` : ''}. `,
      'News event history is a large download; to add it run ',
      el('code', { textContent: `python ingest.py --since ${start} --history gdelt` }));
  }
}

async function pollStatus() {
  try {
    status = await getJSON('/api/status');
    renderSources(status);
    showHistory();
    const h = status.history || {};
    // as history months land, redraw the map (at most every 8 s) so it fills in while you watch
    if (historyDone !== -1 && h.done !== historyDone && Date.now() - lastHistoryRefresh > 8000 && !popupOpen) {
      lastHistoryRefresh = Date.now();
      load();
    }
    historyDone = h.done;
    // a live pull just ended (the server pulls every feed on start): show its reports now, not at the next 60 s tick
    const pulling = Boolean(status.live && status.live.running);
    if (wasPulling && !pulling && !popupOpen && !document.hidden) { clearTimeout(timer); load(true); }
    wasPulling = pulling;
  } catch { /* keep the last status on screen */ }
  const busy = status && status.collecting && (status.live.running || (status.history.total && status.history.done < status.history.total));
  setTimeout(pollStatus, busy ? 3000 : 15000);
}

// ---- layers: topic chips (what happened), evidence chips (how we know), and the full grid under "Edit"
function dotStyle(e) {
  const c = color(e.category), ground = token('--ground');
  const styles = { official: { radius: 5, weight: 1.5, color: ground, fillColor: c, fillOpacity: .95 },
                   headline: { radius: 5, weight: 2, color: c, fillColor: ground, fillOpacity: .7 },
                   coded: { radius: 5, weight: 2, color: c, dashArray: '3 2', fillColor: c, fillOpacity: .15 },
                   social: { radius: 3.5, weight: 1.5, color: c, fillColor: ground, fillOpacity: .5 } };
  return styles[e.evidence] || styles.official;
}
const numCell = ev => { const n = el('span', { className: 'n num' }); n.dataset.ev = ev; return n; };  // dataset is read-only, so not via el()
const topicInputs = t => [...document.querySelectorAll(`#cats .group[data-topic="${t}"] input`)];
const evidenceOn = () => [...$('echips').children].filter(b => b.getAttribute('aria-pressed') === 'true').map(b => b.dataset.ev);
const countOf = (cat, evs) => evs.reduce((sum, v) => sum + ((counts[cat] || {})[v] || 0), 0);

function layerRow(c) {
  // satellite hotspots outnumber everything else ~50:1, so they start off to keep the other layers readable
  const checked = c.count > 0 && c.id !== 'disaster.fire_hotspot';
  const input = el('input', { type: 'checkbox', value: c.id, checked });
  input.dataset.default = String(checked);
  const only = el('button', { type: 'button', className: 'link only', textContent: 'Only' });
  only.setAttribute('aria-label', `Only ${c.label}`);
  only.addEventListener('click', ev => {
    ev.preventDefault();  // inside the label: don't also toggle this row's checkbox
    document.querySelectorAll('#cats input').forEach(i => { i.checked = i === input; });
    refresh();
  });
  const dot = el('span', { className: 'dot' });
  dot.style.background = color(c.id);
  const name = el('span', { className: 'layer-name' }, input, dot, el('span', { className: 'ellipsis', textContent: c.label, title: c.label }), only);
  return el('label', { className: 'layer grid-row' }, name, ...evidence.map(v => numCell(v.id)));
}

function buildLayers(m) {
  topics = m.topics; evidence = m.evidence;
  for (const v of evidence) evLabels[v.id] = v.label;
  for (const c of m.categories) counts[c.id] = c.evidence;
  // the grid's column heads: the same marks as the evidence chips
  $('cats').append(el('div', { className: 'grid-row grid-heads', ariaHidden: 'true' }, el('span'),
                      ...evidence.map(v => el('span', { title: v.label }, evMark(v.id)))));
  for (const t of topics) {
    // crime has 14 types: start it folded
    const box = el('details', { className: 'group', open: t.id !== 'crime' });
    box.dataset.topic = t.id;
    const dot = el('span', { className: 'dot' });
    dot.style.background = token(`--t-${t.id}`);
    box.append(el('summary', { className: 'group-head grid-row' },
                  el('span', { className: 'layer-name' }, icon('chevron'), dot, el('span', { className: 'group-title', textContent: t.label })),
                  ...evidence.map(v => numCell(v.id))));
    for (const c of m.categories) if (c.topic === t.id) box.append(layerRow(c));
    $('cats').append(box);

    const chipDot = el('span', { className: 'dot' });
    chipDot.style.background = token(`--t-${t.id}`);
    const chip = el('button', { type: 'button', className: 'gchip', title: t.label }, chipDot,
                    el('span', { className: 'label', textContent: t.label }), el('span', { className: 'n num' }));
    chip.dataset.topic = t.id;
    chip.addEventListener('click', () => {  // all on unless already all on, then all off
      const ins = topicInputs(t.id), on = !ins.every(i => i.checked);
      ins.forEach(i => { i.checked = on; });
      refresh();
    });
    $('tchips').append(chip);
  }
  for (const v of evidence) {
    const chip = el('button', { type: 'button', className: 'gchip', title: v.label }, evMark(v.id),
                    el('span', { className: 'label', textContent: v.label }), el('span', { className: 'n num' }));
    chip.dataset.ev = v.id;
    chip.setAttribute('aria-pressed', 'true');
    chip.addEventListener('click', () => {
      chip.setAttribute('aria-pressed', String(chip.getAttribute('aria-pressed') !== 'true'));
      refresh();
    });
    $('echips').append(chip);
  }
}

// ---- views: named starting points; any change by hand makes the view "Custom"
const VIEWS = {
  all: { days: 7 },
  disasters: { days: 1, topics: ['disaster'] },
  verified: { days: 7, evidence: ['official'] },
  security: { days: 7, topics: ['conflict', 'unrest'], evidence: ['official', 'headline'] },
};
const viewCats = v => [...document.querySelectorAll('#cats input')]
  .filter(i => i.dataset.default === 'true' && (!v.topics || v.topics.includes(topicOf(i.value)))).map(i => i.value);
function applyView(name) {
  const v = VIEWS[name], on = new Set(viewCats(v));
  document.querySelectorAll('#cats input').forEach(i => { i.checked = on.has(i.value); });
  for (const b of $('echips').children) b.setAttribute('aria-pressed', String(!v.evidence || v.evidence.includes(b.dataset.ev)));
  setRange(v.days);
}
function currentView() {
  const pressed = document.querySelector('[data-days][aria-pressed="true"]');
  const cats = [...document.querySelectorAll('#cats input:checked')].map(i => i.value).sort().join();
  const evs = evidenceOn().join();
  return Object.keys(VIEWS).find(name => {
    const v = VIEWS[name];
    return pressed && pressed.dataset.days === String(v.days) && viewCats(v).sort().join() === cats
      && (v.evidence ? evidence.map(x => x.id).filter(x => v.evidence.includes(x)) : evidence.map(x => x.id)).join() === evs;
  }) || '';
}

// One line saying what the map shows, so the feed never hides the filters behind it.
function rangeText() {
  const quick = document.querySelector('[data-days][aria-pressed="true"]');
  if (quick && quick.dataset.days !== 'custom') return quick.dataset.days === 'all' ? 'All stored data' : quick.textContent;
  const s = $('start').value, e = $('end').value;
  if (!s) return '';
  const f = v => fmtDay.format(new Date(`${v}T12:00`));
  return s === e ? f(s) : `${f(s)} – ${f(e)}`;
}
const EV_SHORT = { official: 'official', headline: 'headlines', coded: 'coded news', social: 'posts' };
function updateSummary() {
  const inputs = [...document.querySelectorAll('#cats input')];
  if (!inputs.length) return;
  const evs = evidenceOn(), all = evidence.map(v => v.id);
  for (const chip of $('tchips').children) {
    const ins = topicInputs(chip.dataset.topic), on = ins.filter(i => i.checked);
    chip.setAttribute('aria-pressed', on.length === 0 ? 'false' : on.length === ins.length ? 'true' : 'mixed');
    chip.querySelector('.n').textContent = on.length && evs.length ? compact.format(on.reduce((s, i) => s + countOf(i.value, evs), 0)) : '';
  }
  const checked = inputs.filter(i => i.checked).map(i => i.value);
  for (const chip of $('echips').children) {
    chip.querySelector('.n').textContent = compact.format(checked.reduce((s, c) => s + countOf(c, [chip.dataset.ev]), 0));
  }
  // the grid: every cell keeps its count; cells outside the filter dim
  for (const row of document.querySelectorAll('#cats .layer')) {
    const input = row.querySelector('input'), c = input.value;
    row.classList.toggle('empty', !countOf(c, all));
    for (const cell of row.querySelectorAll('.n')) {
      const n = (counts[c] || {})[cell.dataset.ev] || 0;
      cell.textContent = n ? compact.format(n) : '·';
      cell.classList.toggle('off', !input.checked || !evs.includes(cell.dataset.ev));
    }
  }
  for (const box of document.querySelectorAll('#cats .group')) {
    const ins = topicInputs(box.dataset.topic);
    for (const cell of box.querySelector('summary').querySelectorAll('.n')) {
      const n = ins.reduce((s, i) => s + ((counts[i.value] || {})[cell.dataset.ev] || 0), 0);
      cell.textContent = n ? compact.format(n) : '·';
      cell.classList.toggle('off', !evs.includes(cell.dataset.ev));
    }
  }
  // empty layers (no events in the range) are not worth naming as "off"
  const live = inputs.filter(i => countOf(i.value, all));
  const off = live.filter(i => !i.checked);
  // whole topics on or off (a view like "Conflict and unrest"): name the topics, not a count of types
  const topicState = topics.map(t => { const ins = topicInputs(t.id).filter(i => countOf(i.value, all));
                                       return [t, ins.length && ins.every(i => i.checked), ins.every(i => !i.checked)]; });
  const wholeOn = topicState.filter(([, on]) => on).map(([t]) => TOPIC_CHIP[t.id].toLowerCase());
  const whole = topicState.every(([, on, offAll]) => on || offAll) && wholeOn.length && wholeOn.length <= 2;
  const what = off.length === 0 ? 'all topics'
    : off.length === live.length ? 'no topics'
    : whole ? `${wholeOn.join(', ')} only`
    : off.length <= 2 ? `${off.map(i => labels[i.value]).join(', ')} off`
    : `${live.length - off.length} of ${live.length} types`;
  const evOff = all.filter(v => !evs.includes(v));
  const how = evOff.length === 0 ? '' : evs.length === 0 ? 'no evidence' : evs.length === 1 ? `${EV_SHORT[evs[0]]} only`
    : `${evOff.map(v => EV_SHORT[v]).join(', ')} off`;
  $('summary').textContent = [rangeText(), what, how].filter(Boolean).join(' · ');
  const view = currentView();
  $('view').value = view;
  $('reset').hidden = view === 'all';
}

function showUpdated(m) {
  dataFirst = m.first;
  $('updated').replaceChildren('Stored data ', el('span', { className: 'num', textContent: `${fmtDay.format(utc(m.first))} → ${fmtExact.format(utc(m.last))}` }),
                              ` · times in your time zone (${Intl.DateTimeFormat().resolvedOptions().timeZone})`);
}

getJSON('/api/meta').then(m => {
  for (const c of m.categories) labels[c.id] = c.label;
  buildLayers(m);
  if (!m.last) { setStatus('No data yet: the server is collecting it now (see Sources).'); applyView('all'); return; }
  showUpdated(m);
  applyView('all');
}).catch(err => setStatus(`Could not load data: ${err.message || err}. Is server.py running?`, true))
  .finally(pollStatus);

$('cats').addEventListener('change', refresh);
$('start').addEventListener('change', () => syncDates('custom'));
$('end').addEventListener('change', () => syncDates('custom'));
document.querySelectorAll('[data-days]').forEach(b => b.addEventListener('click', () => {
  const d = b.dataset.days;
  if (d === 'custom') { syncDates('custom'); $('start').focus(); }  // keeps the current dates, shows the inputs
  else setRange(d === 'all' ? 'all' : +d);
}));
$('edit-layers').addEventListener('click', () => {
  const open = $('cats').hidden;
  $('cats').hidden = !open;
  $('panel').classList.toggle('editing', open);  // the grid takes the feed's room until Done
  $('edit-layers').setAttribute('aria-expanded', String(open));
  $('edit-layers').textContent = open ? 'Done' : 'Edit types';
});
$('reset').addEventListener('click', () => applyView('all'));
$('view').addEventListener('change', () => { if ($('view').value) applyView($('view').value); });
// Escape closes the Edit grid, as Done does
addEventListener('keydown', e => { if (e.key === 'Escape' && !$('cats').hidden) { $('edit-layers').click(); $('edit-layers').focus(); } });
// A dot's popup pans the map clear of the panels; reloading then would redraw the dots and close that popup.
// So a move with a popup open reloads once the popup closes.
let movedUnderPopup = false;
map.on('moveend', () => { if (popupOpen) movedUnderPopup = true; else refresh(); });

// ---- the Philippines: its border outlined and framed clear of the panel, and its status counted
Places.load().then(f => {
  L.geoJSON(f, { interactive: false, style: { color: token('--ink-2'), weight: 1.5, dashArray: '5 4', fill: false } }).addTo(map);
  const panel = $('panel').getBoundingClientRect();
  map.fitBounds(Places.bounds(f), phone.matches ? { paddingTopLeft: [16, 16], paddingBottomRight: [16, panel.height + 16] }
                                                 : { padding: [32, 32] });
  countryStatus(f);
  // counted once, "Today" went stale on a page left open (and wrong after midnight): recount every 5 minutes
  setInterval(() => { if (!document.hidden) countryStatus(f); }, 5 * LIVE_MS);
});

// ---- live: re-pull the view and the layer counts on a timer
const setLive = () => { $('live').dataset.state = popupOpen || document.hidden ? 'paused' : 'live';
                        $('live').textContent = popupOpen ? 'Paused' : 'Live'; };
// body.popup-open: on phones the scale strip steps aside so it can't cover the popup
map.on('popupopen', ev => { popupOpen = true; setLive(); document.body.classList.add('popup-open'); lamp.home = ev.popup.getLatLng(); lampOn(lamp.home); })
   .on('popupclose', () => {
     popupOpen = false; setLive(); document.body.classList.remove('popup-open'); lampOff();
     if (movedUnderPopup) { movedUnderPopup = false; refresh(); }
   });
document.addEventListener('visibilitychange', setLive);
setInterval(() => {
  if (document.hidden || popupOpen || !$('start').value) return;  // redrawing dots would close the popup being read
  const quick = document.querySelector('[data-days][aria-pressed="true"]');
  if (quick && !['all', 'custom'].includes(quick.dataset.days)) {  // a quick range keeps following the clock past midnight
    const end = new Date();
    $('end').value = day(end);
    $('start').value = startFor(+quick.dataset.days, end);
  }
  clearTimeout(timer);
  load(true);
}, LIVE_MS);


// ---- the Philippines' status: how much is being reported inside its border, the last 7 days, day by day and by topic.
// Heat cells over its box at a fine zoom, kept only if they fall inside the border. Fire hotspots left out, as on
// the rest of the map. The level compares today with the week's daily average: it measures reporting, not danger, and says so.
async function countryStatus(f) {
  const box = $('country-status');
  box.hidden = false;
  try {
    const m = await getJSON(`/api/meta?${new URLSearchParams({ tz: tzParam() })}`);
    const cats = m.categories.filter(c => c.id !== 'disaster.fire_hotspot');
    const bbox = [f.box.w, f.box.s, f.box.e, f.box.n].join(','), now = new Date();
    const days = [...Array(7)].map((_, i) => day(new Date(now - (6 - i) * 864e5)));
    // the 12 answers repeat most cells, and a border test walks every ring: test each cell once
    const known = new Map();
    const within = (lat, lng) => { const k = `${lat},${lng}`; if (!known.has(k)) known.set(k, Places.contains(f, lng, lat)); return known.get(k); };
    const inside = cells => cells.reduce((s, [lat, lng, n]) => s + (within(lat, lng) ? n : 0), 0);
    const ask = (start, end, ids) => ids.length
      ? getJSON(`/api/heatmap?${new URLSearchParams({ start, end, tz: tzParam(), categories: ids.join(','), bbox, zoom: '9' })}`).then(inside)
      : 0;
    const [perDay, perTopic] = await Promise.all([
      Promise.all(days.map(d => ask(d, d, cats.map(c => c.id)))),
      Promise.all(m.topics.map(t => ask(days[0], days[6], cats.filter(c => c.topic === t.id).map(c => c.id)))),
    ]);
    const week = perDay.reduce((s, n) => s + n, 0), today = perDay[6], avg = week / 7, ratio = today / Math.max(avg, 1);
    const [level, led, why] = !week ? ['Quiet', 'off', 'No reports placed inside this border in the last 7 days.']
      : ratio >= 2.5 && today >= 10 ? ['Surging', 'danger', `Today has ${ratio.toFixed(1)}× the week's daily average.`]
      : ratio >= 1.4 ? ['Rising', 'amber', "Today is running above the week's daily average."]
      : ratio <= .5 && avg >= 4 ? ['Easing', 'ink-2', "Today is well below the week's daily average."]
      : ['Steady', 'ok', "Today is in line with the week's daily average."];
    $('status-level').textContent = level;
    $('status-led').classList.toggle('off', led === 'off');
    if (led !== 'off') $('status-led').style.setProperty('--c', `var(--${led})`);
    box.dataset.level = level.toLowerCase();
    $('status-why').textContent = `${why} Counts are reports placed inside the border; today is your calendar day so far.`;
    const fmt = n => Math.round(n).toLocaleString();
    $('st-week').textContent = fmt(week); $('st-today').textContent = fmt(today); $('st-avg').textContent = fmt(avg);
    const top = Math.max(1, ...perDay), wd = new Intl.DateTimeFormat(undefined, { weekday: 'short' });
    $('st-days').replaceChildren(...perDay.map((n, i) => {
      const bar = el('i');
      bar.style.height = `${Math.max(4, 100 * n / top)}%`;
      const li = el('li', { title: `${days[i]}: ${n.toLocaleString()} reports` }, el('span', { className: 'col' }, bar),
                    el('span', { textContent: i === 6 ? 'Today' : wd.format(new Date(`${days[i]}T12:00`)) }));
      if (i === 6) li.className = 'today';
      return li;
    }));
    const most = Math.max(1, ...perTopic);
    $('st-topics').replaceChildren(...m.topics.map((t, i) => {
      const dot = el('span', { className: perTopic[i] ? 'led' : 'led off' }), bar = el('i');
      dot.style.setProperty('--c', token(`--t-${t.id}`));
      bar.style.setProperty('--c', token(`--t-${t.id}`));
      bar.style.width = `${(100 * perTopic[i] / most).toFixed(1)}%`;
      return el('li', {}, dot, el('span', { textContent: t.label }), el('b', { className: 'num', textContent: perTopic[i].toLocaleString() }),
                el('span', { className: 'track' }, bar));
    }));
  } catch (err) {
    $('status-level').textContent = 'Status unavailable';
    $('status-why').textContent = `Could not count the reports: ${err.message || err}.`;
  }
}

'use strict';
if (!window.L || !L.heatLayer) {  // the page has no other use for the CDN, so say what is missing instead of "Loading…"
  $('status').textContent = 'Could not load the map library from unpkg.com. Check the internet connection, then reload.';
  $('status').classList.add('error');
  throw new Error('Leaflet or leaflet.heat did not load');
}
const POINTS_ZOOM = 6;      // at or above this zoom, also draw individual events
const REPORTS_SHOWN = 100;  // rows listed at first, and added by each "Show more"; /api/events returns up to 1000, newest first
const LIVE_MS = 60e3;       // re-pull the view this often (server.py collects new data every 5 minutes)
// Every report has a topic (what happened) and an evidence level (how we know); both lists come from /api/meta.
const TOPIC_CHIP = { disaster: 'Hazards', conflict: 'Conflict', unrest: 'Unrest', crime: 'Crime', health: 'Health',
                     politics: 'Elections', mobility: 'Traffic', news: 'Other' };

// each topic's symbol, on the map's points and in the rail: one filled shape on a 16-unit square (holes by even-odd)
const TOPIC_SHAPE = {
  disaster: 'M8 1.5L15 14H1zM7.1 6v4h1.8V6zM7.1 11v1.7h1.8V11z',
  conflict: 'M8 .8l1.6 3.9 3.5-2-1.2 3.9 3.5 1.4-3.5 1.6 1.4 3.6-3.6-1.4L8 15.2l-1.7-3.4-3.6 1.4 1.4-3.6L.6 8l3.5-1.4-1.2-3.9 3.5 2z',
  unrest: 'M1.5 6H5l8-4v12l-8-4H1.5zM5 11l2.4 1.2.6 2.8H5.6z',
  crime: 'M8 1l6 2.2v4.3c0 3.6-2.5 6.2-6 7.5-3.5-1.3-6-3.9-6-7.5V3.2z',
  health: 'M5.8 1.8h4.4v4h4v4.4h-4v4H5.8v-4h-4V5.8h4z',
  politics: 'M8 1l7 3.8v1.4H1V4.8zM2.5 7.2h2.2v4.6H2.5zM6.9 7.2h2.2v4.6H6.9zM11.3 7.2h2.2v4.6h-2.2zM1 12.8h14V15H1z',
  mobility: 'M4 2.5h8L13.6 7l1.4 1.4V14h-2.6v-1.8H3.6V14H1V8.4L2.4 7zM5.1 4.2L4.2 7h7.6l-.9-2.8z',
  news: 'M2 2h12v12H2zM4 4v3h8V4zM4 8.6V10h8V8.6zM4 11.2v1.3h5v-1.3z',
};
const topicMark = t => {
  const s = document.createElementNS('http://www.w3.org/2000/svg', 'svg'), p = document.createElementNS('http://www.w3.org/2000/svg', 'path');
  s.setAttribute('viewBox', '0 0 16 16'); s.setAttribute('class', 'dot'); s.setAttribute('aria-hidden', 'true');
  p.setAttribute('d', TOPIC_SHAPE[t] || TOPIC_SHAPE.news); p.setAttribute('fill-rule', 'evenodd');
  s.style.fill = token(`--t-${t}`); s.append(p);
  return s;
};

const icon = (name, cls = '') => {
  const s = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
  s.setAttribute('aria-hidden', 'true'); if (cls) s.setAttribute('class', cls);
  const u = document.createElementNS('http://www.w3.org/2000/svg', 'use');
  u.setAttribute('href', `#i-${name}`); s.append(u);
  return s;
};
const topicOf = id => id.split('.')[0];
const color = id => token(`--t-${topicOf(id)}`);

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
// zoomSnap .5: the docked title and legend strips leave the chart too short for the islands at zoom 6, and zoom 5 left
// half the frame to China
const map = L.map('map', { zoomControl: false, preferCanvas: true, maxBounds: AREA, maxBoundsViscosity: 1, zoomSnap: .5 });
map.fitBounds([[4.5, 116.5], [21, 127]]);
const fitArea = () => map.setMinZoom(map.getBoundsZoom(AREA));
fitArea();
map.on('resize', fitArea);
new ResizeObserver(() => map.invalidateSize()).observe($('map'));  // the docked strips change height as fonts load
const zoomBar = L.control.zoom({ position: 'topright' }).addTo(map).getContainer();
// back to the whole country in one step, after a flight to a report. In the zoom bar, so it is built as Leaflet builds those
const whole = zoomBar.appendChild(el('a', { href: '#', role: 'button', title: 'Show the whole country', ariaLabel: 'Show the whole country' }, icon('frame')));
L.DomEvent.disableClickPropagation(whole);
whole.addEventListener('click', e => { e.preventDefault(); untilDone(Places.load).then(frameCountry); });
function frameCountry(f) {
  map.fitBounds(Places.bounds(f), phone.matches ? { paddingTopLeft: [16, 16], paddingBottomRight: [16, $('panel').offsetHeight + 16] }
                                                 : { padding: [32, 32] });
}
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
// simpleheat reads the whole canvas back (getImageData) on every redraw: a CPU-backed canvas makes that readback cheap
const simpleheatGPU = window.simpleheat;
window.simpleheat = canvas => { canvas.getContext('2d', { willReadFrequently: true }); return simpleheatGPU(canvas); };
const heat = L.heatLayer([], { radius: 16, blur: 12, maxZoom: 0, max: 1.2, minOpacity: 0.08, gradient: BAND_GRADIENT }).addTo(map);
const points = L.layerGroup().addTo(map);
map.createPane('points').style.zIndex = 455;  // over the live traffic (420) and the place names (450), under the lamp (460)
// a report's point: the circle says how we know (dotStyle), the symbol in it the topic. On canvas, as hundreds can be in view
const shapes = Object.fromEntries(Object.entries(TOPIC_SHAPE).map(([t, d]) => [t, new Path2D(d)]));
const Point = L.CircleMarker.extend({
  _updatePath() {
    L.CircleMarker.prototype._updatePath.call(this);
    const { _ctx: ctx, _drawing: drawing } = this._renderer, o = this.options;
    if (!drawing || this._empty()) return;
    const k = this._radius * 1.15 / 16;
    ctx.save();
    ctx.translate(this._point.x, this._point.y); ctx.scale(k, k); ctx.translate(-8, -8);
    ctx.globalAlpha = o.opacity; ctx.fillStyle = o.ink;
    ctx.fill(shapes[o.topic] || shapes.news, 'evenodd');
    ctx.restore();
  },
});

// ---- the graticule: a chart's 5-degree grid, under the heat, so a place keeps its bearings at any zoom
map.createPane('graticule').style.zIndex = 250;  // over the tiles (200), under the heat (400)
const meridians = [], parallels = [];
for (let lng = 110; lng <= 140; lng += 5) meridians.push([[0, lng], [28, lng]]);
for (let lat = 0; lat <= 25; lat += 5) parallels.push([[lat, 110], [lat, 140]]);
L.polyline([...meridians, ...parallels], { pane: 'graticule', interactive: false, color: token('--ink-3'), weight: 1, opacity: .22 }).addTo(map);

// ---- the neatline: a chart's graduated border. Alternating bars mark whole steps of latitude and longitude along each
// edge, labelled in degrees and minutes; the pointer's position rides the border as a magenta tick with its fix.
const NEAT_STEPS = [1 / 60, 1 / 30, 1 / 12, 1 / 6, 1 / 4, 1 / 2, 1, 2, 5, 10];  // degrees, finest first: 1′ to 10°
const edges = {};
for (const n of document.querySelectorAll('.edge')) {
  edges[n.dataset.edge] = { marks: n.appendChild(el('div')), tick: n.appendChild(el('i')) };
  edges[n.dataset.edge].tick.hidden = true;
}
const fixLabel = edges.s.tick.parentNode.appendChild(el('span', { className: 'fix', hidden: true }));
const dm = (v, pos, neg, dec = 0) => {
  const a = Math.abs(v); let d = Math.floor(a), m = +((a - d) * 60).toFixed(dec);
  if (m >= 60) { d += 1; m = 0; }
  const min = dec ? `${m.toFixed(dec).padStart(dec + 3, '0')}′` : m ? `${String(m).padStart(2, '0')}′` : '';
  return `${d}°${min}${v >= 0 ? pos : neg}`;
};
function neatline() {
  if (!$('map').previousElementSibling.offsetWidth) return;  // the edges are hidden on narrow screens
  const b = map.getBounds(), size = map.getSize(), c = b.getCenter();
  const axes = [
    ['n', 's', b.getWest(), b.getEast(), size.x, v => map.latLngToContainerPoint([c.lat, v]).x, v => dm(v, 'E', 'W'), 'left', 'width'],
    ['w', 'e', b.getSouth(), b.getNorth(), size.y, v => map.latLngToContainerPoint([v, c.lng]).y, v => dm(v, 'N', 'S'), 'top', 'height'],
  ];
  for (const [e1, e2, lo, hi, px, at, name, pos, len] of axes) {
    const step = min => NEAT_STEPS.find(s => px * s / (hi - lo) >= min) || NEAT_STEPS.at(-1);
    const bar = step(22), label = step(110);
    let html = '';
    for (let i = Math.floor(lo / bar); i * bar <= hi; i++) {
      if (Math.abs(i) % 2) continue;  // every other step is filled, so the border alternates like a chart's
      const a = at(i * bar), z = at((i + 1) * bar);
      html += `<b style="${pos}:${Math.min(a, z).toFixed(1)}px;${len}:${Math.abs(z - a).toFixed(1)}px"></b>`;
    }
    for (let j = Math.ceil(lo / label); j * label <= hi; j++) {
      const p = at(j * label);
      if (p > 24 && p < px - 24) html += `<span style="${pos}:${p.toFixed(1)}px">${name(j * label)}</span>`;
    }
    edges[e1].marks.innerHTML = edges[e2].marks.innerHTML = html;  // numbers only: nothing from a feed
  }
}
let neatFrame = 0;
map.on('move zoom resize', () => { cancelAnimationFrame(neatFrame); neatFrame = requestAnimationFrame(neatline); });
// at most once a frame, and by transform: the ticks and fix ride their own layers, so a pointer move repaints nothing
let fixFrame = 0, fixAt = null;
function showFix() {
  const { containerPoint: { x, y }, latlng } = fixAt;
  for (const k of ['n', 's']) { edges[k].tick.hidden = false; edges[k].tick.style.transform = `translateX(${x}px)`; }
  for (const k of ['w', 'e']) { edges[k].tick.hidden = false; edges[k].tick.style.transform = `translateY(${y}px)`; }
  fixLabel.hidden = false;
  fixLabel.style.transform = `translateX(calc(${Math.max(90, Math.min(map.getSize().x - 90, x))}px - 50%))`;
  fixLabel.textContent = `${dm(latlng.lat, 'N', 'S', 1)}  ${dm(latlng.lng, 'E', 'W', 1)}`;
}
map.on('mousemove', ev => { fixAt = ev; if (!fixFrame) fixFrame = requestAnimationFrame(() => { fixFrame = 0; showFix(); }); });
map.on('mouseout', () => {
  cancelAnimationFrame(fixFrame); fixFrame = 0;
  for (const k in edges) edges[k].tick.hidden = true; fixLabel.hidden = true;
});

// ---- the lamp: the report under the eye lights its place on the chart, and everything else on the map dims a step
map.createPane('lamp').style.zIndex = 460;  // over the points (455), under the bubbles (600)
const lamp = L.marker([0, 0], { pane: 'lamp', interactive: false, keyboard: false,
                                icon: L.divIcon({ className: 'lamp', html: '<i></i>', iconSize: [280, 280] }) });
let popupOpen = false;  // set by the popupopen/popupclose handlers below
const lampOn = at => { if (!lamp.getLatLng().equals(at)) lamp.remove();  // a new place takes a new fix
                       lamp.setLatLng(at).addTo(map); document.body.classList.add('lamp-on'); };
// with a popup open the lamp goes back to the popup's place (lamp.home) instead of out
const lampOff = () => { if (popupOpen) { lamp.setLatLng(lamp.home); return; } lamp.remove(); document.body.classList.remove('lamp-on'); };

// ---- count bubbles: real event counts per area, so a longer time range shows bigger numbers (the heat is relative)
const BUBBLE_PX = 90;  // heat cells within the same 90px screen square merge into one bubble
const BUBBLES_LABELLED = 10;  // the busiest areas in view that show their count
const bubbles = L.layerGroup().addTo(map);
const compact = new Intl.NumberFormat(undefined, { notation: 'compact', maximumFractionDigits: 1 });
let sounded = new Map();  // the bubbles on the map, by place and count: one that did not change stays as it is
function drawBubbles(cells) {
  const before = sounded;
  sounded = new Map();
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
    const id = `${z} ${at} ${b.n} ${top}`, hit = Math.max(24, size);  // the small marks keep a 24 px target
    sounded.set(id, before.get(id) || L.marker(at, { title: `${b.n.toLocaleString()} reports. Select to zoom in.`, alt: `${b.n} reports`, zIndexOffset: top ? 1000 : 0,
                   icon: L.divIcon({ className: top ? 'bubble num' : 'bubble minor', iconSize: [hit, hit],
                                     html: `<i style="width:${size}px;height:${size}px">${top ? compact.format(b.n) : ''}</i>` }) })
      .on('click', () => map.setView(at, Math.min(z + 2, POINTS_ZOOM)))
      .addTo(bubbles));
    before.delete(id);
  });
  for (const m of before.values()) { m.getElement().classList.add('leave'); setTimeout(() => m.remove(), 160); }
}

// ---- panel: sidebar on desktop; on phones a bottom sheet at three heights (the toggle and data-sheet do nothing wider):
// peek (header and the newest report, the start), half (filters and feed), full (room to edit layers)
const SHEETS = ['peek', 'half', 'full'];
const sheet = () => $('panel').dataset.sheet;
// the sheet takes its new height at once, then slides there by transform: one layout, not one a frame.
// dragged: how far a finger has already moved it
function setSheet(s, dragged = 0) {
  const p = $('panel'), h = p.offsetHeight;
  p.dataset.sheet = document.body.dataset.sheet = s;
  $('toggle').setAttribute('aria-expanded', String(s !== 'peek'));
  p.style.transform = '';
  const dy = phone.matches ? p.offsetHeight - h + dragged : 0;
  if (dy) move(p, [{ transform: `translateY(${dy}px)` }, { transform: 'none' }], 320);
}
$('toggle').addEventListener('click', () => setSheet(sheet() === 'peek' ? 'half' : 'peek'));
setSheet('peek');
phone.addEventListener('change', () => setSheet('peek'));  // a rotated tablet, a resized window
// swipe the sheet's header up or down to change its height: it follows the finger. A short touch is left to the buttons in it
let dragFrom = null;
$('panel').querySelector('.bar').addEventListener('pointerdown', e => { if (phone.matches) dragFrom = e.clientY; });
const dragged = e => sheet() === 'full' ? Math.max(0, e.clientY - dragFrom) : e.clientY - dragFrom;  // full has nowhere further up
addEventListener('pointermove', e => { if (dragFrom !== null && Math.abs(dragged(e)) > 4) $('panel').style.transform = `translateY(${dragged(e)}px)`; });
addEventListener('pointerup', e => {
  if (dragFrom === null) return;
  const dy = dragged(e), i = SHEETS.indexOf(sheet());
  dragFrom = null;
  if (Math.abs(dy) > 4) setSheet(SHEETS[Math.abs(dy) > 40 ? Math.max(0, Math.min(2, i + (dy < 0 ? 1 : -1))) : i], dy);
});
// a cancelled touch (the system took it) ends the drag: else the next map pan would move the sheet
addEventListener('pointercancel', () => { if (dragFrom !== null) { dragFrom = null; setSheet(sheet()); } });
$('feed-title').addEventListener('click', () => { if (phone.matches && sheet() === 'peek') setSheet('half'); });
// keep the map's bottom controls and attribution above the sheet
new ResizeObserver(() => document.documentElement.style.setProperty('--sheet', `${$('panel').offsetHeight}px`)).observe($('panel'));

// ---- the panel's tabs: Reports, Status, Nationwide (arrow keys move between them)
const tabs = [...document.querySelectorAll('#panel [role="tab"]')];
function selectTab(t) {
  const from = tabs.find(x => x.getAttribute('aria-selected') === 'true');
  for (const x of tabs) {
    const on = x === t;
    x.setAttribute('aria-selected', String(on));
    x.tabIndex = on ? 0 : -1;
    $(x.getAttribute('aria-controls')).hidden = !on;
  }
  $('body').scrollTop = 0;
  if (from !== t) {  // the underline travels, and the panel comes in from the side its tab is on
    slideMark(from, t);
    const side = tabs.indexOf(t) > tabs.indexOf(from) ? 16 : -16;
    move($(t.getAttribute('aria-controls')), [{ opacity: 0, transform: `translateX(${side}px)` }, { opacity: 1, transform: 'none' }], 240);
  }
  guide();
}
tabs.forEach(t => t.addEventListener('click', () => selectTab(t)));
$('panel').querySelector('.tabs').addEventListener('keydown', e => {
  if (!['ArrowLeft', 'ArrowRight', 'Home', 'End'].includes(e.key)) return;
  const on = tabs.filter(t => !t.hidden), i = on.indexOf(document.activeElement);
  const next = e.key === 'Home' ? on[0] : e.key === 'End' ? on.at(-1)
    : on[(i + (e.key === 'ArrowRight' ? 1 : -1) + on.length) % on.length];
  e.preventDefault(); next.focus(); selectTab(next);
});
// Nationwide shows only when it has reports; if it empties while open, the reports come back
function showNatTab(on) {
  $('tab-nat').hidden = !on;
  if (!on && $('tab-nat').getAttribute('aria-selected') === 'true') selectTab($('feed-title'));
}

let reportsTotal = '';  // what the Reports badge shows once its roll ends
// ---- guide words: the span of reports in view, as at the head of a lexicon page, recomputed as the list scrolls
function guide() {
  const rows = [...$('reports').querySelectorAll('li[data-topic]')];
  if ($('tab-reports').hidden || !rows.length) { $('guide-span').textContent = $('guide-count').textContent = ''; return; }
  const box = $('body').getBoundingClientRect(), top = box.top + $('guide').offsetHeight;
  const seen = rows.filter(r => { const b = r.getBoundingClientRect(); return b.bottom > top + 8 && b.top < box.bottom - 8; });
  if (!seen.length) return;
  const t = r => r.querySelector('time').textContent.split(' · ')[0];
  $('guide-span').textContent = `${t(seen[0])} → ${t(seen.at(-1))}`;
  $('guide-count').textContent = `${rows.indexOf(seen[0]) + 1}–${rows.indexOf(seen.at(-1)) + 1} of ${reportsTotal}`;
}
let guideFrame = 0;
$('body').addEventListener('scroll', () => { cancelAnimationFrame(guideFrame); guideFrame = requestAnimationFrame(guide); }, { passive: true });

// ---- the chosen line burns brightest: pointing at a topic dims every other topic's dots and rows
let focused = null;
function focusTopic(t) {
  focused = t;
  for (const c of $('tchips').children) c.classList.toggle('focus', c.dataset.topic === t);
  points.eachLayer(l => {
    if (!l.options.topic) return;  // the approximate-place rings carry no topic
    const on = !t || l.options.topic === t;
    l.setStyle({ opacity: on ? 1 : .15, fillOpacity: on ? l.options.base.fillOpacity : .04 });
  });
  for (const li of document.querySelectorAll('.report-list li[data-topic]')) li.classList.toggle('dim', Boolean(t) && li.dataset.topic !== t);
}

// one control eases the whole heat: the strength slider moves the top of the scale (leaflet.heat's max)
$('heat-strength').addEventListener('input', e => heat.setOptions({ max: 1.2 * 2 ** ((50 - e.target.value) / 25) }));

// ---- time range. The date inputs are days in this browser's time zone; the server is told the offset.
// days: 1, 7, 30, 'all', or 'custom' (the date inputs show only for custom).
// 1 is the last 24 hours: yesterday and today, cut to 24 h by the server (hours=24), so it is never "since midnight".
const searched = () => $('search').value.trim();
const startFor = (days, end) => daysAgo(Math.max(1, days - 1), end);
const rangeParams = () => {
  const q = { start: $('start').value, end: $('end').value, tz: tzParam() };
  const quick = document.querySelector('[data-days][aria-pressed="true"]');
  if (searched()) q.q = searched();
  return quick && quick.dataset.days === '1' ? { ...q, hours: '24' } : q;
};
function syncDates(days) {
  $('end').min = $('start').value;
  $('start').max = $('end').value;
  const range = document.querySelector('.seg'), from = range.querySelector('[aria-pressed="true"]');
  for (const b of range.children) b.setAttribute('aria-pressed', String(b.dataset.days === String(days)));
  slideMark(from, range.querySelector('[aria-pressed="true"]'));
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
const LOCATED = { point: 'Exact location from the source', area: 'Centre of the area or province the report names',
                  name: 'Approximate: the centre of the town, district or barangay the text names',
                  country: 'Not on the map: the report names no place' };
function when(e) {
  const d = utc(e.event_time);
  if (e.time_precision === 'week') return `Week of ${fmtDay.format(d)}`;
  return e.time_precision === 'day' ? `${fmtDay.format(d)} (time not given)` : fmtExact.format(d);
}
function since(e) {
  const h = (utc(e.event_time) - Date.now()) / 36e5;
  if (e.time_precision !== 'exact') {  // calendar days: a date stored at 12:00 UTC is 20:00 in Manila, not "tomorrow"
    const d = Math.round((new Date(`${e.event_time.slice(0, 10)}T12:00`) - new Date(`${day(new Date())}T12:00`)) / 864e5);
    return Math.abs(d) < 30 ? rel.format(d, 'day') : fmtDay.format(utc(e.event_time));
  }
  if (Math.abs(h) < 1) return rel.format(Math.round(h * 60), 'minute');
  if (Math.abs(h) < 24) return rel.format(Math.round(h), 'hour');
  return Math.abs(h) < 24 * 60 ? rel.format(Math.round(h / 24), 'day') : fmtDay.format(utc(e.event_time));
}

// ---- popups and the reports list. Built with textContent: every field comes from outside feeds.
function sourceLink(e) {
  if (!safeUrl(e.url)) return null;
  const label = { reported: 'Open the article', published: 'Open the article', posted: 'Open the post' }[e.time_kind]
                || (e.source === 'ucdp' ? 'Search for the article' : `Open on ${sourceInfo(e.source)[0]}`);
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
  if (APPROX[e.located]) chips.append(el('span', { className: 'chip muted', textContent: APPROX[e.located] }));
  if (e.sources > 1) chips.append(el('span', { className: 'chip', textContent: `Carried by ${e.sources} sources` }));
  const where = [e.place, e.country && !(e.place || '').endsWith(e.country) ? e.country : null].filter(Boolean).join(', ');
  const rows = el('dl', { className: 'pop-rows' }, ...[
    row(KIND[e.time_kind] || 'Time', `${when(e)} · ${since(e)}`),
    e.reported_time && e.reported_time !== e.event_time ? row('Reported', fmtExact.format(utc(e.reported_time))) : null,
    row('Where', where),
    row('Involved', e.actors),
    row('Location', LOCATED[e.located]),
  ].filter(Boolean));
  const div = el('div', { className: 'pop' }, el('p', { className: 'pop-title', textContent: plain(e.title) || labels[e.category] }), chips, rows);
  if (e.detail) div.append(el('p', { className: 'pop-detail', textContent: e.detail }));
  div.append(el('p', { className: 'pop-meta' }, `${sourceName(e)} · `, el('span', { className: 'num', textContent: `${e.event_time} UTC` })));
  const link = sourceLink(e);
  if (link) div.append(link);
  return div;
}

// popups open clear of what covers the map: on desktop the rail and the reports sit beside it; on phones the reports
// sheet floats over its foot
const popupOpts = () => phone.matches
  ? { maxHeight: Math.round(innerHeight * .4), autoPanPaddingTopLeft: [10, 10], autoPanPaddingBottomRight: [10, $('panel').offsetHeight + 10] }
  : { autoPanPaddingTopLeft: [24, 24], autoPanPaddingBottomRight: [24, 24] };
const shortTime = e => e.time_precision === 'exact' ? hhmm(e.event_time) : e.event_time.slice(5, 10).replace('-', '/');
// one row per report: the URL merges a GDELT article coded as several events, but official feeds share one URL across
// many events (every FIRMS hotspot, a volcano's weekly GVP reports), so they key on their own ids
const keyOf = e => e.evidence === 'official' ? `${e.source} ${e.source_id}` : e.url || `${e.title}${e.lat}${e.lng}`;
let shownKeys = new Set(), shownNewest = '', placeCounts = new Map(), shownSig = null;
// a report that just arrived ripples once on its place (app.css .ripple), then the marker goes
const ripple = at => { const m = L.marker(at, { pane: 'lamp', interactive: false, keyboard: false,
                                               icon: L.divIcon({ className: 'ripple', iconSize: [96, 96] }) }).addTo(map);
                       setTimeout(() => m.remove(), 2200); };
// the signature: the place headline announces the place of the report under the eye, else the country
const titleCase = s => s.toLowerCase().replace(/(^|[\s\-(/.'])(\p{L})/gu, (m, a, b) => a + b.toUpperCase());
function announce(e) {
  const name = $('place-name'), text = e ? titleCase(dateline(e)) : 'Philippines';
  if (name.textContent !== text) {
    name.textContent = text;
    name.style.fontSize = '';
    if (name.scrollWidth > name.clientWidth) name.style.fontSize = `${Math.max(16, parseFloat(getComputedStyle(name).fontSize) * name.clientWidth / name.scrollWidth)}px`;
    name.classList.remove('swap'); void name.offsetWidth; name.classList.add('swap');
  }
  const n = e && placeCounts.get(dateline(e));
  $('place-count').replaceChildren(...(n ? [el('b', { textContent: n }), n === 1 ? 'report here in this list' : 'reports here in this list'] : []));
}
// one per story (the server groups outlets carrying the same report), and GDELT often codes one article as several
// events: listed and drawn once, as the heat counts it
function perStory(all) {
  const seen = new Set();
  return all.filter(e => {
    const k = keyOf(e), s = e.story ?? k;
    const fresh = !seen.has(k) && !seen.has(s);
    seen.add(k).add(s);
    return fresh;
  });
}
// the report under the pointer or the focus: its place lit and named
// once a frame: leaving one row for the next is one change, not "out, then on", each measuring the page
let lit = null, litFrame = 0;
const point = e => { lit = e && keyOf(e); cancelAnimationFrame(litFrame);
                     litFrame = requestAnimationFrame(() => { if (e) lampOn([e.lat, e.lng]); else lampOff(); announce(e); }); };
const light = e => point(e);
const unlight = () => point(null);
// the foot of a list that holds more than it shows
function listEnd(id, shown, total, more) {
  const box = $(id);
  box.hidden = shown >= total;
  box.querySelector('p').textContent = `The newest ${shown.toLocaleString()} of ${total.toLocaleString()}${more ? ' loaded. Narrow the dates or the view to reach older ones' : ''}.`;
}
let listed = [], shown = REPORTS_SHOWN;
$('reports-end').querySelector('button').addEventListener('click', () => { shown += REPORTS_SHOWN; renderReports(listed, true); });
function renderReports(all, live) {
  listed = all;
  const evs = perStory(all);
  // NEW = arrived since the previous live refresh; a filter or map change starts a fresh baseline
  const isNew = e => live && !shownKeys.has(keyOf(e)) && e.event_time > shownNewest;
  // a small pan or zoom often brings back the same reports: keep the rows (a rebuild is a full relayout). A live tick
  // always rebuilds, so the rows' times stay current.
  const sig = `${all.length >= 1000} ${shown} ${searched()}\n${evs.map(keyOf).join('\n')}`;
  if (!live && sig === shownSig) return;
  shownSig = sig;
  const rows = [];
  let arrived = false;
  const n = Math.min(evs.length, shown);
  // the server sends at most 1000 (before the article dedup above): a full answer means there are more
  reportsTotal = evs.length ? (all.length >= 1000 ? '1k+' : evs.length.toLocaleString()) : '';
  roll($('reports-badge'), reportsTotal);
  placeCounts = new Map();
  for (const e of evs) if (e.located !== 'country') placeCounts.set(dateline(e), (placeCounts.get(dateline(e)) || 0) + 1);
  listEnd('reports-end', n, evs.length, all.length >= 1000);
  if (!evs.length) rows.push(el('li', { className: 'empty-note', textContent: searched()
    ? `No reports in this view hold “${searched()}”. Check the spelling, zoom out or widen the time range.`
    : 'No reports in this view. Zoom out, widen the time range or turn on more types.' }));
  for (const e of evs.slice(0, n)) {
    const fresh = isNew(e);
    arrived ||= fresh;
    rows.push(reportRow(e, fresh));
    if (fresh && e.located !== 'country') ripple([e.lat, e.lng]);
  }
  setRows($('reports'), rows);
  // a removed row never says the pointer or focus left it: put the lamp out when its report is no longer listed
  if (lit && !evs.slice(0, n).some(e => keyOf(e) === lit)) unlight();
  if (arrived) {  // restart the one-shot pulse on the Live chip
    $('live').classList.remove('arrived'); void $('live').offsetWidth; $('live').classList.add('arrived');
  }
  shownKeys = new Set(evs.map(keyOf));
  shownNewest = evs.length ? evs[0].event_time : shownNewest;
  focusTopic(focused);
  cancelAnimationFrame(guideFrame); guideFrame = requestAnimationFrame(guide);  // measured with the frame's own layout, not a forced one
}

// One report in a list: dateline and type, the headline, then time, sourcing and tags. A placed report lights its place
// and flies there; a nationwide one has no place to show, so it opens in the list itself, never on the map.
const APPROX = { name: 'Approx. place', area: 'Approx. area' };
const APPROX_M = { name: 2000, area: 25000 };  // ring radius, metres: about a town's or district's reach, a province's
const openReport = e => L.popup(popupOpts()).setLatLng([e.lat, e.lng]).setContent(popup(e)).openOn(map);
function reportRow(e, fresh = false, open = false) {
  const kind = el('span', { className: 'kind', textContent: labels[e.category] });
  kind.style.setProperty('--c', color(e.category));
  const slug = el('span', { className: 'slug' }, el('span', { className: 'dateline', textContent: dateline(e) }), ' · ', kind);
  const line = el('span', { className: 'line' },
                  el('time', { className: 'num', textContent: `${shortTime(e)} · ${since(e)}`, title: when(e) }),
                  el('span', { className: 'sourcing' }, evMark(e.evidence, color(e.category)), `${evLabels[e.evidence] || e.evidence} · ${sourceName(e)}`));
  if (fresh) slug.prepend(el('span', { className: 'tag new', textContent: 'New' }));
  if (e.deaths) line.append(el('span', { className: 'tag danger', textContent: `${e.deaths} killed` }));
  if (e.sources > 1) line.append(el('span', { className: 'tag', textContent: `${e.sources} sources`, title: 'Outlets, sites or feeds carrying this story' }));
  if (APPROX[e.located]) line.append(el('span', { className: 'tag quiet', textContent: APPROX[e.located], title: LOCATED[e.located] }));
  const b = el('button', { type: 'button', className: 'report' }, slug, el('b', { className: 'headline', textContent: plain(e.title) || labels[e.category] }), line);
  const li = el('li', {}, b);
  li.dataset.topic = topicOf(e.category);
  li.dataset.key = keyOf(e);
  if (e.located === 'country') {
    b.setAttribute('aria-expanded', 'false');
    b.addEventListener('click', () => {
      const opening = b.getAttribute('aria-expanded') !== 'true';
      b.setAttribute('aria-expanded', String(opening));
      if (opening) li.append(el('div', { className: 'nat-detail' }, popup(e))); else li.querySelector('.nat-detail').remove();
    });
    if (open) b.click();
    return li;
  }
  if (fresh) b.classList.add('fresh');
  for (const ev of ['pointerenter', 'focus']) b.addEventListener(ev, () => light(e));
  for (const ev of ['pointerleave', 'blur']) b.addEventListener(ev, unlight);
  b.addEventListener('click', () => {
    setSheet('peek');
    // open once the flight lands: auto-pan is skipped mid-flight, which left popups under the filter sheet
    document.body.classList.add('flying');
    map.once('moveend', () => document.body.classList.remove('flying'));
    map.once('moveend', () => openReport(e));
    map.flyTo([e.lat, e.lng], Math.max(map.getZoom(), 10), { animate: !calm.matches });
  });
  return li;
}

// The Nationwide shelf: the same filters and dates, no map view. Fetched again only when those change or on a live tick.
const NATIONWIDE_SHOWN = 30;
let nationwideFor = '', national = [], nationalMore = false, nationalShown = NATIONWIDE_SHOWN;
$('nat-end').querySelector('button').addEventListener('click', () => { nationalShown += NATIONWIDE_SHOWN; renderNationwide(); });
function renderNationwide() {
  // a live tick must not fold the report being read
  const open = new Set([...$('nat-reports').querySelectorAll('[aria-expanded="true"]')].map(b => b.closest('li').dataset.key));
  setRows($('nat-reports'), national.slice(0, nationalShown).map(e => reportRow(e, false, open.has(keyOf(e)))));
  listEnd('nat-end', Math.min(national.length, nationalShown), national.length, nationalMore);
}
function loadNationwide(q, force) {
  const key = String(q);
  if (!force && key === nationwideFor) return;
  if (key !== nationwideFor) nationalShown = NATIONWIDE_SHOWN;
  nationwideFor = key;
  getJSON('/api/events?' + q).then(rows => {
    if (key !== nationwideFor) return;
    const seen = new Set();
    national = rows.filter(e => !seen.has(e.story) && seen.add(e.story));
    nationalMore = rows.length >= 1000;
    showNatTab(national.length > 0);
    roll($('nat-badge'), nationalMore ? '1k+' : national.length.toLocaleString());
    renderNationwide();
  }).catch(() => showNatTab(false));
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

// new heat dissolves into the old: a copy of the old picture fades out as the new one comes up. Unchanged heat stays put.
let heatSig = '', ghost = null;
map.on('zoomstart', () => ghost?.remove());  // the copy does not zoom with the map
function showHeat(cells) {
  const sig = String(cells);
  if (sig === heatSig) return;
  heatSig = sig;
  ghost?.remove();
  const c = heat._canvas;
  if (c.width && c.height && move(c, [{ opacity: 0 }, {}], 420, { easing: 'linear' })) {
    ghost = c.cloneNode();
    ghost.getContext('2d').drawImage(c, 0, 0);
    c.before(ghost);
    const copy = ghost;
    move(copy, [{}, { opacity: 0 }], 420, { easing: 'linear' }).onfinish = () => copy.remove();
  }
  const max = Math.log1p(cells.reduce((m, c) => Math.max(m, c[2]), 1));
  heat.setLatLngs(cells.map(([lat, lng, n]) => [lat, lng, Math.log1p(n) / max]));
}

async function load(live = false) {
  // the border's fitBounds can fire moveend before /api/meta built the layers: loading then flashed "No topics selected"
  if (!document.querySelector('#cats input')) return;
  const cats = [...document.querySelectorAll('#cats input:checked')].map(i => i.value), evs = evidenceOn();
  updateSummary();
  saveState();
  if (!live) shown = REPORTS_SHOWN;
  const id = ++seq;
  showHistory();
  updateCounts(live);
  if (!cats.length || !evs.length) {
    showHeat([]); points.clearLayers(); drawBubbles([]);
    setStatus(cats.length ? 'No evidence level selected' : 'No topics selected'); $('hint').textContent = '';
    renderReports([], false);
    showNatTab(false); nationwideFor = '';
    return;
  }
  const q = new URLSearchParams({ ...rangeParams(), categories: cats.join(','), evidence: evs.join(','),
                                  bbox: map.getBounds().toBBoxString(), zoom: Math.round(map.getZoom()) });  // mid-flight zooms are fractional; the server wants a whole level
  const showPoints = map.getZoom() >= POINTS_ZOOM;
  loadNationwide(new URLSearchParams({ ...rangeParams(), categories: cats.join(','), evidence: evs.join(','), scope: 'nationwide' }), live);
  $('progress').classList.add('on');
  try {
    const [cells, found] = await Promise.all([getJSON('/api/heatmap?' + q), getJSON('/api/events?' + q)]);
    if (id !== seq) return;  // a newer request superseded this one
    renderReports(found, live);  // first: it measures the rows, which is cheap only while the page is still clean
    showHeat(cells);
    drawBubbles(showPoints ? [] : cells);  // close in, single-event dots take over
    points.clearLayers();
    map.getContainer().classList.toggle('pointed', showPoints);
    const ringed = new Set();
    const dots = showPoints ? perStory(found) : [];
    for (const e of dots) {
      // a report placed by a name sits on that town's or province's centre: from street level its dot read as the spot
      // itself (a stabbing in Intramuros on Manila's centre). A ring the size of the place says how far off it may be.
      if (APPROX_M[e.located] && !ringed.has(`${e.lat},${e.lng}`)) {
        ringed.add(`${e.lat},${e.lng}`);
        L.circle([e.lat, e.lng], { radius: APPROX_M[e.located], interactive: false, color: token('--ink-3'), weight: 1,
                                   opacity: .35, fillOpacity: .03 }).addTo(points);  // faint and solid: dozens overlap in a city
      }
      new Point([e.lat, e.lng], { ...dotStyle(e), pane: 'points', topic: topicOf(e.category), base: dotStyle(e) })
        .bindPopup(() => popup(e), popupOpts())
        .on('mouseover', () => lampOn([e.lat, e.lng])).on('mouseout', lampOff).addTo(points);
    }
    focusTopic(focused);
    // the same number as the Reports badge, while the answer holds every report in view; past that, the map's own count
    const total = found.length < 1000 ? perStory(found).length : cells.reduce((s, c) => s + c[2], 0);
    setStatus(`${total.toLocaleString()} ${total === 1 ? 'report' : 'reports'} in view`);
    if (wanted) {  // a link from the landing page names a report: open it, once
      const e = found.find(x => `${x.source} ${x.source_id}` === wanted);
      wanted = null;
      if (e) openReport(e);
    }
    $('hint').textContent = showPoints ? `${dots.length.toLocaleString()} newest drawn: the symbol is the topic, the ring how we know. Select one for details.`
                                       : 'Numbers count reports in the busiest areas; hover a small mark for its count. Zoom in to see single reports.';
  } catch (err) {
    if (id === seq) setStatus(`Could not load data: ${err.message || err}. Is server.py running?`, true);
  } finally {
    if (id === seq) $('progress').classList.remove('on');
  }
}


// ---- sources and history: what the server is collecting, from /api/status
const SOCIAL_JOBS = ['mastodon', 'bluesky', 'reddit', 'telegram', 'facebook', 'instagram', 'facebook-feeds', 'instagram-feeds', 'instagram-api', 'captures'];
const jobEvidence = n => n === 'gdelt' ? 'coded' : ['google-news', 'news-feeds', 'search'].includes(n) ? 'headline'
  : SOCIAL_JOBS.includes(n) ? 'social' : 'official';
const HISTORY_LABELS = { usgs: 'earthquakes', eonet: 'NASA events', 'google-news': 'headlines', acled: 'ACLED conflict events' };
let down = false;  // the server did not answer the last status poll
// the licences of these two ask for a credit on the map itself; each is added once and taken off the list
const CREDITS = {
  ucdp: 'Conflict data: <a href="https://ucdp.uu.se/">UCDP</a> (<a href="https://creativecommons.org/licenses/by/4.0/">CC BY 4.0</a>)',
  acled: 'Conflict data: <a href="https://acleddata.com/">ACLED</a> (Armed Conflict Location &amp; Event Data)',
};
let status = null, historyDone = -1, lastHistoryRefresh = 0, wasPulling = false;

function renderSources(st) {
  for (const n of Object.keys(CREDITS)) {
    if (((st.sources || {})[n] || {}).state !== 'ok') continue;  // no sources when not collecting
    map.attributionControl.addAttribution(CREDITS[n]);
    delete CREDITS[n];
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
  const live = st.live.running ? 'Pulling now.' : st.live.next_at ? `Next pull at ${hhmm(st.live.next_at)}.` : '';
  $('sources-note').textContent = `Sources are pulled every ${st.every_min} min while the server runs: earthquakes every 2 min, fire hotspots and volcano reports less often. Delay is the median time from event to map, for each source's newest pull. ${live}`;
  // 'x' only labels stored posts: the captures feed pulls them, so it would wait here forever. The Graph API and ACLED
  // are second ways to what is read without keys: the server names them only when theirs are set, and captures only
  // when it has a browser for them
  const names = [...new Set([...Object.keys(SOURCES).filter(n => !['collector', 'x', 'instagram-api', 'acled', 'captures'].includes(n)), ...Object.keys(st.sources)])]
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
    // feeds repeat their newest items every pull: how many were new says whether the source moved
    const n = s.state === 'running' ? 'pulling…' : s.new != null ? `${s.new.toLocaleString()} new / ${s.rows.toLocaleString()}`
      : s.rows != null ? `${s.rows.toLocaleString()} events` : s.state === 'waiting' ? 'waiting' : '';
    const sub = s.state === 'failed' ? el('small', { className: 'err', textContent: `${s.error_kind ? s.error_kind + ': ' : ''}${s.error}` })
      : el('small', { textContent: s.state === 'off' ? `${what}. ${s.error}`
          : `${what}${s.at ? ` · ${hhmm(s.at)}` : ''}${s.delay_min != null ? ` · delay ${delayText(s.delay_min)}` : ''}` });
    const row = el('li', { className: 'src' }, el('span', { className: 'dot' }), el('b', { textContent: label }),
                   el('span', { className: 'n num', textContent: n }), sub);
    row.dataset.state = s.state;
    list.append(row);
  }
}

const delayText = m => m < 120 ? `${m} min` : m < 2880 ? `${Math.round(m / 60)} h` : `${Math.round(m / 1440)} d`;

function showHistory() {
  const box = $('history'), start = $('start').value;
  const old = Boolean(start) && start < daysAgo(30);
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
    if (down) { down = false; clearTimeout(timer); load(true); }  // the server is back: show what came in meanwhile
    setLive();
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
  } catch { down = true; setLive(); }  // the last reports stay on screen, but nothing new comes in: say so
  const busy = status && status.collecting && (status.live.running || (status.history.total && status.history.done < status.history.total));
  setTimeout(pollStatus, busy ? 3000 : 15000);
}

// ---- layers: topic chips (what happened), evidence chips (how we know), and the full grid under "Edit"
function dotStyle(e) {
  const c = color(e.category), ground = token('--ground');
  const r = map.getZoom() < 9 ? 8 : map.getZoom() < 12 ? 10 : 12;  // small while the whole country's are in view
  const styles = { official: { radius: r, weight: 1.5, color: ground, fillColor: c, fillOpacity: 1, ink: ground },
                   headline: { radius: r, weight: 2, color: c, fillColor: ground, fillOpacity: .92, ink: c },
                   coded: { radius: r, weight: 2, color: c, dashArray: '3 2', fillColor: ground, fillOpacity: .92, ink: c },
                   social: { radius: r - 2, weight: 1, color: c, fillColor: ground, fillOpacity: .92, ink: c } };
  return styles[e.evidence] || styles.official;
}
const numCell = ev => { const n = el('span', { className: 'n num' }); n.dataset.ev = ev; return n; };  // dataset is read-only, so not via el()
const topicInputs = t => [...document.querySelectorAll(`#cats .group[data-topic="${t}"] input`)];
const evidenceOn = () => [...$('echips').children].filter(b => b.getAttribute('aria-pressed') === 'true').map(b => b.dataset.ev);
const countOf = (cat, evs) => evs.reduce((sum, v) => sum + ((counts[cat] || {})[v] || 0), 0);

function layerRow(c) {
  // satellite hotspots outnumber everything else ~50:1, so they start off to keep the other layers readable.
  // An empty layer starts on too: on a fresh store every layer is empty, and its first reports must show without a reload.
  const checked = c.id !== 'disaster.fire_hotspot';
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
    // crime has the most types: start it folded
    const box = el('details', { className: 'group', open: t.id !== 'crime' });
    box.dataset.topic = t.id;
    box.append(el('summary', { className: 'group-head grid-row' },
                  el('span', { className: 'layer-name' }, icon('chevron'), topicMark(t.id), el('span', { className: 'group-title', textContent: t.label })),
                  ...evidence.map(v => numCell(v.id))));
    for (const c of m.categories) if (c.topic === t.id) box.append(layerRow(c));
    $('cats').append(box);

    const chip = el('button', { type: 'button', className: 'gchip', title: t.label }, topicMark(t.id),
                    el('span', { className: 'label', textContent: t.label }), el('span', { className: 'n num' }));
    chip.dataset.topic = t.id;
    for (const [ev, on] of [['pointerenter', 1], ['focus', 1], ['pointerleave', 0], ['blur', 0]])
      chip.addEventListener(ev, () => focusTopic(on ? t.id : null));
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
  $('search').value = '';
  setRange(v.days);
}

// ---- the address holds what the map shows, so a reload keeps it and a copied link opens it: #days (or start and end),
// types, ev, q and at=lat,lng,zoom; open names one report (the landing page's links)
const linked = new URLSearchParams(location.hash.slice(1));
let wanted = linked.get('open');
const linkedAt = (linked.get('at') || '').split(',').map(Number);
const framed = linkedAt.length === 3 && linkedAt.every(Number.isFinite);  // the link says where to look: do not frame the country
if (framed) map.setView(linkedAt.slice(0, 2), linkedAt[2], { animate: false });
addEventListener('hashchange', () => location.reload());  // a link pasted over this one; saveState does not fire it
function saveState() {
  const s = new URLSearchParams(), days = document.querySelector('[data-days][aria-pressed="true"]')?.dataset.days;
  const inputs = [...document.querySelectorAll('#cats input')], evs = evidenceOn(), c = map.getCenter();
  if (days === 'custom') { s.set('start', $('start').value); s.set('end', $('end').value); } else if (days && days !== '7') s.set('days', days);
  if (inputs.some(i => String(i.checked) !== i.dataset.default)) s.set('types', inputs.filter(i => i.checked).map(i => i.value).join());
  if (evs.length !== evidence.length) s.set('ev', evs.join());
  if (searched()) s.set('q', searched());
  s.set('at', [c.lat.toFixed(4), c.lng.toFixed(4), +map.getZoom().toFixed(1)].join());
  history.replaceState(null, '', `#${String(s).replaceAll('%2C', ',')}`);
}
function openState() {
  applyView('all');
  if (linked.has('types')) { const on = linked.get('types').split(','); document.querySelectorAll('#cats input').forEach(i => { i.checked = on.includes(i.value); }); }
  if (linked.has('ev')) { const on = linked.get('ev').split(','); for (const b of $('echips').children) b.setAttribute('aria-pressed', String(on.includes(b.dataset.ev))); }
  $('search').value = linked.get('q') || '';
  const days = linked.get('days'), [start, end] = ['start', 'end'].map(k => linked.get(k));
  if (['1', '30', 'all'].includes(days)) setRange(days === 'all' ? days : +days);
  else if ([start, end].every(d => /^\d{4}-\d\d-\d\d$/.test(d || '')) && start <= end) { $('start').value = start; $('end').value = end; syncDates('custom'); }
}
function currentView() {
  if (searched()) return '';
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
    roll(chip.querySelector('.n'), on.length && evs.length ? compact.format(on.reduce((s, i) => s + countOf(i.value, evs), 0)) : '');
  }
  const checked = inputs.filter(i => i.checked).map(i => i.value);
  for (const chip of $('echips').children) {
    roll(chip.querySelector('.n'), compact.format(checked.reduce((s, c) => s + countOf(c, [chip.dataset.ev]), 0)));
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
  $('summary').textContent = [searched() && `“${searched()}”`, rangeText(), what, how].filter(Boolean).join(' · ');
  const view = currentView();
  $('view').value = view;
  $('reset').hidden = view === 'all';
}

function showUpdated(m) {
  dataFirst = m.first;
  $('updated').replaceChildren('Stored data ', el('span', { className: 'num', textContent: `${fmtDay.format(utc(m.first))} → ${fmtExact.format(utc(m.last))}` }),
                              ` · times in your time zone (${Intl.DateTimeFormat().resolvedOptions().timeZone})`);
}

untilDone(() => getJSON('/api/meta'), err => setStatus(`Could not load data: ${err.message || err}. Is server.py running? Trying again.`, true)).then(m => {
  for (const c of m.categories) labels[c.id] = c.label;
  buildLayers(m);
  if (m.last) showUpdated(m); else setStatus('No data yet: the server is collecting it now (see Sources).');
  openState();
  pollStatus();
});

$('cats').addEventListener('change', refresh);
// a typed date past the other one moves that one too: the server refuses start after end
$('start').addEventListener('change', () => { if (!$('start').value) return;  // cleared: wait for a whole date
                                            if ($('start').value > $('end').value) $('end').value = $('start').value; syncDates('custom'); });
$('end').addEventListener('change', () => { if (!$('end').value) return;
                                          if ($('end').value < $('start').value) $('start').value = $('end').value; syncDates('custom'); });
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
$('search').addEventListener('input', refresh);
$('view').addEventListener('change', () => { if ($('view').value) applyView($('view').value); });
// Escape closes the Edit grid, as Done does
// and an open report: Leaflet hears it only while the map itself has the focus. "/" goes to the search
addEventListener('keydown', e => {
  const typing = e.target.closest?.('input, select, textarea');
  if (e.key === '/' && !typing && !e.ctrlKey && !e.metaKey && !e.altKey) { e.preventDefault(); $('search').focus(); $('search').select(); }
  if (e.key !== 'Escape' || e.target === $('search')) return;  // there it clears the search, as in any search box
  if (!$('cats').hidden) { $('edit-layers').click(); $('edit-layers').focus(); } else map.closePopup();
});
// A dot's popup pans the map clear of the panels; reloading then would redraw the dots and close that popup.
// So a move with a popup open reloads once the popup closes.
let movedUnderPopup = false;
map.on('moveend', () => { if (popupOpen) movedUnderPopup = true; else refresh(); });

// ---- the Philippines: its border outlined and framed clear of the panel, and its status counted
untilDone(Places.load).then(f => {
  L.geoJSON(f, { interactive: false, style: { color: token('--ink-2'), weight: 1.5, dashArray: '5 4', fill: false } }).addTo(map);
  if (!framed) frameCountry(f);
  neatline();
  countryStatus(f);
  // counted once, "Today" went stale on a page left open (and wrong after midnight): recount every 5 minutes
  setInterval(() => { if (!document.hidden) countryStatus(f); }, 5 * LIVE_MS);
});
policeCount();
setInterval(() => { if (!document.hidden) policeCount(); }, 5 * LIVE_MS);

// ---- live: re-pull the view and the layer counts on a timer
function setLive() {
  const [state, text, why] = down ? ['down', 'Offline', 'The server is not answering. The reports shown are the last ones received.']
    : popupOpen || document.hidden ? ['paused', 'Paused', 'Updates wait until the open report is closed.']
    : status && !status.collecting ? ['idle', 'Not live', 'The server is not collecting: the map shows stored reports only.']
    : ['live', 'Live', 'New reports show within a minute.'];
  const chip = $('live');
  chip.dataset.state = state; chip.title = why;
  if (chip.textContent !== text) chip.textContent = text;
}
// body.popup-open: on phones the scale strip steps aside so it can't cover the popup
map.on('popupopen', ev => { popupOpen = true; setLive(); document.body.classList.add('popup-open'); lamp.home = ev.popup.getLatLng(); lampOn(lamp.home); })
   .on('popupclose', () => {
     popupOpen = false; setLive(); document.body.classList.remove('popup-open'); lampOff();
     if (movedUnderPopup) { movedUnderPopup = false; refresh(); }
   });
// back in a tab left for a while: catch up now, not at the next tick
document.addEventListener('visibilitychange', () => { setLive(); if (Date.now() - tickedAt >= LIVE_MS) tick(); });
let tickedAt = Date.now();
function tick() {
  if (document.hidden || popupOpen || !$('start').value) return;  // redrawing dots would close the popup being read
  const quick = document.querySelector('[data-days][aria-pressed="true"]');
  if (quick && quick.dataset.days !== 'custom') {  // a quick range keeps following the clock past midnight
    const end = new Date();
    $('end').value = day(end);
    if (quick.dataset.days !== 'all') $('start').value = startFor(+quick.dataset.days, end);  // "All" keeps its first day
  }
  clearTimeout(timer);
  tickedAt = Date.now();
  load(true);
}
setInterval(tick, LIVE_MS);


// ---- crime and police reports of the last 24 hours, 7 days, 30 days and year: the ranges of the time buttons, so each
// number is the one on the crime chip for that range. Filters and the search do not change it.
function policeCount() {
  const now = new Date();
  for (const b of document.querySelectorAll('[data-police]')) {
    const days = +b.dataset.police;
    const q = new URLSearchParams({ start: startFor(days, now), end: day(now), tz: tzParam(), hours: days === 1 ? '24' : '0' });
    getJSON('/api/meta?' + q).then(m => roll(b, m.categories.reduce((s, c) => s + (c.topic === 'crime' ? c.count : 0), 0).toLocaleString()))
      .catch(() => {});  // the last count stays; the Live chip says when the server is down
  }
}

// ---- the Philippines' status: how much is being reported inside its border, the last 7 days, day by day and by topic.
// Heat cells over its box at a fine zoom, kept only if they fall inside the border. Fire hotspots left out, as on
// the rest of the map. The level compares the last 24 hours with the six full days before today: a day so far against full
// days read "Easing" every morning. It measures reporting, not danger, and says so.
let statusSig = '';
async function countryStatus(f) {
  try {
    const m = await getJSON(`/api/meta?${new URLSearchParams({ tz: tzParam() })}`);
    const cats = m.categories.filter(c => c.id !== 'disaster.fire_hotspot');
    const bbox = [f.box.w, f.box.s, f.box.e, f.box.n].join(','), now = new Date();
    const days = [...Array(7)].map((_, i) => daysAgo(6 - i, now));
    // the 12 answers repeat most cells, and a border test walks every ring: test each cell once
    const known = new Map();
    const within = (lat, lng) => { const k = `${lat},${lng}`; if (!known.has(k)) known.set(k, Places.contains(f, lng, lat)); return known.get(k); };
    const inside = cells => cells.reduce((s, [lat, lng, n]) => s + (within(lat, lng) ? n : 0), 0);
    const ask = (start, end, ids, more = {}) => ids.length
      ? getJSON(`/api/heatmap?${new URLSearchParams({ start, end, tz: tzParam(), categories: ids.join(','), bbox, zoom: '9', ...more })}`).then(inside)
      : 0;
    const all = cats.map(c => c.id);
    const [last24, perDay, perTopic] = await Promise.all([
      ask(days[5], days[6], all, { hours: '24' }),
      Promise.all(days.map(d => ask(d, d, all))),
      Promise.all(m.topics.map(t => ask(days[0], days[6], cats.filter(c => c.topic === t.id).map(c => c.id)))),
    ]);
    const week = perDay.reduce((s, n) => s + n, 0), avg = (week - perDay[6]) / 6, ratio = last24 / Math.max(avg, 1);
    const [level, led, why] = !week ? ['Quiet', 'off', 'No reports placed inside this border in the last 7 days.']
      : ratio >= 2.5 && last24 >= 10 ? ['Surging', 'danger', `The last 24 hours have ${ratio.toFixed(1)}× the week's daily average.`]
      : ratio >= 1.4 ? ['Rising', 'amber', "The last 24 hours are running above the week's daily average."]
      : ratio <= .5 && avg >= 4 ? ['Easing', 'ink-2', "The last 24 hours are well below the week's daily average."]
      : ['Steady', 'ok', "The last 24 hours are in line with the week's daily average."];
    $('status-level').textContent = level;
    $('status-led').classList.toggle('off', led === 'off');
    if (led !== 'off') $('status-led').style.setProperty('--c', `var(--${led})`);
    $('title-block').dataset.level = level.toLowerCase();
    $('cond').hidden = false;
    $('status-why').textContent = `${why} Counts are reports placed inside the border. The average is of the six full days before today.`;
    const fmt = n => Math.round(n).toLocaleString();
    roll($('st-week'), fmt(week)); roll($('st-last'), fmt(last24)); roll($('st-avg'), fmt(avg));
    const sig = String([days, perDay, perTopic]);
    if (sig === statusSig) return;  // the recount found nothing new: leave the bars still
    statusSig = sig;
    const top = Math.max(1, ...perDay), wd = new Intl.DateTimeFormat(undefined, { weekday: 'short' });
    $('st-spark').replaceChildren(...perDay.map((n, i) => {
      const bar = el('i');
      bar.style.height = `${Math.max(6, 100 * n / top)}%`;
      bar.style.setProperty('--i', i);
      return el('li', { title: `${i === 6 ? 'Today' : days[i]}: ${n.toLocaleString()} reports` }, bar);
    }));
    $('st-days').replaceChildren(...perDay.map((n, i) => {
      const bar = el('i');
      bar.style.height = `${Math.max(4, 100 * n / top)}%`;
      bar.style.setProperty('--i', i);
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
      bar.style.setProperty('--i', i);
      return el('li', {}, dot, el('span', { textContent: t.label }), el('b', { className: 'num', textContent: perTopic[i].toLocaleString() }),
                el('span', { className: 'track' }, bar));
    }));
  } catch (err) {
    $('status-level').textContent = 'Status unavailable';
    $('status-why').textContent = `Could not count the reports: ${err.message || err}.`;
  }
}

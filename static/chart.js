'use strict';
// The map page's chart: the Leaflet map and what is drawn on it. Topic symbols, base tiles, heat, points, graticule,
// neatline, lamp and count bubbles. status.js and app.js load after it and use its names.
if (!window.L || !L.heatLayer) {  // the page has no other use for the CDN, so say what is missing instead of "Loading…"
  $('status').textContent = 'Could not load the map library from unpkg.com. Check the internet connection, then reload.';
  $('status').classList.add('error');
  throw new Error('Leaflet or leaflet.heat did not load');
}
const POINTS_ZOOM = 6;      // at or above this zoom, also draw individual events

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
const svg = (tag, attrs, ...kids) => {
  const e = document.createElementNS('http://www.w3.org/2000/svg', tag);
  for (const k in attrs) e.setAttribute(k, attrs[k]);
  e.append(...kids);
  return e;
};
const topicMark = t => svg('svg', { viewBox: '0 0 16 16', class: 'dot', 'aria-hidden': 'true', style: `fill: ${token(`--t-${t}`)}` },
                           svg('path', { d: TOPIC_SHAPE[t] || TOPIC_SHAPE.news, 'fill-rule': 'evenodd' }));
const icon = name => svg('svg', { 'aria-hidden': 'true' }, svg('use', { href: `#i-${name}` }));
const color = id => token(`--t-${topicOf(id)}`);

const phone = matchMedia('(max-width: 640px)');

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
const placeNames = L.tileLayer(ESRI, { ...tiles, style: 'Canvas/World_Dark_Gray_Reference', pane: 'labels' });
// Leaflet shows the old zoom's tiles, enlarged, until the new ones arrive: on a slow line that left names 16 times their
// size across the map. A name is of no use at another size, so the layer waits empty instead
placeNames._retainParent = () => false;
placeNames.addTo(map);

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

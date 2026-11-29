'use strict';
const POINTS_ZOOM = 6;      // at or above this zoom, also draw individual events
const REPORTS_SHOWN = 100;  // /api/events returns up to 1000, newest first
const LIVE_MS = 60e3;       // re-pull the view this often; run `python ingest.py --every 5` to keep the data fresh
const GROUPS = { disaster: 'Natural hazards', crime: 'Crime (police data + news)', news: 'Unrest and conflict (news)',
                 headline: 'News headlines', social: 'Social media posts' };

const $ = id => document.getElementById(id);
const el = (tag, props = {}, ...kids) => { const e = Object.assign(document.createElement(tag), props); e.append(...kids); return e; };
const icon = (name, cls = '') => {
  const s = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
  s.setAttribute('aria-hidden', 'true'); if (cls) s.setAttribute('class', cls);
  const u = document.createElementNS('http://www.w3.org/2000/svg', 'use');
  u.setAttribute('href', `#i-${name}`); s.append(u);
  return s;
};
const css = getComputedStyle(document.documentElement);
const token = name => css.getPropertyValue(name).trim();
const group = id => { const p = id.split('.')[0]; return p in GROUPS ? p : 'news'; };  // civil.* and conflict.* are news
const color = id => token(`--g-${group(id)}`);
const phone = matchMedia('(max-width: 640px)');
const labels = {};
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
// One world only: no side-by-side copies, and panning stops at the edges.
const WORLD = L.latLngBounds([-85, -180], [85, 180]);
const map = L.map('map', { zoomControl: false, preferCanvas: true, maxBounds: WORLD, maxBoundsViscosity: 1 });
// never zoom out past the level where the one world still fills the window (a world tile is 256px at zoom 0)
const fitWorld = () => map.setMinZoom(Math.ceil(Math.log2(Math.max(map.getSize().x, map.getSize().y) / 256)));
fitWorld();
map.on('resize', fitWorld);
map.setView([20, 0], Math.max(2, map.getMinZoom()));
// on desktop the panel covers the left 372px: shift the world so its centre sits in the visible part
if (!phone.matches) map.panBy([-(360 + 12) / 2, 0], { animate: false });
L.control.zoom({ position: 'topright' }).addTo(map);
const ESRI = 'https://server.arcgisonline.com/ArcGIS/rest/services/{style}/MapServer/tile/{z}/{y}/{x}';
const attribution = 'Imagery &copy; Esri, Maxar, Earthstar Geographics, and the GIS User Community';
const tiles = { maxZoom: 16, noWrap: true, bounds: WORLD };
L.tileLayer(ESRI, { ...tiles, style: 'World_Imagery', attribution, className: 'base-tiles' }).addTo(map);
map.createPane('labels').style.zIndex = 450;  // above the heat canvas (overlay pane, 400), below markers (600)
L.tileLayer(ESRI, { ...tiles, style: 'Reference/World_Boundaries_and_Places', pane: 'labels' }).addTo(map);

// The heat is drawn in six hard-edged bands, the same six as the scale strip.
const BANDS = [1, 2, 3, 4, 5, 6].map(i => token(`--b${i}`));
const gradient = {};
BANDS.forEach((c, i) => { gradient[i / BANDS.length + 0.001] = c; gradient[(i + 1) / BANDS.length] = c; });
$('scale').querySelector('.scale-bands').append(...BANDS.map(c => { const i = el('i'); i.style.background = c; return i; }));
// maxZoom 0 turns off leaflet.heat's zoom scaling: the server already aggregates per zoom.
// max 1.2: a typical cell scores ~0.2 of the busiest one; overlaps add up so dense clusters reach the top band.
const heat = L.heatLayer([], { radius: 16, blur: 12, maxZoom: 0, max: 1.2, minOpacity: 0.08, gradient }).addTo(map);
const points = L.layerGroup().addTo(map);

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
  const covered = phone.matches || $('panel').classList.contains('collapsed') ? 0 : $('panel').getBoundingClientRect().right;
  let labelled = 0;
  [...bins.values()].sort((a, b) => b.n - a.n).forEach(b => {
    const at = map.unproject([b.x / b.n, b.y / b.n], z);
    const top = labelled < BUBBLES_LABELLED && map.latLngToContainerPoint(at).x > covered + 28 && ++labelled > 0;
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
// days: 1, 7, 30, 'all', or 'custom' (the date inputs show only for custom)
const day = d => new Date(d - d.getTimezoneOffset() * 6e4).toISOString().slice(0, 10);  // local calendar day
const tzParam = () => String(new Date().getTimezoneOffset());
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
  $('start').value = days !== 'all' ? day(new Date(end - (days - 1) * 864e5)) : dataFirst ? day(utc(dataFirst)) : day(end);
  syncDates(days);
}

// ---- times: stored in UTC, shown in local time at the precision the source has
const utc = t => new Date(t.replace(' ', 'T') + 'Z');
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
  if (e.severity) chips.append(el('span', { className: 'chip', textContent: e.severity }));
  if (e.deaths) chips.append(el('span', { className: 'chip danger', textContent: `${e.deaths.toLocaleString()} killed` }));
  if (e.located === 'name') chips.append(el('span', { className: 'chip muted', textContent: 'Approximate place' }));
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
const short = (s, max = 60) => s && s.length > max ? `${s.slice(0, max - 1).trimEnd()}…` : s;  // alerts can name 20 provinces
// popups open clear of what floats over the map: the panel on desktop; the scale strip and the sheet on phones
const popupOpts = () => phone.matches
  ? { maxHeight: Math.round(innerHeight * .4), autoPanPaddingTopLeft: [10, 110], autoPanPaddingBottomRight: [10, $('panel').offsetHeight + 10] }
  : { autoPanPaddingTopLeft: [$('panel').getBoundingClientRect().right + 10, 10], autoPanPaddingBottomRight: [10, 10] };
const keyOf = e => e.url || `${e.title}${e.lat}${e.lng}`;
let shownKeys = new Set(), shownNewest = '';
function renderReports(all, live) {
  const seen = new Set();  // GDELT often codes one article as several events: list it once
  const evs = all.filter(e => { const k = keyOf(e); return !seen.has(k) && seen.add(k); });
  // NEW = arrived since the previous live refresh; a filter or map change starts a fresh baseline
  const isNew = e => live && !shownKeys.has(keyOf(e)) && e.event_time > shownNewest;
  const list = $('reports');
  let arrived = false;
  list.replaceChildren();
  const n = Math.min(evs.length, REPORTS_SHOWN);
  $('reports-badge').textContent = evs.length ? (evs.length >= 1000 ? '1k+' : evs.length.toLocaleString()) : '';
  $('reports-count').textContent = evs.length > n ? `Showing the newest ${n}.` : '';
  if (!evs.length) list.append(el('li', { className: 'empty-note', textContent: 'No reports in this view. Zoom out, widen the time range or turn on more layers.' }));
  for (const e of evs.slice(0, n)) {
    const dot = el('span', { className: 'dot' });
    dot.style.background = color(e.category);
    const meta = el('small', {}, el('span', { className: 'num', textContent: since(e), title: when(e) }),
                    el('span', { textContent: [short(e.place), labels[e.category], sourceName(e)].filter(Boolean).join(' · ') }));
    if (isNew(e)) { meta.prepend(el('span', { className: 'tag new', textContent: 'New' })); arrived = true; }
    if (e.deaths) meta.append(el('span', { className: 'tag danger', textContent: `${e.deaths} killed` }));
    if (e.located === 'name') meta.append(el('span', { className: 'tag', textContent: 'Approx. place', title: LOCATED.name }));
    const b = el('button', { type: 'button', className: 'report' }, dot, el('span', {}, el('b', { textContent: e.title || labels[e.category] }), meta));
    b.addEventListener('click', () => {
      if (phone.matches) setCollapsed(true);
      map.flyTo([e.lat, e.lng], Math.max(map.getZoom(), 10));
      L.popup(popupOpts()).setLatLng([e.lat, e.lng]).setContent(popup(e)).openOn(map);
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
const getJSON = url => fetch(url).then(r => r.ok ? r.json() : r.json().then(b => Promise.reject(b.error || r.statusText),
                                                                         () => Promise.reject(r.statusText)));

// Layer counts follow the selected dates. Re-fetched when the range changes, and on every live tick.
let countsFor = '';
function updateCounts(force) {
  const q = new URLSearchParams({ start: $('start').value, end: $('end').value, tz: tzParam() });
  if (!force && String(q) === countsFor) return;
  countsFor = String(q);
  getJSON('/api/meta?' + q).then(m => {
    if (String(q) !== countsFor) return;  // the range changed again meanwhile
    for (const c of m.categories) {
      const label = document.querySelector(`#cats input[value="${c.id}"]`)?.closest('.layer');
      if (!label) continue;
      label.querySelector('.n').textContent = c.count.toLocaleString();
      label.dataset.count = c.count;
      label.classList.toggle('empty', !c.count);
    }
    updateSummary();
    if (m.last) showUpdated(m);
  }).catch(() => {});
}

async function load(live = false) {
  const cats = [...document.querySelectorAll('#cats input:checked')].map(i => i.value);
  updateSummary();
  const id = ++seq;
  showHistory();
  updateCounts(live);
  if (!cats.length) {
    heat.setLatLngs([]); points.clearLayers(); bubbles.clearLayers();
    setStatus('No layers selected'); $('hint').textContent = '';
    renderReports([], false);
    return;
  }
  const q = new URLSearchParams({ start: $('start').value, end: $('end').value, tz: tzParam(), categories: cats.join(','),
                                  bbox: map.getBounds().toBBoxString(), zoom: Math.round(map.getZoom()) });  // mid-flight zooms are fractional; the server wants a whole level
  const showPoints = map.getZoom() >= POINTS_ZOOM;
  $('panel').classList.add('loading');
  try {
    const [cells, evs] = await Promise.all([getJSON('/api/heatmap?' + q), getJSON('/api/events?' + q)]);
    if (id !== seq) return;  // a newer request superseded this one
    const max = Math.log1p(cells.reduce((m, c) => Math.max(m, c[2]), 1));
    heat.setLatLngs(cells.map(([lat, lng, n]) => [lat, lng, Math.log1p(n) / max]));
    drawBubbles(showPoints ? [] : cells);  // close in, single-event dots take over
    renderReports(evs, live);
    points.clearLayers();
    for (const e of showPoints ? evs : []) {
      L.circleMarker([e.lat, e.lng], { radius: 5, weight: 1.5, color: token('--ground'), fillOpacity: .95, fillColor: color(e.category) })
        .bindPopup(() => popup(e), popupOpts()).addTo(points);
    }
    const total = cells.reduce((s, c) => s + c[2], 0);
    setStatus(`${total.toLocaleString()} events in view`);
    $('hint').textContent = showPoints ? `${evs.length.toLocaleString()} newest drawn as dots. Select one for details.`
                                       : 'Numbers count events in the busiest areas; hover a small mark for its count. Zoom in to see single events.';
  } catch (err) {
    if (id === seq) setStatus(`Could not load data: ${err}. Is server.py running?`, true);
  } finally {
    if (id === seq) $('panel').classList.remove('loading');
  }
}


// ---- sources and history: what the server is collecting, from /api/status
const SOURCES = {
  usgs: ['USGS earthquakes', 'Earthquakes M2.5+ worldwide'],
  emsc: ['EMSC earthquakes', 'Quakes USGS does not list, mostly Europe and the Mediterranean'],
  alerthub: ['IFRC Alert Hub', 'Severe and extreme official warnings from national agencies worldwide'],
  acled: ['ACLED', 'Battles, explosions, violence against civilians, protests, riots (free account)'],
  eonet: ['NASA EONET', 'Wildfires, storms, floods, volcanoes, drought'],
  firms: ['NASA FIRMS', 'Satellite fire hotspots, last 24 h'],
  gdacs: ['GDACS', 'UN/EU disaster alerts: cyclones, floods, volcanoes'],
  gvp: ['Smithsonian GVP', 'Weekly volcanic activity reports'],
  nws: ['US Weather Service', 'Severe and extreme warnings with an area'],
  gdelt: ['GDELT news events', 'Protests, clashes, assaults, arrests, coded from world news'],
  'google-news': ['Google News', 'Top stories, world and national news, and crisis searches, in 10 editions'],
  'news-feeds': ['Outlet RSS', '85 outlets worldwide (BBC in 19 sections, Al Jazeera, SCMP, Rappler, Arab News, Punch…) plus ReliefWeb disasters'],
  mastodon: ['Mastodon', 'Public posts tagged #earthquake, #protest, #shooting…'],
  bluesky: ['Bluesky', 'Post search (needs an app password)'],
  reddit: ['Reddit', 'Post search (needs a free app id)'],
  telegram: ['Telegram', 'Public channels you list'],
  facebook: ['Facebook', 'Pages you list, as RSS feeds from a bridge'],
  instagram: ['Instagram', 'Accounts you list, as RSS feeds from a bridge'],
  'instagram-api': ['Instagram (Graph API)', 'Business and creator accounts you list'],
  collector: ['Collector', 'Background collection'],
};
const sourceInfo = name => name.startsWith('police-')
  ? [`${name.slice(7).replace('-md', ' (MD)').replace(/^\w/, c => c.toUpperCase())} police`, 'Official incident reports']
  : SOURCES[name] || [name, ''];
const HISTORY_LABELS = { usgs: 'earthquakes', eonet: 'NASA events', 'google-news': 'headlines', acled: 'ACLED conflict events' };
let acledCredited = false;  // ACLED's terms ask for a credit on the map itself
let status = null, historyDone = -1, lastHistoryRefresh = 0;

function renderSources(st) {
  if (!acledCredited && (st.sources.acled || {}).state === 'ok') {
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
  $('sources-note').textContent = `Every source is pulled every ${st.every_min} min while the server runs (police hourly). ${live}`;
  const names = [...new Set([...Object.keys(SOURCES).filter(n => n !== 'collector'), ...Object.keys(st.sources)])]
    .filter(n => n !== 'collector' || st.sources.collector.state === 'failed');
  const on = names.filter(n => (st.sources[n] || {}).state !== 'off');
  const ok = on.filter(n => (st.sources[n] || {}).state === 'ok').length;
  const failed = on.filter(n => (st.sources[n] || {}).state === 'failed').length;
  $('sources-badge').textContent = `${ok}/${on.length}`;
  $('sources-btn').dataset.state = failed ? 'failed' : 'ok';  // the header dot turns red when any source failed
  $('sources-btn').setAttribute('aria-label', `Sources: ${ok} of ${on.length} working${failed ? `, ${failed} failed` : ''}`);
  for (const name of names) {
    const s = st.sources[name] || { state: 'waiting' };
    const [label, what] = sourceInfo(name);
    const n = s.state === 'running' ? 'pulling…' : s.rows != null ? `${s.rows.toLocaleString()} events` : s.state === 'waiting' ? 'waiting' : '';
    const sub = s.state === 'failed' ? el('small', { className: 'err', textContent: s.error })
      : el('small', { textContent: s.state === 'off' ? `${what}. ${s.error}` : `${what}${s.at ? ` · ${s.at.slice(11, 16)} UTC` : ''}` });
    const row = el('li', { className: 'src' }, el('span', { className: 'dot' }), el('b', { textContent: label }),
                   el('span', { className: 'n num', textContent: n }), sub);
    row.dataset.state = s.state;
    list.append(row);
  }
}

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
      'News events and police history are large downloads; to add them run ',
      el('code', { textContent: `python ingest.py --since ${start} --history gdelt,police` }));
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
  } catch { /* keep the last status on screen */ }
  const busy = status && status.collecting && (status.live.running || (status.history.total && status.history.done < status.history.total));
  setTimeout(pollStatus, busy ? 3000 : 15000);
}

// ---- layers
function category(c) {
  // satellite hotspots outnumber everything else ~50:1, so they start off to keep the other layers readable
  const checked = c.count > 0 && c.id !== 'disaster.fire_hotspot';
  const dot = el('span', { className: 'dot' });
  dot.style.background = color(c.id);
  const input = el('input', { type: 'checkbox', value: c.id, checked });
  input.dataset.default = String(checked);
  const only = el('button', { type: 'button', className: 'link only', textContent: 'Only' });
  only.setAttribute('aria-label', `Only ${c.label}`);
  only.addEventListener('click', ev => {
    ev.preventDefault();  // inside the label: don't also toggle this row's checkbox
    document.querySelectorAll('#cats input').forEach(i => { i.checked = i === input; });
    refresh();
  });
  const row = el('label', { className: 'layer' + (c.count ? '' : ' empty') }, input, dot,
                 el('span', { textContent: c.label }), only, el('span', { className: 'n num', textContent: c.count.toLocaleString() }));
  row.dataset.count = c.count;
  return row;
}

// Each group is one chip: on, partly on (mixed) or off. "Edit layers" opens the full list underneath.
const GROUP_CHIP = { disaster: 'Hazards', crime: 'Crime', news: 'Unrest', headline: 'Headlines', social: 'Social' };
const groupInputs = g => [...document.querySelectorAll(`#cats .group[data-group="${g}"] input`)];
function buildLayers(m) {
  for (const [g, title] of Object.entries(GROUPS)) {
    // crime has 15 categories: start it folded
    const box = el('details', { className: 'group', open: g !== 'crime' });
    box.dataset.group = g;
    const dot = el('span', { className: 'dot' });
    dot.style.background = token(`--g-${g}`);
    box.append(el('summary', { className: 'group-head' }, icon('chevron'), dot, el('span', { className: 'group-title', textContent: title })));
    for (const c of m.categories) if (group(c.id) === g) box.append(category(c));
    $('cats').append(box);

    const chipDot = el('span', { className: 'dot' });
    chipDot.style.background = token(`--g-${g}`);
    const chip = el('button', { type: 'button', className: 'gchip', title: title }, chipDot,
                    el('span', { textContent: GROUP_CHIP[g] }), el('span', { className: 'n num' }));
    chip.dataset.group = g;
    chip.addEventListener('click', () => {  // all on unless already all on, then all off
      const ins = groupInputs(g), on = !ins.every(i => i.checked);
      ins.forEach(i => { i.checked = on; });
      refresh();
    });
    $('gchips').append(chip);
  }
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
function updateSummary() {
  const rows = [...document.querySelectorAll('#cats .layer')];
  if (!rows.length) return;
  for (const chip of $('gchips').children) {
    const ins = groupInputs(chip.dataset.group), on = ins.filter(i => i.checked).length;
    chip.setAttribute('aria-pressed', on === 0 ? 'false' : on === ins.length ? 'true' : 'mixed');
    const n = ins.reduce((sum, i) => sum + (i.checked ? +i.closest('.layer').dataset.count : 0), 0);
    chip.querySelector('.n').textContent = on ? compact.format(n) : '';
  }
  // empty layers (no events in the range) are not worth naming as "off"
  const live = rows.filter(r => !r.classList.contains('empty'));
  const off = live.filter(r => !r.querySelector('input').checked);
  const layers = off.length === 0 ? 'all layers'
    : off.length === live.length ? 'no layers'
    : off.length <= 2 ? `${off.map(r => r.querySelector('span:not(.dot):not(.n)').textContent).join(', ')} off`
    : `${live.length - off.length} of ${live.length} layers`;
  $('summary').textContent = [rangeText(), layers].filter(Boolean).join(' · ');
  const isDefault = document.querySelector('[data-days="7"]').getAttribute('aria-pressed') === 'true'
    && rows.every(r => { const i = r.querySelector('input'); return String(i.checked) === i.dataset.default; });
  $('reset').hidden = isDefault;
}

function showUpdated(m) {
  dataFirst = m.first;
  $('updated').replaceChildren('Stored data ', el('span', { className: 'num', textContent: `${fmtDay.format(utc(m.first))} → ${fmtExact.format(utc(m.last))}` }),
                              ` · times in your time zone (${Intl.DateTimeFormat().resolvedOptions().timeZone})`);
}

getJSON('/api/meta').then(m => {
  for (const c of m.categories) labels[c.id] = c.label;
  buildLayers(m);
  if (!m.last) { setStatus('No data yet: the server is collecting it now (see Sources).'); setRange(7); return; }
  showUpdated(m);
  setRange(7);
}).catch(err => setStatus(`Could not load data: ${err}. Is server.py running?`, true))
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
  if (phone.matches) setSheet(open ? 'full' : 'half');
  $('edit-layers').setAttribute('aria-expanded', String(open));
  $('edit-layers').textContent = open ? 'Done' : 'Edit layers';
});
$('reset').addEventListener('click', () => {
  document.querySelectorAll('#cats input').forEach(i => { i.checked = i.dataset.default === 'true'; });
  setRange(7);
});
map.on('moveend', refresh);

// ---- live: re-pull the view and the layer counts on a timer
let popupOpen = false;
const setLive = () => { $('live').dataset.state = popupOpen || document.hidden ? 'paused' : 'live';
                        $('live').textContent = popupOpen ? 'Paused' : 'Live'; };
// body.popup-open: on phones the scale strip steps aside so it can't cover the popup
map.on('popupopen', () => { popupOpen = true; setLive(); document.body.classList.add('popup-open'); })
   .on('popupclose', () => { popupOpen = false; setLive(); document.body.classList.remove('popup-open'); });
document.addEventListener('visibilitychange', setLive);
setInterval(() => {
  if (document.hidden || popupOpen || !$('start').value) return;  // redrawing dots would close the popup being read
  const quick = document.querySelector('[data-days][aria-pressed="true"]');
  if (quick && !['all', 'custom'].includes(quick.dataset.days)) {  // a quick range keeps following the clock past midnight
    const end = new Date();
    $('end').value = day(end);
    $('start').value = day(new Date(end - (quick.dataset.days - 1) * 864e5));
  }
  clearTimeout(timer);
  load(true);
}, LIVE_MS);

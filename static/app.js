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
  for (const b of bins.values()) {
    const at = map.unproject([b.x / b.n, b.y / b.n], z), size = Math.round(24 + 6 * Math.log10(b.n));
    L.marker(at, { title: `${b.n.toLocaleString()} events. Select to zoom in.`, alt: `${b.n} events`,
                   icon: L.divIcon({ className: 'bubble num', html: compact.format(b.n), iconSize: [size, size] }) })
      .on('click', () => map.setView(at, Math.min(z + 2, POINTS_ZOOM)))
      .addTo(bubbles);
  }
}

// ---- panel: sidebar on desktop, bottom sheet (collapsed at start) on phones
function setCollapsed(c) {
  $('panel').classList.toggle('collapsed', c);
  $('toggle').setAttribute('aria-expanded', String(!c));
}
$('toggle').addEventListener('click', () => setCollapsed(!$('panel').classList.contains('collapsed')));
setCollapsed(phone.matches);

// ---- tabs (arrow keys move between them, per the ARIA tabs pattern)
const tabs = [$('tab-layers'), $('tab-reports'), $('tab-sources')];
function selectTab(tab) {
  for (const t of tabs) {
    const on = t === tab;
    t.setAttribute('aria-selected', String(on));
    t.tabIndex = on ? 0 : -1;
    $(t.getAttribute('aria-controls')).hidden = !on;
  }
}
tabs.forEach((t, i) => {
  t.addEventListener('click', () => selectTab(t));
  t.addEventListener('keydown', e => {
    if (e.key !== 'ArrowLeft' && e.key !== 'ArrowRight') return;
    const next = tabs[(i + (e.key === 'ArrowRight' ? 1 : tabs.length - 1)) % tabs.length];
    selectTab(next); next.focus();
  });
});

// ---- time range. The date inputs are days in this browser's time zone; the server is told the offset.
const day = d => new Date(d - d.getTimezoneOffset() * 6e4).toISOString().slice(0, 10);  // local calendar day
const tzParam = () => String(new Date().getTimezoneOffset());
function syncDates(days) {
  $('end').min = $('start').value;
  $('start').max = $('end').value;
  document.querySelectorAll('[data-days]').forEach(b => b.setAttribute('aria-pressed', String(b.dataset.days === String(days))));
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
  div.append(el('p', { className: 'pop-meta' }, `${sourceInfo(e.source)[0]} · `, el('span', { className: 'num', textContent: `${e.event_time} UTC` })));
  const link = sourceLink(e);
  if (link) div.append(link);
  return div;
}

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
  $('reports-count').textContent = evs.length ? `Newest ${n} of ${evs.length >= 1000 ? '1,000+' : evs.length.toLocaleString()} in view.` : '';
  if (!evs.length) list.append(el('li', { className: 'empty-note', textContent: 'No reports in this view. Zoom out, widen the time range or turn on more layers.' }));
  for (const e of evs.slice(0, n)) {
    const dot = el('span', { className: 'dot' });
    dot.style.background = color(e.category);
    const meta = el('small', {}, el('span', { className: 'num', textContent: since(e), title: when(e) }),
                    el('span', { textContent: [e.place, labels[e.category], sourceInfo(e.source)[0]].filter(Boolean).join(' · ') }));
    if (isNew(e)) { meta.prepend(el('span', { className: 'tag new', textContent: 'New' })); arrived = true; }
    if (e.deaths) meta.append(el('span', { className: 'tag danger', textContent: `${e.deaths} killed` }));
    if (e.located === 'name') meta.append(el('span', { className: 'tag', textContent: 'Approx. place', title: LOCATED.name }));
    const b = el('button', { type: 'button', className: 'report' }, dot, el('span', {}, el('b', { textContent: e.title || labels[e.category] }), meta));
    b.addEventListener('click', () => {
      if (phone.matches) setCollapsed(true);
      map.flyTo([e.lat, e.lng], Math.max(map.getZoom(), 10));
      L.popup().setLatLng([e.lat, e.lng]).setContent(popup(e)).openOn(map);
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
      const label = document.querySelector(`#cats input[value="${c.id}"]`)?.closest('.cat');
      if (!label) continue;
      label.querySelector('.n').textContent = c.count.toLocaleString();
      label.classList.toggle('empty', !c.count);
    }
    if (m.last) showUpdated(m);
  }).catch(() => {});
}

async function load(live = false) {
  const cats = [...document.querySelectorAll('#cats input:checked')].map(i => i.value);
  $('layers-count').textContent = `${cats.length}/${Object.keys(labels).length}`;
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
                                  bbox: map.getBounds().toBBoxString(), zoom: map.getZoom() });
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
        .bindPopup(() => popup(e)).addTo(points);
    }
    const total = cells.reduce((s, c) => s + c[2], 0);
    setStatus(`${total.toLocaleString()} events in view`);
    $('hint').textContent = showPoints ? `${evs.length.toLocaleString()} newest drawn as dots. Select one for details.`
                                       : `Numbers are events per area. Zoom to level ${POINTS_ZOOM} or closer to see single events.`;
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
    return;
  }
  const live = st.live.running ? 'Pulling now.' : st.live.next_at ? `Next pull at ${st.live.next_at.slice(11, 16)} UTC.` : '';
  $('sources-note').textContent = `Every source is pulled every ${st.every_min} min while the server runs (police hourly). ${live}`;
  const names = [...new Set([...Object.keys(SOURCES).filter(n => n !== 'collector'), ...Object.keys(st.sources)])]
    .filter(n => n !== 'collector' || st.sources.collector.state === 'failed');
  const on = names.filter(n => (st.sources[n] || {}).state !== 'off');
  $('sources-badge').textContent = `${on.filter(n => (st.sources[n] || {}).state === 'ok').length}/${on.length}`;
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
  return el('label', { className: 'cat' + (c.count ? '' : ' empty') },
            el('input', { type: 'checkbox', value: c.id, checked }), dot,
            el('span', { textContent: c.label }), el('span', { className: 'n num', textContent: c.count.toLocaleString() }));
}

function buildLayers(m) {
  for (const [g, title] of Object.entries(GROUPS)) {
    // crime has 15 categories: start it folded
    const box = el('details', { className: 'group', open: g !== 'crime' });
    const dot = el('span', { className: 'dot' });
    dot.style.background = token(`--g-${g}`);
    const head = el('summary', { className: 'group-head' }, icon('chevron'), dot, el('span', { className: 'group-title', textContent: title }));
    for (const [text, on] of [['All', true], ['None', false]]) {
      const b = el('button', { type: 'button', className: 'link', textContent: text });
      b.setAttribute('aria-label', `${text} ${title}`);
      b.addEventListener('click', ev => {
        ev.preventDefault();  // inside <summary>: don't fold the group
        box.querySelectorAll('input').forEach(i => { i.checked = on; });
        refresh();
      });
      head.append(b);
    }
    box.append(head);
    for (const c of m.categories) if (group(c.id) === g) box.append(category(c));
    $('cats').append(box);
  }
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
$('start').addEventListener('change', () => syncDates(0));
$('end').addEventListener('change', () => syncDates(0));
document.querySelectorAll('[data-days]').forEach(b => b.addEventListener('click', () =>
  setRange(b.dataset.days === 'all' ? 'all' : +b.dataset.days)));
map.on('moveend', refresh);

// ---- live: re-pull the view and the layer counts on a timer
let popupOpen = false;
const setLive = () => { $('live').dataset.state = popupOpen || document.hidden ? 'paused' : 'live';
                        $('live').textContent = popupOpen ? 'Paused' : 'Live'; };
map.on('popupopen', () => { popupOpen = true; setLive(); }).on('popupclose', () => { popupOpen = false; setLive(); });
document.addEventListener('visibilitychange', setLive);
setInterval(() => {
  if (document.hidden || popupOpen || !$('start').value) return;  // redrawing dots would close the popup being read
  const quick = document.querySelector('[data-days][aria-pressed="true"]');
  if (quick && quick.dataset.days !== 'all') {  // a quick range keeps following the clock past midnight
    const end = new Date();
    $('end').value = day(end);
    $('start').value = day(new Date(end - (quick.dataset.days - 1) * 864e5));
  }
  clearTimeout(timer);
  load(true);
}, LIVE_MS);

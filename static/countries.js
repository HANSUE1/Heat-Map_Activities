'use strict';
// Country picker: every country coloured by its reports in the last 7 days, in the map's six bands.
// Selecting one (on the map, in the list or by search) opens /map.html?country=<ISO>.
const $ = id => document.getElementById(id);
const css = getComputedStyle(document.documentElement);
const token = name => css.getPropertyValue(name).trim();
const BANDS = [1, 2, 3, 4, 5, 6].map(i => token(`--b${i}`));
const phone = matchMedia('(max-width: 640px)');
const day = d => new Date(d - d.getTimezoneOffset() * 6e4).toISOString().slice(0, 10);
const now = new Date();
const range = { start: day(new Date(now - 6 * 864e5)), end: day(now), tz: String(now.getTimezoneOffset()) };
const getJSON = url => fetch(url).then(r => r.ok ? r.json() : Promise.reject(new Error(r.statusText)));
const el = (tag, props = {}, ...kids) => { const e = Object.assign(document.createElement(tag), props); e.append(...kids); return e; };

$('scale').querySelector('.scale-bands').append(...BANDS.map(c => { const i = el('i'); i.style.background = c; return i; }));

// ---- the map: one world, the same dimmed imagery as the heat map
const WORLD = L.latLngBounds([-60, -180], [85, 180]);
const map = L.map('map', { zoomControl: false, maxBounds: WORLD, maxBoundsViscosity: 1 });
const fitWorld = () => map.setMinZoom(Math.ceil(Math.log2(Math.max(map.getSize().x, map.getSize().y) / 256)));
fitWorld();
map.on('resize', fitWorld);
map.setView([20, 0], Math.max(2, map.getMinZoom()));
L.control.zoom({ position: 'topright' }).addTo(map);
const ESRI = 'https://server.arcgisonline.com/ArcGIS/rest/services/{style}/MapServer/tile/{z}/{y}/{x}';
L.tileLayer(ESRI, { style: 'Canvas/World_Light_Gray_Base', maxZoom: 10, noWrap: true, bounds: WORLD,
                    attribution: 'Basemap &copy; Esri, HERE, Garmin · Borders: Natural Earth' }).addTo(map);
map.createPane('labels').style.zIndex = 450;  // place names above the shading
L.tileLayer(ESRI, { style: 'Canvas/World_Light_Gray_Reference', maxZoom: 10, noWrap: true, bounds: WORLD, pane: 'labels' }).addTo(map);

let counts = new Map(), peak = 1, layer = null;
const band = n => n ? BANDS[Math.min(5, Math.floor(6 * Math.log1p(n) / Math.log1p(peak)))] : null;
const style = f => {
  const c = band(counts.get(f.properties.iso) || 0);
  return { color: token('--ink'), weight: .5, opacity: .35, fillColor: c || token('--muted'), fillOpacity: c ? .72 : .05 };
};
const label = f => {
  const n = counts.get(f.properties.iso) || 0;
  return `${f.properties.name} · ${n ? `≈${n.toLocaleString()} reports` : 'no reports'}`;
};

function highlight(iso, on) {
  layer && layer.eachLayer(l => {
    if (l.feature.properties.iso !== iso) return;
    l.setStyle(on ? { color: token('--ink'), weight: 2.5, opacity: 1 } : { color: token('--ink'), weight: .5, opacity: .35 });
    if (on) l.bringToFront();
  });
}

// ---- data: heat cells at a fine grid, counted into the country each falls in
$('panel').classList.add('loading');
Promise.all([Places.load(), getJSON(`/api/meta?${new URLSearchParams(range)}`)]).then(async ([features, m]) => {
  const cats = m.categories.filter(c => c.id !== 'disaster.fire_hotspot').map(c => c.id);
  const cells = await getJSON(`/api/heatmap?${new URLSearchParams({ ...range, categories: cats.join(','), bbox: '-180,-90,180,90', zoom: '7' })}`);
  counts = await Places.countBy(cells);
  peak = Math.max(1, ...counts.values());
  const total = [...counts.values()].reduce((s, n) => s + n, 0);
  $('status').textContent = `${total.toLocaleString()} reports · ${counts.size} countries · 7 days`;

  layer = L.geoJSON({ type: 'FeatureCollection', features }, {
    style,
    onEachFeature: (f, l) => {
      l.bindTooltip(() => label(f), { sticky: true, direction: 'top', className: 'country-tip' });
      l.on('mouseover', () => highlight(f.properties.iso, true)).on('mouseout', () => highlight(f.properties.iso, false))
       .on('click', () => Places.go(f.properties.iso));
    },
  }).addTo(map);

  const top = features.filter(f => counts.get(f.properties.iso))
    .sort((a, b) => counts.get(b.properties.iso) - counts.get(a.properties.iso)).slice(0, 15);
  $('busiest').replaceChildren(...top.map((f, i) => {
    const iso = f.properties.iso, n = counts.get(iso);
    const sw = el('span', { className: 'swatch' });
    sw.style.background = band(n);
    const b = el('button', { type: 'button', className: 'country' }, el('span', { className: 'rank num', textContent: i + 1 }), sw,
                 el('span', { className: 'name', textContent: f.properties.name }), el('span', { className: 'n num', textContent: `≈${n.toLocaleString()}` }));
    b.addEventListener('click', () => Places.go(iso));
    for (const [ev, on] of [['mouseenter', true], ['focus', true], ['mouseleave', false], ['blur', false]]) b.addEventListener(ev, () => highlight(iso, on));
    return el('li', {}, b);
  }));
}).catch(err => {
  $('status').textContent = `Could not load the counts: ${err.message}. Is server.py running?`;
  $('status').classList.add('error');
}).finally(() => $('panel').classList.remove('loading'));

// ---- search: Enter or Open goes to the highlighted or best-matching country
const pick = Places.attachSearch($('q'), $('q-list'));
$('find').addEventListener('submit', async e => {
  e.preventDefault();
  if (!$('q').value.trim()) return;
  if (!await pick()) $('find-msg').textContent = `No country called "${$('q').value.trim()}". Try its English name.`;
});
$('q').addEventListener('input', () => { $('find-msg').textContent = ''; });

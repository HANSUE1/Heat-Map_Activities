'use strict';
// Landing: the live world heat map sits behind the page. Scrolling through "how we know" shows the official reports
// alone, then adds headlines, coded news and posts, one evidence level per step. Counts are the last 7 days, live.
const $ = id => document.getElementById(id);
const css = getComputedStyle(document.documentElement);
const BANDS = [1, 2, 3, 4, 5, 6].map(i => css.getPropertyValue(`--b${i}`).trim());
const gradient = {};
BANDS.forEach((c, i) => { gradient[i / BANDS.length + 0.001] = c; gradient[(i + 1) / BANDS.length] = c; });  // the map's six hard bands
const LEVELS = ['official', 'headline', 'coded', 'social'];
const STEPS = { all: LEVELS, official: LEVELS.slice(0, 1), headline: LEVELS.slice(0, 2), coded: LEVELS.slice(0, 3), social: LEVELS };
const day = d => new Date(d - d.getTimezoneOffset() * 6e4).toISOString().slice(0, 10);  // local calendar day
const now = new Date();
const range = { start: day(new Date(now - 6 * 864e5)), end: day(now), tz: String(now.getTimezoneOffset()) };
const getJSON = url => fetch(url).then(r => r.ok ? r.json() : Promise.reject(new Error(r.statusText)));

// ---- the stage: a still world map, nothing to drag; the page scrolls over it
const map = L.map('stage', { zoomControl: false, dragging: false, scrollWheelZoom: false, doubleClickZoom: false, boxZoom: false,
                             keyboard: false, touchZoom: false, zoomSnap: 0, worldCopyJump: false });
L.tileLayer('https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}',
            { maxZoom: 6, noWrap: true, bounds: [[-85, -180], [85, 180]], className: 'base-tiles',  // no tiles past the edges
              attribution: 'Imagery &copy; Esri, Maxar, Earthstar Geographics' }).addTo(map);
const heat = L.heatLayer([], { radius: 14, blur: 12, maxZoom: 0, max: 1.2, minOpacity: 0.08, gradient }).addTo(map);
const wide = matchMedia('(min-width: 900px)');
// on wide screens the copy holds the left of the page, so the land sits to its right
const frame = () => map.fitBounds([[-55, -168], [75, 180]], { paddingTopLeft: [wide.matches ? Math.min(innerWidth * .38, 600) : 0, 40] });
frame();
addEventListener('resize', frame);

// ---- data: one heat request per evidence level, the same layers the map opens with (fire hotspots off)
const cells = {};
let peak = 1, shown = null, current = 'all';
function show(step) {
  if (step === shown || !cells.official) return;
  shown = step;
  const sum = new Map();
  for (const ev of STEPS[step]) for (const [lat, lng, n] of cells[ev]) { const k = `${lat},${lng}`; sum.set(k, (sum.get(k) || 0) + n); }
  // scaled to the busiest cell with every level on, so the early steps look as sparse as they are
  heat.setLatLngs([...sum].map(([k, n]) => [...k.split(',').map(Number), Math.log1p(n) / peak]));
  document.body.dataset.step = step;
}

getJSON(`/api/meta?${new URLSearchParams(range)}`).then(async m => {
  const cats = m.categories.filter(c => c.id !== 'disaster.fire_hotspot');
  const by = Object.fromEntries(LEVELS.map(ev => [ev, cats.reduce((s, c) => s + (c.evidence[ev] || 0), 0)]));
  for (const ev of LEVELS) document.querySelectorAll(`[data-count="${ev}"]`).forEach(b => { b.textContent = by[ev].toLocaleString(); });
  $('total').textContent = LEVELS.reduce((s, ev) => s + by[ev], 0).toLocaleString();
  const q = { ...range, categories: cats.map(c => c.id).join(','), bbox: '-180,-90,180,90', zoom: String(Math.max(2, Math.round(map.getZoom()))) };
  const got = await Promise.all(LEVELS.map(ev => getJSON(`/api/heatmap?${new URLSearchParams({ ...q, evidence: ev })}`)));
  LEVELS.forEach((ev, i) => { cells[ev] = got[i]; });
  const all = new Map();
  for (const ev of LEVELS) for (const [lat, lng, n] of cells[ev]) { const k = `${lat},${lng}`; all.set(k, (all.get(k) || 0) + n); }
  peak = Math.log1p(Math.max(1, ...all.values()));
  show(current || 'all');
}).catch(() => {
  $('total').textContent = 'No';
  document.querySelector('.live-line').append(' (the map server is not answering; start it with python server.py)');
});

// ---- the scroll story: the step crossing the middle of the screen decides what the map shows
const io = new IntersectionObserver(entries => {
  for (const e of entries) {
    e.target.toggleAttribute('data-active', e.isIntersecting);
    if (e.isIntersecting) { current = e.target.dataset.step; show(current); }
  }
}, { rootMargin: '-45% 0px -45% 0px' });
document.querySelectorAll('[data-step]').forEach(s => io.observe(s));

// ---- the primary action: find a country, open its heat map
const pick = Places.attachSearch($('q'), $('q-list'));
const msg = Object.assign(document.createElement('p'), { className: 'find-msg', role: 'status' });
$('hero-find').after(msg);
$('hero-find').addEventListener('submit', async e => {
  e.preventDefault();
  if (!$('q').value.trim()) { location.href = '/map.html'; return; }
  if (!await pick()) msg.textContent = `No country called "${$('q').value.trim()}". Try its English name, or pick from the map of countries.`;
});
$('q').addEventListener('input', () => { msg.textContent = ''; });

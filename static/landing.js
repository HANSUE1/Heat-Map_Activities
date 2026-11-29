'use strict';
// Landing: the newest real reports run as a ticker under the LED world, and a strip map that shows one sourcing level
// at a time. Every number is live from the server: the last 7 days, fire hotspots left out as on the map.
const $ = id => document.getElementById(id);
const el = (tag, props = {}, ...kids) => { const e = Object.assign(document.createElement(tag), props); e.append(...kids); return e; };
const css = getComputedStyle(document.documentElement);
const token = name => css.getPropertyValue(name).trim();
const BANDS = [1, 2, 3, 4, 5, 6].map(i => token(`--b${i}`));
const gradient = {};
BANDS.forEach((c, i) => { gradient[i / BANDS.length + 0.001] = c; gradient[(i + 1) / BANDS.length] = c; });  // six hard bands
const LEVELS = ['official', 'headline', 'coded', 'social'];
const NAMES = { all: 'All sourcing', official: 'Official and measured', headline: 'News headlines', coded: 'Machine-coded news', social: 'Social posts' };
const day = d => new Date(d - d.getTimezoneOffset() * 6e4).toISOString().slice(0, 10);  // local calendar day
const now = new Date();
const range = { start: day(new Date(now - 6 * 864e5)), end: day(now), tz: String(now.getTimezoneOffset()) };
const getJSON = url => fetch(url).then(r => r.ok ? r.json() : Promise.reject(new Error(r.statusText)));

// ---- the strip map: still and dark, the heat in the six bands adding light
const map = L.map('stage', { zoomControl: false, dragging: false, scrollWheelZoom: false, doubleClickZoom: false, boxZoom: false,
                             keyboard: false, touchZoom: false, zoomSnap: 0, attributionControl: false });
L.tileLayer('https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Dark_Gray_Base/MapServer/tile/{z}/{y}/{x}',
            { maxZoom: 6, noWrap: true, bounds: [[-85, -180], [85, 180]] }).addTo(map);
const heat = L.heatLayer([], { radius: 12, blur: 10, maxZoom: 0, max: 1.2, minOpacity: 0.08, gradient }).addTo(map);
const frame = () => map.fitBounds([[-50, -165], [72, 178]], { padding: [6, 6] });
frame();
addEventListener('resize', frame);

const cells = {};
let peak = 1, shown = 'all';
function show(step) {
  shown = step;
  for (const b of document.querySelectorAll('.level')) b.setAttribute('aria-pressed', String(b.dataset.step === step));
  $('strip-caption').textContent = NAMES[step];
  if (!cells.official) return;
  const sum = new Map();
  for (const ev of step === 'all' ? LEVELS : [step]) for (const [lat, lng, n] of cells[ev]) { const k = `${lat},${lng}`; sum.set(k, (sum.get(k) || 0) + n); }
  // scaled to the busiest cell with every level on, so a thin level looks as thin as it is
  heat.setLatLngs([...sum].map(([k, n]) => [...k.split(',').map(Number), Math.log1p(n) / peak]));
}
document.querySelectorAll('.level').forEach(b => b.addEventListener('click', () => show(b.dataset.step)));

// ---- the wire: the newest reports, set as wire items
const EV = { official: 'Official', headline: 'Headline', coded: 'Coded', social: 'Post' };
const dateline = e => {
  const first = (e.place || '').split(/[,;]| - /)[0].trim();
  const pick = first && first.length <= 32 && !first.includes(':') ? first : e.country || first || 'Location withheld';
  return (pick.length > 40 ? `${pick.slice(0, 39)}…` : pick).toUpperCase();
};
const rel = new Intl.RelativeTimeFormat(undefined, { numeric: 'auto', style: 'short' });
const ago = e => { const m = Math.round((new Date(e.event_time.replace(' ', 'T') + 'Z') - Date.now()) / 6e4);
                   return Math.abs(m) < 60 ? rel.format(m, 'minute') : rel.format(Math.round(m / 60), 'hour'); };
function renderWire(events, labels, colors) {
  const seen = new Set();
  const items = events.filter(e => e.time_precision === 'exact' && e.event_time <= new Date().toISOString().replace('T', ' ').slice(0, 19))
    .filter(e => { const k = e.url || e.title; return !seen.has(k) && seen.add(k); }).slice(0, 10);
  $('wire').replaceChildren(...items.map(e => {
    const kind = el('span', { className: 'kind', textContent: labels[e.category] || '' });
    kind.style.color = colors[e.category.split('.')[0]];
    const mark = el('span', { className: 'ev' });
    mark.dataset.ev = e.evidence;
    mark.style.setProperty('--c', colors[e.category.split('.')[0]]);
    return el('li', {}, el('a', { href: `/map.html`, className: 'wire-item' },
      el('span', { className: 'slug' }, `${dateline(e)} · `, kind),
      el('span', { className: 'headline', textContent: e.title || labels[e.category] }),
      el('span', { className: 'line' }, el('span', { className: 'num', textContent: `${e.event_time.slice(11, 16)}Z · ${ago(e)}` }),
         el('span', { className: 'sourcing' }, mark, EV[e.evidence] || e.evidence))));
  }));
  // printed twice for a seamless lap; the copy is hidden from assistive tech and the keyboard
  $('wire').append(...[...$('wire').children].map(li => { const c = li.cloneNode(true); c.setAttribute('aria-hidden', 'true');
                                                         c.querySelector('a').tabIndex = -1; return c; }));
  if (!items.length) $('wire').replaceChildren(el('li', { className: 'wire-empty', textContent: 'No reports yet: the server is still collecting.' }));
}

getJSON(`/api/meta?${new URLSearchParams(range)}`).then(async m => {
  const cats = m.categories.filter(c => c.id !== 'disaster.fire_hotspot');
  const by = Object.fromEntries(LEVELS.map(ev => [ev, cats.reduce((s, c) => s + (c.evidence[ev] || 0), 0)]));
  const total = LEVELS.reduce((s, ev) => s + by[ev], 0);
  for (const ev of LEVELS) document.querySelector(`[data-count="${ev}"]`).textContent = by[ev].toLocaleString();
  document.querySelector('[data-count="all"]').textContent = total.toLocaleString();
  $('total').textContent = total.toLocaleString();
  const labels = Object.fromEntries(m.categories.map(c => [c.id, c.label]));
  const colors = Object.fromEntries(m.topics.map(t => [t.id, token(`--t-${t.id}`)]));
  const q = { ...range, categories: cats.map(c => c.id).join(','), bbox: '-180,-90,180,90' };
  getJSON(`/api/events?${new URLSearchParams({ ...q, zoom: '2' })}`).then(evs => renderWire(evs, labels, colors));
  // the hero's LED world lights the same week, on a finer grid than the strip map so the glows fall where things happened
  getJSON(`/api/heatmap?${new URLSearchParams({ ...q, zoom: '5' })}`).then(c => Intro.hot(c));
  const zoom = String(Math.max(2, Math.round(map.getZoom())));
  const got = await Promise.all(LEVELS.map(ev => getJSON(`/api/heatmap?${new URLSearchParams({ ...q, zoom, evidence: ev })}`)));
  LEVELS.forEach((ev, i) => { cells[ev] = got[i]; });
  const all = new Map();
  for (const ev of LEVELS) for (const [lat, lng, n] of cells[ev]) { const k = `${lat},${lng}`; all.set(k, (all.get(k) || 0) + n); }
  peak = Math.log1p(Math.max(1, ...all.values()));
  show(shown);
}).catch(() => {
  $('total').textContent = 'No';
  $('wire').replaceChildren(el('li', { className: 'wire-empty', textContent: 'The map server is not answering. Start it with python server.py.' }));
});

// ---- the primary action: find a country, open its heat map
// leaving for the globe: the page dims and drifts back, and the globe fades in on the next page
const calm = () => !window.gsap || matchMedia('(prefers-reduced-motion: reduce)').matches;
function leave(href) {
  if (calm()) { location.href = href; return; }
  gsap.to('body', { opacity: 0, scale: .97, filter: 'blur(6px)', duration: .55, ease: 'power2.in', onComplete: () => { location.href = href; } });
}
document.querySelectorAll('a[href="/countries.html"]').forEach(a => a.addEventListener('click', e => {
  if (e.metaKey || e.ctrlKey || e.shiftKey || e.button) return;  // a new tab or window: let the browser have it
  e.preventDefault();
  leave(a.href);
}));
addEventListener('pageshow', e => { if (e.persisted && window.gsap) gsap.set('body', { clearProps: 'all' }); });

// a country found here is opened on the globe, which dives into it
const pick = Places.attachSearch($('q'), $('q-list'), f => leave(`/countries.html?focus=${encodeURIComponent(f.properties.iso)}`));
const msg = el('p', { className: 'find-msg', role: 'status' });
$('hero-find').after(msg);
$('hero-find').addEventListener('submit', async e => {
  e.preventDefault();
  if (!$('q').value.trim()) { leave('/countries.html'); return; }
  if (!await pick()) msg.textContent = `No country called "${$('q').value.trim()}". Try its English name, or browse countries.`;
});
$('q').addEventListener('input', () => { msg.textContent = ''; });

// the ticker moves on its own, so it gets a real stop (WCAG 2.2.2), not only hover
$('ticker-pause').addEventListener('click', e => {
  const on = e.currentTarget.closest('.ticker').classList.toggle('paused');
  e.currentTarget.setAttribute('aria-pressed', String(on));
});

'use strict';
// Helpers both pages use (landing, map). Loaded first. Classic scripts share one global scope,
// so a page script must not declare these names again.
const $ = id => document.getElementById(id);
const el = (tag, props = {}, ...kids) => { const e = Object.assign(document.createElement(tag), props); e.append(...kids); return e; };
const css = getComputedStyle(document.documentElement);
const token = name => css.getPropertyValue(name).trim();

// the six heat bands (base.css --b1..--b6), and leaflet.heat's gradient drawing them as hard steps, not a blend
const BANDS = [1, 2, 3, 4, 5, 6].map(i => token(`--b${i}`));
const BAND_GRADIENT = Object.fromEntries(BANDS.flatMap((c, i) => [[i / BANDS.length + 0.001, c], [(i + 1) / BANDS.length, c]]));

// times: the store writes UTC 'YYYY-MM-DD HH:MM:SS'; the date filters are calendar days in this browser's time zone
const day = d => new Date(d - d.getTimezoneOffset() * 6e4).toISOString().slice(0, 10);
const utc = t => new Date(t.replace(' ', 'T') + 'Z');
const tzParam = () => String(new Date().getTimezoneOffset());
const lastWeek = () => { const now = new Date(); return { start: day(new Date(now - 6 * 864e5)), end: day(now), tz: tzParam() }; };

// the API answers errors as {"error": "..."}: reject with that message, else the HTTP status text
const getJSON = url => fetch(url).then(r => r.ok ? r.json()
  : r.json().then(b => b.error || r.statusText, () => r.statusText).then(msg => Promise.reject(new Error(msg))));

// The evidence mark: solid official, ring headline, dashed ring coded news, small ring social post (base.css .ev).
function evMark(ev, c) {
  const m = el('span', { className: 'ev' });
  m.dataset.ev = ev;
  if (c) m.style.setProperty('--c', c);
  return m;
}

// a wire dateline: the place in capitals (its first part only: alerts can name 20 provinces), else the country
function dateline(e) {
  if (e.located === 'country') return 'NATIONWIDE';
  const first = (e.place || '').split(/[,;]| - /)[0].trim();
  const usable = first && first.length <= 32 && !first.includes(':');  // an alert's area list is not a dateline
  const pick = usable ? first : e.country || first || 'Location withheld';
  return (pick.length > 40 ? `${pick.slice(0, 39).trimEnd()}…` : pick).toUpperCase();
}

'use strict';
// Helpers both pages use (landing, map). Loaded first. Classic scripts share one global scope,
// so a page script must not declare these names again.
const $ = id => document.getElementById(id);
const el = (tag, props = {}, ...kids) => { const e = Object.assign(document.createElement(tag), props); e.append(...kids); return e; };
const css = getComputedStyle(document.documentElement);
// cached: the tokens never change at runtime, and reading computed style after a DOM change forces a full style
// recalc. Uncached, building the 100-row report list recalculated the page once per row (~400 ms a redraw).
const tokens = new Map();
const token = name => { if (!tokens.has(name)) tokens.set(name, css.getPropertyValue(name).trim()); return tokens.get(name); };

// the six heat bands (base.css --b1..--b6), and leaflet.heat's gradient drawing them as hard steps, not a blend
const BANDS = [1, 2, 3, 4, 5, 6].map(i => token(`--b${i}`));
const BAND_GRADIENT = Object.fromEntries(BANDS.flatMap((c, i) => [[i / BANDS.length + 0.001, c], [(i + 1) / BANDS.length, c]]));

// times: the store writes UTC 'YYYY-MM-DD HH:MM:SS'; the date filters are calendar days in this browser's time zone
const day = d => new Date(d - d.getTimezoneOffset() * 6e4).toISOString().slice(0, 10);
// the local day n calendar days before `from`: counted in days, not 24 h steps, which skip or repeat a day across DST
const daysAgo = (n, from = new Date()) => { const d = new Date(from); d.setDate(d.getDate() - n); return day(d); };
const utc = t => new Date(t.replace(' ', 'T') + 'Z');
const tzParam = () => String(new Date().getTimezoneOffset());
const rel = new Intl.RelativeTimeFormat(undefined, { numeric: 'auto', style: 'short' });
// a clock time in this browser's time zone, 24-hour: UTC read as local put the newest report 8 hours back in Manila
const clock = new Intl.DateTimeFormat(undefined, { hour: '2-digit', minute: '2-digit', hourCycle: 'h23' });
const hhmm = t => clock.format(utc(t));
// a link from a feed, only if it is http(s): a "javascript:" link in a feed must never become a clickable href
const safeUrl = u => /^https?:\/\//i.test(u || '') ? u : null;
// posts arrive in markdown ("**Magnitude:** 4.9"): show the words, not the asterisks
const plain = t => (t || '').replace(/\*\*|__|`/g, '');

const calm = matchMedia('(prefers-reduced-motion: reduce)');
// a count that changes rolls to its new value (motion only when the data moved); anything not a plain number is set.
// A newer value ends the roll before it, which would otherwise finish last and leave its old number on screen.
const rolls = new WeakMap();  // node -> its latest roll
function roll(node, text) {
  const mine = {};
  rolls.set(node, mine);
  const to = Number(String(text).replace(/,/g, '')), from = Number(node.textContent.replace(/,/g, ''));
  if (!/^[\d,]+$/.test(String(text)) || !node.textContent || Number.isNaN(from) || from === to
      || calm.matches) { node.textContent = text; return; }
  const t0 = performance.now(), ms = 600;
  const step = t => { if (rolls.get(node) !== mine) return;
                      const k = Math.min(1, (t - t0) / ms), e = 1 - (1 - k) ** 3;
                      node.textContent = Math.round(from + (to - from) * e).toLocaleString(); if (k < 1) requestAnimationFrame(step); };
  requestAnimationFrame(step);
}

// replace a list's rows, keeping the keyboard's place: the pages redraw every minute, and focus fell back to the top of
// the page each time. Rows are matched by data-key.
function setRows(list, rows) {
  const at = list.contains(document.activeElement) && document.activeElement.closest('[data-key]');
  list.replaceChildren(...rows);
  const again = at && [...list.querySelectorAll('[data-key]')].find(r => r.dataset.key === at.dataset.key);
  if (again) again.querySelector('a, button')?.focus({ preventScroll: true });
}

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

// every feed: [name, what it carries]. The map's sources panel lists them; both pages name a report's source with them
const SOURCES = {
  usgs: ['USGS earthquakes', 'Earthquakes M2.5+ in and around the Philippines'],
  emsc: ['EMSC earthquakes', 'Quakes USGS does not list'],
  alerthub: ['IFRC Alert Hub', 'Severe and extreme official warnings, PAGASA among them'],
  acled: ['ACLED', 'Battles, explosions, violence against civilians, protests, riots (free account)'],
  eonet: ['NASA EONET', 'Wildfires, storms, floods, volcanoes'],
  firms: ['NASA FIRMS', 'Satellite fire hotspots (MODIS), high confidence only'],
  gdacs: ['GDACS', 'UN/EU disaster alerts: typhoons, floods, volcanoes'],
  gvp: ['Smithsonian GVP', 'Weekly volcanic activity reports: Taal, Mayon, Kanlaon…'],
  gdelt: ['GDELT news events', 'Protests, clashes, assaults, arrests, coded from the news'],
  'google-news': ['Google News', 'Philippines edition: top stories, national news and crisis searches'],
  'news-feeds': ['Outlet RSS', 'Rappler, Inquirer, GMA, Philstar, Manila Times, MindaNews and regional papers in the Visayas, Mindanao and Baguio'],
  search: ['Your searches', 'Google News Philippines searches from SEARCH_QUERIES'],
  mastodon: ['Mastodon', 'Public posts tagged #earthquake, #protest, #shooting…'],
  bluesky: ['Bluesky', 'Post search'],
  reddit: ['Reddit', 'Post search (needs a free app id)'],
  telegram: ['Telegram', 'Public channels you list'],
  facebook: ['Facebook', 'Pages you list, as RSS feeds from a bridge'],
  instagram: ['Instagram', 'Accounts you list, as RSS feeds from a bridge'],
  'instagram-api': ['Instagram (Graph API)', 'Business and creator accounts you list'],
  x: ['X', 'Timelines you scrolled and captured (ingest.py --captures)'],
  captures: ['Captured feeds', 'X, Instagram and Facebook pages a browser scrolls (CAPTURE_URLS)'],
  collector: ['Collector', 'Background collection'],
};
const sourceInfo = name => SOURCES[name] || [name, ''];
// outlet feeds are stored as "rss-<key>"; the outlet's own name is in actors
const sourceName = e => e.source.startsWith('rss-') ? e.actors || 'News feed' : sourceInfo(e.source)[0];

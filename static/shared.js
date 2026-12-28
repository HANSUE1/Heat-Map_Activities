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

const topicOf = id => id.split('.')[0];  // a category id is topic.subtype
// satellite hotspots outnumber everything else ~50:1: the map starts with them off, the landing and the counts leave them out
const HOTSPOTS = 'disaster.fire_hotspot';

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
// motion started from script: the one curve, and nothing at all when the reader asked for less (base.css stops only CSS)
const move = (node, frames, ms, more) => calm.matches ? null : node.animate(frames, { duration: ms, easing: token('--ease'), ...more });
// the chosen mark (a tab's underline, the time range's white block; both ::after) travels from the old choice to the new
function slideMark(from, to) {
  if (!from || from === to) return;
  const a = from.getBoundingClientRect(), b = to.getBoundingClientRect();
  if (a.width && b.width) move(to, [{ transform: `translateX(${a.left - b.left}px) scaleX(${a.width / b.width})` }, { transform: 'none' }], 280, { pseudoElement: '::after' });
}
// a count that changes rolls to its new value (motion only when the data moved); anything not a plain number is set.
// A newer value ends the roll before it, which would otherwise finish last and leave its old number on screen.
const rolls = new WeakMap();  // node -> its latest roll
function roll(node, text) {
  const mine = {};
  rolls.set(node, mine);
  const to = Number(String(text).replace(/,/g, '')), from = Number(node.textContent.replace(/[,…—]/g, ''));  // a placeholder rolls up from 0
  if (!/^[\d,]+$/.test(String(text)) || !node.textContent || Number.isNaN(from) || from === to
      || calm.matches) { node.textContent = text; return; }
  const t0 = performance.now(), ms = 600;
  const step = t => { if (rolls.get(node) !== mine) return;
                      const k = Math.min(1, (t - t0) / ms), e = 1 - (1 - k) ** 3;
                      node.textContent = Math.round(from + (to - from) * e).toLocaleString(); if (k < 1) requestAnimationFrame(step); };
  requestAnimationFrame(step);
}

// replace a list's rows, keeping the keyboard's place: the pages redraw every minute, and focus fell back to the top of
// the page each time. Rows are matched by data-key. Rows on screen slide from their old place to the new one and new
// ones fade in; in the map's panel, a list scrolled down holds the row being read still instead.
const onScreen = b => b.bottom > 0 && b.top < innerHeight && b.right > 0 && b.left < innerWidth;
function setRows(list, rows) {
  const at = list.contains(document.activeElement) && document.activeElement.closest('[data-key]');
  const was = new Map(), keyed = () => [...list.querySelectorAll('[data-key]')].map(r => [r, r.getBoundingClientRect()]);
  const old = keyed(), tall = new Map(old.map(([r, b]) => [r.dataset.key, b.height - 1]));  // less the rule under a row
  for (const [r, b] of old) if (onScreen(b)) was.set(r.dataset.key, b);
  const box = list.closest('#body'), reading = box && box.scrollTop > 0 && box.getBoundingClientRect().top;
  // rows off screen are not laid out (app.css content-visibility): their known heights keep the reading place exact
  if (reading) for (const r of rows) if (tall.has(r.dataset.key)) r.style.containIntrinsicSize = `auto ${tall.get(r.dataset.key)}px`;
  list.replaceChildren(...rows);
  let now = keyed();
  if (reading) {
    const held = now.find(([r]) => was.has(r.dataset.key) && was.get(r.dataset.key).bottom > reading + 40);
    if (held) box.scrollTop += held[1].top - was.get(held[0].dataset.key).top;
    now = [];
  }
  let i = 0;
  for (const [r, b] of now) {
    if (!onScreen(b)) continue;
    const a = was.get(r.dataset.key);
    if (!a) {  // a fresh report has its own arrival (.fresh)
      if (!r.matches('.fresh') && !r.querySelector('.fresh'))
        move(r, [{ opacity: 0, transform: 'translateY(8px)' }, { opacity: 1, transform: 'none' }], 280, { delay: 25 * Math.min(i++, 8), fill: 'backwards' });
    } else if (a.top !== b.top || a.left !== b.left)
      move(r, [{ transform: `translate(${a.left - b.left}px, ${a.top - b.top}px)` }, { transform: 'none' }], 420);
  }
  const again = at && [...list.querySelectorAll('[data-key]')].find(r => r.dataset.key === at.dataset.key);
  if (again) again.querySelector('a, button')?.focus({ preventScroll: true });
}

// the API answers errors as {"error": "..."}: reject with that message, else the HTTP status text
const getJSON = url => fetch(url).then(r => r.ok ? r.json()
  : r.json().then(b => b.error || r.statusText, () => r.statusText).then(msg => Promise.reject(new Error(msg))));

// a job the page cannot do without (its categories, the border): tried again until the server answers
const untilDone = (job, failed = () => {}) => job().catch(err => { failed(err);
  return new Promise(r => setTimeout(r, 5000)).then(() => untilDone(job, failed)); });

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
  ucdp: ['UCDP', 'Deadly clashes and attacks on civilians, about a month late (Uppsala University)'],
  acled: ['ACLED', 'Battles, explosions, violence against civilians, protests, riots (free account)'],
  eonet: ['NASA EONET', 'Wildfires, storms, floods, volcanoes'],
  firms: ['NASA FIRMS', 'Satellite fire hotspots (MODIS), high confidence only'],
  gdacs: ['GDACS', 'UN/EU disaster alerts: typhoons, floods, volcanoes'],
  gvp: ['Smithsonian GVP', 'Weekly volcanic activity reports: Taal, Mayon, Kanlaon…'],
  tomtom: ['TomTom Traffic', 'Road speeds now, for the Live traffic layer (free key)'],
  gdelt: ['GDELT news events', 'Protests, clashes, assaults, arrests, coded from the news'],
  'google-news': ['Google News', 'Philippines edition: top stories, national news and crisis searches'],
  'news-feeds': ['Outlet RSS', 'Rappler, Inquirer, GMA, Philstar, Manila Times, MindaNews and regional papers in the Visayas, Mindanao and Baguio'],
  search: ['Your searches', 'Google News Philippines searches from SEARCH_QUERIES'],
  mastodon: ['Mastodon', 'Public posts tagged #earthquake, #protest, #shooting…'],
  bluesky: ['Bluesky', 'Post search'],
  reddit: ['Reddit', 'Posts of Philippine subreddits that Google News lists, some hours late'],
  telegram: ['Telegram', 'Public Philippine news channels'],
  facebook: ['Facebook', 'Newest posts of news, police and disaster office pages'],
  instagram: ['Instagram', 'Newest posts of news outlets'],
  'instagram-api': ['Instagram (Graph API)', 'Business and creator accounts you list'],
  x: ['X', 'Timelines you scrolled and captured (ingest.py --captures)'],
  captures: ['Captured feeds', 'X, Instagram and Facebook pages a browser scrolls (CAPTURE_URLS)'],
  collector: ['Collector', 'Background collection'],
};
const sourceInfo = name => SOURCES[name] || [name, ''];
// outlet feeds are stored as "rss-<key>"; the outlet's own name is in actors
const sourceName = e => e.source.startsWith('rss-') ? e.actors || 'News feed' : sourceInfo(e.source)[0];

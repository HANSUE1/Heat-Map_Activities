'use strict';
// Landing: the last 24 hours as a watch log. Every number is live from the server: how the day's reports were placed,
// the newest reports in a row, the placed ones logged by the hour and numbered against the chart (field.js), and the
// national news that names no place in its own column. Satellite fire hotspots are left out, as on the map.
const PLACED = { point: 'Exact point', name: 'Town named', area: 'Province named', country: 'Nationwide' };
const EV = { official: 'Official', headline: 'Headline', coded: 'Coded', social: 'Post' };
const LOG_SHOWN = 24, NAT_SHOWN = 8;
const LOG_REST = $('log-rest').textContent;
// the last 24 hours, taken again at every refresh so the page keeps following the clock
const lastDay = () => ({ start: daysAgo(1), end: day(new Date()), tz: tzParam(), hours: '24' });

const ago = e => { const m = Math.round((utc(e.event_time) - Date.now()) / 6e4);
                   return Math.abs(m) < 60 ? rel.format(m, 'minute') : rel.format(Math.round(m / 60), 'hour'); };
const keyOf = e => `${e.source} ${e.source_id}`;
const stamp = e => hhmm(e.event_time);
const hourOf = d => `${day(d)}T${String(d.getHours()).padStart(2, '0')}`;  // a local hour, as a datetime prefix
const nowStore = () => new Date().toISOString().replace('T', ' ').slice(0, 19);
// one row per story, timed to the minute, not in the future (an alert's expiry is not news)
function newest(events, n) {
  const seen = new Set(), now = nowStore();
  return events.filter(e => e.time_precision === 'exact' && e.event_time <= now)
    .filter(e => { const k = e.story || e.url || e.title; return !seen.has(k) && seen.add(k); }).slice(0, n);
}
// posts carry emoji and bare links: the log shows the words only, cut at 140 characters
const words = t => {
  const s = plain(t).replace(/https?:\/\/\S+|\b\S+\.(?:com|net|org|ph|ly|gl)\/\S*/g, '')
    .replace(/[\p{Extended_Pictographic}\u{FE0F}\u{1F3FB}-\u{1F3FF}]/gu, '').replace(/\s+/g, ' ').trim();
  return s.length > 140 ? `${s.slice(0, 139).trimEnd()}…` : s;
};
const headline = (e, label) => safeUrl(e.url)
  ? el('a', { className: 'hl', href: e.url, target: '_blank', rel: 'noopener noreferrer', textContent: words(e.title) || label })
  : el('span', { className: 'hl', textContent: words(e.title) || label });

// the live map, opened on this report's place with the report itself open
const mapLink = e => `/map.html#${new URLSearchParams({ days: '1', at: `${e.lat},${e.lng},10`, open: keyOf(e) })}`;

// ---- the wire: the newest reports, set as wire items
function renderWire(events, labels, colors) {
  const items = newest(events, 10);
  setRows($('wire'), items.map(e => {
    const kind = el('span', { className: 'kind', textContent: labels[e.category] || '' });
    kind.style.color = colors[e.category.split('.')[0]];
    const mark = evMark(e.evidence, colors[e.category.split('.')[0]]);
    const li = el('li', {}, el('a', { href: mapLink(e), className: 'wire-item' },
      el('span', { className: 'slug' }, `${dateline(e)} · `, kind),
      el('span', { className: 'headline', textContent: words(e.title) || labels[e.category] }),
      el('span', { className: 'line' }, el('span', { className: 'num', textContent: `${stamp(e)} · ${ago(e)}` }),
         el('span', { className: 'sourcing' }, mark, EV[e.evidence] || e.evidence))));
    li.dataset.key = keyOf(e);
    return li;
  }));
  if (!items.length) $('wire').replaceChildren(el('li', { className: 'wire-empty', textContent: 'No reports yet: the server is still collecting.' }));
}

// ---- the log: placed reports grouped by the local hour, each numbered as on the chart
let logItems = [], logFor = '';  // the reports as last drawn, and what that drawing was made from
function renderLog(items, labels, colors) {
  // the log holds clock times, not ages: with the same reports in the same hour there is nothing to redraw
  const sig = [hourOf(new Date()), ...items.map(keyOf)].join('\n');
  if (sig === logFor) return;
  logFor = sig;
  const before = new Set(logItems.map(keyOf)), litKey = document.querySelector('.entry.lit')?.dataset.key;
  logItems = items;
  const hours = new Map();
  items.forEach((e, i) => { e.n = i + 1; const h = hourOf(utc(e.event_time)); hours.set(h, [...(hours.get(h) || []), e]); });
  const thisHour = hourOf(new Date());
  setRows($('log'), [...hours].map(([h, es]) => {
    const li = el('li', { className: 'hour' },
      el('time', { className: 'hour-mark num', dateTime: `${h}:00`, textContent: `${h.slice(11)}:00` }),
      el('ol', { className: 'entries' }, ...es.map(e => {
        const c = colors[e.category.split('.')[0]];
        const kind = el('span', { className: 'kind', textContent: labels[e.category] || '' });
        kind.style.color = c;
        const row = el('li', { className: before.has(keyOf(e)) ? 'entry' : 'entry fresh' },
          el('span', { className: 'n num', textContent: e.n }),
          el('div', { className: 'entry-body' },
            el('p', { className: 'dl' }, `${dateline(e)} · `, kind),
            headline(e, labels[e.category]),
            el('p', { className: 'tag' }, el('span', { className: 'num', textContent: stamp(e) }),
              el('span', { className: 'sourcing' }, evMark(e.evidence, c), EV[e.evidence] || e.evidence),
              el('a', { className: `placed${e.located === 'point' ? '' : ' approx'}`, href: mapLink(e), title: 'Show on the live map', textContent: PLACED[e.located] || e.located }),
              el('span', { textContent: sourceName(e) }))));
        row.dataset.key = keyOf(e); row.dataset.n = e.n; row.dataset.located = e.located; row.style.setProperty('--i', e.n);
        return row;
      })));
    if (h === thisHour) li.classList.add('now');
    return li;
  }));
  if (!items.length) $('log').replaceChildren(el('li', { className: 'log-empty', textContent: 'No placed reports in the last 24 hours yet.' }));
  Field.marks(items.map(e => ({ n: e.n, lat: e.lat, lng: e.lng, fresh: !before.has(keyOf(e)) })));
  // numbers move as reports arrive: the lamp follows its report, or goes out with it
  if (litKey) lamp([...document.querySelectorAll('.entry')].find(r => r.dataset.key === litKey) || null);
}

// the signature move: the entry under the pointer or focus lamps its number on the chart and its rung on the ladder
function lamp(row) {
  const n = row ? Number(row.dataset.n) : null;
  for (const r of document.querySelectorAll('.entry')) r.classList.toggle('lit', r === row);
  $('log').toggleAttribute('data-lit', !!row);
  for (const r of document.querySelectorAll('.rungs li')) r.toggleAttribute('data-on', !!row && r.dataset.located === row.dataset.located);
  const e = row && logItems[n - 1];
  $('chart-caption').textContent = e ? `${n} · ${dateline(e)} · ${PLACED[e.located] || e.located}` : 'Point at a report to light its place.';
  Field.lamp(n);
}
{
  const log = $('log'), pick = t => t.closest && t.closest('.entry');
  log.addEventListener('pointerover', ev => { const r = pick(ev.target); if (r) lamp(r); });
  log.addEventListener('pointerleave', () => { if (!log.contains(document.activeElement)) lamp(null); });
  log.addEventListener('focusin', ev => lamp(pick(ev.target)));
  log.addEventListener('focusout', ev => { if (!log.contains(ev.relatedTarget)) lamp(null); });
}

// ---- national news that names no place: listed, never drawn
function renderNationwide(events, count, labels) {
  roll($('nat-count'), count ? count.toLocaleString() : '');
  const items = newest(events, NAT_SHOWN);
  setRows($('nat-list'), items.map(e => {
    const li = el('li', {}, headline(e, labels[e.category]),
      el('span', { className: 'nat-meta' }, `${sourceName(e)} · `, el('span', { className: 'num', textContent: stamp(e) })));
    li.dataset.key = keyOf(e);
    return li;
  }));
  if (!items.length) $('nat-list').replaceChildren(el('li', { className: 'nat-empty', textContent: 'None in the last 24 hours.' }));
}

// ---- the ladder: five rungs with the day's counts, each with its share of the total
function renderLadder(located) {
  const total = Object.values(located).reduce((a, b) => a + b, 0);
  for (const r of document.querySelectorAll('.rungs li')) {
    const n = located[r.dataset.located] || 0;
    roll(r.querySelector('b'), n.toLocaleString());
    r.style.setProperty('--share', total ? n / total : 0);
  }
  return total;
}

// ---- copy buttons in Run your own
for (const b of document.querySelectorAll('[data-copy]')) b.addEventListener('click', () => {
  const said = b.querySelector('span');
  navigator.clipboard.writeText($(b.dataset.copy).textContent)
    .then(() => { said.textContent = 'Copied'; }, () => { said.textContent = 'Select and copy'; })
    .then(() => setTimeout(() => { said.textContent = 'Copy'; }, 2000));
});

// the categories, their labels and colours never change while the server runs: asked once, again only after a failure
let setup = null;
const getSetup = () => setup ||= getJSON('/api/meta').then(m => ({
  cats: m.categories.filter(c => c.id !== 'disaster.fire_hotspot').map(c => c.id).join(','),
  labels: Object.fromEntries(m.categories.map(c => [c.id, c.label])),
  colors: Object.fromEntries(m.topics.map(t => [t.id, token(`--t-${t.id}`)])),
}));

function load(first) {
  const range = lastDay();
  return getSetup().then(({ cats, labels, colors }) => {
    const q = { ...range, categories: cats, bbox: '110,0,140,28' };  // the Philippines and its waters
    return Promise.all([
      getJSON(`/api/meta?${new URLSearchParams({ ...range, categories: cats })}`),
      getJSON(`/api/events?${new URLSearchParams({ ...q, zoom: '2' })}`),
      getJSON(`/api/events?${new URLSearchParams({ ...range, categories: cats, scope: 'nationwide' })}`),
    ]).then(([counted, evs, nat]) => {
      const located = counted.located, total = renderLadder(located);
      const placed = total - (located.country || 0);
      const items = newest(evs, LOG_SHOWN);
      $('live-text').replaceChildren(el('b', { className: 'num', textContent: total.toLocaleString() }),
        ` reports in the last 24 hours${items.length ? `, the newest ${ago(items[0])}` : ''}`);
      renderWire(evs, labels, colors);
      renderLog(items, labels, colors);
      renderNationwide(nat, located.country || 0, labels);
      $('log-rest').textContent = placed > items.length  // back to the page's own note when the log holds them all
        ? `The log shows the newest ${items.length}. The live map has all ${placed.toLocaleString()} placed reports from the last 24 hours, and every day before.`
        : LOG_REST;
      getJSON(`/api/heatmap?${new URLSearchParams({ ...q, zoom: '7' })}`).then(c => Field.hot(c), () => {});  // no heat: the chart keeps its land and numbers
    });
  }).catch(() => {
    setup = null;  // the server may have been down: ask for the categories again next time
    if (!first) return;  // a missed refresh keeps the last log on screen
    const down = 'The map server is not answering. Start it with python server.py.';
    $('live-text').textContent = down;
    $('wire').replaceChildren(el('li', { className: 'wire-empty', textContent: down }));
    $('log').replaceChildren(el('li', { className: 'log-empty', textContent: down }));
    for (const b of document.querySelectorAll('.rungs b')) b.textContent = '–';
  });
}
load(true);
setInterval(() => document.hidden || load(false), 60e3);  // every minute, as the map; not in a hidden tab

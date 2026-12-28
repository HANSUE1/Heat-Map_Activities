'use strict';
// The map page: the panel and its tabs, the report lists, popups, filters, the address, and the live refresh.
// chart.js (the map) and status.js (sources, history, country status) load first; one global scope, as shared.js says.
if (!window.L || !L.heatLayer) throw new Error('no map: chart.js has told the reader why');
const REPORTS_SHOWN = 100;  // rows listed at first, and added by each "Show more"; /api/events returns up to 1000, newest first
const LIVE_MS = 60e3;       // re-pull the view this often (server.py collects new data every 5 minutes)
const TOPIC_CHIP = { disaster: 'Hazards', conflict: 'Conflict', unrest: 'Unrest', crime: 'Crime', health: 'Health',
                     politics: 'Elections', mobility: 'Traffic', news: 'Other' };
// Every report has a topic (what happened) and an evidence level (how we know); both lists come from /api/meta.
const labels = {}, evLabels = {};
let topics = [], evidence = [], counts = {};  // counts: category -> {evidence: n} in the selected range
let dataFirst = null;

// ---- panel: sidebar on desktop; on phones a bottom sheet at three heights (the toggle and data-sheet do nothing wider):
// peek (header and the newest report, the start), half (filters and feed), full (room to edit layers)
const SHEETS = ['peek', 'half', 'full'];
const sheet = () => $('panel').dataset.sheet;
// the sheet takes its new height at once, then slides there by transform: one layout, not one a frame.
// dragged: how far a finger has already moved it
function setSheet(s, dragged = 0) {
  const p = $('panel'), h = p.offsetHeight;
  p.dataset.sheet = document.body.dataset.sheet = s;
  $('toggle').setAttribute('aria-expanded', String(s !== 'peek'));
  p.style.transform = '';
  const dy = phone.matches ? p.offsetHeight - h + dragged : 0;
  if (dy) move(p, [{ transform: `translateY(${dy}px)` }, { transform: 'none' }], 320);
}
$('toggle').addEventListener('click', () => setSheet(sheet() === 'peek' ? 'half' : 'peek'));
setSheet('peek');
phone.addEventListener('change', () => setSheet('peek'));  // a rotated tablet, a resized window
// swipe the sheet's header up or down to change its height: it follows the finger. A short touch is left to the buttons in it
let dragFrom = null;
$('panel').querySelector('.bar').addEventListener('pointerdown', e => { if (phone.matches) dragFrom = e.clientY; });
const dragged = e => sheet() === 'full' ? Math.max(0, e.clientY - dragFrom) : e.clientY - dragFrom;  // full has nowhere further up
addEventListener('pointermove', e => { if (dragFrom !== null && Math.abs(dragged(e)) > 4) $('panel').style.transform = `translateY(${dragged(e)}px)`; });
addEventListener('pointerup', e => {
  if (dragFrom === null) return;
  const dy = dragged(e), i = SHEETS.indexOf(sheet());
  dragFrom = null;
  if (Math.abs(dy) > 4) setSheet(SHEETS[Math.abs(dy) > 40 ? Math.max(0, Math.min(2, i + (dy < 0 ? 1 : -1))) : i], dy);
});
// a cancelled touch (the system took it) ends the drag: else the next map pan would move the sheet
addEventListener('pointercancel', () => { if (dragFrom !== null) { dragFrom = null; setSheet(sheet()); } });
$('feed-title').addEventListener('click', () => { if (phone.matches && sheet() === 'peek') setSheet('half'); });
// keep the map's bottom controls and attribution above the sheet
new ResizeObserver(() => document.documentElement.style.setProperty('--sheet', `${$('panel').offsetHeight}px`)).observe($('panel'));

// ---- the panel's tabs: Reports, Status, Nationwide (arrow keys move between them)
const tabs = [...document.querySelectorAll('#panel [role="tab"]')];
function selectTab(t) {
  const from = tabs.find(x => x.getAttribute('aria-selected') === 'true');
  for (const x of tabs) {
    const on = x === t;
    x.setAttribute('aria-selected', String(on));
    x.tabIndex = on ? 0 : -1;
    $(x.getAttribute('aria-controls')).hidden = !on;
  }
  $('body').scrollTop = 0;
  if (from !== t) {  // the underline travels, and the panel comes in from the side its tab is on
    slideMark(from, t);
    const side = tabs.indexOf(t) > tabs.indexOf(from) ? 16 : -16;
    move($(t.getAttribute('aria-controls')), [{ opacity: 0, transform: `translateX(${side}px)` }, { opacity: 1, transform: 'none' }], 240);
  }
  guide();
}
tabs.forEach(t => t.addEventListener('click', () => selectTab(t)));
$('panel').querySelector('.tabs').addEventListener('keydown', e => {
  if (!['ArrowLeft', 'ArrowRight', 'Home', 'End'].includes(e.key)) return;
  const on = tabs.filter(t => !t.hidden), i = on.indexOf(document.activeElement);
  const next = e.key === 'Home' ? on[0] : e.key === 'End' ? on.at(-1)
    : on[(i + (e.key === 'ArrowRight' ? 1 : -1) + on.length) % on.length];
  e.preventDefault(); next.focus(); selectTab(next);
});
// Nationwide shows only when it has reports; if it empties while open, the reports come back
function showNatTab(on) {
  $('tab-nat').hidden = !on;
  if (!on && $('tab-nat').getAttribute('aria-selected') === 'true') selectTab($('feed-title'));
}

let reportsTotal = '';  // what the Reports badge shows once its roll ends
// ---- guide words: the span of reports in view, as at the head of a lexicon page, recomputed as the list scrolls
function guide() {
  const rows = [...$('reports').querySelectorAll('li[data-topic]')];
  if ($('tab-reports').hidden || !rows.length) { $('guide-span').textContent = $('guide-count').textContent = ''; return; }
  const box = $('body').getBoundingClientRect(), top = box.top + $('guide').offsetHeight;
  const seen = rows.filter(r => { const b = r.getBoundingClientRect(); return b.bottom > top + 8 && b.top < box.bottom - 8; });
  if (!seen.length) return;
  const t = r => r.querySelector('time').textContent.split(' · ')[0];
  $('guide-span').textContent = `${t(seen[0])} → ${t(seen.at(-1))}`;
  $('guide-count').textContent = `${rows.indexOf(seen[0]) + 1}–${rows.indexOf(seen.at(-1)) + 1} of ${reportsTotal}`;
}
let guideFrame = 0;
$('body').addEventListener('scroll', () => { cancelAnimationFrame(guideFrame); guideFrame = requestAnimationFrame(guide); }, { passive: true });

// ---- the chosen line burns brightest: pointing at a topic dims every other topic's dots and rows
let focused = null;
function focusTopic(t) {
  focused = t;
  for (const c of $('tchips').children) c.classList.toggle('focus', c.dataset.topic === t);
  points.eachLayer(l => {
    if (!l.options.topic) return;  // the approximate-place rings carry no topic
    const on = !t || l.options.topic === t;
    l.setStyle({ opacity: on ? 1 : .15, fillOpacity: on ? l.options.base.fillOpacity : .04 });
  });
  for (const li of document.querySelectorAll('.report-list li[data-topic]')) li.classList.toggle('dim', Boolean(t) && li.dataset.topic !== t);
}

// one control eases the whole heat: the strength slider moves the top of the scale (leaflet.heat's max)
$('heat-strength').addEventListener('input', e => heat.setOptions({ max: 1.2 * 2 ** ((50 - e.target.value) / 25) }));

// ---- time range. The date inputs are days in this browser's time zone; the server is told the offset.
// days: 1, 7, 30, 'all', or 'custom' (the date inputs show only for custom).
// 1 is the last 24 hours: yesterday and today, cut to 24 h by the server (hours=24), so it is never "since midnight".
const searched = () => $('search').value.trim();
const chosenDays = () => document.querySelector('[data-days][aria-pressed="true"]')?.dataset.days;
const startFor = (days, end) => daysAgo(Math.max(1, days - 1), end);
const rangeParams = () => {
  const q = { start: $('start').value, end: $('end').value, tz: tzParam() };
  if (searched()) q.q = searched();
  return chosenDays() === '1' ? { ...q, hours: '24' } : q;
};
function syncDates(days) {
  $('end').min = $('start').value;
  $('start').max = $('end').value;
  const range = document.querySelector('.seg'), from = range.querySelector('[aria-pressed="true"]');
  for (const b of range.children) b.setAttribute('aria-pressed', String(b.dataset.days === String(days)));
  slideMark(from, range.querySelector('[aria-pressed="true"]'));
  if (days !== 'custom') showDates(false);
  refresh();
}
// the date inputs open over the page, so they close again: the button, Escape, or a press anywhere else
function showDates(on) {
  $('dates').hidden = !on;
  $('dates-btn').setAttribute('aria-expanded', String(on));
  if (on) $('start').focus();
}
document.addEventListener('pointerdown', e => { if (!e.target.closest('.when')) showDates(false); }, true);  // capture: the map's own buttons keep the event to themselves
function setRange(days) {
  const end = new Date();
  $('end').value = day(end);
  $('start').value = days !== 'all' ? startFor(days, end) : dataFirst ? day(utc(dataFirst)) : day(end);
  syncDates(days);
}

// ---- times: stored in UTC, shown in local time at the precision the source has
const fmtExact = new Intl.DateTimeFormat(undefined, { dateStyle: 'medium', timeStyle: 'short' });
const fmtDay = new Intl.DateTimeFormat(undefined, { dateStyle: 'medium' });
const KIND = { occurred: 'Happened', observed: 'Last observed', detected: 'Detected', issued: 'Issued',
               reported: 'Reported', published: 'Published', posted: 'Posted' };
const LOCATED = { point: 'Exact location from the source', area: 'Centre of the area or province the report names',
                  name: 'Approximate: the centre of the town, district or barangay the text names',
                  country: 'Not on the map: the report names no place' };
// the day here, not in the UTC text: a headline of 26 Dec is stored as that midnight in Manila, 25 Dec 16:00 UTC
const localDay = e => day(utc(e.event_time));
function when(e) {
  const d = utc(e.event_time);
  if (e.time_precision === 'week') return `Week of ${fmtDay.format(d)}`;
  return e.time_precision === 'day' ? `${fmtDay.format(d)} (time not given)` : fmtExact.format(d);
}
function since(e) {
  const h = (utc(e.event_time) - Date.now()) / 36e5;
  if (e.time_precision !== 'exact') {  // calendar days: a date stored at 12:00 UTC is 20:00 in Manila, not "tomorrow"
    const d = Math.round((new Date(`${localDay(e)}T12:00`) - new Date(`${day(new Date())}T12:00`)) / 864e5);
    return Math.abs(d) < 30 ? rel.format(d, 'day') : fmtDay.format(utc(e.event_time));
  }
  if (Math.abs(h) < 1) return rel.format(Math.round(h * 60), 'minute');
  if (Math.abs(h) < 24) return rel.format(Math.round(h), 'hour');
  return Math.abs(h) < 24 * 60 ? rel.format(Math.round(h / 24), 'day') : fmtDay.format(utc(e.event_time));
}

// ---- popups and the reports list. Built with textContent: every field comes from outside feeds.
function sourceLink(e) {
  if (!safeUrl(e.url)) return null;
  const label = { reported: 'Open the article', published: 'Open the article', posted: 'Open the post' }[e.time_kind]
                || (e.source === 'ucdp' ? 'Search for the article' : `Open on ${sourceInfo(e.source)[0]}`);
  return el('a', { className: 'pop-link', href: e.url, target: '_blank', rel: 'noopener noreferrer' }, label, icon('external'));
}
function row(label, value, cls = '') {
  return value ? el('div', { className: `pop-row ${cls}` }, el('dt', { textContent: label }), el('dd', { textContent: value })) : null;
}
function popup(e) {
  const chips = el('div', { className: 'pop-chips' }, el('span', { className: 'chip cat', textContent: labels[e.category] }));
  chips.firstChild.style.setProperty('--c', color(e.category));
  chips.append(el('span', { className: 'chip', textContent: evLabels[e.evidence] || e.evidence }));
  if (e.severity) chips.append(el('span', { className: 'chip', textContent: e.severity }));
  if (e.deaths) chips.append(el('span', { className: 'chip danger', textContent: `${e.deaths.toLocaleString()} killed` }));
  if (APPROX[e.located]) chips.append(el('span', { className: 'chip muted', textContent: APPROX[e.located] }));
  if (e.sources > 1) chips.append(el('span', { className: 'chip', textContent: `Carried by ${e.sources} sources` }));
  const where = [e.place, e.country && !(e.place || '').endsWith(e.country) ? e.country : null].filter(Boolean).join(', ');
  const rows = el('dl', { className: 'pop-rows' }, ...[
    row(KIND[e.time_kind] || 'Time', `${when(e)} · ${since(e)}`),
    e.reported_time && e.reported_time !== e.event_time ? row('Reported', fmtExact.format(utc(e.reported_time))) : null,
    row('Where', where),
    row('Involved', e.actors),
    row('Location', LOCATED[e.located]),
  ].filter(Boolean));
  const cut = (e.title || '').length >= 200 ? '…' : '';  // the store keeps the first 200 characters
  const div = el('div', { className: 'pop' }, el('p', { className: 'pop-title', textContent: plain(e.title) + cut || labels[e.category] }), chips, rows);
  if (e.detail) div.append(el('p', { className: 'pop-detail', textContent: e.detail }));
  div.append(el('p', { className: 'pop-meta' }, sourceName(e),
                ...(e.time_precision === 'exact' ? [' · ', el('span', { className: 'num', textContent: `${e.event_time} UTC` })] : [])));
  const link = sourceLink(e);
  if (link) div.append(link);
  return div;
}

// popups open clear of what covers the map: on desktop the rail and the reports sit beside it; on phones the reports
// sheet floats over its foot
const popupOpts = () => phone.matches
  ? { maxHeight: Math.round(innerHeight * .4), autoPanPaddingTopLeft: [10, 10], autoPanPaddingBottomRight: [10, $('panel').offsetHeight + 10] }
  : { autoPanPaddingTopLeft: [24, 24], autoPanPaddingBottomRight: [24, 24] };
const shortTime = e => e.time_precision === 'exact' ? hhmm(e.event_time) : localDay(e).slice(5).replace('-', '/');
// one row per report: the URL merges a GDELT article coded as several events, but official feeds share one URL across
// many events (every FIRMS hotspot, a volcano's weekly GVP reports), so they key on their own ids
const keyOf = e => e.evidence === 'official' ? `${e.source} ${e.source_id}` : e.url || `${e.title}${e.lat}${e.lng}`;
let shownKeys = new Set(), shownNewest = '', placeCounts = new Map(), shownSig = null;
// a report that just arrived ripples once on its place (app.css .ripple), then the marker goes
const ripple = at => { const m = L.marker(at, { pane: 'lamp', interactive: false, keyboard: false,
                                               icon: L.divIcon({ className: 'ripple', iconSize: [96, 96] }) }).addTo(map);
                       setTimeout(() => m.remove(), 2200); };
// the signature: the place headline announces the place of the report under the eye, else the country
const titleCase = s => s.toLowerCase().replace(/(^|[\s\-(/.'])(\p{L})/gu, (m, a, b) => a + b.toUpperCase());
function announce(e) {
  const name = $('place-name'), text = e ? titleCase(dateline(e)) : 'Philippines';
  if (name.textContent !== text) {
    name.textContent = text;
    name.style.fontSize = '';
    if (name.scrollWidth > name.clientWidth) name.style.fontSize = `${Math.max(16, parseFloat(getComputedStyle(name).fontSize) * name.clientWidth / name.scrollWidth)}px`;
    name.classList.remove('swap'); void name.offsetWidth; name.classList.add('swap');
  }
  const n = e && placeCounts.get(dateline(e));
  $('place-count').replaceChildren(...(n ? [el('b', { textContent: n }), n === 1 ? 'report here in this list' : 'reports here in this list'] : []));
}
// one per story (the server groups outlets carrying the same report), and GDELT often codes one article as several
// events: listed and drawn once, as the heat counts it
function perStory(all) {
  const seen = new Set();
  return all.filter(e => {
    const k = keyOf(e), s = e.story ?? k;
    const fresh = !seen.has(k) && !seen.has(s);
    seen.add(k).add(s);
    return fresh;
  });
}
// the report under the pointer or the focus: its place lit and named
// once a frame: leaving one row for the next is one change, not "out, then on", each measuring the page
let lit = null, litFrame = 0;
const light = e => { lit = e && keyOf(e); cancelAnimationFrame(litFrame);
                     litFrame = requestAnimationFrame(() => { if (e) lampOn([e.lat, e.lng]); else lampOff(); announce(e); }); };
const unlight = () => light(null);
// the foot of a list that holds more than it shows
function listEnd(id, shown, total, more) {
  const box = $(id);
  box.hidden = shown >= total;
  box.querySelector('p').textContent = `The newest ${shown.toLocaleString()} of ${total.toLocaleString()}${more ? ' loaded. Narrow the dates or the view to reach older ones' : ''}.`;
}
let listed = [], shown = REPORTS_SHOWN;
$('reports-end').querySelector('button').addEventListener('click', () => { shown += REPORTS_SHOWN; renderReports(listed, true); });
function renderReports(all, live) {
  listed = all;
  const evs = perStory(all);
  // NEW = arrived since the previous live refresh; a filter or map change starts a fresh baseline
  const isNew = e => live && !shownKeys.has(keyOf(e)) && e.event_time > shownNewest;
  // a small pan or zoom often brings back the same reports: keep the rows (a rebuild is a full relayout). A live tick
  // always rebuilds, so the rows' times stay current.
  const sig = `${all.length >= 1000} ${shown} ${searched()}\n${evs.map(keyOf).join('\n')}`;
  if (!live && sig === shownSig) return;
  shownSig = sig;
  const rows = [];
  let arrived = false;
  const n = Math.min(evs.length, shown);
  // the server sends at most 1000 (before the article dedup above): a full answer means there are more
  reportsTotal = evs.length ? (all.length >= 1000 ? '1k+' : evs.length.toLocaleString()) : '';
  roll($('reports-badge'), reportsTotal);
  placeCounts = new Map();
  for (const e of evs) if (e.located !== 'country') placeCounts.set(dateline(e), (placeCounts.get(dateline(e)) || 0) + 1);
  listEnd('reports-end', n, evs.length, all.length >= 1000);
  if (!evs.length) rows.push(el('li', { className: 'empty-note', textContent: searched()
    ? `No reports in this view hold “${searched()}”. Check the spelling, zoom out or widen the time range.`
    : 'No reports in this view. Zoom out, widen the time range or turn on more types.' }));
  for (const e of evs.slice(0, n)) {
    const fresh = isNew(e);
    arrived ||= fresh;
    rows.push(reportRow(e, fresh));
    if (fresh && e.located !== 'country') ripple([e.lat, e.lng]);
  }
  setRows($('reports'), rows);
  // a removed row never says the pointer or focus left it: put the lamp out when its report is no longer listed
  if (lit && !evs.slice(0, n).some(e => keyOf(e) === lit)) unlight();
  if (arrived) {  // restart the one-shot pulse on the Live chip
    $('live').classList.remove('arrived'); void $('live').offsetWidth; $('live').classList.add('arrived');
  }
  shownKeys = new Set(evs.map(keyOf));
  shownNewest = evs.length ? evs[0].event_time : shownNewest;
  focusTopic(focused);
  cancelAnimationFrame(guideFrame); guideFrame = requestAnimationFrame(guide);  // measured with the frame's own layout, not a forced one
}

// One report in a list: dateline and type, the headline, then time, sourcing and tags. A placed report lights its place
// and flies there; a nationwide one has no place to show, so it opens in the list itself, never on the map.
const APPROX = { name: 'Approx. place', area: 'Approx. area' };
const APPROX_M = { name: 2000, area: 25000 };  // ring radius, metres: about a town's or district's reach, a province's
const openReport = e => L.popup(popupOpts()).setLatLng([e.lat, e.lng]).setContent(popup(e)).openOn(map);
function reportRow(e, fresh = false, open = false) {
  const kind = el('span', { className: 'kind', textContent: labels[e.category] });
  kind.style.setProperty('--c', color(e.category));
  const slug = el('span', { className: 'slug' }, el('span', { className: 'dateline', textContent: dateline(e) }), ' · ', kind);
  const line = el('span', { className: 'line' },
                  el('time', { className: 'num', textContent: `${shortTime(e)} · ${since(e)}`, title: when(e) }),
                  el('span', { className: 'sourcing' }, evMark(e.evidence, color(e.category)), `${evLabels[e.evidence] || e.evidence} · ${sourceName(e)}`));
  if (fresh) slug.prepend(el('span', { className: 'tag new', textContent: 'New' }));
  if (e.deaths) line.append(el('span', { className: 'tag danger', textContent: `${e.deaths} killed` }));
  if (e.sources > 1) line.append(el('span', { className: 'tag', textContent: `${e.sources} sources`, title: 'Outlets, sites or feeds carrying this story' }));
  if (APPROX[e.located]) line.append(el('span', { className: 'tag quiet', textContent: APPROX[e.located], title: LOCATED[e.located] }));
  const b = el('button', { type: 'button', className: 'report' }, slug, el('b', { className: 'headline', textContent: plain(e.title) || labels[e.category] }), line);
  const li = el('li', {}, b);
  li.dataset.topic = topicOf(e.category);
  li.dataset.key = keyOf(e);
  if (e.located === 'country') {
    b.setAttribute('aria-expanded', 'false');
    b.addEventListener('click', () => {
      const opening = b.getAttribute('aria-expanded') !== 'true';
      b.setAttribute('aria-expanded', String(opening));
      if (opening) li.append(el('div', { className: 'nat-detail' }, popup(e))); else li.querySelector('.nat-detail').remove();
    });
    if (open) b.click();
    return li;
  }
  if (fresh) b.classList.add('fresh');
  for (const ev of ['pointerenter', 'focus']) b.addEventListener(ev, () => light(e));
  for (const ev of ['pointerleave', 'blur']) b.addEventListener(ev, unlight);
  b.addEventListener('click', () => {
    setSheet('peek');
    // open once the flight lands: auto-pan is skipped mid-flight, which left popups under the filter sheet
    document.body.classList.add('flying');
    map.once('moveend', () => document.body.classList.remove('flying'));
    map.once('moveend', () => openReport(e));
    map.flyTo([e.lat, e.lng], Math.max(map.getZoom(), 10), { animate: !calm.matches });
  });
  return li;
}

// The Nationwide shelf: the same filters and dates, no map view. Fetched again only when those change or on a live tick.
const NATIONWIDE_SHOWN = 30;
let nationwideFor = '', national = [], nationalMore = false, nationalShown = NATIONWIDE_SHOWN;
$('nat-end').querySelector('button').addEventListener('click', () => { nationalShown += NATIONWIDE_SHOWN; renderNationwide(); });
function renderNationwide() {
  // a live tick must not fold the report being read
  const open = new Set([...$('nat-reports').querySelectorAll('[aria-expanded="true"]')].map(b => b.closest('li').dataset.key));
  setRows($('nat-reports'), national.slice(0, nationalShown).map(e => reportRow(e, false, open.has(keyOf(e)))));
  listEnd('nat-end', Math.min(national.length, nationalShown), national.length, nationalMore);
}
function loadNationwide(q, force) {
  const key = String(q);
  if (!force && key === nationwideFor) return;
  const changed = key !== nationwideFor;
  if (changed) nationalShown = NATIONWIDE_SHOWN;
  nationwideFor = key;
  getJSON('/api/events?' + q).then(rows => {
    if (key !== nationwideFor) return;
    const seen = new Set();
    national = rows.filter(e => !seen.has(e.story) && seen.add(e.story));
    nationalMore = rows.length >= 1000;
    showNatTab(national.length > 0);
    roll($('nat-badge'), nationalMore ? '1k+' : national.length.toLocaleString());
    renderNationwide();
  }).catch(() => {  // a missed refresh keeps the list; a list for other filters goes, and is asked for again at the next load
    if (changed && key === nationwideFor) { nationwideFor = ''; showNatTab(false); }
  });
}

// ---- loading
let seq = 0, timer;
function refresh() { clearTimeout(timer); timer = setTimeout(load, 250); }  // debounce pans and clicks
const setStatus = (text, error = false) => { $('status').textContent = text; $('status').classList.toggle('error', error); };

// Layer counts follow the selected dates. Re-fetched when the range changes, and on every live tick.
let countsFor = '';
function updateCounts(force) {
  const q = new URLSearchParams(rangeParams());
  if (!force && String(q) === countsFor) return;
  countsFor = String(q);
  getJSON('/api/meta?' + q).then(m => {
    if (String(q) !== countsFor) return;  // the range changed again meanwhile
    for (const c of m.categories) counts[c.id] = c.evidence;
    updateSummary();
    if (m.last) showUpdated(m);
  }).catch(() => {});
}

// new heat dissolves into the old: a copy of the old picture fades out as the new one comes up. Unchanged heat stays put.
let heatSig = '', ghost = null;
map.on('zoomstart', () => ghost?.remove());  // the copy does not zoom with the map
function showHeat(cells) {
  const sig = String(cells);
  if (sig === heatSig) return;
  heatSig = sig;
  ghost?.remove();
  const c = heat._canvas;
  if (c.width && c.height && move(c, [{ opacity: 0 }, {}], 420, { easing: 'linear' })) {
    ghost = c.cloneNode();
    ghost.getContext('2d').drawImage(c, 0, 0);
    c.before(ghost);
    const copy = ghost;
    move(copy, [{}, { opacity: 0 }], 420, { easing: 'linear' }).onfinish = () => copy.remove();
  }
  const max = Math.log1p(cells.reduce((m, c) => Math.max(m, c[2]), 1));
  heat.setLatLngs(cells.map(([lat, lng, n]) => [lat, lng, Math.log1p(n) / max]));
}

async function load(live = false) {
  // the border's fitBounds can fire moveend before /api/meta built the layers: loading then flashed "No topics selected"
  if (!typeInputs().length) return;
  const cats = typesOn(), evs = evidenceOn();
  updateSummary();
  saveState();
  if (!live) shown = REPORTS_SHOWN;
  const id = ++seq;
  showHistory();
  updateCounts(live);
  if (!cats.length || !evs.length) {
    showHeat([]); points.clearLayers(); drawBubbles([]);
    setStatus(cats.length ? 'No evidence level selected' : 'No topics selected'); $('hint').textContent = '';
    renderReports([], false);
    showNatTab(false); nationwideFor = '';
    return;
  }
  const q = new URLSearchParams({ ...rangeParams(), categories: cats.join(','), evidence: evs.join(','),
                                  bbox: map.getBounds().toBBoxString(), zoom: Math.round(map.getZoom()) });  // mid-flight zooms are fractional; the server wants a whole level
  const showPoints = map.getZoom() >= POINTS_ZOOM;
  loadNationwide(new URLSearchParams({ ...rangeParams(), categories: cats.join(','), evidence: evs.join(','), scope: 'nationwide' }), live);
  $('progress').classList.add('on');
  try {
    const [cells, found] = await Promise.all([getJSON('/api/heatmap?' + q), getJSON('/api/events?' + q)]);
    if (id !== seq) return;  // a newer request superseded this one
    renderReports(found, live);  // first: it measures the rows, which is cheap only while the page is still clean
    showHeat(cells);
    drawBubbles(showPoints ? [] : cells);  // close in, single-event dots take over
    points.clearLayers();
    map.getContainer().classList.toggle('pointed', showPoints);
    const ringed = new Set();
    const dots = showPoints ? perStory(found) : [];
    for (const e of dots) {
      // a report placed by a name sits on that town's or province's centre: from street level its dot read as the spot
      // itself (a stabbing in Intramuros on Manila's centre). A ring the size of the place says how far off it may be.
      if (APPROX_M[e.located] && !ringed.has(`${e.lat},${e.lng}`)) {
        ringed.add(`${e.lat},${e.lng}`);
        L.circle([e.lat, e.lng], { radius: APPROX_M[e.located], interactive: false, color: token('--ink-3'), weight: 1,
                                   opacity: .35, fillOpacity: .03 }).addTo(points);  // faint and solid: dozens overlap in a city
      }
      new Point([e.lat, e.lng], { ...dotStyle(e), pane: 'points', topic: topicOf(e.category), base: dotStyle(e) })
        .bindPopup(() => popup(e), popupOpts())
        .on('mouseover', () => lampOn([e.lat, e.lng])).on('mouseout', lampOff).addTo(points);
    }
    focusTopic(focused);
    // the same number as the Reports badge, while the answer holds every report in view; past that, the map's own count
    const total = found.length < 1000 ? perStory(found).length : cells.reduce((s, c) => s + c[2], 0);
    setStatus(`${total.toLocaleString()} ${total === 1 ? 'report' : 'reports'} in view`);
    if (wanted) {  // a link from the landing page names a report: open it, once
      const e = found.find(x => `${x.source} ${x.source_id}` === wanted);
      wanted = null;
      if (e) openReport(e);
    }
    $('hint').textContent = showPoints ? `${dots.length.toLocaleString()} newest drawn: the symbol is the topic, the ring how we know. Select one for details.`
                                       : 'Numbers count reports in the busiest areas; hover a small mark for its count. Zoom in to see single reports.';
  } catch (err) {
    if (id === seq) setStatus(`Could not load data: ${err.message || err}. Is server.py running?`, true);
  } finally {
    if (id === seq) $('progress').classList.remove('on');
  }
}


// ---- layers: topic chips (what happened), evidence chips (how we know), and the full grid under "Edit"
function dotStyle(e) {
  const c = color(e.category), ground = token('--ground');
  const r = map.getZoom() < 9 ? 8 : map.getZoom() < 12 ? 10 : 12;  // small while the whole country's are in view
  const styles = { official: { radius: r, weight: 1.5, color: ground, fillColor: c, fillOpacity: 1, ink: ground },
                   headline: { radius: r, weight: 2, color: c, fillColor: ground, fillOpacity: .92, ink: c },
                   coded: { radius: r, weight: 2, color: c, dashArray: '3 2', fillColor: ground, fillOpacity: .92, ink: c },
                   social: { radius: r - 2, weight: 1, color: c, fillColor: ground, fillOpacity: .92, ink: c } };
  return styles[e.evidence] || styles.official;
}
const numCell = ev => { const n = el('span', { className: 'n num' }); n.dataset.ev = ev; return n; };  // dataset is read-only, so not via el()
const typeInputs = () => [...document.querySelectorAll('#cats input')];
const typesOn = () => typeInputs().filter(i => i.checked).map(i => i.value);
const setTypes = ids => typeInputs().forEach(i => { i.checked = ids.includes(i.value); });
const topicInputs = t => [...document.querySelectorAll(`#cats .group[data-topic="${t}"] input`)];
const evidenceOn = () => [...$('echips').children].filter(b => b.getAttribute('aria-pressed') === 'true').map(b => b.dataset.ev);
const setEvidence = ids => { for (const b of $('echips').children) b.setAttribute('aria-pressed', String(ids.includes(b.dataset.ev))); };
const countOf = (cat, evs) => evs.reduce((sum, v) => sum + ((counts[cat] || {})[v] || 0), 0);

function layerRow(c) {
  // an empty layer starts on too: on a fresh store every layer is empty, and its first reports must show without a reload
  const checked = c.id !== HOTSPOTS;
  const input = el('input', { type: 'checkbox', value: c.id, checked });
  input.dataset.default = String(checked);
  const only = el('button', { type: 'button', className: 'link only', textContent: 'Only' });
  only.setAttribute('aria-label', `Only ${c.label}`);
  only.addEventListener('click', ev => {
    ev.preventDefault();  // inside the label: don't also toggle this row's checkbox
    setTypes([c.id]);
    refresh();
  });
  const dot = el('span', { className: 'dot' });
  dot.style.background = color(c.id);
  const name = el('span', { className: 'layer-name' }, input, dot, el('span', { className: 'ellipsis', textContent: c.label, title: c.label }), only);
  return el('label', { className: 'layer grid-row' }, name, ...evidence.map(v => numCell(v.id)));
}

function buildLayers(m) {
  topics = m.topics; evidence = m.evidence;
  for (const v of evidence) evLabels[v.id] = v.label;
  for (const c of m.categories) counts[c.id] = c.evidence;
  // the grid's column heads: the same marks as the evidence chips
  $('cats').append(el('div', { className: 'grid-row grid-heads', ariaHidden: 'true' }, el('span'),
                      ...evidence.map(v => el('span', { title: v.label }, evMark(v.id)))));
  for (const t of topics) {
    // crime has the most types: start it folded
    const box = el('details', { className: 'group', open: t.id !== 'crime' });
    box.dataset.topic = t.id;
    box.append(el('summary', { className: 'group-head grid-row' },
                  el('span', { className: 'layer-name' }, icon('chevron'), topicMark(t.id), el('span', { className: 'group-title', textContent: t.label })),
                  ...evidence.map(v => numCell(v.id))));
    for (const c of m.categories) if (c.topic === t.id) box.append(layerRow(c));
    $('cats').append(box);

    const chip = el('button', { type: 'button', className: 'gchip', title: t.label }, topicMark(t.id),
                    el('span', { className: 'label', textContent: t.label }), el('span', { className: 'n num' }));
    chip.dataset.topic = t.id;
    for (const [ev, on] of [['pointerenter', 1], ['focus', 1], ['pointerleave', 0], ['blur', 0]])
      chip.addEventListener(ev, () => focusTopic(on ? t.id : null));
    chip.addEventListener('click', () => {  // all on unless already all on, then all off
      const ins = topicInputs(t.id), on = !ins.every(i => i.checked);
      ins.forEach(i => { i.checked = on; });
      refresh();
    });
    $('tchips').append(chip);
  }
  for (const v of evidence) {
    const chip = el('button', { type: 'button', className: 'gchip', title: v.label }, evMark(v.id),
                    el('span', { className: 'label', textContent: v.label }), el('span', { className: 'n num' }));
    chip.dataset.ev = v.id;
    chip.setAttribute('aria-pressed', 'true');
    chip.addEventListener('click', () => {
      chip.setAttribute('aria-pressed', String(chip.getAttribute('aria-pressed') !== 'true'));
      refresh();
    });
    $('echips').append(chip);
  }
}

// ---- views: named starting points; any change by hand makes the view "Custom"
const VIEWS = {
  all: { days: 7 },
  disasters: { days: 1, topics: ['disaster'] },
  verified: { days: 7, evidence: ['official'] },
  security: { days: 7, topics: ['conflict', 'unrest'], evidence: ['official', 'headline'] },
};
const viewCats = v => typeInputs()
  .filter(i => i.dataset.default === 'true' && (!v.topics || v.topics.includes(topicOf(i.value)))).map(i => i.value);
function applyView(name) {
  const v = VIEWS[name];
  setTypes(viewCats(v));
  setEvidence(v.evidence || evidence.map(x => x.id));
  $('search').value = '';
  setRange(v.days);
}

// ---- the address holds what the map shows, so a reload keeps it and a copied link opens it: #days (or start and end),
// types, ev, q and at=lat,lng,zoom; open names one report (the landing page's links)
const linked = new URLSearchParams(location.hash.slice(1));
let wanted = linked.get('open');
const linkedAt = (linked.get('at') || '').split(',').map(Number);
const framed = linkedAt.length === 3 && linkedAt.every(Number.isFinite);  // the link says where to look: do not frame the country
if (framed) map.setView(linkedAt.slice(0, 2), linkedAt[2], { animate: false });
addEventListener('hashchange', () => location.reload());  // a link pasted over this one; saveState does not fire it
function saveState() {
  const s = new URLSearchParams(), days = chosenDays(), evs = evidenceOn(), c = map.getCenter();
  if (days === 'custom') { s.set('start', $('start').value); s.set('end', $('end').value); } else if (days && days !== '7') s.set('days', days);
  if (typeInputs().some(i => String(i.checked) !== i.dataset.default)) s.set('types', typesOn().join());
  if (evs.length !== evidence.length) s.set('ev', evs.join());
  if (searched()) s.set('q', searched());
  s.set('at', [c.lat.toFixed(4), c.lng.toFixed(4), +map.getZoom().toFixed(1)].join());
  history.replaceState(null, '', `#${String(s).replaceAll('%2C', ',')}`);
}
function openState() {
  applyView('all');
  if (linked.has('types')) setTypes(linked.get('types').split(','));
  if (linked.has('ev')) setEvidence(linked.get('ev').split(','));
  $('search').value = linked.get('q') || '';
  const days = linked.get('days'), [start, end] = ['start', 'end'].map(k => linked.get(k));
  if (['1', '30', 'all'].includes(days)) setRange(days === 'all' ? days : +days);
  else if ([start, end].every(d => /^\d{4}-\d\d-\d\d$/.test(d || '')) && start <= end) { $('start').value = start; $('end').value = end; syncDates('custom'); }
}
function currentView() {
  if (searched()) return '';
  const days = chosenDays(), cats = typesOn().sort().join(), evs = evidenceOn().join();
  return Object.keys(VIEWS).find(name => {
    const v = VIEWS[name];
    return days === String(v.days) && viewCats(v).sort().join() === cats
      && (v.evidence ? evidence.map(x => x.id).filter(x => v.evidence.includes(x)) : evidence.map(x => x.id)).join() === evs;
  }) || '';
}

// One line saying what the map shows, so the feed never hides the filters behind it.
function rangeText() {
  const days = chosenDays();
  if (days && days !== 'custom') return days === 'all' ? 'All stored data' : days === '1' ? '24h' : `${days}d`;
  const s = $('start').value, e = $('end').value;
  if (!s) return '';
  const f = v => fmtDay.format(new Date(`${v}T12:00`));
  return s === e ? f(s) : `${f(s)} – ${f(e)}`;
}
const EV_SHORT = { official: 'official', headline: 'headlines', coded: 'coded news', social: 'posts' };
function updateSummary() {
  const inputs = typeInputs();
  if (!inputs.length) return;
  const evs = evidenceOn(), all = evidence.map(v => v.id);
  for (const chip of $('tchips').children) {
    const ins = topicInputs(chip.dataset.topic), on = ins.filter(i => i.checked);
    chip.setAttribute('aria-pressed', on.length === 0 ? 'false' : on.length === ins.length ? 'true' : 'mixed');
    roll(chip.querySelector('.n'), on.length && evs.length ? compact.format(on.reduce((s, i) => s + countOf(i.value, evs), 0)) : '');
  }
  const checked = inputs.filter(i => i.checked).map(i => i.value);
  for (const chip of $('echips').children) {
    roll(chip.querySelector('.n'), compact.format(checked.reduce((s, c) => s + countOf(c, [chip.dataset.ev]), 0)));
  }
  // the grid: every cell keeps its count; cells outside the filter dim
  for (const row of document.querySelectorAll('#cats .layer')) {
    const input = row.querySelector('input'), c = input.value;
    row.classList.toggle('empty', !countOf(c, all));
    for (const cell of row.querySelectorAll('.n')) {
      const n = (counts[c] || {})[cell.dataset.ev] || 0;
      cell.textContent = n ? compact.format(n) : '·';
      cell.classList.toggle('off', !input.checked || !evs.includes(cell.dataset.ev));
    }
  }
  for (const box of document.querySelectorAll('#cats .group')) {
    const ins = topicInputs(box.dataset.topic);
    for (const cell of box.querySelector('summary').querySelectorAll('.n')) {
      const n = ins.reduce((s, i) => s + ((counts[i.value] || {})[cell.dataset.ev] || 0), 0);
      cell.textContent = n ? compact.format(n) : '·';
      cell.classList.toggle('off', !evs.includes(cell.dataset.ev));
    }
  }
  // empty layers (no events in the range) are not worth naming as "off"
  const live = inputs.filter(i => countOf(i.value, all));
  const off = live.filter(i => !i.checked);
  // whole topics on or off (a view like "Conflict and unrest"): name the topics, not a count of types
  const topicState = topics.map(t => { const ins = topicInputs(t.id).filter(i => countOf(i.value, all));
                                       return [t, ins.length && ins.every(i => i.checked), ins.every(i => !i.checked)]; });
  const wholeOn = topicState.filter(([, on]) => on).map(([t]) => TOPIC_CHIP[t.id].toLowerCase());
  const whole = topicState.every(([, on, offAll]) => on || offAll) && wholeOn.length && wholeOn.length <= 2;
  const what = off.length === 0 ? 'all topics'
    : off.length === live.length ? 'no topics'
    : whole ? `${wholeOn.join(', ')} only`
    : off.length <= 2 ? `${off.map(i => labels[i.value]).join(', ')} off`
    : `${live.length - off.length} of ${live.length} types`;
  const evOff = all.filter(v => !evs.includes(v));
  const how = evOff.length === 0 ? '' : evs.length === 0 ? 'no evidence' : evs.length === 1 ? `${EV_SHORT[evs[0]]} only`
    : `${evOff.map(v => EV_SHORT[v]).join(', ')} off`;
  $('summary').textContent = [searched() && `“${searched()}”`, rangeText(), what, how].filter(Boolean).join(' · ');
  const view = currentView();
  $('view').value = view;
  $('reset').hidden = view === 'all';
}

function showUpdated(m) {
  dataFirst = m.first;
  $('updated').replaceChildren('Stored data ', el('span', { className: 'num', textContent: `${fmtDay.format(utc(m.first))} → ${fmtExact.format(utc(m.last))}` }),
                              ` · times in your time zone (${Intl.DateTimeFormat().resolvedOptions().timeZone})`);
}

untilDone(() => getJSON('/api/meta'), err => setStatus(`Could not load data: ${err.message || err}. Is server.py running? Trying again.`, true)).then(m => {
  for (const c of m.categories) labels[c.id] = c.label;
  buildLayers(m);
  if (m.last) showUpdated(m); else setStatus('No data yet: the server is collecting it now (see Sources).');
  openState();
  pollStatus();
});

$('cats').addEventListener('change', refresh);
// a typed date past the other one moves that one too: the server refuses start after end
$('start').addEventListener('change', () => { if (!$('start').value) return;  // cleared: wait for a whole date
                                            if ($('start').value > $('end').value) $('end').value = $('start').value; syncDates('custom'); });
$('end').addEventListener('change', () => { if (!$('end').value) return;
                                          if ($('end').value < $('start').value) $('start').value = $('end').value; syncDates('custom'); });
document.querySelectorAll('[data-days]').forEach(b => b.addEventListener('click', () => {
  const d = b.dataset.days;
  if (d === 'custom') { const open = $('dates').hidden; syncDates('custom'); showDates(open); }  // keeps the current dates
  else setRange(d === 'all' ? 'all' : +d);
}));
$('edit-layers').addEventListener('click', () => {
  const open = $('cats').hidden;
  $('cats').hidden = !open;
  $('panel').classList.toggle('editing', open);  // the grid takes the feed's room until Done
  $('edit-layers').setAttribute('aria-expanded', String(open));
  $('edit-layers').textContent = open ? 'Done' : 'Edit types';
});
$('reset').addEventListener('click', () => applyView('all'));
$('search').addEventListener('input', refresh);
$('view').addEventListener('change', () => { if ($('view').value) applyView($('view').value); });
// Escape closes the date inputs, the Edit grid, as Done does, and an open report: Leaflet hears it only while the map itself has the focus. "/" goes to the search
addEventListener('keydown', e => {
  const typing = e.target.closest?.('input, select, textarea');
  if (e.key === '/' && !typing && !e.ctrlKey && !e.metaKey && !e.altKey) { e.preventDefault(); $('search').focus(); $('search').select(); }
  if (e.key !== 'Escape' || e.target === $('search')) return;  // there it clears the search, as in any search box
  if (!$('dates').hidden) { showDates(false); $('dates-btn').focus(); }
  else if (!$('cats').hidden) { $('edit-layers').click(); $('edit-layers').focus(); } else map.closePopup();
});
// A dot's popup pans the map clear of the panels; reloading then would redraw the dots and close that popup.
// So a move with a popup open reloads once the popup closes.
let movedUnderPopup = false;
map.on('moveend', () => { if (popupOpen) movedUnderPopup = true; else refresh(); });

// ---- the Philippines: its border outlined and framed clear of the panel, and its status counted
untilDone(Places.load).then(f => {
  L.geoJSON(f, { interactive: false, style: { color: token('--ink-2'), weight: 1.5, dashArray: '5 4', fill: false } }).addTo(map);
  if (!framed) frameCountry(f);
  neatline();
  countryStatus(f);
  // counted once, "Today" went stale on a page left open (and wrong after midnight): recount every 5 minutes
  setInterval(() => { if (!document.hidden) countryStatus(f); }, 5 * LIVE_MS);
});
policeCount();
setInterval(() => { if (!document.hidden) policeCount(); }, 5 * LIVE_MS);

// ---- live: re-pull the view and the layer counts on a timer
function setLive() {
  const [state, text, why] = down ? ['down', 'Offline', 'The server is not answering. The reports shown are the last ones received.']
    : popupOpen || document.hidden ? ['paused', 'Paused', 'Updates wait until the open report is closed.']
    : status && !status.collecting ? ['idle', 'Not live', 'The server is not collecting: the map shows stored reports only.']
    : ['live', 'Live', 'New reports show within a minute.'];
  const chip = $('live');
  chip.dataset.state = state; chip.title = why;
  if (chip.textContent !== text) chip.textContent = text;
}
// body.popup-open: on phones the scale strip steps aside so it can't cover the popup
map.on('popupopen', ev => { popupOpen = true; setLive(); document.body.classList.add('popup-open'); lamp.home = ev.popup.getLatLng(); lampOn(lamp.home); })
   .on('popupclose', () => {
     popupOpen = false; setLive(); document.body.classList.remove('popup-open'); lampOff();
     if (movedUnderPopup) { movedUnderPopup = false; refresh(); }
   });
// back in a tab left for a while: catch up now, not at the next tick
document.addEventListener('visibilitychange', () => { setLive(); if (Date.now() - tickedAt >= LIVE_MS) tick(); });
let tickedAt = Date.now();
function tick() {
  if (document.hidden || popupOpen || !$('start').value) return;  // redrawing dots would close the popup being read
  const days = chosenDays();
  if (days && days !== 'custom') {  // a quick range keeps following the clock past midnight
    const end = new Date();
    $('end').value = day(end);
    if (days !== 'all') $('start').value = startFor(+days, end);  // "All" keeps its first day
  }
  clearTimeout(timer);
  tickedAt = Date.now();
  load(true);
}
setInterval(tick, LIVE_MS);

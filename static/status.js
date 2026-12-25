'use strict';
// The map page's counts of its own: the Sources panel and history progress (/api/status), and the Status tab: crime and
// police counts and report activity inside the border. Functions only: app.js, loaded next, starts them.
// ---- sources and history: what the server is collecting, from /api/status
const SOCIAL_JOBS = ['mastodon', 'bluesky', 'reddit', 'telegram', 'facebook', 'instagram', 'facebook-feeds', 'instagram-feeds', 'instagram-api', 'captures'];
const jobEvidence = n => n === 'gdelt' ? 'coded' : ['google-news', 'news-feeds', 'search'].includes(n) ? 'headline'
  : SOCIAL_JOBS.includes(n) ? 'social' : 'official';
const HISTORY_LABELS = { usgs: 'earthquakes', eonet: 'NASA events', 'google-news': 'headlines', acled: 'ACLED conflict events' };
let down = false;  // the server did not answer the last status poll
// the licences of these two ask for a credit on the map itself; each is added once and taken off the list
const CREDITS = {
  ucdp: 'Conflict data: <a href="https://ucdp.uu.se/">UCDP</a> (<a href="https://creativecommons.org/licenses/by/4.0/">CC BY 4.0</a>)',
  acled: 'Conflict data: <a href="https://acleddata.com/">ACLED</a> (Armed Conflict Location &amp; Event Data)',
};
let status = null, historyDone = -1, lastHistoryRefresh = 0, wasPulling = false;

function renderSources(st) {
  for (const n of Object.keys(CREDITS)) {
    if (((st.sources || {})[n] || {}).state !== 'ok') continue;  // no sources when not collecting
    map.attributionControl.addAttribution(CREDITS[n]);
    delete CREDITS[n];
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
  const live = st.live.running ? 'Pulling now.' : st.live.next_at ? `Next pull at ${hhmm(st.live.next_at)}.` : '';
  $('sources-note').textContent = `Sources are pulled every ${st.every_min} min while the server runs: earthquakes every 2 min, fire hotspots and volcano reports less often. Delay is the median time from event to map, for each source's newest pull. ${live}`;
  // 'x' only labels stored posts: the captures feed pulls them, so it would wait here forever. The Graph API and ACLED
  // are second ways to what is read without keys: the server names them only when theirs are set, and captures only
  // when it has a browser for them
  const names = [...new Set([...Object.keys(SOURCES).filter(n => !['collector', 'x', 'instagram-api', 'acled', 'captures'].includes(n)), ...Object.keys(st.sources)])]
    .filter(n => n !== 'collector' || st.sources.collector.state === 'failed');
  const on = names.filter(n => (st.sources[n] || {}).state !== 'off');
  const ok = on.filter(n => (st.sources[n] || {}).state === 'ok').length;
  const failed = on.filter(n => (st.sources[n] || {}).state === 'failed').length;
  $('sources-badge').textContent = `${ok}/${on.length}`;
  $('sources-btn').dataset.state = failed ? 'failed' : 'ok';  // the header dot turns red when any source failed
  $('sources-btn').setAttribute('aria-label', `Sources: ${ok} of ${on.length} working${failed ? `, ${failed} failed` : ''}`);
  const evOrder = evidence.map(v => v.id);
  names.sort((a, b) => evOrder.indexOf(jobEvidence(a)) - evOrder.indexOf(jobEvidence(b)));  // stable: keeps the order within a level
  let heading = null;
  for (const name of names) {
    if (jobEvidence(name) !== heading) {
      heading = jobEvidence(name);
      list.append(el('li', { className: 'src-head', textContent: evLabels[heading] || heading }));
    }
    const s = st.sources[name] || { state: 'waiting' };
    const [label, what] = sourceInfo(name);
    // feeds repeat their newest items every pull: how many were new says whether the source moved
    const n = s.state === 'running' ? 'pulling…' : s.new != null ? `${s.new.toLocaleString()} new / ${s.rows.toLocaleString()}`
      : s.rows != null ? `${s.rows.toLocaleString()} events` : s.state === 'waiting' ? 'waiting' : '';
    const sub = s.state === 'failed' ? el('small', { className: 'err', textContent: `${s.error_kind ? s.error_kind + ': ' : ''}${s.error}` })
      : el('small', { textContent: s.state === 'off' ? `${what}. ${s.error}`
          : `${what}${s.at ? ` · ${hhmm(s.at)}` : ''}${s.delay_min != null ? ` · delay ${delayText(s.delay_min)}` : ''}` });
    const row = el('li', { className: 'src' }, el('span', { className: 'dot' }), el('b', { textContent: label }),
                   el('span', { className: 'n num', textContent: n }), sub);
    row.dataset.state = s.state;
    list.append(row);
  }
}

const delayText = m => m < 120 ? `${m} min` : m < 2880 ? `${Math.round(m / 60)} h` : `${Math.round(m / 1440)} d`;

function showHistory() {
  const box = $('history'), start = $('start').value;
  const old = Boolean(start) && start < daysAgo(30);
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
      'News event history is a large download; to add it run ',
      el('code', { textContent: `python ingest.py --since ${start} --history gdelt` }));
  }
}

async function pollStatus() {
  try {
    status = await getJSON('/api/status');
    if (down) { down = false; clearTimeout(timer); load(true); }  // the server is back: show what came in meanwhile
    setLive();
    renderSources(status);
    showHistory();
    const h = status.history || {};
    // as history months land, redraw the map (at most every 8 s) so it fills in while you watch
    if (historyDone !== -1 && h.done !== historyDone && Date.now() - lastHistoryRefresh > 8000 && !popupOpen) {
      lastHistoryRefresh = Date.now();
      load();
    }
    historyDone = h.done;
    // a live pull just ended (the server pulls every feed on start): show its reports now, not at the next 60 s tick
    const pulling = Boolean(status.live && status.live.running);
    if (wasPulling && !pulling && !popupOpen && !document.hidden) { clearTimeout(timer); load(true); }
    wasPulling = pulling;
  } catch { down = true; setLive(); }  // the last reports stay on screen, but nothing new comes in: say so
  const busy = status && status.collecting && (status.live.running || (status.history.total && status.history.done < status.history.total));
  setTimeout(pollStatus, busy ? 3000 : 15000);
}

// ---- crime and police reports of the last 24 hours, 7 days, 30 days and year: the ranges of the time buttons, so each
// number is the one on the crime chip for that range. Filters and the search do not change it.
function policeCount() {
  const now = new Date();
  for (const b of document.querySelectorAll('[data-police]')) {
    const days = +b.dataset.police;
    const q = new URLSearchParams({ start: startFor(days, now), end: day(now), tz: tzParam(), hours: days === 1 ? '24' : '0' });
    getJSON('/api/meta?' + q).then(m => roll(b, m.categories.reduce((s, c) => s + (c.topic === 'crime' ? c.count : 0), 0).toLocaleString()))
      .catch(() => {});  // the last count stays; the Live chip says when the server is down
  }
}

// ---- the Philippines' status: how much is being reported inside its border, the last 7 days, day by day and by topic.
// Heat cells over its box at a fine zoom, kept only if they fall inside the border. Fire hotspots left out, as on
// the rest of the map. The level compares the last 24 hours with the six full days before today: a day so far against full
// days read "Easing" every morning. It measures reporting, not danger, and says so.
let statusSig = '';
async function countryStatus(f) {
  try {
    const m = await getJSON(`/api/meta?${new URLSearchParams({ tz: tzParam() })}`);
    const cats = m.categories.filter(c => c.id !== 'disaster.fire_hotspot');
    const bbox = [f.box.w, f.box.s, f.box.e, f.box.n].join(','), now = new Date();
    const days = [...Array(7)].map((_, i) => daysAgo(6 - i, now));
    // the 12 answers repeat most cells, and a border test walks every ring: test each cell once
    const known = new Map();
    const within = (lat, lng) => { const k = `${lat},${lng}`; if (!known.has(k)) known.set(k, Places.contains(f, lng, lat)); return known.get(k); };
    const inside = cells => cells.reduce((s, [lat, lng, n]) => s + (within(lat, lng) ? n : 0), 0);
    const ask = (start, end, ids, more = {}) => ids.length
      ? getJSON(`/api/heatmap?${new URLSearchParams({ start, end, tz: tzParam(), categories: ids.join(','), bbox, zoom: '9', ...more })}`).then(inside)
      : 0;
    const all = cats.map(c => c.id);
    const [last24, perDay, perTopic] = await Promise.all([
      ask(days[5], days[6], all, { hours: '24' }),
      Promise.all(days.map(d => ask(d, d, all))),
      Promise.all(m.topics.map(t => ask(days[0], days[6], cats.filter(c => c.topic === t.id).map(c => c.id)))),
    ]);
    const week = perDay.reduce((s, n) => s + n, 0), avg = (week - perDay[6]) / 6, ratio = last24 / Math.max(avg, 1);
    const [level, led, why] = !week ? ['Quiet', 'off', 'No reports placed inside this border in the last 7 days.']
      : ratio >= 2.5 && last24 >= 10 ? ['Surging', 'danger', `The last 24 hours have ${ratio.toFixed(1)}× the week's daily average.`]
      : ratio >= 1.4 ? ['Rising', 'amber', "The last 24 hours are running above the week's daily average."]
      : ratio <= .5 && avg >= 4 ? ['Easing', 'ink-2', "The last 24 hours are well below the week's daily average."]
      : ['Steady', 'ok', "The last 24 hours are in line with the week's daily average."];
    $('status-level').textContent = level;
    $('status-led').classList.toggle('off', led === 'off');
    if (led !== 'off') $('status-led').style.setProperty('--c', `var(--${led})`);
    $('title-block').dataset.level = level.toLowerCase();
    $('cond').hidden = false;
    $('status-why').textContent = `${why} Counts are reports placed inside the border. The average is of the six full days before today.`;
    const fmt = n => Math.round(n).toLocaleString();
    roll($('st-week'), fmt(week)); roll($('st-last'), fmt(last24)); roll($('st-avg'), fmt(avg));
    const sig = String([days, perDay, perTopic]);
    if (sig === statusSig) return;  // the recount found nothing new: leave the bars still
    statusSig = sig;
    const top = Math.max(1, ...perDay), wd = new Intl.DateTimeFormat(undefined, { weekday: 'short' });
    $('st-spark').replaceChildren(...perDay.map((n, i) => {
      const bar = el('i');
      bar.style.height = `${Math.max(6, 100 * n / top)}%`;
      bar.style.setProperty('--i', i);
      return el('li', { title: `${i === 6 ? 'Today' : days[i]}: ${n.toLocaleString()} reports` }, bar);
    }));
    $('st-days').replaceChildren(...perDay.map((n, i) => {
      const bar = el('i');
      bar.style.height = `${Math.max(4, 100 * n / top)}%`;
      bar.style.setProperty('--i', i);
      const li = el('li', { title: `${days[i]}: ${n.toLocaleString()} reports` }, el('span', { className: 'col' }, bar),
                    el('span', { textContent: i === 6 ? 'Today' : wd.format(new Date(`${days[i]}T12:00`)) }));
      if (i === 6) li.className = 'today';
      return li;
    }));
    const most = Math.max(1, ...perTopic);
    $('st-topics').replaceChildren(...m.topics.map((t, i) => {
      const dot = el('span', { className: perTopic[i] ? 'led' : 'led off' }), bar = el('i');
      dot.style.setProperty('--c', token(`--t-${t.id}`));
      bar.style.setProperty('--c', token(`--t-${t.id}`));
      bar.style.width = `${(100 * perTopic[i] / most).toFixed(1)}%`;
      bar.style.setProperty('--i', i);
      return el('li', {}, dot, el('span', { textContent: t.label }), el('b', { className: 'num', textContent: perTopic[i].toLocaleString() }),
                el('span', { className: 'track' }, bar));
    }));
  } catch (err) {
    $('status-level').textContent = 'Status unavailable';
    $('status-why').textContent = `Could not count the reports: ${err.message || err}.`;
  }
}

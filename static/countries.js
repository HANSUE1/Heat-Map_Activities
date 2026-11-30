'use strict';
// The globe: every country's land drawn in dots, brighter where there were more reports in the last 7 days, with the
// busiest places rising as spikes. Selecting a country (on the globe, in the list or by search) turns the globe to face
// it, the page fades, and /map.html?country=<ISO>, its report, opens.
const LAMP = token('--lamp');
const reduced = matchMedia('(prefers-reduced-motion: reduce)').matches;
const phone = matchMedia('(max-width: 640px)');
const now = new Date();
const range = lastWeek();
const esc = s => String(s).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));

document.querySelector('.scale-bands').append(...BANDS.map(c => { const i = el('i'); i.style.background = c; i.style.color = c; return i; }));

let counts = new Map(), peak = 1, hover = null, diving = false;
const level = n => Math.min(5, Math.floor(6 * Math.log1p(n) / Math.log1p(peak)));
const band = n => n ? BANDS[level(n)] : null;
// The globe draws a lighter copy of the borders: the 1:50m coasts have about 100k points, too many to extrude and
// triangulate smoothly. Islets under 0.05 square degrees go (unless one is the whole country), points closer than
// 0.5 degrees to the last kept one are dropped, and a ring too small to thin (Singapore, Malta) stays whole.
// About 25k points remain. The report map and the counting keep the full borders.
const thin = ring => {
  const out = [ring[0]];
  for (const pt of ring.slice(1, -1)) { const q = out[out.length - 1]; if (Math.abs(pt[0] - q[0]) + Math.abs(pt[1] - q[1]) > .5) out.push(pt); }
  out.push(ring[ring.length - 1]);
  return out.length >= 4 ? out : ring;
};
const extent = ring => { const xs = ring.map(pt => pt[0]), ys = ring.map(pt => pt[1]); return (Math.max(...xs) - Math.min(...xs)) * (Math.max(...ys) - Math.min(...ys)); };
const lite = f => {
  if (f.geometry.type === 'Polygon') return { ...f, geometry: { type: 'Polygon', coordinates: f.geometry.coordinates.map(thin) } };
  const big = Math.max(...f.geometry.coordinates.map(pl => extent(pl[0])));
  const keep = f.geometry.coordinates.filter(pl => extent(pl[0]) >= Math.min(.05, big));
  return { ...f, geometry: { type: 'MultiPolygon', coordinates: keep.map(pl => pl.map(thin)) } };
};
let onGlobe = new Map();  // iso -> the globe's copy, so the list and search light the same shape the pointer does
const shape = f => onGlobe.get(f.properties.iso) || f;
const centre = f => { const [[s, w], [n, e]] = Places.bounds(f); return { lat: (s + n) / 2, lng: (w + e) / 2, span: Math.max(n - s, (e - w) * Math.cos((s + n) * Math.PI / 360)) }; };

// ---- the globe. Without WebGL the list and search still open reports; the stage says why it is empty.
let world = null;
try {
  world = Globe({ animateIn: !reduced })($('globe'))
    .backgroundColor('rgba(0,0,0,0)')
    .showAtmosphere(true).atmosphereColor('#7a3a22').atmosphereAltitude(0.12)
    // land as dots, each country in its band; a country with no reports stays chart-dark
    .hexPolygonResolution(3).hexPolygonMargin(0.42).hexPolygonUseDots(true).hexPolygonAltitude(0.004)
    .hexPolygonColor(f => band(counts.get(f.properties.iso) || 0) || '#3d2f29')
    // borders and the hit area: clear caps, a faint ink line; the lamp lights the one under the pointer
    .polygonCapColor(f => f === hover ? 'rgba(255,90,60,.14)' : 'rgba(0,0,0,0)')
    .polygonSideColor(f => f === hover ? 'rgba(255,90,60,.22)' : 'rgba(0,0,0,0)')
    .polygonStrokeColor(f => f === hover ? LAMP : 'rgba(230,217,200,.18)')
    .polygonAltitude(f => f === hover ? 0.025 : 0.006)
    .polygonsTransitionDuration(220)
    .polygonLabel(f => {
      const n = counts.get(f.properties.iso) || 0;
      return `<div class="globe-tip"><b>${esc(f.properties.name)}</b><span>${n ? `≈${n.toLocaleString()} reports · 7 days` : 'No reports in 7 days'}</span><em>Select to open its report</em></div>`;
    })
    .onPolygonHover(f => { hover = f || null; $('globe').style.cursor = f ? 'pointer' : ''; repaint(); })
    .onPolygonClick(f => dive(f))
    // the busiest cells rise as spikes in their band
    .pointColor(p => p.c).pointAltitude(p => p.h).pointRadius(0.16).pointsMerge(true);
  world.globeMaterial().color.set('#120d0b');
  world.globeMaterial().emissive.set('#0a0706');
  world.globeMaterial().specular.set('#000000');  // matte, like chart paper: no glossy highlight
  world.globeMaterial().shininess = 0;
  // start facing the visitor's own side of the world, then turn slowly until they take hold of it
  world.pointOfView({ lat: 18, lng: -now.getTimezoneOffset() / 4, altitude: phone.matches ? 3.4 : 2.3 });
  const controls = world.controls();
  controls.autoRotate = !reduced;
  controls.autoRotateSpeed = 0.3;  // a slow drift until someone takes hold of it
  let idle;
  controls.addEventListener('start', () => { controls.autoRotate = false; clearTimeout(idle); });
  controls.addEventListener('end', () => { idle = setTimeout(() => { controls.autoRotate = !reduced && !diving; }, 9000); });
  const fit = () => world.width($('globe').clientWidth).height($('globe').clientHeight);
  fit();
  addEventListener('resize', fit);
} catch (err) {
  world = null;
  $('globe').replaceChildren(el('p', { className: 'no-globe', textContent: 'This browser cannot draw the 3D globe (WebGL is off). Search or pick from the list to open a country.' }));
}
const repaint = () => world && world.polygonCapColor(world.polygonCapColor()).polygonStrokeColor(world.polygonStrokeColor())
                                   .polygonSideColor(world.polygonSideColor()).polygonAltitude(world.polygonAltitude());

// ---- opening a country: the globe turns to face it (0.7 s), the page fades (0.3 s), and its report opens
function dive(f) {
  if (diving || !f) return;
  diving = true;
  const { iso, name } = f.properties;
  $('announce').textContent = `Opening the report for ${name}`;
  if (!world || reduced) return Places.go(iso);
  const { lat, lng } = centre(f);
  hover = shape(f); repaint();
  world.controls().autoRotate = false;
  world.controls().enabled = false;
  world.pointOfView({ lat, lng, altitude: Math.min(world.pointOfView().altitude, 1.8) }, 700);
  setTimeout(() => document.body.classList.add('leaving'), 550);
  setTimeout(() => Places.go(iso), 850);
}
addEventListener('pageshow', e => {  // back from the report: the page comes from the cache faded out, so bring it back
  if (!e.persisted) return;
  diving = false;
  document.body.classList.remove('leaving');
  if (world) { world.controls().enabled = true; world.pointOfView({ altitude: 2.3 }, 800); }
});

// turn the globe to a country without diving (pointing at a row in the list)
let aimTimer;
function aim(f) {
  if (!world || diving) return;
  clearTimeout(aimTimer);
  aimTimer = setTimeout(() => {
    const { lat, lng } = centre(f);
    world.controls().autoRotate = false;
    hover = shape(f); repaint();
    world.pointOfView({ lat, lng, altitude: Math.min(world.pointOfView().altitude, 2.3) }, 900);
  }, 180);
}

// ---- data: heat cells at a fine grid, counted into the country each falls in; topic totals from meta
document.querySelector('.hud-left').classList.add('loading');
Promise.all([Places.load(), getJSON(`/api/meta?${new URLSearchParams(range)}`)]).then(async ([features, m]) => {
  const cats = m.categories.filter(c => c.id !== 'disaster.fire_hotspot');
  const cells = await getJSON(`/api/heatmap?${new URLSearchParams({ ...range, categories: cats.map(c => c.id).join(','), bbox: '-180,-90,180,90', zoom: '7' })}`);
  counts = await Places.countBy(cells);
  peak = Math.max(1, ...counts.values());
  const total = [...counts.values()].reduce((s, n) => s + n, 0);
  $('status').textContent = `${counts.size} countries reporting · fire hotspots left out`;
  $('total').textContent = total.toLocaleString();

  // topic rows: a dot in the topic's colour, its share as a bar
  const byTopic = m.topics.map(t => ({ ...t, n: cats.filter(c => c.topic === t.id).reduce((s, c) => s + c.count, 0) }));
  const most = Math.max(1, ...byTopic.map(t => t.n));
  $('topics').replaceChildren(...byTopic.map(t => {
    const led = el('span', { className: t.n ? 'led' : 'led off' });
    led.style.setProperty('--c', token(`--t-${t.id}`));
    const bar = el('i');
    bar.style.width = `${(100 * t.n / most).toFixed(1)}%`;
    bar.style.setProperty('--c', token(`--t-${t.id}`));
    return el('li', {}, led, el('span', { className: 'topic', textContent: t.label }), el('b', { className: 'num', textContent: t.n.toLocaleString() }),
              el('span', { className: 'bar' }, bar));
  }));

  if (world) {
    const drawn = features.map(lite);
    onGlobe = new Map(drawn.map(f => [f.properties.iso, f]));
    world.hexPolygonsData(drawn).polygonsData(drawn);
    const top = [...cells].sort((a, b) => b[2] - a[2]).slice(0, 900), hi = Math.log1p(top[0] ? top[0][2] : 1);
    world.pointsData(top.map(([lat, lng, n]) => {
      const k = Math.log1p(n) / hi;
      return { lat, lng, h: 0.01 + 0.16 * k * k, c: BANDS[Math.min(5, 2 + Math.floor(4 * k))] };
    }));
  }

  const top = features.filter(f => counts.get(f.properties.iso))
    .sort((a, b) => counts.get(b.properties.iso) - counts.get(a.properties.iso)).slice(0, 15);
  $('busiest').replaceChildren(...top.map((f, i) => {
    const n = counts.get(f.properties.iso);
    const led = el('span', { className: 'led' });
    led.style.setProperty('--c', band(n));
    const b = el('button', { type: 'button', className: 'country' }, el('span', { className: 'rank num', textContent: String(i + 1).padStart(2, '0') }), led,
                 el('span', { className: 'name', textContent: f.properties.name }), el('span', { className: 'n num', textContent: `≈${n.toLocaleString()}` }));
    b.addEventListener('click', () => dive(f));
    b.addEventListener('mouseenter', () => aim(f));
    b.addEventListener('focus', () => aim(f));
    return el('li', {}, b);
  }));
  const focus = features.find(f => f.properties.iso === (new URLSearchParams(location.search).get('focus') || '').toUpperCase());
  if (focus) setTimeout(() => dive(focus), reduced ? 0 : 900);  // let the globe settle, then turn to it
}).catch(err => {
  $('status').textContent = `Could not load the counts: ${err.message}. Is server.py running?`;
  $('status').classList.add('error');
}).finally(() => document.querySelector('.hud-left').classList.remove('loading'));

// ---- search: Enter or Go dives to the highlighted or best-matching country
const pick = Places.attachSearch($('q'), $('q-list'), f => dive(f));
$('find').addEventListener('submit', async e => {
  e.preventDefault();
  if (!$('q').value.trim()) return;
  if (!await pick()) $('find-msg').textContent = `No country called "${$('q').value.trim()}". Try its English name.`;
});
$('q').addEventListener('input', () => { $('find-msg').textContent = ''; });

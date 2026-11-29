'use strict';
// The globe: every country's land lit in dots, brighter where there were more reports in the last 7 days, with the
// busiest places rising as light spikes and pulsing rings. Selecting a country (on the globe, in the list or by search)
// swings the globe round to face it, dives in, and opens /map.html?country=<ISO>, its report.
const $ = id => document.getElementById(id);
const css = getComputedStyle(document.documentElement);
const token = name => css.getPropertyValue(name).trim();
const BANDS = [1, 2, 3, 4, 5, 6].map(i => token(`--b${i}`));
const CYAN = token('--cyan');
const reduced = matchMedia('(prefers-reduced-motion: reduce)').matches;
const phone = matchMedia('(max-width: 640px)');
const day = d => new Date(d - d.getTimezoneOffset() * 6e4).toISOString().slice(0, 10);
const now = new Date();
const range = { start: day(new Date(now - 6 * 864e5)), end: day(now), tz: String(now.getTimezoneOffset()) };
const getJSON = url => fetch(url).then(r => r.ok ? r.json() : Promise.reject(new Error(r.statusText)));
const el = (tag, props = {}, ...kids) => { const e = Object.assign(document.createElement(tag), props); e.append(...kids); return e; };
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

// ---- arriving: the page fades in out of deep space, the stars first, then the globe, then the instruments
if (window.gsap && !reduced) {
  gsap.timeline({ defaults: { ease: 'expo.out' } })
    .from('.stage', { opacity: 0, duration: 1.4, ease: 'power2.out' })
    .from('.globe', { scale: .7, opacity: 0, duration: 2.2, clearProps: 'transform,opacity' }, .2)
    .from('.masthead', { y: -20, opacity: 0, duration: 1, clearProps: 'all' }, .5)
    .from('.hud-left', { x: -50, opacity: 0, duration: 1.1, clearProps: 'all' }, .8)
    .from('.hud-right', { x: 50, opacity: 0, duration: 1.1, clearProps: 'all' }, .9)
    .from('.hint', { y: 12, opacity: 0, duration: .8, clearProps: 'all' }, 1.4);
}

// ---- the globe. Without WebGL the list and search still open reports; the stage says why it is empty.
let world = null;
try {
  world = Globe({ animateIn: !reduced })($('globe'))
    .backgroundColor('rgba(0,0,0,0)')
    .showAtmosphere(true).atmosphereColor(CYAN).atmosphereAltitude(0.16)
    // land as LED dots, lit in the country's band
    .hexPolygonResolution(3).hexPolygonMargin(0.42).hexPolygonUseDots(true).hexPolygonAltitude(0.004)
    .hexPolygonColor(f => band(counts.get(f.properties.iso) || 0) || '#1e2b4d')
    // borders and the hit area: clear caps, a faint line, lit and raised under the pointer
    .polygonCapColor(f => f === hover ? 'rgba(56,232,255,.16)' : 'rgba(0,0,0,0)')
    .polygonSideColor(f => f === hover ? 'rgba(56,232,255,.25)' : 'rgba(0,0,0,0)')
    .polygonStrokeColor(f => f === hover ? CYAN : 'rgba(130,170,255,.28)')
    .polygonAltitude(f => f === hover ? 0.025 : 0.006)
    .polygonsTransitionDuration(220)
    .polygonLabel(f => {
      const n = counts.get(f.properties.iso) || 0;
      return `<div class="globe-tip"><b>${esc(f.properties.name)}</b><span>${n ? `≈${n.toLocaleString()} reports · 7 days` : 'No reports in 7 days'}</span><em>Select to open its report</em></div>`;
    })
    .onPolygonHover(f => { hover = f || null; $('globe').style.cursor = f ? 'pointer' : ''; repaint(); })
    .onPolygonClick(f => dive(f))
    // the busiest cells rise as light spikes; the busiest countries pulse
    .pointColor(p => p.c).pointAltitude(p => p.h).pointRadius(0.16).pointsMerge(true)
    .ringColor(() => t => `rgba(56,232,255,${1 - t})`).ringMaxRadius(4).ringPropagationSpeed(2.2).ringRepeatPeriod(1600);
  world.globeMaterial().color.set('#050b18');
  world.globeMaterial().emissive.set('#030714');
  // start facing the visitor's own side of the world, then turn slowly until they take hold of it
  world.pointOfView({ lat: 18, lng: -now.getTimezoneOffset() / 4, altitude: phone.matches ? 3.4 : 2.3 });
  const controls = world.controls();
  controls.autoRotate = !reduced;
  controls.autoRotateSpeed = 0.45;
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

// ---- the dive (a GSAP timeline): the panels fly off, the globe swings round to face the country while pulling back,
// then plunges in; a shock ring bursts from the centre, light rays streak past, the country's name locks on, and a
// flash of light hands over to its report, which surfaces out of the glare on the next page.
let diveTl = null;
function dive(f) {
  if (diving || !f) return;
  diving = true;
  const { iso, name } = f.properties;
  $('announce').textContent = `Opening the report for ${name}`;
  if (!world || reduced || !window.gsap) return Places.go(iso);
  const { lat, lng, span } = centre(f);
  hover = shape(f); repaint();
  world.controls().autoRotate = false;
  world.controls().enabled = false;
  $('warp-name').textContent = name;
  diveTl = gsap.timeline({ defaults: { ease: 'power2.in' }, onComplete: () => Places.go(iso) })
    .addLabel('swing', 0)
    .call(() => world.pointOfView({ lat, lng, altitude: 2.6 }, 750), null, 'swing')
    .to('.hud-left', { x: -80, opacity: 0, duration: .5 }, 'swing')
    .to('.hud-right', { x: 80, opacity: 0, duration: .5 }, 'swing')
    .to('.hint, .masthead', { opacity: 0, y: -10, duration: .4 }, 'swing')
    .addLabel('plunge', .75)
    .call(() => world.pointOfView({ lat, lng, altitude: Math.max(0.08, Math.min(0.9, span / 80)) }, 1150), null, 'plunge')
    .set('.warp', { autoAlpha: 1 }, 'plunge')
    .fromTo('.shock', { scale: 0, opacity: 1 }, { scale: 9, opacity: 0, duration: 1, ease: 'expo.out' }, 'plunge')
    .to('.globe', { scale: 1.45, filter: 'brightness(1.9) saturate(1.4)', duration: 1.1, ease: 'power3.in' }, 'plunge+=0.25')
    .fromTo('.rays', { opacity: 0, scale: .25, rotate: -6 }, { opacity: 1, scale: 1.3, rotate: 10, duration: 1.05, ease: 'power3.in' }, 'plunge+=0.35')
    .fromTo('.vignette', { opacity: 0 }, { opacity: 1, duration: .8 }, 'plunge+=0.55')
    .fromTo('.warp-name', { opacity: 0, letterSpacing: '1em', filter: 'blur(10px)' },
                          { opacity: 1, letterSpacing: '.3em', filter: 'blur(0px)', duration: .7, ease: 'expo.out' }, 'plunge+=0.6')
    .fromTo('.warp-sub', { opacity: 0, y: 8 }, { opacity: 1, y: 0, duration: .4, ease: 'power2.out' }, '<0.25')
    .to('.flash', { opacity: 1, duration: .28 }, '+=0.12');
}
addEventListener('pageshow', e => {  // back from the report: the page comes from the cache mid-dive, so reset it
  if (!e.persisted) return;
  diving = false;
  if (diveTl) { diveTl.kill(); diveTl = null; }
  if (window.gsap) gsap.set('.hud-left, .hud-right, .hint, .masthead, .globe, .warp, .shock, .rays, .vignette, .warp-name, .warp-sub, .flash', { clearProps: 'all' });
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
  if (window.gsap && !reduced) {  // the total rolls up like an LED counter
    const o = { n: 0 };
    gsap.to(o, { n: total, duration: 1.6, ease: 'power3.out', onUpdate: () => { $('total').textContent = Math.round(o.n).toLocaleString(); } });
  } else $('total').textContent = total.toLocaleString();

  // topic rows: an LED in the topic's colour, its share as a lit bar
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
    const busiest = features.filter(f => counts.get(f.properties.iso)).sort((a, b) => counts.get(b.properties.iso) - counts.get(a.properties.iso));
    world.ringsData(busiest.slice(0, 6).map(f => { const { lat, lng } = centre(f); return { lat, lng }; }));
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
  if (focus) setTimeout(() => dive(focus), reduced ? 0 : 1600);  // let the globe arrive, then dive
  if (window.gsap && !reduced) gsap.from('#busiest li, #topics li', { opacity: 0, x: 14, duration: .5, ease: 'power2.out', stagger: .035, clearProps: 'all' });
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

'use strict';
// Countries for the landing search, the country picker and the map's ?country= view.
// Borders: Natural Earth 1:110m admin-0 countries (public domain), trimmed to iso, name and 2-decimal coordinates.
// shortcut: 1:110m leaves out the smallest countries (Singapore, Malta, Bahrain...); switch to the 1:50m file if they matter.
const Places = (() => {
  let features = null;
  const load = () => features || (features = fetch('/countries.geojson').then(r => r.json()).then(fc => {
    for (const f of fc.features) f.box = box(polys(f).flatMap(p => p[0]));
    return fc.features;
  }));
  const polys = f => f.geometry.type === 'Polygon' ? [f.geometry.coordinates] : f.geometry.coordinates;
  function box(points) {
    let w = 180, s = 90, e = -180, n = -90;
    for (const [x, y] of points) { w = Math.min(w, x); e = Math.max(e, x); s = Math.min(s, y); n = Math.max(n, y); }
    return { w, s, e, n, area: (e - w) * (n - s) };
  }

  // Where to point the map: the country's main parts only, so France is not stretched to French Guiana,
  // nor Russia across the antimeridian. Parts at least a quarter the size of the biggest count.
  function bounds(f) {
    const parts = polys(f).map(p => box(p[0]));
    const big = Math.max(...parts.map(b => b.area));
    const keep = parts.filter(b => b.area >= big / 4);
    return [[Math.min(...keep.map(b => b.s)), Math.min(...keep.map(b => b.w))],
            [Math.max(...keep.map(b => b.n)), Math.max(...keep.map(b => b.e))]];
  }

  function inRing(x, y, ring) {
    let inside = false;
    for (let i = 0, j = ring.length - 1; i < ring.length; j = i++) {
      const [xi, yi] = ring[i], [xj, yj] = ring[j];
      if ((yi > y) !== (yj > y) && x < (xj - xi) * (y - yi) / (yj - yi) + xi) inside = !inside;
    }
    return inside;
  }
  const inBox = (b, x, y) => x >= b.w && x <= b.e && y >= b.s && y <= b.n;
  const contains = (f, x, y) => inBox(f.box, x, y) && polys(f).some(p => inRing(x, y, p[0]) && !p.slice(1).some(h => inRing(x, y, h)));

  // Heat cells [lat, lng, n] -> Map(iso -> n). The 1:110m coasts are coarse, so a coastal city can fall just outside
  // its border: a point inside no border goes to the smallest country whose box holds it.
  async function countBy(cells) {
    const fs = await load(), out = new Map();
    for (const [lat, lng, n] of cells) {
      let f = fs.find(c => contains(c, lng, lat));
      if (!f) f = fs.filter(c => inBox(c.box, lng, lat)).sort((a, b) => a.box.area - b.box.area)[0];
      if (f) out.set(f.properties.iso, (out.get(f.properties.iso) || 0) + n);
    }
    return out;
  }

  const go = iso => { location.href = `/map.html?country=${encodeURIComponent(iso)}`; };
  const fold = s => s.normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase();

  // A combobox (ARIA 1.2 pattern): type to filter, arrows to move, Enter to choose, Escape to close.
  // Names that start with the typed text come first. onPick gets the chosen feature.
  function attachSearch(input, list, onPick = f => go(f.properties.iso)) {
    let items = [], active = -1;
    const render = () => {
      list.replaceChildren(...items.map((f, i) => {
        const li = document.createElement('li');
        li.id = `${list.id}-${i}`;
        li.setAttribute('role', 'option');
        li.setAttribute('aria-selected', String(i === active));
        li.textContent = f.properties.name;
        li.addEventListener('mousedown', e => { e.preventDefault(); onPick(f); });  // before the input's blur closes the list
        return li;
      }));
      list.hidden = !items.length;
      input.setAttribute('aria-expanded', String(items.length > 0));
      if (active >= 0) input.setAttribute('aria-activedescendant', `${list.id}-${active}`);
      else input.removeAttribute('aria-activedescendant');
    };
    const match = async q => {
      q = fold(q.trim());
      if (!q) return [];
      const fs = await load();
      return fs.filter(f => fold(f.properties.name).includes(q))
        .sort((a, b) => fold(b.properties.name).startsWith(q) - fold(a.properties.name).startsWith(q)).slice(0, 8);
    };
    input.addEventListener('input', async () => { items = await match(input.value); active = items.length ? 0 : -1; render(); });
    input.addEventListener('keydown', e => {
      if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
        if (!items.length) return;
        e.preventDefault();
        active = (active + (e.key === 'ArrowDown' ? 1 : items.length - 1)) % items.length;
        render();
      } else if (e.key === 'Escape') { items = []; active = -1; render(); }
    });
    input.addEventListener('blur', () => { items = []; active = -1; render(); });
    // Enter or the button: the highlighted name, else the best match for what was typed. null: nothing matched.
    return async () => {
      const f = active >= 0 ? items[active] : (await match(input.value))[0];
      if (f) onPick(f);
      return f || null;
    };
  }

  return { load, bounds, countBy, attachSearch, go };
})();

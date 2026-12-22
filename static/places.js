'use strict';
// The Philippines' border, for the map's frame and status and the landing chart. Natural Earth 1:50m admin-0
// (public domain); countries.geojson also holds the neighbours region.py needs to tell land from sea.
const Places = (() => {
  let ph = null;
  const polys = f => f.geometry.type === 'Polygon' ? [f.geometry.coordinates] : f.geometry.coordinates;
  function box(points) {
    let w = 180, s = 90, e = -180, n = -90;
    for (const [x, y] of points) { w = Math.min(w, x); e = Math.max(e, x); s = Math.min(s, y); n = Math.max(n, y); }
    return { w, s, e, n };
  }
  const load = () => ph || (ph = fetch('/countries.geojson').then(r => r.json()).then(fc => {
    const f = fc.features.find(c => c.properties.iso === 'PH');
    f.box = box(polys(f).flatMap(p => p[0]));
    return f;
  }).catch(err => { ph = null; throw err; }));  // a failed load is not kept: the next call asks again
  const bounds = f => [[f.box.s, f.box.w], [f.box.n, f.box.e]];

  function inRing(x, y, ring) {
    let inside = false;
    for (let i = 0, j = ring.length - 1; i < ring.length; j = i++) {
      const [xi, yi] = ring[i], [xj, yj] = ring[j];
      if ((yi > y) !== (yj > y) && x < (xj - xi) * (y - yi) / (yj - yi) + xi) inside = !inside;
    }
    return inside;
  }
  const contains = (f, x, y) => x >= f.box.w && x <= f.box.e && y >= f.box.s && y <= f.box.n
    && polys(f).some(p => inRing(x, y, p[0]) && !p.slice(1).some(h => inRing(x, y, h)));

  return { load, bounds, contains, polys };
})();

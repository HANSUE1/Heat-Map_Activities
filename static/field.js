'use strict';
// The landing's chart beside the log: the Philippines in dots from its real border, a 5-degree graticule, the last
// 24 hours' heat in the six bands, and the log's numbered places. Pointing at a log entry puts the lamp on its number
// and dims the rest. Once the chart is in view the day is plotted on it, oldest report first; after that only a report
// that just arrived is, and the lamp. landing.js feeds it: Field.hot(cells), Field.marks(list), Field.lamp(n).
const Field = (() => {
  const canvas = $('chart'), ctx = canvas.getContext('2d');
  const STEP = 6;  // px between land dots: a data grid, finer than the 8 px layout cell so small islands survive
  const WEST = 116.4, EAST = 127, SOUTH = 4.4, NORTH = 21.2;  // Philippine land, with a little sea around it
  const INK = token('--ink'), INK2 = token('--ink-2'), INK3 = token('--ink-3'), LAMP = token('--lamp'), GROUND = token('--chart');
  const MONO = `600 11px ${token('--mono')}`;
  let W = 0, H = 0, s = 1, ox = 0, oy = 0, border = null, cells = [], marks = [], lit = null;
  let seen = false, litAt = 0, frame = 0;
  const PLOT = 420, APART = 35, LIGHT = 220;  // ms: one mark settling, the gap between two, the lamp coming up
  const ease = t => calm.matches ? 1 : 1 - (1 - Math.max(0, Math.min(1, t))) ** 3;
  // a mark's .at is when its ring starts to close on its place; Infinity until the chart is first in view
  const plot = () => { const fresh = marks.filter(m => m.at === Infinity).sort((a, b) => b.n - a.n), t = performance.now();
                       fresh.forEach((m, i) => { m.at = t + i * APART; }); };
  const base = document.createElement('canvas'), bx = base.getContext('2d');
  const project = (lng, lat) => [(lng - WEST) * s + ox, (NORTH - lat) * s + oy];  // equirectangular

  // one soft glow per band, drawn once and stamped for every hot cell
  const sprites = BANDS.map(c => {
    const g = document.createElement('canvas'); g.width = g.height = 64;
    const x = g.getContext('2d'), r = x.createRadialGradient(32, 32, 0, 32, 32, 32);
    r.addColorStop(0, c); r.addColorStop(.35, c); r.addColorStop(1, 'rgba(0,0,0,0)');
    x.fillStyle = r; x.fillRect(0, 0, 64, 64);
    return g;
  });

  function layout() {
    const dpr = Math.min(2, devicePixelRatio || 1);
    W = canvas.clientWidth; H = canvas.clientHeight;
    if (!W || !H) return;
    for (const c of [canvas, base]) { c.width = Math.round(W * dpr); c.height = Math.round(H * dpr); }
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0); bx.setTransform(dpr, 0, 0, dpr, 0, 0);
    const pad = 16;
    s = Math.min((W - 2 * pad) / (EAST - WEST), (H - 2 * pad) / (NORTH - SOUTH));
    ox = (W - (EAST - WEST) * s) / 2; oy = (H - (NORTH - SOUTH) * s) / 2;
    paintBase();
  }

  // the still layer: graticule, land, heat. Repainted only when the size, the border or the heat changes.
  function paintBase() {
    if (!W) return;
    bx.globalCompositeOperation = 'source-over'; bx.globalAlpha = 1;
    bx.fillStyle = GROUND; bx.fillRect(0, 0, W, H);
    bx.strokeStyle = INK3; bx.globalAlpha = .16; bx.lineWidth = 1; bx.beginPath();
    for (let lng = 120; lng <= 125; lng += 5) { const x = Math.round(project(lng, 0)[0]) + .5; bx.moveTo(x, 0); bx.lineTo(x, H); }
    for (let lat = 5; lat <= 20; lat += 5) { const y = Math.round(project(0, lat)[1]) + .5; bx.moveTo(0, y); bx.lineTo(W, y); }
    bx.stroke();
    if (border) {
      // the land mask: the border drawn small, one pixel per dot, then every covered pixel becomes a dot
      const cols = Math.ceil(W / STEP), rows = Math.ceil(H / STEP);
      const m = document.createElement('canvas'); m.width = cols; m.height = rows;
      const mx = m.getContext('2d', { willReadFrequently: true });
      mx.scale(1 / STEP, 1 / STEP); mx.beginPath();
      for (const p of Places.polys(border)) for (const ring of p) ring.forEach(([lng, lat], i) => mx[i ? 'lineTo' : 'moveTo'](...project(lng, lat)));
      mx.fill('evenodd');
      const a = mx.getImageData(0, 0, cols, rows).data;
      bx.globalAlpha = .3; bx.fillStyle = INK;
      for (let j = 0; j < rows; j++) for (let i = 0; i < cols; i++)
        if (a[(j * cols + i) * 4 + 3] >= 60) bx.fillRect(i * STEP + STEP / 2 - 1, j * STEP + STEP / 2 - 1, 2, 2);
    }
    // the day's heat binned to the dot grid; brighter is more
    const bins = new Map();
    for (const [lat, lng, n] of cells) {
      const [x, y] = project(lng, lat);
      if (x < 0 || y < 0 || x > W || y > H) continue;
      const k = `${Math.floor(x / STEP)},${Math.floor(y / STEP)}`;
      bins.set(k, (bins.get(k) || 0) + n);
    }
    const top = [...bins].sort((a, b) => b[1] - a[1]).slice(0, 220);
    if (top.length) {
      const hi = Math.log1p(top[0][1]);
      bx.globalCompositeOperation = 'lighter';
      for (const [k, n] of top.reverse()) {  // the brightest last, on top
        const [i, j] = k.split(',').map(Number), q = Math.log1p(n) / hi, size = 6 + 18 * q;
        bx.globalAlpha = .3 + .45 * q;
        bx.drawImage(sprites[Math.min(5, Math.floor(q * 5))], i * STEP + STEP / 2 - size / 2, j * STEP + STEP / 2 - size / 2, size, size);
      }
    }
    draw();
  }

  // the numbered places: entries that share a spot share one ring, their numbers listed beside it
  function groups() {
    const out = [];
    for (const m of marks) {
      const [x, y] = project(m.lng, m.lat);
      const g = out.find(g => Math.hypot(g.x - x, g.y - y) < 10);
      if (g) { g.ns.push(m.n); g.at = Math.min(g.at, m.at); } else out.push({ x, y, ns: [m.n], at: m.at });
    }
    return out;
  }
  const label = ns => ns.length > 3 ? `${ns.slice(0, 3).join(',')}+${ns.length - 3}` : ns.join(',');

  function draw(now = performance.now()) {
    cancelAnimationFrame(frame); frame = 0;
    if (!W) return;
    ctx.globalCompositeOperation = 'source-over'; ctx.globalAlpha = 1;
    ctx.drawImage(base, 0, 0, W, H);
    const gs = groups(), on = gs.find(g => g.ns.includes(lit)), up = ease((now - litAt) / LIGHT), dim = 1 - .65 * up;
    for (const g of gs) g.k = g === on || calm.matches ? 1 : ease((now - g.at) / PLOT);
    if (on) {  // the lamp: a magenta wash under the lit place, as on the map (app.css .lamp)
      ctx.globalAlpha = up;
      const pool = ctx.createRadialGradient(on.x, on.y, 0, on.x, on.y, 90);
      pool.addColorStop(0, 'rgba(233,85,159,.32)'); pool.addColorStop(.4, 'rgba(233,85,159,.12)'); pool.addColorStop(1, 'rgba(233,85,159,0)');
      ctx.fillStyle = pool; ctx.fillRect(on.x - 90, on.y - 90, 180, 180);
    }
    ctx.font = MONO; ctx.textBaseline = 'middle';
    const taken = [], clear = (x, y, w) => !taken.some(r => x < r.x + r.w + 4 && r.x < x + w + 4 && Math.abs(r.y - y) < 16);
    for (const g of [...gs.filter(g => g !== on && g.k > 0), ...(on ? [on] : [])]) {  // the lit one last, on top
      const hot = g === on, text = hot ? `${lit}${g.ns.length > 1 ? ` +${g.ns.length - 1}` : ''}` : label(g.ns);
      const ink = g.k * (on && !hot ? dim : 1);
      ctx.globalAlpha = ink;
      ctx.strokeStyle = hot ? LAMP : INK2; ctx.lineWidth = hot ? 2 : 1.5;
      ctx.beginPath(); ctx.arc(g.x, g.y, hot ? 20 - 12 * up : 18 - 14 * g.k, 0, 2 * Math.PI); ctx.stroke();  // the ring closes on its place
      // a label goes right of its ring, else left; an unlit one with no room on either side keeps only its ring
      const w = ctx.measureText(text).width;
      const sides = [g.x + 12, g.x - 12 - w].filter(x => x > 2 && x + w < W - 2);
      const tx = sides.find(x => clear(x, g.y, w)) ?? (hot ? sides[0] ?? g.x + 12 : null);
      if (tx === null) continue;
      taken.push({ x: tx, y: g.y, w });
      ctx.fillStyle = GROUND; ctx.globalAlpha = Math.min(.85, ink);
      ctx.fillRect(tx - 3, g.y - 8, w + 6, 16);
      ctx.globalAlpha = ink;
      ctx.fillStyle = hot ? LAMP : INK2; ctx.fillText(text, tx, g.y + .5);
    }
    ctx.globalAlpha = 1;
    if ((on && up < 1) || gs.some(g => g.k < 1 && g.at < Infinity)) frame = requestAnimationFrame(draw);
  }

  new IntersectionObserver(([e], io) => { if (e.isIntersecting) { io.disconnect(); seen = true; plot(); draw(); } }, { threshold: .35 }).observe(canvas);
  new ResizeObserver(() => { clearTimeout(layout.t); layout.t = setTimeout(layout, 60); }).observe(canvas);
  untilDone(Places.load).then(f => { border = f; paintBase(); });
  return {
    hot(c) { cells = c; paintBase(); },
    marks(list) { marks = list.map(m => ({ ...m, at: (m.fresh || !seen) && !calm.matches ? Infinity : 0 })); if (seen) plot(); draw(); },
    lamp(n) { if (n !== lit) litAt = performance.now(); lit = n; draw(); },
  };
})();

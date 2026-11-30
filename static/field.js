'use strict';
// The landing's chart: the Philippines in dots from its real border, a 5-degree graticule, the week's busiest places
// glowing in the heat bands, and the lamp on the busiest of all. Drawn once, and again on resize: nothing moves,
// so there is nothing to skip and nothing to reduce. landing.js hands it the week's heat cells through Field.hot(cells).
const Field = (() => {
  const canvas = $('field'), ctx = canvas.getContext('2d');
  const STEP = 8;  // px between land dots
  const WEST = 114, NORTH = 21.5, SPAN_X = 16, SPAN_Y = 17;  // the Philippines and its waters, 114-130E, 4.5-21.5N
  const INK = token('--ink'), INK3 = token('--ink-3'), LAMP = token('--lamp');
  let W = 0, H = 0, s = 1, ox = 0, oy = 0, border = null, cells = [], dots = null;
  const project = (lng, lat) => [(lng - WEST) * s + ox, (NORTH - lat) * s + oy];  // equirectangular

  // one soft glow per band, drawn once and stamped for every hotspot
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
    canvas.width = Math.round(W * dpr); canvas.height = Math.round(H * dpr);
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    const wide = W > 900;  // on wide screens the islands sit right of the headline; on phones, centred behind it
    s = Math.min(W * (wide ? .52 : 1) / SPAN_X, H * .86 / SPAN_Y);
    ox = wide ? W * .95 - SPAN_X * s : (W - SPAN_X * s) / 2;
    oy = (H - SPAN_Y * s) / 2;
    dots = null;
    draw();
  }

  // the land mask: the border drawn small, one pixel per dot, then every covered pixel becomes a dot
  function buildDots() {
    const cols = Math.ceil(W / STEP), rows = Math.ceil(H / STEP);
    const m = document.createElement('canvas'); m.width = cols; m.height = rows;
    const mx = m.getContext('2d', { willReadFrequently: true });
    mx.scale(1 / STEP, 1 / STEP);
    mx.beginPath();
    for (const p of Places.polys(border)) for (const ring of p) ring.forEach(([lng, lat], i) => mx[i ? 'lineTo' : 'moveTo'](...project(lng, lat)));
    mx.fill('evenodd');
    const a = mx.getImageData(0, 0, cols, rows).data;
    dots = [];
    for (let j = 0; j < rows; j++) for (let i = 0; i < cols; i++) if (a[(j * cols + i) * 4 + 3] >= 60) dots.push([i * STEP + STEP / 2, j * STEP + STEP / 2]);
  }

  function draw() {
    ctx.globalCompositeOperation = 'source-over';
    ctx.globalAlpha = 1;
    ctx.clearRect(0, 0, W, H);
    // the graticule, every 5 degrees
    ctx.strokeStyle = INK3; ctx.globalAlpha = .14; ctx.lineWidth = 1; ctx.beginPath();
    for (let lng = 110; lng <= 135; lng += 5) { const x = Math.round(project(lng, 0)[0]) + .5; ctx.moveTo(x, 0); ctx.lineTo(x, H); }
    for (let lat = 0; lat <= 25; lat += 5) { const y = Math.round(project(0, lat)[1]) + .5; ctx.moveTo(0, y); ctx.lineTo(W, y); }
    ctx.stroke();
    // the land
    if (border && !dots) buildDots();
    ctx.globalAlpha = .32; ctx.fillStyle = INK;
    for (const [x, y] of dots || []) ctx.fillRect(x - 1, y - 1, 2, 2);
    if (!cells.length) return;
    // the week's heat cells binned to the dot grid; the busiest few hundred glow, brighter is more
    const bins = new Map();
    for (const [lat, lng, n] of cells) {
      const [x, y] = project(lng, lat);
      if (x < 0 || y < 0 || x > W || y > H) continue;
      const k = `${Math.floor(x / STEP)},${Math.floor(y / STEP)}`;
      bins.set(k, (bins.get(k) || 0) + n);
    }
    const top = [...bins].sort((a, b) => b[1] - a[1]).slice(0, 260);
    if (!top.length) return;
    const hi = Math.log1p(top[0][1]);
    ctx.globalCompositeOperation = 'lighter';
    for (const [k, n] of top.slice().reverse()) {  // the brightest last, on top
      const [i, j] = k.split(',').map(Number), q = Math.log1p(n) / hi, size = 8 + 24 * q;
      ctx.globalAlpha = .35 + .5 * q;
      ctx.drawImage(sprites[Math.min(5, 1 + Math.floor(q * 5))], i * STEP + STEP / 2 - size / 2, j * STEP + STEP / 2 - size / 2, size, size);
    }
    // the lamp on the busiest place of the week: a warm pool, its centre ringed in lamp red
    const [i, j] = top[0][0].split(',').map(Number), x = i * STEP + STEP / 2, y = j * STEP + STEP / 2;
    const pool = ctx.createRadialGradient(x, y, 0, x, y, 140);
    pool.addColorStop(0, 'rgba(255,222,186,.22)'); pool.addColorStop(.35, 'rgba(255,150,100,.08)'); pool.addColorStop(1, 'rgba(255,110,70,0)');
    ctx.globalAlpha = 1; ctx.fillStyle = pool; ctx.fillRect(x - 140, y - 140, 280, 280);
    ctx.globalCompositeOperation = 'source-over';
    ctx.strokeStyle = LAMP; ctx.lineWidth = 2; ctx.beginPath(); ctx.arc(x, y, 11, 0, 2 * Math.PI); ctx.stroke();
  }

  layout();
  addEventListener('resize', () => { clearTimeout(layout.t); layout.t = setTimeout(layout, 150); });
  Places.load().then(f => { border = f; draw(); });
  return { hot(c) { cells = c; draw(); } };
})();

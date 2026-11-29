'use strict';
// The landing's opening. On black, a scan line opens like an old monitor; the world assembles in LEDs from the real
// country borders, row by row out from the middle; the week's busiest places flare in the heat colours; the name decodes;
// then the page fades up around it, and the LED world stays on behind the headline with its hotspots gently alive.
// A click, any key or Skip ends it at once. With reduced motion it draws only the settled frame.
// landing.js hands it the week's heat cells through Intro.hot(cells).
const Intro = (() => {
  const root = document.documentElement, canvas = document.getElementById('field'), ctx = canvas.getContext('2d');
  const playing = root.classList.contains('intro');
  const STEP = 10, NAME_AT = 1250, END = 2900;  // px between LEDs; when the name shows; when the page takes over (ms)
  const css = getComputedStyle(root), token = n => css.getPropertyValue(n).trim();
  const BANDS = [1, 2, 3, 4, 5, 6].map(i => token(`--b${i}`)), CYAN = token('--cyan');
  let W = 0, H = 0, s = 1, ox = 0, oy = 0, dots = [], cells = [], hot = [], features = null, base = null, lastDot = 0;
  let t0 = performance.now(), ended = !playing;
  const now = () => (playing ? performance.now() - t0 : 1e7);
  const project = (lng, lat) => [(lng + 180) * s + ox, (82 - lat) * s + oy];  // equirectangular, 82N to 58S

  // one soft glow per band, drawn once and stamped for every hotspot
  const sprites = BANDS.map(c => {
    const g = document.createElement('canvas'); g.width = g.height = 64;
    const x = g.getContext('2d'), r = x.createRadialGradient(32, 32, 0, 32, 32, 32);
    r.addColorStop(0, '#fff'); r.addColorStop(.18, c); r.addColorStop(1, 'rgba(0,0,0,0)');
    x.fillStyle = r; x.fillRect(0, 0, 64, 64);
    return g;
  });

  function layout() {
    const dpr = Math.min(2, devicePixelRatio || 1);
    W = canvas.clientWidth; H = canvas.clientHeight;
    canvas.width = Math.round(W * dpr); canvas.height = Math.round(H * dpr);
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    s = Math.max(W / 360, H * .5 / 140);  // fill the width; on tall phones fill half the height and crop the sides
    ox = (W - 360 * s) / 2 + (W > 900 ? W * .12 : 0);  // on wide screens the world sits right of the headline
    oy = (H - 140 * s) / 2;
    base = null;
    if (features) buildDots();
  }

  // the land mask: the borders drawn small, one pixel per LED, then every lit pixel becomes a dot
  function buildDots() {
    const cols = Math.ceil(W / STEP), rows = Math.ceil(H / STEP);
    const m = document.createElement('canvas'); m.width = cols; m.height = rows;
    const mx = m.getContext('2d', { willReadFrequently: true });
    mx.scale(1 / STEP, 1 / STEP);
    mx.beginPath();
    for (const f of features) {
      const polys = f.geometry.type === 'Polygon' ? [f.geometry.coordinates] : f.geometry.coordinates;
      for (const p of polys) for (const ring of p) ring.forEach(([lng, lat], i) => mx[i ? 'lineTo' : 'moveTo'](...project(lng, lat)));
    }
    mx.fill('evenodd');
    const a = mx.getImageData(0, 0, cols, rows).data;
    const fast = performance.now() - t0 > END;  // a resize after the intro shows the dots at once
    dots = [];
    for (let j = 0; j < rows; j++) for (let i = 0; i < cols; i++) {
      if (a[(j * cols + i) * 4 + 3] < 90) continue;
      const x = i * STEP + STEP / 2, y = j * STEP + STEP / 2;
      dots.push({ x, y, at: fast ? -1e6 : 380 + Math.abs(y - H / 2) / (H / 2) * 900 + Math.random() * 160 });
    }
    lastDot = dots.reduce((m, d) => Math.max(m, d.at), 0);
    placeHot();
    if (!playing) frame();
  }

  // the week's heat cells binned to LEDs; the busiest few hundred flare, brightest last
  function placeHot() {
    if (!cells.length || !dots.length) return;
    const bins = new Map();
    for (const [lat, lng, n] of cells) {
      const [x, y] = project(lng, lat);
      if (x < 0 || y < 0 || x > W || y > H) continue;
      const k = `${Math.floor(x / STEP)},${Math.floor(y / STEP)}`;
      bins.set(k, (bins.get(k) || 0) + n);
    }
    const top = [...bins].sort((a, b) => b[1] - a[1]).slice(0, 260), hi = Math.log1p(top.length ? top[0][1] : 1);
    const start = Math.max(now(), 1450);
    hot = top.map(([k, n]) => {
      const [i, j] = k.split(',').map(Number), q = Math.log1p(n) / hi;
      return { x: i * STEP + STEP / 2, y: j * STEP + STEP / 2, q, band: Math.min(5, 1 + Math.floor(q * 5)),
               at: start + (1 - q) * 650 + Math.random() * 220, phase: Math.random() * 6.3 };
    });
  }

  function frame() {
    const t = now();
    ctx.clearRect(0, 0, W, H);
    ctx.globalCompositeOperation = 'source-over';
    // the scan line that opens the screen
    if (t < 700) {
      const w = W * Math.min(1, t / 340), a = t < 420 ? 1 : 1 - (t - 420) / 280;
      ctx.globalAlpha = a; ctx.fillStyle = CYAN; ctx.shadowColor = CYAN; ctx.shadowBlur = 16;
      ctx.fillRect((W - w) / 2, H / 2 - 1, w, 2);
      ctx.shadowBlur = 0;
    }
    // the LEDs: each switches on bright, then settles to a dim glow. Once all have settled they are cached as one image.
    if (base) ctx.drawImage(base, 0, 0, W, H);
    else {
      ctx.fillStyle = '#8fb8ff';
      for (const d of dots) {
        const a = (t - d.at) / 200;
        if (a <= 0) continue;
        ctx.globalAlpha = a < 1 ? a : .3 + .7 * Math.max(0, 1 - (t - d.at - 200) / 500);
        ctx.fillRect(d.x - 1.2, d.y - 1.2, 2.4, 2.4);
      }
      if (dots.length && t > lastDot + 800) {
        base = document.createElement('canvas'); base.width = canvas.width; base.height = canvas.height;
        const b = base.getContext('2d'); b.scale(canvas.width / W, canvas.height / H);
        b.fillStyle = '#8fb8ff'; b.globalAlpha = .3;
        for (const d of dots) b.fillRect(d.x - 1.2, d.y - 1.2, 2.4, 2.4);
      }
    }
    // the hotspots: a flash as each arrives, then a slow breathing glow
    ctx.globalCompositeOperation = 'lighter';
    for (const h of hot) {
      const a = (t - h.at) / 320;
      if (a <= 0) continue;
      const live = a < 1 ? a * 1.4 : .78 + .22 * Math.sin(t / 650 + h.phase);
      const size = (8 + 26 * h.q) * (a < 1 ? 1 + (1 - a) * 1.4 : 1);
      ctx.globalAlpha = Math.min(1, live * (.4 + .6 * h.q));
      ctx.drawImage(sprites[h.band], h.x - size / 2, h.y - size / 2, size, size);
    }
    ctx.globalAlpha = 1;
    ctx.globalCompositeOperation = 'source-over';
  }

  // the name decodes from noise into letters while the hotspots flare
  function decode(el, ms) {
    const text = el.textContent, glyphs = 'ABCDEFGHJKLMNPQRSTUVWXYZ0123456789#%&*+=<>/';
    const from = performance.now();
    (function tick() {
      const k = Math.min(1, (performance.now() - from) / ms);
      el.textContent = [...text].map((c, i) => c === ' ' || i / text.length < k ? c : glyphs[Math.floor(Math.random() * glyphs.length)]).join('');
      if (k < 1) requestAnimationFrame(tick);
    })();
  }

  function finish() {
    if (ended) return;
    ended = true;
    t0 = Math.min(t0, performance.now() - END);
    root.classList.remove('intro', 'intro-named');
    root.classList.add('intro-done');
    for (const e of ['pointerdown', 'keydown']) removeEventListener(e, finish, true);
  }

  layout();
  addEventListener('resize', () => { clearTimeout(layout.t); layout.t = setTimeout(layout, 150); });
  Places.load().then(fs => { features = fs; buildDots(); });
  if (playing) {
    for (const e of ['pointerdown', 'keydown']) addEventListener(e, finish, true);
    document.getElementById('skip').addEventListener('click', finish);
    setTimeout(() => { if (!ended) { root.classList.add('intro-named'); decode(document.getElementById('intro-word'), 800); } }, NAME_AT);
    setTimeout(finish, END);
    // keep drawing for the breathing hotspots, but only while the hero is on screen
    (function loop() { if (scrollY < H) frame(); requestAnimationFrame(loop); })();
  }
  return { hot(c) { cells = c; placeHot(); if (!playing) frame(); } };
})();

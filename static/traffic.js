'use strict';
// Live road traffic over the chart: how fast each road moves now, whatever dates are chosen. server.py asks TomTom for
// the tiles (sources/traffic.py) and answers {level: [line, ...]}, each line [x0, y0, x1, y1, ...] in 0..4096.
const TRAFFIC_MS = 120e3;   // repaint the roads in view this often
const FIRST_ZOOM = 7;       // TomTom's tiles are empty for wider views, so those shrink this zoom's tiles
const TRAFFIC_TILE = 512;   // half the requests of 256 px tiles on each axis, so a tile is one zoom level above the map's
// drawn in this order, so the worst road lies on top. Width says it as well as colour; closed is the only dashed one.
// shortcut: both directions of a two-way road share one line and the slower one shows; offset them if that misleads
const ROADS = [['light', 1.5], ['moderate', 3], ['heavy', 5], ['closed', 3]];

map.createPane('traffic').style.zIndex = 420;  // over the heat (400), under the place names (450) and the reports' points (455)
const trafficNote = (text, error = false) => { $('traffic-note').textContent = text; $('traffic-note').classList.toggle('error', error); };
let trafficAt = 0;  // when the newest tile arrived

function drawRoads(canvas, roads) {
  const ctx = canvas.getContext('2d'), k = canvas.width / 4096, px = canvas.width / TRAFFIC_TILE;
  // the whole country's roads at full width would hide the heat; below FIRST_ZOOM tiles are shrunk, so draw wider to match
  const thin = (map.getZoom() < 9 ? .6 : 1) * 2 ** Math.max(0, FIRST_ZOOM - map.getZoom());
  ctx.clearRect(0, 0, canvas.width, canvas.height);
  ctx.lineJoin = 'round';
  for (const [name, width] of ROADS) {
    const path = new Path2D();
    for (const line of roads[name]) {
      path.moveTo(line[0] * k, line[1] * k);
      for (let i = 2; i < line.length; i += 2) path.lineTo(line[i] * k, line[i + 1] * k);
    }
    ctx.setLineDash([]);
    ctx.lineCap = map.getZoom() < 9 ? 'butt' : 'round';  // round ends on thousands of short pieces swell the heavy ones
    ctx.strokeStyle = token('--chart');  // a dark edge keeps each road readable over bright heat
    ctx.lineWidth = (width * thin + (map.getZoom() < 9 ? thin : 1.5)) * px;
    ctx.stroke(path);
    if (name === 'closed') { ctx.lineCap = 'butt'; ctx.setLineDash([5 * px, 4 * px]); }
    ctx.strokeStyle = token(`--road-${name}`);
    ctx.lineWidth = width * thin * px;
    ctx.stroke(path);
  }
}

async function paintRoads(canvas, { x, y, z }) {
  try {
    const roads = await getJSON(`/api/traffic/${z - 1}/${x}/${y}`);
    if (!map.hasLayer(roadLayer)) return;
    drawRoads(canvas, roads);
    trafficAt = Date.now();
    trafficNote(`Now, whatever the dates. Updated ${clock.format(trafficAt)}.${map.getZoom() < 11 ? ' Zoom in for city streets.' : ''}`);
  } catch (err) {  // the roads already drawn stay, so say how old they are
    if (map.hasLayer(roadLayer)) trafficNote(`No live traffic: ${err.message || err}.${trafficAt ? ` Last updated ${clock.format(trafficAt)}.` : ''}`, true);
  }
}

const RoadLayer = L.GridLayer.extend({
  createTile(coords, done) {
    const canvas = el('canvas'), size = this.getTileSize(), dpr = Math.min(2, devicePixelRatio || 1);
    canvas.width = size.x * dpr; canvas.height = size.y * dpr;
    paintRoads(canvas, coords).then(() => done(null, canvas));
    return canvas;
  },
  repaint() { for (const t of Object.values(this._tiles)) if (t.current) paintRoads(t.el, t.coords); },  // in place: no flicker
});
// the islands' own box, not the whole chart: open sea has no roads to ask for. No requests while a pan or zoom runs.
const roadLayer = new RoadLayer({ pane: 'traffic', tileSize: TRAFFIC_TILE, minNativeZoom: FIRST_ZOOM, maxNativeZoom: 16, noWrap: true,
                                  bounds: [[4.4, 116.8], [21.3, 126.8]], updateWhenIdle: true, updateWhenZooming: false, keepBuffer: 1,
                                  attribution: 'Traffic &copy; <a href="https://www.tomtom.com/">TomTom</a>' });

function showTraffic(on) {
  $('traffic-btn').setAttribute('aria-pressed', String(on));
  trafficNote(on ? 'Loading…' : 'Off');
  if (on) roadLayer.addTo(map); else roadLayer.remove();
}
$('traffic-btn').addEventListener('click', () => showTraffic(!map.hasLayer(roadLayer)));
const repaintRoads = () => { if (!document.hidden && map.hasLayer(roadLayer)) roadLayer.repaint(); };
setInterval(repaintRoads, TRAFFIC_MS);
document.addEventListener('visibilitychange', () => { if (Date.now() - trafficAt >= TRAFFIC_MS) repaintRoads(); });
showTraffic(true);

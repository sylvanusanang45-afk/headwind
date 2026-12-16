import L from 'leaflet';
import { LEVELS, hexToRgb } from './risk';

const RGB = LEVELS.map((l) => hexToRgb(l.color));
// Calm stretches stay faint so the eye goes to the trouble spots.
const ALPHA = [0.22, 0.45, 0.58, 0.7, 0.8];

/**
 * Canvas heat layer.
 *
 * Each corridor sample paints a soft radial blob in its risk colour. Overlapping blobs
 * blend rather than add up (unlike intensity-sum heatmaps), so a long run of "Low"
 * samples can never read as "hot" just because the points are close together.
 * Higher-risk blobs are painted last so they stay on top.
 */
export const HeatLayer = L.Layer.extend({
  initialize(options) {
    L.setOptions(this, options);
    this._points = [];
    this._radiusM = 20000;
    this._raf = 0;
  },

  setData(points, radiusM) {
    this._points = points.slice().sort((a, b) => a.level - b.level);
    this._radiusM = radiusM;
    this._schedule();
  },

  onAdd(map) {
    this._map = map;
    this._canvas = L.DomUtil.create('canvas', 'headwind-heat');
    this._canvas.style.pointerEvents = 'none';
    map.getPane(this.options.pane).appendChild(this._canvas);
    map.on('moveend resize zoomend', this._schedule, this);
    map.on('zoomstart', this._hide, this);
    this._schedule();
  },

  onRemove(map) {
    map.off('moveend resize zoomend', this._schedule, this);
    map.off('zoomstart', this._hide, this);
    cancelAnimationFrame(this._raf);
    this._raf = 0;
    L.DomUtil.remove(this._canvas);
    this._canvas = null;
  },

  _hide() {
    if (this._canvas) this._canvas.style.opacity = '0';
  },

  _schedule() {
    if (this._raf || !this._map) return;
    this._raf = requestAnimationFrame(() => {
      this._raf = 0;
      this._draw();
    });
  },

  _draw() {
    const map = this._map;
    const canvas = this._canvas;
    if (!map || !canvas) return;

    // Oversize the canvas by 25% each side so dragging doesn't reveal blank edges.
    const size = map.getSize();
    const padX = Math.round(size.x * 0.25);
    const padY = Math.round(size.y * 0.25);
    const w = size.x + padX * 2;
    const h = size.y + padY * 2;
    if (canvas.width !== w) canvas.width = w;
    if (canvas.height !== h) canvas.height = h;
    canvas.style.width = `${w}px`;
    canvas.style.height = `${h}px`;
    L.DomUtil.setPosition(canvas, map.containerPointToLayerPoint([-padX, -padY]));
    canvas.style.opacity = '1';

    const ctx = canvas.getContext('2d');
    ctx.clearRect(0, 0, w, h);
    const zoom = map.getZoom();

    for (const p of this._points) {
      const pt = map.latLngToContainerPoint([p.lat, p.lon]);
      const x = pt.x + padX;
      const y = pt.y + padY;
      const metresPerPx = (156543.03392 * Math.cos((p.lat * Math.PI) / 180)) / 2 ** zoom;
      const radius = Math.min(220, Math.max(12, this._radiusM / metresPerPx));
      if (x < -radius || y < -radius || x > w + radius || y > h + radius) continue;

      const [r, g, b] = RGB[p.level];
      const a = ALPHA[p.level];
      const grad = ctx.createRadialGradient(x, y, 0, x, y, radius);
      grad.addColorStop(0, `rgba(${r},${g},${b},${a})`);
      grad.addColorStop(0.5, `rgba(${r},${g},${b},${a * 0.7})`);
      grad.addColorStop(1, `rgba(${r},${g},${b},0)`);
      ctx.fillStyle = grad;
      ctx.fillRect(x - radius, y - radius, radius * 2, radius * 2);
    }
  },
});

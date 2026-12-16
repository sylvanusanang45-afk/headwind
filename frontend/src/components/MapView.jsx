import { useEffect, useRef } from 'react';
import L from 'leaflet';
import 'leaflet/dist/leaflet.css';
import { HeatLayer } from '../lib/heatLayer';
import { LEVELS } from '../lib/risk';
import { fmtDuration, fmtLocal } from '../lib/format';
import { truckPositionAt } from '../lib/timeline';

const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

const pin = (text, cls) =>
  L.divIcon({ className: '', html: `<div class="pin ${cls}">${text}</div>`, iconSize: [28, 28], iconAnchor: [14, 14] });

const truckIcon = L.divIcon({
  className: '',
  html: '<div class="truckdot"><span></span></div>',
  iconSize: [22, 22],
  iconAnchor: [11, 11],
});

function checkpointTip(cp) {
  return (
    `<strong>Mile ${cp.mile}: ${esc(LEVELS[cp.level].label)}</strong><br>` +
    `${esc(fmtLocal(cp.eta, cp.utc_offset_s, cp.tz))}<br>` +
    `Wind ${cp.wind.toFixed(0)} mph, rain ${cp.rain.toFixed(2)}, snow ${cp.snow.toFixed(2)} in/hr`
  );
}

export default function MapView({ result, selectedId, onSelectRoute, hour, showHeat, activeCp, onActiveCp }) {
  const elRef = useRef(null);
  const mapRef = useRef(null);
  const routeLayer = useRef(null);
  const cpLayer = useRef(null);
  const heatRef = useRef(null);
  const truckRef = useRef(null);
  const markers = useRef([]);
  const fittedFor = useRef(null);
  const handlers = useRef({});
  handlers.current = { onSelectRoute, onActiveCp };

  // One-time map setup.
  useEffect(() => {
    const map = L.map(elRef.current, { zoomControl: false, preferCanvas: true, worldCopyJump: true }).setView([39.5, -98.35], 4);
    L.control.zoom({ position: 'topright' }).addTo(map);
    L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
      maxZoom: 19,
      attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors',
    }).addTo(map);
    map.createPane('heat').style.zIndex = '350'; // above tiles, below route lines
    heatRef.current = new HeatLayer({ pane: 'heat' }).addTo(map);
    routeLayer.current = L.layerGroup().addTo(map);
    cpLayer.current = L.layerGroup().addTo(map);
    mapRef.current = map;
    return () => {
      map.remove();
      mapRef.current = null;
      truckRef.current = null;
    };
  }, []);

  // Routes, checkpoints and end pins.
  useEffect(() => {
    const map = mapRef.current;
    if (!map) return;
    routeLayer.current.clearLayers();
    cpLayer.current.clearLayers();
    markers.current = [];
    if (!result) return;

    const sel = result.routes.find((r) => r.id === selectedId) ?? result.routes[0];

    for (const r of result.routes) {
      if (r === sel) continue;
      const line = L.polyline(r.segments.flatMap((s) => s.path), {
        color: '#74818c',
        weight: 5,
        opacity: 0.85,
        lineCap: 'round',
        lineJoin: 'round',
      }).addTo(routeLayer.current);
      line.bindTooltip(`${esc(r.label)}: ${esc(fmtDuration(r.drive_s + r.rest_s))}. Click to inspect.`, { sticky: true });
      line.on('click', () => handlers.current.onSelectRoute(r.id));
    }

    L.polyline(sel.segments.flatMap((s) => s.path), {
      color: '#ffffff', weight: 11, opacity: 1, lineCap: 'round', lineJoin: 'round', interactive: false,
    }).addTo(routeLayer.current);
    for (const seg of sel.segments) {
      L.polyline(seg.path, {
        color: LEVELS[seg.level].color, weight: 6, opacity: 1, lineCap: 'butt', lineJoin: 'round', interactive: false,
      }).addTo(routeLayer.current);
    }

    sel.checkpoints.forEach((cp, i) => {
      const m = L.circleMarker([cp.lat, cp.lon], {
        radius: 5.5, color: '#ffffff', weight: 2, fillColor: LEVELS[cp.level].color, fillOpacity: 1,
      });
      m.bindTooltip(checkpointTip(cp), { direction: 'top', offset: [0, -6] });
      m.on('click', () => handlers.current.onActiveCp(i));
      m.addTo(cpLayer.current);
      markers.current.push(m);
    });

    const first = sel.checkpoints[0];
    const last = sel.checkpoints[sel.checkpoints.length - 1];
    L.marker([first.lat, first.lon], { icon: pin('A', 'start'), keyboard: false, title: result.request.origin.label }).addTo(cpLayer.current);
    L.marker([last.lat, last.lon], { icon: pin('B', 'end'), keyboard: false, title: result.request.destination.label }).addTo(cpLayer.current);

    if (fittedFor.current !== result) {
      fittedFor.current = result;
      const bounds = L.latLngBounds(result.routes.flatMap((r) => r.segments.flatMap((s) => s.path)));
      map.fitBounds(bounds, { paddingTopLeft: [40, 40], paddingBottomRight: [40, 220] });
    }
  }, [result, selectedId]);

  // Highlight the checkpoint picked in the table or on the map.
  useEffect(() => {
    markers.current.forEach((m, i) => {
      m.setRadius(i === activeCp ? 9 : 5.5);
      if (i !== activeCp) m.closeTooltip();
    });
    const m = activeCp != null ? markers.current[activeCp] : null;
    const map = mapRef.current;
    if (m && map) {
      m.bringToFront();
      if (!map.getBounds().contains(m.getLatLng())) map.panTo(m.getLatLng());
      m.openTooltip();
    }
  }, [activeCp, result, selectedId]);

  // Heatmap follows the slider.
  useEffect(() => {
    const layer = heatRef.current;
    if (!layer) return;
    if (!result || !showHeat) {
      layer.setData([], 0);
      return;
    }
    const pts = result.heat.points.map((p) => ({ lat: p.lat, lon: p.lon, level: p.s.charCodeAt(hour) - 48 }));
    layer.setData(pts, Math.max(6, result.meta.interval_mi * 0.8) * 1609.344);
  }, [result, hour, showHeat]);

  // Truck marker: where the selected route's truck is at the slider hour.
  useEffect(() => {
    const map = mapRef.current;
    if (!map) return;
    if (!result || !showHeat) {
      if (truckRef.current) {
        truckRef.current.remove();
        truckRef.current = null;
      }
      return;
    }
    const sel = result.routes.find((r) => r.id === selectedId) ?? result.routes[0];
    const pos = truckPositionAt(sel, Date.parse(result.heat.base) + hour * 3600000);
    if (truckRef.current) truckRef.current.setLatLng(pos);
    else truckRef.current = L.marker(pos, { icon: truckIcon, interactive: false, zIndexOffset: 1000 }).addTo(map);
  }, [result, selectedId, hour, showHeat]);

  return <div ref={elRef} className="map" role="application" aria-label="Route map" />;
}
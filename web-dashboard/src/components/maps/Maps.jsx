import { useEffect } from 'react';
import { MapContainer, TileLayer, Polygon, Polyline, Circle, CircleMarker, Tooltip, useMap, useMapEvents } from 'react-leaflet';
import 'leaflet/dist/leaflet.css';
import { COLORS } from '../../theme';

const TILES = 'https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png';
const ATTR = '&copy; OpenStreetMap contributors';
const STATUS_COLOR = { online: COLORS.dotSuccess, degraded: COLORS.dotWarning, offline: COLORS.dotDanger };
const PK_CENTER = [31.5, 73.3];

const Fit = ({ points, pad = 40 }) => {
  const map = useMap();
  useEffect(() => {
    if (points && points.length > 1) map.fitBounds(points, { padding: [pad, pad], maxZoom: 15 });
    else if (points && points.length === 1) map.setView(points[0], 13);
  }, [JSON.stringify(points)]); // eslint-disable-line react-hooks/exhaustive-deps
  return null;
};

const Base = ({ height, children, center = PK_CENTER, zoom = 6 }) => (
  <MapContainer center={center} zoom={zoom} style={{ height, width: '100%' }} scrollWheelZoom={false}>
    <TileLayer url={TILES} attribution={ATTR} />
    {children}
  </MapContainer>
);

// All zones + cameras. When a zone is selected the map zooms to its boundary.
export const ZonesMap = ({ zones, cameras, selected, height = 340 }) => {
  const z = zones.find((x) => x.id === selected);
  const focus = z ? z.boundary : zones.flatMap((x) => x.boundary);
  return (
    <Base height={height}>
      <Fit points={focus} />
      {zones.map((zone) => (
        <Polygon key={zone.id} positions={zone.boundary} pathOptions={{ color: zone.color, weight: selected === zone.id ? 3 : 2, fillOpacity: selected === zone.id ? 0.22 : 0.12 }}>
          <Tooltip sticky>{zone.name} · {zone.area}</Tooltip>
        </Polygon>
      ))}
      {zones.map((zone) => {
        const c = zone.boundary.reduce((a, p) => [a[0] + p[0] / zone.boundary.length, a[1] + p[1] / zone.boundary.length], [0, 0]);
        return !selected || selected === 'all' ? <CircleMarker key={`c-${zone.id}`} center={c} radius={9} pathOptions={{ color: zone.color, fillColor: zone.color, fillOpacity: 0.85 }}><Tooltip>{zone.name}</Tooltip></CircleMarker> : null;
      })}
      {cameras.filter((c) => !selected || selected === 'all' || c.zoneId === selected).map((c) => (
        <CircleMarker key={c.id} center={[c.lat, c.lng]} radius={6} pathOptions={{ color: '#fff', weight: 1.5, fillColor: STATUS_COLOR[c.status], fillOpacity: 1 }}>
          <Tooltip>{c.id} · {c.name} ({c.status})</Tooltip>
        </CircleMarker>
      ))}
    </Base>
  );
};

// Click the map to add boundary points (FR-03: interactive map boundary drawing)
const Clicker = ({ onAdd }) => { useMapEvents({ click: (e) => onAdd([+e.latlng.lat.toFixed(5), +e.latlng.lng.toFixed(5)]) }); return null; };
export const BoundaryPicker = ({ value = [], onChange, height = 300, color = COLORS.primary }) => (
  <Base height={height}>
    <Fit points={value.length ? value : undefined} />
    <Clicker onAdd={(p) => onChange([...value, p])} />
    {value.length >= 3 ? <Polygon positions={value} pathOptions={{ color, fillOpacity: 0.2 }} /> : value.length === 2 ? <Polyline positions={value} pathOptions={{ color }} /> : null}
    {value.map((p, i) => <CircleMarker key={i} center={p} radius={5} pathOptions={{ color: '#fff', fillColor: color, fillOpacity: 1 }}><Tooltip>Point {i + 1}</Tooltip></CircleMarker>)}
  </Base>
);

// Travel path of one vehicle across cameras, oldest -> newest
export const PathMap = ({ points, height = 300 }) => {
  const line = points.map((p) => [p.lat, p.lng]);
  return (
    <Base height={height}>
      <Fit points={line} />
      {line.length > 1 && <Polyline positions={line} pathOptions={{ color: COLORS.primary, weight: 3, dashArray: '6 8' }} />}
      {points.map((p, i) => (
        <CircleMarker key={`${p.id}-${i}`} center={[p.lat, p.lng]} radius={i === points.length - 1 ? 9 : 6} pathOptions={{ color: '#fff', weight: 1.5, fillColor: i === points.length - 1 ? COLORS.primary : '#60A5FA', fillOpacity: 1 }}>
          <Tooltip>{i + 1}. {p.label}</Tooltip>
        </CircleMarker>
      ))}
    </Base>
  );
};

// Where an incident happened, with the cameras around it. `onPick` makes the place clickable.
export const IncidentMap = ({ point, radius, cameras, zones = [], onPick, height = 280 }) => {
  const ring = radius ? radius / 111000 : 0;       // degrees, enough to frame the circle
  const frame = point && radius ? [[point[0] - ring, point[1] - ring], [point[0] + ring, point[1] + ring]] : cameras.length ? cameras.map((c) => [c.lat, c.lng]) : zones.flatMap((z) => z.boundary);
  return (
    <Base height={height}>
      <Fit points={frame} pad={14} />
      {onPick && <Clicker onAdd={onPick} />}
      {zones.map((z) => <Polygon key={z.id} positions={z.boundary} interactive={false} pathOptions={{ color: z.color, weight: 1.5, fillOpacity: 0.05 }} />)}
      {point && radius && <Circle center={point} radius={radius} interactive={false} pathOptions={{ color: COLORS.primary, weight: 1.5, fillOpacity: 0.07 }} />}
      {cameras.map((c) => (
        <CircleMarker key={c.id} center={[c.lat, c.lng]} radius={6} bubblingMouseEvents pathOptions={{ color: '#fff', weight: 1.5, fillColor: STATUS_COLOR[c.status] || COLORS.muted, fillOpacity: 1 }}><Tooltip>{c.name}</Tooltip></CircleMarker>
      ))}
      {point && <CircleMarker center={point} radius={9} interactive={false} pathOptions={{ color: '#fff', weight: 3, fillColor: COLORS.dotDanger, fillOpacity: 1 }} />}
    </Base>
  );
};

// Dangerous places: the circle grows with the number of incidents, and is red where there was an accident
export const RoadsMap = ({ roads, height = 380 }) => {
  const most = Math.max(1, ...roads.map((r) => r.total));
  return (
    <Base height={height}>
      <Fit points={roads.map((r) => [r.lat, r.lng])} />
      {roads.map((r) => (
        <CircleMarker key={r.camera_id} center={[r.lat, r.lng]} radius={8 + 16 * Math.sqrt(r.total / most)}
          pathOptions={{ color: '#fff', weight: 1.5, fillColor: r.accidents ? COLORS.dotDanger : COLORS.dotWarning, fillOpacity: 0.75 }}>
          <Tooltip>{r.camera_name}: {r.accidents} accidents, {r.total - r.accidents} other</Tooltip>
        </CircleMarker>
      ))}
    </Base>
  );
};

// The officer (blue) and the open alerts around them, coloured by severity
const SEVERITY_COLOR = { high: COLORS.dotDanger, medium: COLORS.dotWarning, low: COLORS.primary };
export const PatrolMap = ({ me, alerts, height = 280 }) => {
  const spots = alerts.map((a) => [a.place.lat, a.place.lng]);
  return (
    <Base height={height}>
      <Fit points={me ? [[me.lat, me.lng], ...spots.slice(0, 5)] : spots} />
      {alerts.map((a) => (
        <CircleMarker key={a.id} center={[a.place.lat, a.place.lng]} radius={8} pathOptions={{ color: '#fff', weight: 1.5, fillColor: SEVERITY_COLOR[a.severity], fillOpacity: 1 }}><Tooltip>{a.reason}</Tooltip></CircleMarker>
      ))}
      {me && <CircleMarker center={[me.lat, me.lng]} radius={10} pathOptions={{ color: '#fff', weight: 3, fillColor: '#2563EB', fillOpacity: 1 }}><Tooltip permanent>You</Tooltip></CircleMarker>}
    </Base>
  );
};

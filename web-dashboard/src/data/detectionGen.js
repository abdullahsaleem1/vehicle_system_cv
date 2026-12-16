// Simulated ANPR + attribute CNN + Re-ID output. A real backend pushes the same shape over Socket.io.
import { VEHICLE_COLORS, VEHICLE_TYPES } from './constants';
import { pick, rand, randInt } from '../utils/format';

const car = (plate, color, type, n) => ({ plate, color, type, reid: `RID-${String(n).padStart(4, '0')}` });
export const VEHICLES = [
  car('LHR-1234', 'White', 'Sedan', 1), car('LHR-7890', 'Black', 'SUV', 2), car('LEA-2201', 'Silver', 'Sedan', 3),
  car('ISB-4455', 'Grey', 'SUV', 4), car('ISB-5678', 'Black', 'Sedan', 5), car('RWP-6677', 'White', 'Van', 6),
  car('RWP-9012', 'Red', 'Sedan', 7), car('GUJ-2211', 'Blue', 'Sedan', 8), car('GUJ-3344', 'Silver', 'SUV', 9),
  car('FSD-8843', 'White', 'Truck', 10), car('MUL-1099', 'Green', 'Bus', 11), car('LHR-3321', 'Red', 'Motorcycle', 12),
  car('LHR-5566', 'Black', 'Motorcycle', 13), car('ISB-1180', 'White', 'SUV', 14), car('RWP-4410', 'Yellow', 'Van', 15),
  car('FSD-2029', 'Grey', 'Sedan', 16), car('LEB-7712', 'White', 'Sedan', 17), car('LHR-9087', 'Blue', 'Truck', 18),
  car('KHI-6043', 'Black', 'SUV', 19), car('PEW-3305', 'Silver', 'Van', 20), car('SKT-1428', 'White', 'Bus', 21),
  car('BWP-5521', 'Green', 'Sedan', 22), car('ISB-7099', 'Red', 'Motorcycle', 23), car('LHR-4012', 'Grey', 'SUV', 24),
];
const PREFIX = ['LHR', 'ISB', 'RWP', 'FSD', 'GUJ', 'MUL', 'KHI', 'PEW', 'SKT', 'BWP', 'LEA', 'LEB'];
let reidCounter = 200;
let detCounter = 0;

export const nextDetId = () => `DET-${Date.now().toString(36).toUpperCase()}${(detCounter++ % 1296).toString(36).toUpperCase().padStart(2, '0')}`;

const unknownVehicle = () => ({
  plate: `${pick(PREFIX)}-${randInt(1000, 9999)}`,
  color: pick(VEHICLE_COLORS).name,
  type: pick(VEHICLE_TYPES),
  reid: `RID-${String(reidCounter++).padStart(4, '0')}`,
});

/**
 * Build one raw detection for a camera.
 * opts.watchPlates : plates currently on the watchlist (biases the pool so hits occur in a demo)
 * opts.recent      : recent detections (used to build clone-plate events across zones)
 */
export function generateDetection(cam, zone, { watchPlates = [], recent = [], ts = Date.now() } = {}) {
  const r = Math.random();
  let v;
  let clone = false;
  let unreadable = false;

  if (r < 0.1 && watchPlates.length) {
    v = VEHICLES.find((x) => x.plate === pick(watchPlates)) || pick(VEHICLES);
  } else if (r < 0.2) {
    v = unknownVehicle();
  } else {
    v = pick(VEHICLES);
  }

  // clone: same plate seen recently in another zone, but this time with different colour / body type
  if (Math.random() < 0.04) {
    const other = recent.find((d) => d.zoneId !== zone.id && d.plate && ts - d.ts < 10 * 60000 && !d.clone);
    if (other) {
      const base = VEHICLES.find((x) => x.plate === other.plate) || other;
      v = {
        plate: other.plate,
        color: pick(VEHICLE_COLORS.filter((c) => c.name !== base.color)).name,
        type: pick(VEHICLE_TYPES.filter((t) => t !== base.type)),
        reid: `RID-${String(reidCounter++).padStart(4, '0')}`,
      };
      clone = true;
    }
  }
  if (!clone && Math.random() < 0.06) unreadable = true; // occluded / blurred plate -> Re-ID has to identify it

  const lowConf = Math.random() < 0.05;
  const speedy = Math.random() < 0.07;
  const lowLight = new Date(ts).getHours() >= 19 || new Date(ts).getHours() < 6;
  return {
    id: nextDetId(),
    ts,
    cameraId: cam.id,
    zoneId: zone.id,
    plate: unreadable ? '' : v.plate,
    plateRead: !unreadable,
    reidMatch: unreadable ? v.plate : null,
    reidScore: unreadable ? Math.round(rand(78, 96)) : null,
    confidence: lowConf ? +rand(0.5, 0.69).toFixed(2) : +rand(0.8, 0.99).toFixed(2),
    color: v.color,
    type: v.type,
    reid: v.reid,
    speed: speedy ? randInt(zone.thresholds.speedLimit + 25, zone.thresholds.speedLimit + 60) : randInt(22, Math.max(40, zone.thresholds.speedLimit - 12)),
    direction: pick(['Northbound', 'Southbound', 'Eastbound', 'Westbound']),
    lowLight,
    clone,
    anomaly: !unreadable && !clone && Math.random() < 0.035 ? pick(['Unregistered plate', 'Expired tax token']) : null,
    synced: true,
  };
}

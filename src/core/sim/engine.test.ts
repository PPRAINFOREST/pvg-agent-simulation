import { describe, test, expect } from 'vitest';
import { SimEngine } from './engine';
import { pvgVenue } from '../../config/pvg-venue';
import type { FloorDef } from '../../config/venue.types';

const L2 = pvgVenue.terminals.T2.floors.L2;
const QUOTA = Math.round(1200 * 0.55);

test('initial population equals quota', () => {
  const e = new SimEngine({ floor: L2, sim: pvgVenue.sim });
  expect(e.walkers).toHaveLength(QUOTA);
});

test('population stays near quota after stepping', () => {
  const e = new SimEngine({ floor: L2, sim: pvgVenue.sim });
  for (let i = 0; i < 120; i++) e.step();
  expect(e.walkers.length).toBeGreaterThanOrEqual(QUOTA);
  expect(e.walkers.length).toBeLessThan(QUOTA * 1.15);
});

test('flow travellers spawn and progress through the flow', () => {
  const e = new SimEngine({ floor: L2, sim: pvgVenue.sim, arrivalIndex: 2 });
  for (let i = 0; i < 300; i++) e.step();
  const flow = e.walkers.filter((w) => w.kind === 'flow');
  expect(flow.length).toBeGreaterThan(0);
  expect(flow.length).toBeLessThanOrEqual(Math.ceil(QUOTA * 0.85));
  // 应有人已过边检、在行李区驻留
  expect(flow.some((w) => w.phase === 'dwell' || w.phase === 'toExit')).toBe(true);
});

test('a bottleneck (few slow lanes) builds a queue', () => {
  const floor: FloorDef = {
    ...L2,
    servicePoints: L2.servicePoints.map((sp) =>
      sp.id === 'imm_manual' ? { ...sp, lanes: 2, serviceRatePerHour: 60 } : sp),
  };
  const e = new SimEngine({ floor, sim: pvgVenue.sim, arrivalIndex: 4 });
  for (let i = 0; i < 200; i++) e.step();
  expect(e.queueLengths().imm_manual).toBeGreaterThan(0);
});

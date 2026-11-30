import { describe, test, expect } from 'vitest';
import { mmc, littleWait, levelForWait } from './queue';

describe('mmc (M/M/s)', () => {
  test('stable: utilization and finite wait', () => {
    const m = mmc(0.4, 0.2, 4); // a=2, ρ=.5
    expect(m.utilization).toBeCloseTo(0.5);
    expect(m.waitSec).toBeGreaterThanOrEqual(0);
    expect(m.systemLength).toBeGreaterThanOrEqual(m.queueLength);
    expect(m.waitP90Sec).toBeGreaterThanOrEqual(m.waitSec * 0.5);
  });

  test('more servers => less wait at same load', () => {
    const one = mmc(0.5, 1, 1);
    const many = mmc(0.5, 1, 4);
    expect(many.waitSec).toBeLessThan(one.waitSec);
  });

  test('higher arrival => longer wait', () => {
    const low = mmc(0.3, 1, 2);
    const high = mmc(0.8, 1, 2);
    expect(high.waitSec).toBeGreaterThan(low.waitSec);
  });

  test('overloaded (ρ>=1) is unbounded', () => {
    const m = mmc(2, 0.5, 2); // capacity=1 < λ=2
    expect(m.utilization).toBeGreaterThanOrEqual(1);
    expect(m.waitSec).toBe(Infinity);
  });
});

test("little's law wait", () => {
  // 10 people, 12 servers @200/h => capacity 2400/h => wait 15s
  expect(littleWait(10, 12, 200)).toBeCloseTo(15, 5);
});

test('levelForWait thresholds', () => {
  expect(levelForWait(100)).toBe('green');
  expect(levelForWait(400)).toBe('amber');
  expect(levelForWait(1000)).toBe('red');
});

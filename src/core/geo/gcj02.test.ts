import { describe, it, expect } from 'vitest';
import { wgs84ToGcj02, gcj02ToWgs84 } from './gcj02';

describe('GCJ-02 坐标转换', () => {
  it('境内点产生非零偏移', () => {
    const [lng, lat] = wgs84ToGcj02(121.805, 31.144); // 浦东机场
    expect(lng).not.toBe(121.805);
    expect(lat).not.toBe(31.144);
    // 偏移量级合理（GCJ 在华东约几百米 → 经纬度差 0.001~0.01 度）
    expect(Math.abs(lng - 121.805)).toBeGreaterThan(0.0005);
    expect(Math.abs(lng - 121.805)).toBeLessThan(0.02);
  });

  it('WGS→GCJ→WGS 往返误差小于 0.1m（约 1e-6 度）', () => {
    const [gLng, gLat] = wgs84ToGcj02(121.805, 31.144);
    const [wLng, wLat] = gcj02ToWgs84(gLng, gLat);
    expect(Math.abs(wLng - 121.805)).toBeLessThan(1e-6);
    expect(Math.abs(wLat - 31.144)).toBeLessThan(1e-6);
  });

  it('境外点不做偏移', () => {
    expect(wgs84ToGcj02(-0.127, 51.507)).toEqual([-0.127, 51.507]); // 伦敦
    expect(gcj02ToWgs84(-74.006, 40.712)).toEqual([-74.006, 40.712]); // 纽约
  });
});

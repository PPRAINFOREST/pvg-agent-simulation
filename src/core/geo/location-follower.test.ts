import { describe, it, expect } from 'vitest';
import { LocationFollower, haversineM } from './location-follower';
import type { HostPort, HostMethod, GeoFix } from '../../host';

function fix(lng: number, lat: number, accuracyM: number): GeoFix {
  return { lng, lat, accuracyM, crs: 'wgs84', ts: Date.now() };
}

const ALL_CAPS = (): Record<HostMethod, boolean> => ({
  auth: true, location: true, deeplink: true, external: true, close: true,
  share: true, profile: true, title: true, toast: true, theme: true, kv: true,
  track: true, appState: true,
});

class FakeHost implements HostPort {
  cb: ((f: GeoFix) => void) | null = null;
  granted = true;
  meta() { return { host: 'mock' as const, version: 't', theme: 'dark' as const, locale: 'zh', crs: 'wgs84' as const }; }
  capabilities() { return ALL_CAPS(); }
  getAuthContext() { return Promise.resolve({ provider: 'guest', accessToken: null }); }
  requestLocationPermission() { return Promise.resolve(this.granted); }
  getLocation() { return Promise.resolve(null); }
  watchLocation(cb: (f: GeoFix) => void) { this.cb = cb; return () => { this.cb = null; }; }
  openDeeplink() { return Promise.resolve(); }
  openExternal() { /* noop */ }
  close() { /* noop */ }
  share() { return Promise.resolve({}); }
  onThemeChange() { /* noop */ }
  kvGet() { return Promise.resolve(null); }
  kvSet() { return Promise.resolve(); }
  track() { /* noop */ }
  onAppState() { /* noop */ }
}

const OPTS = { minIntervalMs: 0 };

describe('haversineM', () => {
  it('纬度差 0.001° ≈ 111 m', () => {
    const d = haversineM(121.8, 31.14, 121.8, 31.141);
    expect(d).toBeGreaterThan(100);
    expect(d).toBeLessThan(125);
  });
});

describe('LocationFollower', () => {
  it('权限被拒 → start 返回 false', async () => {
    const h = new FakeHost(); h.granted = false;
    const f = new LocationFollower(h, OPTS);
    const out: GeoFix[] = [];
    const ok = await f.start((g) => out.push(g));
    expect(ok).toBe(false);
    expect(out).toHaveLength(0);
  });

  it('首个高精度 fix 立即输出', async () => {
    const h = new FakeHost();
    const f = new LocationFollower(h, OPTS);
    const out: GeoFix[] = [];
    expect(await f.start((g) => out.push(g))).toBe(true);
    h.cb?.(fix(121.808, 31.1443, 10));
    expect(out).toHaveLength(1);
    expect(out[0].lng).toBe(121.808);
  });

  it('首个精度差（>grace）→ weak，不输出', async () => {
    const h = new FakeHost();
    const f = new LocationFollower(h, OPTS);
    const out: GeoFix[] = []; const status: string[] = [];
    await f.start((g) => out.push(g), (s) => status.push(s.kind));
    h.cb?.(fix(121.808, 31.1443, 200));
    expect(out).toHaveLength(0);
    expect(status).toContain('weak');
  });

  it('相近 fix 做平滑：输出落在两点之间', async () => {
    const h = new FakeHost();
    const f = new LocationFollower(h, OPTS);
    const out: GeoFix[] = [];
    await f.start((g) => out.push(g));
    h.cb?.(fix(121.808, 31.1443, 10));
    h.cb?.(fix(121.8081, 31.1443, 10));
    expect(out).toHaveLength(2);
    expect(out[1].lng).toBeGreaterThan(121.808);
    expect(out[1].lng).toBeLessThan(121.8081);
  });

  it('大跳变（漂移）被丢弃', async () => {
    const h = new FakeHost();
    const f = new LocationFollower(h, OPTS);
    const out: GeoFix[] = [];
    await f.start((g) => out.push(g));
    h.cb?.(fix(121.808, 31.1443, 10));
    h.cb?.(fix(121.813, 31.1443, 5)); // ≈475 m 跳变
    expect(out).toHaveLength(1);
  });

  it('stop 后退订（宿主 cb 被清）', async () => {
    const h = new FakeHost();
    const f = new LocationFollower(h, OPTS);
    await f.start(() => {});
    expect(f.active).toBe(true);
    f.stop();
    expect(f.active).toBe(false);
    expect(h.cb).toBeNull();
  });
});

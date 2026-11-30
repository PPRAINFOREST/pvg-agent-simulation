import type {
  HostPort, HostMeta, AuthContext, GeoFix, SharePayload, ShareResult,
  Theme, AppState, HostMethod,
} from './types';
import { HostError } from './types';

// MockHost：单元测试 / 无浏览器环境 / 演示兜底。内存 KV、假定位、无分享。
export class MockHost implements HostPort {
  private kv = new Map<string, string>();
  private theme: Theme = 'dark';
  private themeCb?: (t: Theme) => void;
  private appCb?: (s: AppState) => void;

  meta(): HostMeta {
    return { host: 'mock', version: '0.0.0-mock', theme: this.theme, locale: 'zh-CN', crs: 'wgs84' };
  }

  capabilities(): Record<HostMethod, boolean> {
    return {
      auth: true, location: true, deeplink: false, external: true, close: false,
      share: false, profile: false, title: true, toast: true, theme: true,
      kv: true, track: false, appState: true,
    };
  }

  async getAuthContext(): Promise<AuthContext> {
    return { provider: 'guest', accessToken: null };
  }

  async requestLocationPermission(): Promise<boolean> { return true; }

  async getLocation(): Promise<GeoFix | null> {
    return { lng: 121.8083, lat: 31.1443, floor: 'L2', accuracyM: 30, crs: 'wgs84', ts: Date.now() };
  }

  watchLocation(_cb: (f: GeoFix) => void): () => void { return () => {}; }

  async openDeeplink(_schema: string): Promise<void> {
    throw new HostError('UNSUPPORTED', 'mock host has no deeplink');
  }

  openExternal(url: string): void { this.track('openExternal', { url }); }
  close(): void { /* no-op */ }

  async share(_p: SharePayload): Promise<ShareResult> {
    throw new HostError('UNSUPPORTED', 'mock host has no share');
  }

  setTitle(_t: string): void { /* no-op */ }
  toast(_msg: string): void { /* 内核用 DOM toast */ }

  onThemeChange(cb: (theme: Theme) => void): void { this.themeCb = cb; }

  async kvGet(k: string): Promise<string | null> {
    return this.kv.has(k) ? (this.kv.get(k) as string) : null;
  }
  async kvSet(k: string, v: string): Promise<void> { this.kv.set(k, v); }

  track(_event: string, _props?: Record<string, unknown>): void { /* no-op */ }
  onAppState(cb: (s: AppState) => void): void { this.appCb = cb; }
}

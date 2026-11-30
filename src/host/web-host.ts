import type {
  HostPort, HostMeta, AuthContext, GeoFix, SharePayload, ShareResult,
  Theme, AppState, HostMethod,
} from './types';
import { HostError } from './types';

// WebHost：浏览器 / PWA。W3C geolocation、localStorage、Web Share。
export class WebHost implements HostPort {
  meta(): HostMeta {
    const dark = typeof window !== 'undefined' && !!window.matchMedia?.('(prefers-color-scheme: dark)').matches;
    return {
      host: 'web',
      version: 'web',
      theme: dark ? 'dark' : 'light',
      locale: (navigator.language as string) || 'zh-CN',
      crs: 'wgs84',
    };
  }

  capabilities(): Record<HostMethod, boolean> {
    return {
      auth: true,
      location: 'geolocation' in navigator,
      deeplink: false,
      external: true,
      close: false,
      share: !!navigator.share,
      profile: false,
      title: true,
      toast: true,
      theme: true,
      kv: typeof localStorage !== 'undefined',
      track: false,
      appState: true,
    };
  }

  async getAuthContext(): Promise<AuthContext> {
    return { provider: 'guest', accessToken: null };
  }

  async requestLocationPermission(): Promise<boolean> {
    if (!('geolocation' in navigator)) return false;
    return new Promise<boolean>((resolve) => {
      navigator.geolocation.getCurrentPosition(() => resolve(true), () => resolve(false), { timeout: 8000 });
    });
  }

  getLocation(): Promise<GeoFix | null> {
    return new Promise((resolve, reject) => {
      if (!('geolocation' in navigator)) { resolve(null); return; }
      navigator.geolocation.getCurrentPosition(
        (pos) => resolve({
          lng: pos.coords.longitude,
          lat: pos.coords.latitude,
          accuracyM: pos.coords.accuracy,
          crs: 'wgs84',
          ts: pos.timestamp,
        }),
        (err) => {
          if (err.code === err.PERMISSION_DENIED) reject(new HostError('PERMISSION_DENIED', err.message));
          else reject(new HostError('UNSUPPORTED', err.message));
        },
        { enableHighAccuracy: true, timeout: 10000, maximumAge: 30000 },
      );
    });
  }

  watchLocation(cb: (f: GeoFix) => void): () => void {
    if (!('geolocation' in navigator)) return () => {};
    const id = navigator.geolocation.watchPosition(
      (pos) => cb({
        lng: pos.coords.longitude,
        lat: pos.coords.latitude,
        accuracyM: pos.coords.accuracy,
        crs: 'wgs84',
        ts: pos.timestamp,
      }),
      () => {},
      { enableHighAccuracy: true, maximumAge: 15000 },
    );
    return () => navigator.geolocation.clearWatch(id);
  }

  async openDeeplink(_schema: string): Promise<void> {
    throw new HostError('UNSUPPORTED', 'web host has no native deeplink');
  }

  openExternal(url: string): void { window.open(url, '_blank', 'noopener'); }
  close(): void { /* 浏览器无法自关 */ }

  async share(p: SharePayload): Promise<ShareResult> {
    if (!navigator.share) throw new HostError('UNSUPPORTED', 'Web Share unavailable');
    await navigator.share({ title: p.title, text: p.text, url: p.url });
    return {};
  }

  setTitle(t: string): void { document.title = t; }
  toast(_msg: string): void { /* 内核用 DOM toast */ }

  onThemeChange(cb: (theme: Theme) => void): void {
    const mq = window.matchMedia('(prefers-color-scheme: dark)');
    mq.addEventListener?.('change', (e) => cb(e.matches ? 'dark' : 'light'));
  }

  async kvGet(k: string): Promise<string | null> {
    try { const v = localStorage.getItem(k); return v === null ? null : v; } catch { return null; }
  }
  async kvSet(k: string, v: string): Promise<void> {
    try { localStorage.setItem(k, v); } catch { /* ignore */ }
  }

  track(_event: string, _props?: Record<string, unknown>): void { /* no-op */ }

  onAppState(cb: (s: AppState) => void): void {
    document.addEventListener('visibilitychange', () => cb(document.hidden ? 'hide' : 'show'));
  }
}

import type {
  HostPort, HostMeta, AuthContext, GeoFix, SharePayload, ShareResult,
  Theme, AppState, HostMethod,
} from './types';
import { Capacitor } from '@capacitor/core';
import { Geolocation } from '@capacitor/geolocation';
import { Preferences } from '@capacitor/preferences';
import { Toast } from '@capacitor/toast';
import { Share } from '@capacitor/share';
import { Browser } from '@capacitor/browser';
import { App } from '@capacitor/app';

// CapacitorHost：独立 App。原生插件封装（技术方案 10.7 映射表）。
export class CapacitorHost implements HostPort {
  meta(): HostMeta {
    return {
      host: 'capacitor',
      version: Capacitor.getPlatform(),
      theme: 'dark',
      locale: (navigator.language as string) || 'zh-CN',
      crs: 'wgs84',
    };
  }

  capabilities(): Record<HostMethod, boolean> {
    return {
      auth: true, location: true, deeplink: false, external: true, close: true,
      share: true, profile: false, title: false, toast: true, theme: false,
      kv: true, track: false, appState: true,
    };
  }

  async getAuthContext(): Promise<AuthContext> {
    // 独立 App 无宿主 SSO，本期走游客；后期可接第三方/自建登录
    return { provider: 'guest', accessToken: null };
  }

  async requestLocationPermission(): Promise<boolean> {
    try {
      let st = await Geolocation.checkPermissions();
      if (st.location !== 'granted') st = await Geolocation.requestPermissions();
      return st.location === 'granted';
    } catch { return false; }
  }

  async getLocation(): Promise<GeoFix | null> {
    const pos = await Geolocation.getCurrentPosition({ enableHighAccuracy: true, timeout: 10000 });
    return {
      lng: pos.coords.longitude,
      lat: pos.coords.latitude,
      accuracyM: pos.coords.accuracy,
      crs: 'wgs84',
      ts: pos.timestamp,
    };
  }

  watchLocation(cb: (f: GeoFix) => void): () => void {
    let watchId: string | null = null;
    Geolocation.watchPosition({ enableHighAccuracy: true }, (pos) => {
      if (pos) {
        cb({
          lng: pos.coords.longitude,
          lat: pos.coords.latitude,
          accuracyM: pos.coords.accuracy,
          crs: 'wgs84',
          ts: pos.timestamp,
        });
      }
    }).then((id) => { watchId = id; });
    return () => { if (watchId) Geolocation.clearWatch({ id: watchId }); };
  }

  async openDeeplink(_schema: string): Promise<void> {
    // 独立 App 无宿主原生页可跳
    throw new Error('UNSUPPORTED: capacitor host has no host deeplink');
  }

  openExternal(url: string): void { void Browser.open({ url }); }
  close(): void { App.exitApp(); }

  async share(p: SharePayload): Promise<ShareResult> {
    const r = await Share.share({ title: p.title, text: p.text, url: p.url });
    return { channel: r.activityType };
  }

  setTitle(_t: string): void { /* 全屏壳无原生标题 */ }
  toast(msg: string): void { void Toast.show({ text: msg, duration: 'short', position: 'bottom' }); }
  onThemeChange(_cb: (theme: Theme) => void): void { /* App 固定深色 */ }

  async kvGet(k: string): Promise<string | null> {
    const { value } = await Preferences.get({ key: k });
    return value;
  }
  async kvSet(k: string, v: string): Promise<void> {
    await Preferences.set({ key: k, value: v });
  }

  track(_event: string, _props?: Record<string, unknown>): void { /* no-op */ }

  onAppState(cb: (s: AppState) => void): void {
    void App.addListener('appStateChange', ({ isActive }) => cb(isActive ? 'show' : 'hide'));
  }
}

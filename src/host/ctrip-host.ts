import type {
  HostPort, HostMeta, AuthContext, GeoFix, SharePayload, ShareResult,
  Theme, AppState, HostMethod,
} from './types';
import { HostError } from './types';

// CtripHost：携程 JSBridge 适配（技术方案 10.7）。
// 本期为桩：双向信封（id 请求/响应、超时、标准错误码、GCJ02→WGS84 转换）后续在此实现，内核无感。
export class CtripHost implements HostPort {
  meta(): HostMeta {
    return { host: 'ctrip', version: '0.0.0-stub', theme: 'light', locale: 'zh-CN', crs: 'gcj02' };
  }

  capabilities(): Record<HostMethod, boolean> {
    return {
      auth: true, location: true, deeplink: true, external: true, close: true,
      share: true, profile: true, title: true, toast: true, theme: true,
      kv: true, track: true, appState: true,
    };
  }

  private todo(): never {
    throw new HostError('BRIDGE_MISSING', 'Ctrip JSBridge not wired in this build');
  }

  async getAuthContext(): Promise<AuthContext> { this.todo(); }
  async requestLocationPermission(): Promise<boolean> { this.todo(); }
  async getLocation(): Promise<GeoFix | null> { this.todo(); }
  watchLocation(_cb: (f: GeoFix) => void): () => void { this.todo(); }
  async openDeeplink(_schema: string): Promise<void> { this.todo(); }
  openExternal(_url: string): void { this.todo(); }
  close(): void { this.todo(); }
  async share(_p: SharePayload): Promise<ShareResult> { this.todo(); }
  setTitle(_t: string): void { this.todo(); }
  toast(_msg: string): void { this.todo(); }
  onThemeChange(_cb: (theme: Theme) => void): void { this.todo(); }
  async kvGet(_k: string): Promise<string | null> { this.todo(); }
  async kvSet(_k: string, _v: string): Promise<void> { this.todo(); }
  track(_event: string, _props?: Record<string, unknown>): void { this.todo(); }
  onAppState(_cb: (s: AppState) => void): void { this.todo(); }
}

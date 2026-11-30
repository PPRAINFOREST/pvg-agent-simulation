// Host Adapter —— 宿主能力唯一契约（技术方案 10.7）
// 内核只依赖本接口；不 import 任何宿主 SDK。方法可向后兼容扩展。

export type HostName = 'mock' | 'web' | 'capacitor' | 'ctrip';
export type Crs = 'wgs84' | 'gcj02';
export type Theme = 'light' | 'dark';
export type AppState = 'show' | 'hide';

export interface HostMeta {
  host: HostName;
  version: string;
  theme: Theme;
  locale: string;
  crs: Crs;
}

export interface AuthContext {
  provider: 'ctrip' | 'guest' | string;
  accessToken: string | null;
  userIdHint?: string;
}

export interface GeoFix {
  lng: number;
  lat: number;
  floor?: string;
  accuracyM: number;
  crs: Crs;
  ts: number;
}

export interface SharePayload {
  title: string;
  text?: string;
  url?: string;
  poiId?: string;
}

export interface ShareResult {
  channel?: string;
}

// 能力键，capabilities() 据此让内核决定降级
export type HostMethod =
  | 'auth' | 'location' | 'deeplink' | 'external' | 'close'
  | 'share' | 'profile' | 'title' | 'toast' | 'theme'
  | 'kv' | 'track' | 'appState';

export interface HostPort {
  meta(): HostMeta;
  capabilities(): Record<HostMethod, boolean>;
  // 会话与鉴权
  getAuthContext(): Promise<AuthContext>;
  // 定位（WebView 内 navigator.geolocation 常被禁，定位走宿主）
  requestLocationPermission(): Promise<boolean>;
  getLocation(): Promise<GeoFix | null>;
  watchLocation(cb: (f: GeoFix) => void): () => void; // 返回退订函数
  // 导航与容器
  openDeeplink(schema: string): Promise<void>;
  openExternal(url: string): void;
  close(): void;
  // 分享 / 社交回流
  share(p: SharePayload): Promise<ShareResult>;
  openProfile?(externalUserId: string): void;
  // 容器 UI 与主题
  setTitle?(t: string): void;
  toast?(msg: string): void;
  onThemeChange(cb: (theme: Theme) => void): void;
  // 存储 / 埋点 / 生命周期
  kvGet(k: string): Promise<string | null>;
  kvSet(k: string, v: string): Promise<void>;
  track(event: string, props?: Record<string, unknown>): void;
  onAppState(cb: (s: AppState) => void): void;
}

// 标准错误码：UNSUPPORTED / UNAUTHORIZED / PERMISSION_DENIED / TIMEOUT / BRIDGE_MISSING
export type HostErrorCode =
  | 'UNSUPPORTED' | 'UNAUTHORIZED' | 'PERMISSION_DENIED' | 'TIMEOUT' | 'BRIDGE_MISSING';

export class HostError extends Error {
  code: HostErrorCode;
  constructor(code: HostErrorCode, message?: string) {
    super(message || code);
    this.name = 'HostError';
    this.code = code;
  }
}

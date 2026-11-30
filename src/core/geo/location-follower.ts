// LocationFollower：经 HostPort 订阅宿主定位，做精度门限 + 经纬度域平滑 + 漂移抑制。
// 不依赖任何宿主 SDK；输出可信、平滑后的 GeoFix，由外壳转局部坐标并移动“我”。
import type { HostPort, GeoFix } from '../../host';

export type FollowStatusKind = 'weak' | 'ok';
export interface FollowStatus { kind: FollowStatusKind; accuracyM: number; }

export interface FollowerOptions {
  maxAccuracyM?: number;  // 常规精度门限（默认 70m）
  initialGraceM?: number; // 首个 fix 放宽门限（默认 120m，尽快出位置）
  maxJumpM?: number;      // 相邻可信点最大合理跳变（默认 80m）
  minIntervalMs?: number; // 输出最小间隔（默认 1200ms，防抖）
}

interface Smooth { lng: number; lat: number; accuracyM: number; }

export class LocationFollower {
  private unwatch: (() => void) | null = null;
  private smoothed: Smooth | null = null;
  private lastOutTs = 0;
  constructor(private host: HostPort, private opts: FollowerOptions = {}) {}

  get active(): boolean { return this.unwatch !== null; }

  async start(onFix: (f: GeoFix) => void, onStatus?: (s: FollowStatus) => void): Promise<boolean> {
    if (this.unwatch) return true;
    const granted = await this.host.requestLocationPermission();
    if (!granted) return false;
    this.smoothed = null; this.lastOutTs = 0;
    this.unwatch = this.host.watchLocation((f) => this.handle(f, onFix, onStatus));
    return true;
  }

  stop(): void {
    if (this.unwatch) this.unwatch();
    this.unwatch = null; this.smoothed = null;
  }

  private handle(f: GeoFix, onFix: (f: GeoFix) => void, onStatus?: (s: FollowStatus) => void): void {
    const maxAcc = this.opts.maxAccuracyM ?? 70;
    const grace = this.opts.initialGraceM ?? 120;
    const maxJump = this.opts.maxJumpM ?? 80;
    const minInterval = this.opts.minIntervalMs ?? 1200;
    const isFirst = this.smoothed === null;
    if (!(f.accuracyM > 0 && f.accuracyM <= (isFirst ? grace : maxAcc))) {
      onStatus?.({ kind: 'weak', accuracyM: f.accuracyM });
      return;
    }
    if (isFirst) {
      this.smoothed = { lng: f.lng, lat: f.lat, accuracyM: f.accuracyM };
    } else {
      const prev = this.smoothed as Smooth;
      const jump = haversineM(prev.lng, prev.lat, f.lng, f.lat);
      if (jump > Math.max(maxJump, f.accuracyM * 1.5)) {
        onStatus?.({ kind: 'weak', accuracyM: f.accuracyM });
        return;
      }
      // 指数平滑：精度越高 α 越大
      const alpha = Math.min(0.9, Math.max(0.2, 12 / (f.accuracyM + 12)));
      this.smoothed = {
        lng: prev.lng + (f.lng - prev.lng) * alpha,
        lat: prev.lat + (f.lat - prev.lat) * alpha,
        accuracyM: f.accuracyM,
      };
    }
    const s = this.smoothed as Smooth;
    onStatus?.({ kind: 'ok', accuracyM: f.accuracyM });
    const now = Date.now();
    if (this.lastOutTs === 0 || now - this.lastOutTs >= minInterval) {
      this.lastOutTs = now;
      onFix({ ...f, lng: s.lng, lat: s.lat, accuracyM: s.accuracyM });
    }
  }
}

/** 两点球面距离（米），用于漂移判定。 */
export function haversineM(lng1: number, lat1: number, lng2: number, lat2: number): number {
  const R = 6371000;
  const dLat = (lat2 - lat1) * Math.PI / 180;
  const dLng = (lng2 - lng1) * Math.PI / 180;
  const g = Math.PI / 180;
  const a = Math.sin(dLat / 2) ** 2 +
    Math.cos(lat1 * g) * Math.cos(lat2 * g) * Math.sin(dLng / 2) ** 2;
  return 2 * R * Math.asin(Math.sqrt(a));
}

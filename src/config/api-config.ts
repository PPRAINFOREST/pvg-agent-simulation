// 后端地址解析：真机（Capacitor）用 Mac 热点 IP；浏览器用 localhost。
import { Capacitor } from '@capacitor/core';

// 现场把这里改成 Mac 在 iPhone 热点下的 IP（ipconfig getifaddr en0）
const NATIVE_BASE_URL = 'http://172.20.10.9:8000';

export const API_MODE: 'mock' | 'http' = 'http';

export function apiBaseURL(): string {
  try {
    if (Capacitor.isNativePlatform()) return NATIVE_BASE_URL;
  } catch { /* ignore */ }
  return 'http://localhost:8000';
}

export function wsURLFrom(base: string): string {
  return base.replace(/^http/, 'ws') + '/ws';
}

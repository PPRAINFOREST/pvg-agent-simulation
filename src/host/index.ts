import type { HostPort } from './types';
import { Capacitor } from '@capacitor/core';
import { MockHost } from './mock-host';
import { WebHost } from './web-host';
import { CapacitorHost } from './capacitor-host';
import { CtripHost } from './ctrip-host';

// 运行时探测环境，返回对应宿主实现。
export function createHost(): HostPort {
  // 显式注入优先（iframe / npm 组件 / 测试）
  const injected = (globalThis as { __HOST__?: HostPort }).__HOST__;
  if (injected && typeof injected.meta === 'function') return injected;

  // Capacitor 原生壳
  try {
    if (Capacitor.isNativePlatform()) return new CapacitorHost();
  } catch { /* ignore */ }

  // 携程 JSBridge（本期探测不到，留作未来）
  if ((globalThis as Record<string, unknown>).__CTRIP_BRIDGE__) return new CtripHost();

  // 浏览器 / PWA
  if (typeof window !== 'undefined' && typeof document !== 'undefined') return new WebHost();
  return new MockHost();
}

export * from './types';

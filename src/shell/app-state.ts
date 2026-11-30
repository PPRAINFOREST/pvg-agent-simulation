// 全局 UI 状态（与地图/服务无关的纯界面状态）。
import type { FruitId } from '../core/avatars/fruit-skins';

export type ViewKind = 'overview' | 't2';

export interface Me { x: number; y: number; }

export class AppState {
  view: ViewKind = 't2';
  floor = 'L2';
  shard = 'zh-CN';
  scale = 1200;
  cat: string | null = null;
  me: Me = { x: -380, y: -70 };
  myFruit: FruitId | null = null;
  heading: number | null = null;   // 世界罗盘航向（度，北=0、顺时针）
  queueLevel: Record<string, string> = { imm: 'green', customs: 'green' };
  route: unknown = null;

  t(zh: string, en: string): string {
    return this.shard === 'zh-CN' ? zh : en;
  }
}

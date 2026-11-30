// 地图叠加层：真人标记、气泡、步行路线、放置“我”。
import type { ShellContext } from './types';
import type { PoiDef } from '../config/venue.types';
import { el } from './dom';
import { toast } from './toast';
import { makeFruitEl } from '../core/avatars/fruit-marker';
import { fruitForSeed } from '../core/avatars/fruit-skins';
import type { FruitId } from '../core/avatars/fruit-skins';

interface LngLatLike { lng: number; lat: number; }
interface DemoFriend { x: number; y: number; fruit: FruitId; name: string; }

export class OverlayController {
  private demoFriends: DemoFriend[] = [];
  private demoTimer: ReturnType<typeof setInterval> | null = null;
  constructor(private ctx: ShellContext) {}

  get demoActive(): boolean { return this.demoFriends.length > 0; }

  renderHumans(): void {
    const { map, social, state, venue } = this.ctx;
    map.clearHumans();
    if (state.view !== 't2' || state.floor !== 'L2') return;
    const R = venue.geo.nearbyRadiusM;
    social.getSnapshot().nearby
      .filter((h) => Math.hypot(h.x - state.me.x, h.y - state.me.y) <= R)
      .forEach((h) => {
        map.addHumanMarker(h.x, h.y, makeFruitEl({
          fruit: h.fruit ?? fruitForSeed(h.id),
          name: h.name, blink: true,
        }));
      });
    // 演示好友（工作人员后台投放，纯前端）
    this.demoFriends.forEach((d) => {
      map.addHumanMarker(d.x, d.y, makeFruitEl({ fruit: d.fruit, name: d.name, blink: true }));
    });
    // 自己：世界航向转屏幕系（减 bearing）；无航向则隐藏方向锥
    const coneDeg = state.heading != null ? state.heading - map.getBearing() : null;
    map.addHumanMarker(state.me.x, state.me.y, makeFruitEl({
      fruit: state.myFruit ?? 'strawberry',
      name: state.t('我', 'Me'), me: true, blink: true,
      headingDeg: coneDeg,
      tap: () => this.ctx.wardrobe.open(),
    }));
  }

  addBubble(x: number, y: number, name: string, text: string, npc: boolean): void {
    const d = el('<div class="bb' + (npc ? ' npc' : '') + '"><div class="who">' +
      name + '</div>' + text + '</div>', 'bubble-marker');
    this.ctx.map.addBubbleMarker(x, y, d);
  }

  showRoute(to: PoiDef): void {
    const { state, map } = this.ctx;
    const way: Array<[number, number]> = [
      [state.me.x, state.me.y],
      [state.me.x, -150],
      [to.x, -150],
      [to.x, to.y],
    ];
    map.setRoute(way);
    state.route = to;
    setTimeout(() => {
      if (state.route === to) { map.clearRoute(); state.route = null; }
    }, 26000);
  }

  /** 安静移动「我」到局部坐标（GPS 跟随用）：clamp 到楼层 bounds、按位移推算航向、不弹 toast。 */
  moveMeQuiet(x: number, y: number): void {
    const { state, map, social, venue } = this.ctx;
    if (state.view !== 't2') return;
    const term = venue.terminals[map.terminal];
    const b = term.floors[state.floor].bounds;
    let cx = x, cy = y;
    if (b) {
      cx = Math.min(b.maxX, Math.max(b.minX, x));
      cy = Math.min(b.maxY, Math.max(b.minY, y));
    }
    const dx = cx - state.me.x, dy = cy - state.me.y;
    if (Math.hypot(dx, dy) >= 1.2) {
      state.heading = Math.atan2(dx, dy) * 180 / Math.PI; // 北=0、顺时针
    }
    state.me = { x: cx, y: cy };
    social.setMe(cx, cy);
    map.setMe(cx, cy);
    this.renderHumans();
  }

  /** 手动放置：成功返回 true；点在楼层范围外提示并返回 false。 */
  placeMe(p: LngLatLike): boolean {
    const { state, map, social, venue } = this.ctx;
    if (state.view !== 't2') return false;
    const [x, y] = map.inverseLocal(p.lng, p.lat);
    const term = venue.terminals[map.terminal];
    const b = term.floors[state.floor].bounds;
    if (b && (x < b.minX || x > b.maxX || y < b.minY || y > b.maxY)) {
      toast(state.t('请点在 T2 楼层范围内', 'Tap inside the T2 floor'));
      return false;
    }
    state.me = { x, y };
    state.heading = null; // 手动落点朝向未知，隐藏方向锥直到移动
    social.setMe(x, y);
    map.setMe(x, y);
    this.renderHumans();
    toast(state.t('已把“我的位置”放在这里', 'Location set'));
    return true;
  }

  /** 投放 2 个模拟好友（在我附近、不同水果、轻微游走）；再次调用则清除。返回当前是否处于投放状态。 */
  toggleDemoFriends(): boolean {
    if (this.demoFriends.length) { this.clearDemoFriends(); return false; }
    const { state } = this.ctx;
    const all: FruitId[] = ['strawberry', 'watermelon', 'orange', 'grape', 'peach', 'pineapple'];
    const pool = all.filter((f) => f !== (state.myFruit ?? 'strawberry'));
    const names = ['Lina', 'Kai'];
    this.demoFriends = [0, 1].map((i) => {
      const ang = Math.random() * Math.PI * 2;
      const r = 55 + i * 42;
      return {
        x: state.me.x + Math.cos(ang) * r,
        y: state.me.y + Math.sin(ang) * r,
        fruit: pool[(i * 2 + ((Math.random() * pool.length) | 0)) % pool.length],
        name: names[i],
      };
    });
    this.demoTimer = setInterval(() => this.wanderDemo(), 2200);
    this.renderHumans();
    return true;
  }

  private wanderDemo(): void {
    const { state, venue, map } = this.ctx;
    const term = venue.terminals[map.terminal];
    const b = term.floors[state.floor].bounds;
    this.demoFriends.forEach((d) => {
      d.x += (Math.random() * 2 - 1) * 7;
      d.y += (Math.random() * 2 - 1) * 7;
      if (b) {
        d.x = Math.min(b.maxX, Math.max(b.minX, d.x));
        d.y = Math.min(b.maxY, Math.max(b.minY, d.y));
      }
    });
    this.renderHumans();
  }

  clearDemoFriends(): void {
    this.demoFriends = [];
    if (this.demoTimer) { clearInterval(this.demoTimer); this.demoTimer = null; }
    this.renderHumans();
  }
}

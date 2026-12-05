// MockApi：离线可跑的 ApiClient 实现。数据取自 pvgVenue + mock-data；Realtime 用定时器模拟推送。
import type { ApiClient, RealtimeClient, RealtimeHandlers, ViewSubscription } from './client';
import type {
  VenueMetaDto, FloorGeoDto, GeoFeatureDto, PoiDto, ServicePointDto, RouteDto,
  ChannelDto, MessageDto, Page, FriendDto, DmDto, NearbyUserDto, AiAskReq, AiAnswerDto,
} from './types';
import { MOCK_FRIENDS, MOCK_AI, MOCK_CHATTER, MOCK_DM_REPLIES } from './mock-data';
import { pvgVenue } from '../../config/pvg-venue';
import type { FloorDef } from '../../config/venue.types';
import { SEED_HUMANS } from '../social/social-data';
import { NPC_NAMES, NPC_COLORS } from '../i18n/strings';

const DEG = Math.PI / 180;
const clamp = (v: number, a: number, b: number) => Math.max(a, Math.min(b, v));
const pick = <T,>(arr: T[]): T => arr[Math.floor(Math.random() * arr.length)];

// 局部米坐标 → 经纬度（楼层局部坐标，需叠加 terminal localOrigin）
function makeProjector(origin: [number, number], localOrigin: [number, number]) {
  const mlat = 111320;
  const mlng = 111320 * Math.cos(origin[1] * DEG);
  return {
    lnglat(x: number, y: number): [number, number] {
      return [
        origin[0] + (localOrigin[0] + x) / mlng,
        origin[1] + (localOrigin[1] + y) / mlat,
      ];
    },
  };
}
function rectRing(
  x: number, y: number, w: number, h: number,
  origin: [number, number], localOrigin: [number, number],
): [number, number][] {
  const p = makeProjector(origin, localOrigin);
  return [
    p.lnglat(x - w / 2, y - h / 2), p.lnglat(x + w / 2, y - h / 2),
    p.lnglat(x + w / 2, y + h / 2), p.lnglat(x - w / 2, y + h / 2),
    p.lnglat(x - w / 2, y - h / 2),
  ];
}

const delay = (ms: number) => new Promise<void>((r) => setTimeout(r, ms));
const ME: { id: string; name: string; avatar: string } = { id: 'me', name: '我', avatar: '#0E7490' };

class MockRealtime implements RealtimeClient {
  private view: ViewSubscription = { terminal: 'T2', floor: 'L2' };
  private queueTimer: ReturnType<typeof setInterval> | null = null;
  private chatterTimer: ReturnType<typeof setInterval> | null = null;
  private firstChatter: ReturnType<typeof setTimeout> | null = null;
  private dmTimers: ReturnType<typeof setTimeout>[] = [];
  private shard = 'zh-CN';
  private me = { x: -380, y: -70 };
  private lastPost = 0;

  private h: RealtimeHandlers;
  constructor(h: RealtimeHandlers, private owner: () => MockApi) { this.h = h; }
  setHandlers(h: RealtimeHandlers): void { this.h = h; }
  emitFriendUpdate(friends: FriendDto[]): void { this.h.onFriendUpdate?.(friends); }

  async connect(_token: string, shard: string): Promise<void> {
    this.shard = shard || 'zh-CN';
    this.owner().setActiveShard(this.shard);
    this.h.onOpen?.();
    this.queueTimer = setInterval(() => this.tick(), 2000);
    this.firstChatter = setTimeout(() => this.chatterTick(), 2600);
    this.chatterTimer = setInterval(() => this.chatterTick(), 5200);
    this.pushNearby();
  }

  /** 附近真人 presence（本服） */
  private pushNearby(): void {
    const humans = SEED_HUMANS[this.shard] || SEED_HUMANS['zh-CN'];
    const users: NearbyUserDto[] = humans.map((h) => ({
      id: h.id, name: h.n, avatar: h.c, x: h.x, y: h.y, shard: this.shard,
    }));
    this.h.onNearby?.(users);
  }

  /** NPC 频道消息（双通道：near 带气泡坐标） */
  private chatterTick(): void {
    const shard = this.shard;
    const pool = MOCK_CHATTER[shard] || MOCK_CHATTER['zh-CN'];
    const near = Math.random() < 0.62;
    const body = pick(near ? pool.near : pool.far);
    const names = NPC_NAMES[shard] || NPC_NAMES['zh-CN'];
    const name = pick(names);
    const color = pick(NPC_COLORS);
    let x: number | undefined;
    let y: number | undefined;
    if (near) {
      const humans = SEED_HUMANS[shard] || SEED_HUMANS['zh-CN'];
      const nearbyH = humans.filter((h) => Math.hypot(h.x - this.me.x, h.y - this.me.y) < 120);
      const h = Math.random() < 0.4 && nearbyH.length ? pick(nearbyH) : pick(humans);
      x = h.x; y = h.y;
    }
    const m: MessageDto = {
      id: 'c' + Date.now(),
      channelId: this.view.terminal + '/' + this.view.floor,
      sender: { id: 'npc', name, avatar: color },
      body, createdAt: Date.now(), near, npc: true, x, y,
    };
    this.h.onChannelMessage?.(m);
  }

  private tick(): void {
    const floor = this.owner().getFloorSync(this.view.floor);
    if (!floor) return;
    floor.servicePoints.forEach((sp) => {
      const base = sp.lanes * 6;
      const length = Math.max(0, Math.round(base + (Math.random() - 0.4) * base));
      const p50 = Math.round((length / Math.max(1, sp.lanes)) * (3600 / sp.serviceRatePerHour));
      const level = length > sp.lanes * 10 ? 'red' : length > sp.lanes * 5 ? 'amber' : 'green';
      this.h.onQueue?.({ servicePointId: sp.id, length, p50, p90: Math.round(p50 * 1.6), level });
    });
  }

  setView(v: ViewSubscription): void { this.view = v; }
  sendLocation(_loc: unknown): void { /* mock：不回推 */ }
  updateMe(x: number, y: number): void { this.me = { x, y }; }
  joinChannel(_id: string): void {}
  leaveChannel(_id: string): void {}

  postChannelMessage(channelId: string, body: string): void {
    const now = Date.now();
    if (now - this.lastPost < 5000) { this.h.onError?.('cooldown', '消息冷却中（5 秒）'); return; }
    this.lastPost = now;
    this.h.onChannelMessage?.({
      id: 'm' + now, channelId, sender: ME, body, createdAt: now,
      near: true, npc: false, x: this.me.x, y: this.me.y,
    });
  }

  sendDm(toUser: string, body: string): void {
    const now = Date.now();
    this.h.onDm?.({ id: 'd' + now, fromUser: 'me', toUser, body, createdAt: now });
    const t = setTimeout(() => {
      const f = this.owner().friendById(toUser);
      const fshard = f?.shard || 'zh-CN';
      const replies = MOCK_DM_REPLIES[fshard] || MOCK_DM_REPLIES['zh-CN'];
      this.h.onDm?.({
        id: 'dr' + Date.now(), fromUser: toUser, toUser: 'me',
        body: pick(replies), createdAt: Date.now(),
      });
    }, 1100 + Math.random() * 900);
    this.dmTimers.push(t);
  }

  queryPresence(_cell?: string): void {}
  queryFocus(_walkerId: number): void {}

  disconnect(): void {
    if (this.queueTimer) clearInterval(this.queueTimer);
    if (this.chatterTimer) clearInterval(this.chatterTimer);
    if (this.firstChatter) clearTimeout(this.firstChatter);
    this.dmTimers.forEach((t) => clearTimeout(t));
    this.dmTimers = [];
    this.queueTimer = null; this.chatterTimer = null; this.firstChatter = null;
    this.h.onClose?.();
  }
}

export class MockApi implements ApiClient {
  realtime: RealtimeClient;
  private friends: FriendDto[] = MOCK_FRIENDS.map((f) => ({ ...f }));
  private channelMessages = new Map<string, MessageDto[]>();
  private dms: DmDto[] = [];
  activeShard = 'zh-CN';

  constructor(handlers: RealtimeHandlers = {}) {
    this.realtime = new MockRealtime(handlers, () => this);
  }

  setActiveShard(s: string): void { this.activeShard = s; }
  setRealtimeHandlers(h: RealtimeHandlers): void { (this.realtime as MockRealtime).setHandlers(h); }

  async register(name: string, shard: string) {
    await delay(80);
    const user = { id: 'me', name: name || '我', avatar: '#0E7490', shard };
    return { token: 'mock-token', user };
  }
  setToken(_t: string): void { /* mock no-op */ }
  async setMyFruit(_fruit: string): Promise<void> { /* mock no-op：本地换装已即时生效 */ }
  friendById(id: string): FriendDto | undefined { return this.friends.find((f) => f.id === id); }

  private findHuman(id: string): { h: { n: string; c: string }; shard: string } | null {
    const inActive = (SEED_HUMANS[this.activeShard] || []).find((h) => h.id === id);
    if (inActive) return { h: inActive, shard: this.activeShard };
    for (const [shard, list] of Object.entries(SEED_HUMANS)) {
      const h = list.find((x) => x.id === id);
      if (h) return { h, shard };
    }
    return null;
  }

  getFloorSync(level: string): FloorDef | undefined {
    return pvgVenue.terminals.T2.floors[level];
  }

  async getVenueMeta(): Promise<VenueMetaDto> {
    await delay(120);
    return {
      id: pvgVenue.id,
      name: pvgVenue.name,
      terminals: pvgVenue.terminalOrder.map((id) => {
        const tm = pvgVenue.terminals[id];
        return {
          id: tm.id,
          name: tm.name,
          floors: Object.keys(tm.floors).map((lv) => ({
            level: lv, name: tm.floors[lv].name, lod: tm.floors[lv].lod,
          })),
        };
      }),
    };
  }

  async getFloorGeo(id: string): Promise<FloorGeoDto> {
    await delay(100);
    const level = id.split('/').pop() || 'L2';
    const tm = pvgVenue.terminals.T2;
    const f = tm.floors[level];
    if (!f) throw new Error('floor not found: ' + id);
    const zones: GeoFeatureDto[] = f.zones.map((z) => ({
      type: 'Feature',
      geometry: { type: 'Polygon', coordinates: [rectRing(z.x, z.y, z.w, z.h, pvgVenue.origin, tm.localOrigin)] },
      properties: { id: z.id, kind: z.kind, color: z.color },
    }));
    const pois: PoiDto[] = f.pois.map((p) => ({
      id: p.id, category: p.category, name: p.name, x: p.x, y: p.y, tall: p.tall,
    }));
    const servicePoints: ServicePointDto[] = f.servicePoints.map((s) => {
      const length = s.lanes * 4;
      const p50 = Math.round(4 * (3600 / s.serviceRatePerHour));
      return {
        id: s.id, name: s.name, x: s.x, y: s.y, lanes: s.lanes,
        length, p50, p90: Math.round(p50 * 1.6), level: 'green',
      };
    });
    return { level, zones, pois, servicePoints };
  }

  async searchPois(q: { floor?: string; category?: string; keyword?: string }): Promise<PoiDto[]> {
    await delay(80);
    const kw = q.keyword?.toLowerCase();
    const out: PoiDto[] = [];
    pvgVenue.terminalOrder.forEach((tid) => {
      const tm = pvgVenue.terminals[tid];
      Object.keys(tm.floors).forEach((lv) => {
        if (q.floor && lv !== q.floor) return;
        tm.floors[lv].pois.forEach((p) => {
          if (q.category && p.category !== q.category) return;
          if (kw && !p.name.zh.includes(q.keyword as string) && !p.name.en.toLowerCase().includes(kw)) return;
          out.push({ id: p.id, category: p.category, name: p.name, x: p.x, y: p.y, tall: p.tall });
        });
      });
    });
    return out;
  }

  async getRoute(req: { from: [number, number]; to: [number, number]; floor: string }): Promise<RouteDto> {
    await delay(100);
    const [fx, fy] = req.from;
    const [tx, ty] = req.to;
    const way: [number, number][] = [req.from, [tx, fy], req.to];
    const dist = Math.abs(tx - fx) + Math.abs(ty - fy);
    return { segments: [{ floor: req.floor, mode: 'walk', way }], totalSec: Math.round(dist / 1.3) };
  }

  async getServicePoints(floor: string): Promise<ServicePointDto[]> {
    return (await this.getFloorGeo(floor)).servicePoints;
  }

  async getChannels(_q: { terminal?: string; floor?: string }): Promise<ChannelDto[]> {
    await delay(60);
    return pvgVenue.terminalOrder.flatMap((tid) => {
      const tm = pvgVenue.terminals[tid];
      return Object.keys(tm.floors).map((lv) => ({
        id: tid + '/' + lv,
        title: { zh: tid + ' · ' + lv + ' 大厅频道', en: tid + ' · ' + lv + ' Hall' },
        floor: lv,
      }));
    });
  }

  async getChannelMessages(id: string): Promise<Page<MessageDto>> {
    await delay(60);
    return { items: this.channelMessages.get(id) || [] };
  }

  async postChannelMessage(id: string, body: string): Promise<MessageDto> {
    const m: MessageDto = {
      id: 'm' + Date.now(), channelId: id, sender: ME, body, createdAt: Date.now(),
    };
    const arr = this.channelMessages.get(id) || [];
    arr.push(m);
    this.channelMessages.set(id, arr);
    return m;
  }

  async getFriends(): Promise<FriendDto[]> {
    await delay(80);
    return this.friends.map((f) => ({ ...f }));
  }
  async friendRequest(toUserId: string): Promise<void> {
    await delay(60);
    if (this.friends.some((f) => f.id === toUserId)) return;
    const found = this.findHuman(toUserId);
    if (found) {
      this.friends.push({
        id: toUserId, name: found.h.n, avatar: found.h.c,
        shard: found.shard, online: true,
      });
      (this.realtime as MockRealtime).emitFriendUpdate(this.friends.map((f) => ({ ...f })));
    }
  }
  async friendAccept(_requestId: string): Promise<void> { await delay(60); }

  async sendDm(toUser: string, body: string): Promise<DmDto> {
    await delay(60);
    const d: DmDto = { id: 'd' + Date.now(), fromUser: 'me', toUser: toUser, body, createdAt: Date.now() };
    this.dms.push(d);
    return d;
  }
  async getDmHistory(userId: string): Promise<Page<DmDto>> {
    await delay(60);
    return { items: this.dms.filter((d) => d.toUser === userId || d.fromUser === userId) };
  }

  async askAi(req: AiAskReq): Promise<AiAnswerDto> {
    await delay(500);
    const canned = MOCK_AI[req.shard] || MOCK_AI['zh-CN'];
    const qn = req.question;
    const key: 'sim' | 'tax' | 'pay' | 'trans' =
      /退税|tax/i.test(qn) ? 'tax'
      : /支付|pay|atm|钱/.test(qn) ? 'pay'
      : /交通|地铁|打车|downtown|metro/.test(qn) ? 'trans'
      : 'sim';
    return { answer: canned[key], sources: canned.sources, sessionId: req.sessionId || 's' + Date.now() };
  }
}

// SocialController：在场社交（频道 / 附近 presence / 好友 / 私信）状态与操作的单一管理者。
// 以 ApiClient（REST + Realtime）为唯一数据源：宿主通过 getSnapshot() 读取、onChange 重绘、onBubble 在地图浮现气泡。
// 后端 env（individuals/heat/queue）不在此入库，经构造回调透传给 MapController 消费。
import type { ApiClient } from '../api/client';
import type { RealtimeHandlers } from '../api/client';
import type {
  MessageDto, NearbyUserDto, FriendDto, FriendRequestDto, DmDto,
  NpcDto, HeatCellDto, QueueStateDto, FocusDetailDto,
} from '../api/types';

export interface SocialSnapshot {
  shard: string;
  connected: boolean;
  messages: MessageDto[];
  nearby: NearbyUserDto[];
  friends: FriendDto[];
  friendRequests: FriendRequestDto[];
  activeDm: string | null;
  dm: DmDto[];
  cooldown: number;
}

export interface MapBubble {
  x: number; y: number; name: string; body: string; npc: boolean;
}

export interface SocialControllerOptions {
  shard?: string;
  channelId?: string;
  token?: string;
  onChange?(): void;
  /** 握手回传账号（皮肤跟随账号、跨端一致）。 */
  onMe?(user: { fruit_skin?: string }): void;
  onBubble?(b: MapBubble): void;
  onError?(code: string, msg: string): void;
  // 后端 env 透传（→ MapController）
  onIndividuals?(floor: string, npcs: NpcDto[]): void;
  onHeat?(floor: string, cells: HeatCellDto[]): void;
  onQueue?(q: QueueStateDto): void;
  /** 焦点旅客详情（→ 详情卡片）。 */
  onFocusDetail?(d: FocusDetailDto): void;
}

const KEEP_MESSAGES = 200;
const RENDER_MESSAGES = 60;
const COOLDOWN_SEC = 5;
const DEFAULT_TOKEN = 'mock-token';

export class SocialController {
  private shard: string;
  private channelId: string;
  private token: string;
  private connected = false;
  private connectPromise: Promise<void> | null = null;
  private messagesByShard: Record<string, MessageDto[]> = {};
  private nearby: NearbyUserDto[] = [];
  private friends: FriendDto[] = [];
  private friendRequests: FriendRequestDto[] = [];
  private dmThreads: Record<string, DmDto[]> = {};
  private activeDm: string | null = null;
  private cooldown = 0;
  private me = { x: -380, y: -70 };
  private cdTimer: ReturnType<typeof setInterval> | null = null;
  private readonly onChange: () => void;
  private readonly onMe: (user: { fruit_skin?: string }) => void;
  private readonly onBubble: (b: MapBubble) => void;
  private readonly onError: (code: string, msg: string) => void;
  private readonly onEnvIndividuals: (floor: string, npcs: NpcDto[]) => void;
  private readonly onEnvHeat: (floor: string, cells: HeatCellDto[]) => void;
  private readonly onEnvQueue: (q: QueueStateDto) => void;
  private readonly onFocusDetail: (d: FocusDetailDto) => void;

  constructor(private readonly api: ApiClient, options: SocialControllerOptions = {}) {
    this.shard = options.shard || 'zh-CN';
    this.channelId = options.channelId || 'T2/L2';
    this.token = options.token || DEFAULT_TOKEN;
    this.onChange = options.onChange || (() => {});
    this.onMe = options.onMe || (() => {});
    this.onBubble = options.onBubble || (() => {});
    this.onError = options.onError || (() => {});
    this.onEnvIndividuals = options.onIndividuals || (() => {});
    this.onEnvHeat = options.onHeat || (() => {});
    this.onEnvQueue = options.onQueue || (() => {});
    this.onFocusDetail = options.onFocusDetail || (() => {});
    this.api.setRealtimeHandlers(this.buildHandlers());
    this.cdTimer = setInterval(() => this.tickCooldown(), 1000);
  }

  private buildHandlers(): RealtimeHandlers {
    return {
      onOpen: () => { this.connected = true; this.onChange(); },
      onMe: (u) => this.onMe(u),
      onClose: () => { this.connected = false; this.onChange(); },
      onChannelMessage: (m: MessageDto) => this.handleMessage(m),
      onNearby: (users: NearbyUserDto[]) => { this.nearby = users; this.onChange(); },
      onLeave: (userId: string) => {
        this.nearby = this.nearby.filter((u) => u.id !== userId);
        this.onChange();
      },
      onDm: (dm: DmDto) => this.handleDm(dm),
      onIndividuals: (f: string, n: NpcDto[]) => this.onEnvIndividuals(f, n),
      onHeat: (f: string, c: HeatCellDto[]) => this.onEnvHeat(f, c),
      onQueue: (q: QueueStateDto) => this.onEnvQueue(q),
      onFocusDetail: (d: FocusDetailDto) => this.onFocusDetail(d),
      onFriendRequest: (req: FriendRequestDto) => {
        if (!this.friendRequests.some((r) => r.requestId === req.requestId)) {
          this.friendRequests.push(req);
          this.onChange();
        }
      },
      onFriendUpdate: (friends: FriendDto[]) => { this.friends = friends; this.onChange(); },
      onError: (code: string, msg: string) => this.onError(code, msg),
    };
  }

  /** 进入主界面后连接（引导页期间不连），上报初始位置并加入楼层频道。 */
  async connect(shard?: string, token?: string): Promise<void> {
    if (shard) this.shard = shard;
    if (token) this.token = token;
    if (this.connected) return;
    if (this.connectPromise) return this.connectPromise;
    this.connectPromise = this.api.realtime.connect(this.token, this.shard)
      .then(async () => {
        // 连接前的 updateMe 因 WS 未开会被丢弃；连上后补报初始位置，后端 individuals 以「我」为中心裁剪
        this.api.realtime.updateMe(this.me.x, this.me.y);
        this.api.realtime.joinChannel(this.channelId);
        this.friends = await this.api.getFriends();
        this.onChange();
      })
      .finally(() => { this.connectPromise = null; });
    return this.connectPromise;
  }

  /** 切换语言服：断开后以新 shard 重连；各 shard 消息独立保留。 */
  async setShard(shard: string): Promise<void> {
    if (shard === this.shard) return;
    this.shard = shard;
    if (!this.connected) return;
    this.api.realtime.disconnect();
    await this.connect();
  }

  disconnect(): void {
    if (this.connected) this.api.realtime.disconnect();
  }

  setChannel(channelId: string): void { this.channelId = channelId; }

  setMe(x: number, y: number): void {
    this.me = { x, y };
    this.api.realtime.updateMe(x, y);
  }

  /* ----- 频道消息 ----- */

  private handleMessage(m: MessageDto): void {
    let list = this.messagesByShard[this.shard];
    if (!list) { list = []; this.messagesByShard[this.shard] = list; }
    if (list.some((x) => x.id === m.id)) return;
    list.push(m);
    if (list.length > KEEP_MESSAGES) list.splice(0, list.length - KEEP_MESSAGES);
    this.onChange();
    if (m.near && m.x !== undefined && m.y !== undefined) {
      this.onBubble({ x: m.x, y: m.y, name: m.sender.name, body: m.body, npc: !!m.npc });
    }
  }

  sendChannel(raw: string): void {
    const body = raw.trim();
    if (!body || this.cooldown > 0) return;
    this.api.realtime.updateMe(this.me.x, this.me.y);
    this.api.realtime.postChannelMessage(this.channelId, body);
    this.cooldown = COOLDOWN_SEC;
    this.onChange();
  }

  private tickCooldown(): void {
    if (this.cooldown <= 0) return;
    this.cooldown -= 1;
    if (this.cooldown === 0) this.onChange();
  }

  /* ----- 好友 ----- */

  async addFriend(userId: string): Promise<void> {
    if (this.friends.some((f) => f.id === userId)) return;
    await this.api.friendRequest(userId);
  }

  async acceptFriendRequest(requestId: string): Promise<void> {
    await this.api.friendAccept(requestId);
    this.friendRequests = this.friendRequests.filter((r) => r.requestId !== requestId);
    this.friends = await this.api.getFriends();
    this.onChange();
  }

  dismissFriendRequest(requestId: string): void {
    this.friendRequests = this.friendRequests.filter((r) => r.requestId !== requestId);
    this.onChange();
  }

  /* ----- 私信（可跨服） ----- */

  async openDm(userId: string): Promise<void> {
    this.activeDm = userId;
    if (!this.dmThreads[userId]) {
      const page = await this.api.getDmHistory(userId);
      this.dmThreads[userId] = page.items;
    }
    this.onChange();
  }

  closeDm(): void {
    this.activeDm = null;
    this.onChange();
  }

  sendDm(raw: string): void {
    if (!this.activeDm) return;
    const body = raw.trim();
    if (!body) return;
    this.api.realtime.sendDm(this.activeDm, body);
  }

  private handleDm(dm: DmDto): void {
    const peer = dm.fromUser === 'me' ? dm.toUser : dm.fromUser;
    let thread = this.dmThreads[peer];
    if (!thread) { thread = []; this.dmThreads[peer] = thread; }
    if (thread.some((x) => x.id === dm.id)) return;
    thread.push(dm);
    if (peer === this.activeDm) this.onChange();
  }

  /* ----- 快照 ----- */

  getSnapshot(): SocialSnapshot {
    const all = this.messagesByShard[this.shard] || [];
    return {
      shard: this.shard,
      connected: this.connected,
      messages: all.slice(-RENDER_MESSAGES),
      nearby: this.nearby.slice(),
      friends: this.friends.slice(),
      friendRequests: this.friendRequests.slice(),
      activeDm: this.activeDm,
      dm: this.activeDm ? (this.dmThreads[this.activeDm] || []).slice() : [],
      cooldown: this.cooldown,
    };
  }

  dispose(): void {
    if (this.cdTimer) clearInterval(this.cdTimer);
    this.cdTimer = null;
    this.disconnect();
  }
}

// ApiClient：前端内核依赖的后端出口。REST（async）+ Realtime（WS 封装）。
import type {
  VenueMetaDto, FloorGeoDto, PoiDto, RouteDto, ServicePointDto,
  ChannelDto, MessageDto, Page, FriendDto, FriendRequestDto, DmDto, NearbyUserDto, BubbleDto,
  HeatCellDto, NpcDto, QueueStateDto, AiAskReq, AiAnswerDto, FocusDetailDto,
} from './types';

export interface RealtimeHandlers {
  onOpen?(): void;
  onClose?(): void;
  /** 握手成功后回传当前账号（含 fruit_skin），用于皮肤跟随账号 */
  onMe?(user: AuthUser): void;
  onHeat?(floor: string, cells: HeatCellDto[]): void;
  onIndividuals?(floor: string, npcs: NpcDto[]): void;
  onQueue?(q: QueueStateDto): void;
  onNearby?(users: NearbyUserDto[]): void;
  onLeave?(userId: string): void;
  onBubble?(b: BubbleDto): void;
  onChannelMessage?(m: MessageDto): void;
  onDm?(m: DmDto): void;
  onFriendRequest?(req: FriendRequestDto): void;
  onFriendUpdate?(friends: FriendDto[]): void;
  onFocusDetail?(d: FocusDetailDto): void;
  onError?(code: string, msg: string): void;
}

export interface ViewSubscription { terminal: string; floor: string; cell?: string; }
export interface LocationUpdate {
  terminal: string; floor: string; lng: number; lat: number; source: string;
}

export interface RealtimeClient {
  connect(token: string, shard: string): Promise<void>;
  setView(v: ViewSubscription): void;
  sendLocation(loc: LocationUpdate): void;
  /** 上报「我」的局部米坐标（用于附近气泡；Http 实现转 location.update） */
  updateMe(x: number, y: number): void;
  joinChannel(channelId: string): void;
  leaveChannel(channelId: string): void;
  postChannelMessage(channelId: string, body: string): void;
  sendDm(toUser: string, body: string): void;
  queryPresence(cell?: string): void;
  /** 查询焦点旅客的经历与当前决策（focus.detail 回传）。 */
  queryFocus(walkerId: number): void;
  disconnect(): void;
}

export interface AuthUser { id: string; name: string; avatar: string; shard: string; fruit_skin?: string; }

export interface ApiClient {
  // 鉴权
  register(name: string, shard: string): Promise<{ token: string; user: AuthUser }>;
  setToken?(token: string): void;
  /** 更换「我」的水果皮肤（跟随账号、跨服一致）。 */
  setMyFruit(fruit: string): Promise<void>;
  // 场所
  getVenueMeta(): Promise<VenueMetaDto>;
  getFloorGeo(id: string): Promise<FloorGeoDto>;
  searchPois(q: { floor?: string; category?: string; keyword?: string }): Promise<PoiDto[]>;
  getRoute(req: { from: [number, number]; to: [number, number]; floor: string }): Promise<RouteDto>;
  getServicePoints(floor: string): Promise<ServicePointDto[]>;
  // 频道
  getChannels(q: { terminal?: string; floor?: string }): Promise<ChannelDto[]>;
  getChannelMessages(id: string, before?: string): Promise<Page<MessageDto>>;
  postChannelMessage(id: string, body: string): Promise<MessageDto>;
  // 好友
  getFriends(): Promise<FriendDto[]>;
  friendRequest(toUserId: string): Promise<void>;
  friendAccept(requestId: string): Promise<void>;
  // 私信
  sendDm(toUser: string, body: string): Promise<DmDto>;
  getDmHistory(userId: string, before?: string): Promise<Page<DmDto>>;
  // AI
  askAi(req: AiAskReq): Promise<AiAnswerDto>;
  // 实时
  realtime: RealtimeClient;
  /** 延迟绑定/替换 Realtime 事件处理器（内核可在 api 创建后再接入控制器） */
  setRealtimeHandlers(h: RealtimeHandlers): void;
}

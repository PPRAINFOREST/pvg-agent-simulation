// API 契约 DTO（技术方案 10.2 REST、5.7 WS）。前端内核只依赖这些形状。

export type QueueLevel = 'green' | 'amber' | 'red';

export interface I18nName { zh: string; en: string; }

export interface Page<T> { items: T[]; next?: string; }

// ---- 场所 ----
export interface FloorNodeDto { level: string; name: I18nName; lod: number; }
export interface TerminalNodeDto { id: string; name: I18nName; floors: FloorNodeDto[]; }
export interface VenueMetaDto { id: string; name: I18nName; terminals: TerminalNodeDto[]; }

export interface GeoJsonGeometry { type: string; coordinates: unknown; }
export interface GeoFeatureDto {
  type: 'Feature';
  geometry: GeoJsonGeometry;
  properties: Record<string, unknown>;
}

export interface PoiDto {
  id: string; category: string; name: I18nName;
  x: number; y: number; tall?: boolean;
}

export interface ServicePointDto {
  id: string; name: I18nName; x: number; y: number; lanes: number;
  length: number; p50: number; p90: number; level: QueueLevel;
}

export interface FloorGeoDto {
  level: string;
  zones: GeoFeatureDto[];
  roads?: GeoFeatureDto[];
  pois: PoiDto[];
  servicePoints: ServicePointDto[];
}

export interface RouteSegmentDto { floor: string; mode: 'walk' | 'apm'; way: [number, number][]; }
export interface RouteDto { segments: RouteSegmentDto[]; totalSec: number; }

// ---- 频道 / 消息 ----
export interface ChannelDto { id: string; title: I18nName; floor: string; }
export interface SenderDto { id: string; name: string; avatar: string; fruit?: string; }
export interface MessageDto {
  id: string; channelId?: string; sender: SenderDto;
  body: string; createdAt: number; translated?: string;
  near?: boolean;   // 双通道：true=附近，以气泡浮现
  npc?: boolean;    // 是否 NPC（false=真人/我）
  x?: number; y?: number;  // 气泡局部坐标（near 时）
}

// ---- 好友 / 私信 ----
export interface FriendDto {
  id: string; name: string; avatar: string; shard: string;
  online: boolean; note?: string; fruit?: string;
}
export interface FriendRequestDto { requestId: string; from: SenderDto; }
export interface DmDto {
  id: string; fromUser: string; toUser: string;
  body: string; createdAt: number; translated?: string;
}

// ---- 附近真人 / 气泡 ----
export interface NearbyUserDto {
  id: string; name: string; avatar: string;
  x: number; y: number; shard: string;
  fruit?: string;
}
export interface BubbleDto {
  id: string; kind: 'human' | 'npc'; name: string;
  body: string; x: number; y: number; ttl: number;
}

// ---- 环境（WS 推送）----
export interface HeatCellDto { cell: string; density: number; }
export interface NpcDto {
  id: string; x: number; y: number; heading: number;
  q?: 0 | 1;         // 1=正在服务点/登机口排队（排队者由队列几何权威渲染，个体点跳过）
  kind?: string;
  archetype?: string;
  focus?: 0 | 1;      // 1=焦点旅客，关键决策由运行时大模型介入，独立图层渲染
  awaiting?: 0 | 1;   // 1=正在等待模型返回，原地停留
}
export interface QueueStateDto {
  servicePointId: string; length: number; p50: number; p90: number; level: QueueLevel;
}

// ---- 焦点旅客详情 ----
export interface FocusHistoryItemDto { tick: number; text: string; }
export interface FocusDetailDto {
  walkerId: number;
  archetype: string;
  name: I18nName | string;
  phase: string;
  awaiting: boolean;
  departure: number;
  needs?: Record<string, number> | null;
  history: FocusHistoryItemDto[];
}

// ---- AI ----
export interface AiAskReq {
  question: string; shard: string; floor: string; sessionId?: string;
}
export interface AiAnswerDto {
  answer: string; sources: string[]; poiCards?: PoiDto[];
  poiId?: string; queueP50?: number; queueP90?: number; sessionId: string;
}

// ---- WS 信封（5.7）----
export interface WsEnvelope<T = unknown> { type: string; payload: T; ts: number; v: 1; }

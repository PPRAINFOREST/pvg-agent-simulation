// 通用场所配置 schema（技术方案 3.8）。换场所只换本配置，内核不改。

export interface I18nText { zh: string; en: string; }

export interface CategoryDef {
  id: string;
  name: I18nText;
  icon: string;
  color: string;
}

export type ZoneKind =
  | 'corridor' | 'imm' | 'baggage' | 'customs' | 'meet'
  | 'retail' | 'checkin' | 'security' | 'concourse' | string;

export interface ZoneDef {
  id: string;
  kind: ZoneKind;
  name: I18nText;
  x: number; y: number; w: number; h: number; // 局部米坐标矩形（中心 + 宽高）
  color: string;
  areaRatio?: number;     // 占楼层面积比（技术方案 3.8）
  targetDensity?: number; // 目标密度（人/㎡），可选
}

export interface PoiDef {
  id: string;
  category: string;       // → CategoryDef.id
  x: number; y: number;
  name: I18nText;
  tall?: boolean;         // 2.5D 是否立起
  queue?: [number, number]; // [基础等待秒, 容量]（原型示意）
}

// λ(t) 服务点到达率：分档 levels 或 24h hourly
export interface ArrivalCurve {
  levels?: number[];
  hourly?: number[];
}

export interface ServicePointDef {
  id: string;
  name: I18nText;
  x: number; y: number;
  lanes: number;              // 通道 / 台数
  serviceRatePerHour: number; // 单台服务率（人/小时）
  queueX: number;             // 排队起点 x
  queueDir?: number;          // 队列延伸方向：+1 朝东（默认）/-1 朝西
  color: string;
  arrival?: ArrivalCurve;     // λ(t)
  queueModel?: 'pooled' | 'lanes'; // 池化 FCFS（默认）/ 每通道独立队列（可换队）
  mode?: 'manual' | 'ego' | string; // 人工 / 自助（分流点候选标识）
}

// 分流点：旅客在该点凭人格在若干候选服务点间自主选道
export interface DecisionPointDef {
  id: string;
  name: I18nText;
  x: number; y: number;
  options: string[]; // ServicePointDef.id
}

export interface VerticalNodeDef {
  id: string;
  kind: 'elevator' | 'escalator';
  x: number; y: number;
  floors: string[]; // 垂直贯通、可通达楼层（各层同一 x/y）
  name: I18nText;
}
export interface GateDef { no: number; x: number; y: number; prefix?: string; }
export interface GateRange { range: [number, number]; skip?: number[]; groups?: Record<string, number[]>; }
export interface CarouselDef { x: number; y: number; }

// 旅客流线（数据驱动）：从某类 zone 进入 → 依次经过服务点（之间可驻留）→ 走到 exitX 离场
export interface FlowStep {
  servicePointId?: string;
  decisionPointId?: string;  // 分流点：到达后在候选服务点中自主选道
  afterCarousel?: boolean;   // 服务后去行李转盘驻留
  afterZoneKind?: ZoneKind;  // 服务后去某类 zone
  dwellTicks?: number;       // 驻留时长（引擎 tick 数）
}
export interface FlowDef {
  id: string;
  spawnZoneKind: ZoneKind; // 进入点 zone 类型
  mix: number;             // 该流线占本层生成比例
  steps: FlowStep[];
  exitX?: number;          // 走到该 x 视为离场
}

export interface FloorDef {
  level: string;
  name: I18nText;
  lod: number; // 0 骨架 / 1 精细
  zones: ZoneDef[];
  pois: PoiDef[];
  servicePoints: ServicePointDef[];
  decisionPoints?: DecisionPointDef[];
  carousels?: CarouselDef[];
  gates?: GateDef[];
  gateRange?: GateRange;
  apmPoint?: { x: number; y: number };
  flows?: FlowDef[];
  flightSchedule?: {
    enabled: boolean;
    intervalMin: number;
    paxRange: [number, number];
    // 出港波次（flight bank）：每个 periodMin 一个波，波内 flights 个航班密集排在前
    // peakMin 分钟；缺省则退化为均匀间隔。前端仅作配置展示，真实仿真在后端。
    wave?: { periodMin: number; peakMin: number; flights: number; jitterMin?: number };
  };
  bounds?: { minX: number; maxX: number; minY: number; maxY: number };
}

export interface TerminalDef {
  id: string;
  name: I18nText;
  cx: number; cy: number; w: number; h: number; // L0 骨架（相对全机场 origin，米）
  footprintSize: [number, number];
  popShare: number;                            // 人流占比
  localOrigin: [number, number];               // 楼层局部坐标原点（米）
  floors: Record<string, FloorDef>;
  verticals?: VerticalNodeDef[];               // 电梯/扶梯（各层共用平面位置）
}

export interface GeoConfig {
  h3DefaultRes: number;
  h3HotspotRes: number;
  nearbyRadiusM: number;
  nearbySameFloorOnly: boolean;
}

export interface ApmConfig {
  lines: [number, number][][]; // 几何（相对全机场 origin，米）
  connectsTo?: string;
  oneWayMin?: number;
  headwayMin?: number;
}

export interface SimConfig {
  walkerScale: number;
  flows: string[];
  arrivalLevels: number[]; // 到达强度档（人/小时）
  simRate: number;         // 视觉倍速
  serviceRate: Record<string, number>;
}

export interface SocialConfig {
  shards: string[];
  messageCooldownSec: number;
  channelKeepMessages: number;
  bubbleTtlSec: number;
}

export interface VenueConfig {
  id: string;
  name: I18nText;
  origin: [number, number];
  geo: GeoConfig;
  categories: CategoryDef[];
  terminals: Record<string, TerminalDef>;
  terminalOrder: string[];
  apm: ApmConfig;
  sim: SimConfig;
  social: SocialConfig;
}

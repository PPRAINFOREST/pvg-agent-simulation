// 上海浦东国际机场（PVG）场所配置：自包含、符合 venue schema 的唯一数据来源。
// 坐标：米（东=x，北=y）。全机场 origin 用于 L0 骨架与捷运；T2 楼层用 T2 局部原点。
// 示意非测绘。精细度：L0 = 全机场四栋骨架；L1 精细样板仅 T2 L2 国际到达·迎客。
import type {
  VenueConfig, CategoryDef, ZoneDef, PoiDef, ServicePointDef, FloorDef,
  TerminalDef, GateDef, CarouselDef, FlowDef, VerticalNodeDef, DecisionPointDef,
} from './venue.types';

const tt = (zh: string, en: string) => ({ zh, en });

// 到达强度档（人/小时）与视觉倍速。
const ARR = [400, 800, 1400, 2200, 3200];
const SIM_RATE = 3;
const T2_ORIGIN: [number, number] = [-900, -300];
const FLOOR_BOUNDS = { minX: -450, maxX: 450, minY: -190, maxY: 190 };

/* ------------------------------ 类别 ------------------------------ */
const categories: CategoryDef[] = [
  { id: 'drink', name: tt('饮品', 'Drinks'), icon: 'drink', color: '#B45309' },
  { id: 'food', name: tt('餐饮', 'Food'), icon: 'food', color: '#C2410C' },
  { id: 'shop', name: tt('购物', 'Shopping'), icon: 'shop', color: '#7C3AED' },
  { id: 'charge', name: tt('充电桩', 'Charging'), icon: 'charge', color: '#0891B2' },
  { id: 'toilet', name: tt('洗手间', 'Restroom'), icon: 'toilet', color: '#475569' },
  { id: 'sim', name: tt('流量卡', 'SIM/eSIM'), icon: 'sim', color: '#0D9488' },
  { id: 'tax', name: tt('退税', 'Tax Refund'), icon: 'tax', color: '#CA8A04' },
  { id: 'info', name: tt('问询', 'Information'), icon: 'info', color: '#2563EB' },
];

/* --------------------- 计算各 zone 占楼层面积比 --------------------- */
function withArea(rows: ZoneDef[]): ZoneDef[] {
  const total = rows.reduce((a, z) => a + z.w * z.h, 0) || 1;
  rows.forEach((z) => { z.areaRatio = (z.w * z.h) / total; });
  return rows;
}

/* ----------------- T2 L2 国际到达·迎客（样板层） ----------------- */
const l2Zones: ZoneDef[] = [
  { id: 'corridor', kind: 'corridor', name: tt('到达廊道 · 检疫', 'Arrival · Quarantine'), x: 250, y: -190, w: 200, h: 290, color: '#F1E4D6' },
  { id: 'imm_manual', kind: 'imm', name: tt('人工边检通道', 'Staffed Immigration'), x: 110, y: -262, w: 140, h: 150, color: '#FBD9B8' },
  { id: 'imm_ego', kind: 'imm', name: tt('自助通关', 'e-Gate Self-service'), x: 110, y: -128, w: 140, h: 150, color: '#C7E6FA' },
  { id: 'baggage', kind: 'baggage', name: tt('行李提取', 'Baggage Claim'), x: -90, y: -190, w: 200, h: 290, color: '#D7E7F8' },
  { id: 'customs', kind: 'customs', name: tt('海关', 'Customs'), x: -210, y: -190, w: 120, h: 290, color: '#E2E8F0' },
  { id: 'meet', kind: 'meet', name: tt('迎客大厅', 'Meet & Greet'), x: -450, y: -190, w: 240, h: 290, color: '#D8F3E2' },
  { id: 'retail', kind: 'retail', name: tt('商业服务带', 'Retail & Services'), x: -450, y: 100, w: 700, h: 90, color: '#FBEFC9' },
];

const l2Pois: PoiDef[] = [
  // 商业带
  { id: 'luckin', category: 'drink', x: -392, y: 145, name: tt('瑞幸咖啡', 'luckin coffee') },
  { id: 'starbucks', category: 'drink', x: -300, y: 145, name: tt('星巴克', 'Starbucks') },
  { id: 'noodle', category: 'food', x: -190, y: 145, name: tt('本帮面馆', 'Noodle House') },
  { id: 'bakery', category: 'food', x: -95, y: 145, name: tt('烘焙坊', 'Bakery') },
  { id: 'dutyfree', category: 'shop', x: 20, y: 145, name: tt('中免提货 2E-3', 'CDF Pickup 2E-3') },
  { id: 'convenience', category: 'shop', x: 150, y: 145, name: tt('便利店', 'Convenience') },
  // 迎客大厅（核心服务）
  { id: 'sim-kiosk', category: 'sim', x: -400, y: -120, name: tt('综合服务点 · 流量卡/eSIM（9号门·24h）', 'SIM/eSIM Service (Gate 9, 24h)'), tall: true, queue: [2, 40] },
  { id: 'sim-kiosk2', category: 'sim', x: -250, y: -120, name: tt('综合服务点（2A出口·24h）', 'Service Point (Exit 2A, 24h)'), tall: true, queue: [1, 40] },
  { id: 'tax-refund', category: 'tax', x: -330, y: -40, name: tt('退税咨询', 'Tax Refund Desk'), tall: true, queue: [1, 30] },
  { id: 'info-meet', category: 'info', x: -430, y: 20, name: tt('问询台', 'Information'), tall: true },
  // 设施
  { id: 'charge1', category: 'charge', x: -420, y: -170, name: tt('充电桩', 'Charging'), tall: true },
  { id: 'charge2', category: 'charge', x: 40, y: -170, name: tt('充电桩', 'Charging'), tall: true },
  { id: 'charge3', category: 'charge', x: 300, y: -170, name: tt('充电桩', 'Charging'), tall: true },
  { id: 'wc1', category: 'toilet', x: 40, y: 70, name: tt('洗手间', 'Restroom'), tall: true },
  { id: 'wc2', category: 'toilet', x: -160, y: 70, name: tt('洗手间', 'Restroom'), tall: true },
  { id: 'wc3', category: 'toilet', x: 300, y: 70, name: tt('洗手间', 'Restroom'), tall: true },
];

const l2Sp: ServicePointDef[] = [
  { id: 'imm_manual', name: tt('人工边检通道', 'Staffed Immigration'), x: 180, y: -258, lanes: 6, serviceRatePerHour: 120, queueX: 214, color: '#F59E0B', queueModel: 'lanes', mode: 'manual', arrival: { levels: ARR } },
  { id: 'imm_ego', name: tt('自助通关', 'e-Gate Self-service'), x: 180, y: -128, lanes: 8, serviceRatePerHour: 300, queueX: 214, color: '#0EA5E9', queueModel: 'lanes', mode: 'ego', arrival: { levels: ARR } },
  { id: 'customs', name: tt('海关通道', 'Customs'), x: -150, y: -40, lanes: 6, serviceRatePerHour: 450, queueX: -128, color: '#94A3B8', arrival: { levels: ARR } },
  { id: 'sim-kiosk', name: tt('流量卡柜台', 'SIM Counter'), x: -400, y: -95, lanes: 2, serviceRatePerHour: 45, queueX: -372, color: '#0D9488', arrival: { levels: ARR } },
];

const l2DecisionPoints = [
  { id: 'imm_split', name: tt('边检分流点', 'Immigration Fork'), x: 246, y: -190, options: ['imm_manual', 'imm_ego'] },
];

const l2Carousels: CarouselDef[] = [
  { x: -40, y: -150 }, { x: 30, y: -150 }, { x: -40, y: -40 },
  { x: 30, y: -40 }, { x: -40, y: 70 }, { x: 30, y: 70 },
];

const l2Gates: GateDef[] = [];
for (let g = 58; g <= 90; g += 4) {
  l2Gates.push({ no: g, x: 436, y: -170 + ((g - 58) / 4) * 34 });
}
const intlD: number[] = [];
for (let g = 58; g <= 90; g += 4) intlD.push(g);

const l2Flows: FlowDef[] = [
  {
    id: 'intl_arrival', spawnZoneKind: 'corridor', mix: 0.62,
    steps: [
      { decisionPointId: 'imm_split', afterCarousel: true, dwellTicks: 50 },
      { servicePointId: 'customs' },
    ],
    exitX: -470,
  },
];

/* --------------------------- T2 L1 / L3 --------------------------- */
const l1Zones: ZoneDef[] = [
  { id: 'b1', kind: 'baggage', name: tt('国内/国际行李提取大厅', 'Baggage Hall'), x: -450, y: -190, w: 420, h: 290, color: '#D7E7F8' },
  { id: 'm1', kind: 'meet', name: tt('到达迎客 · 地面交通', 'Arrivals · Ground Transport'), x: -30, y: -190, w: 480, h: 290, color: '#D8F3E2' },
  { id: 'r1', kind: 'retail', name: tt('服务带', 'Services'), x: -450, y: 100, w: 700, h: 90, color: '#FBEFC9' },
];
/* --------------------------- T2 L3 国际出发（西→东：值机→安检→出境边检→空侧→登机口） --------------------------- */
const l3Zones: ZoneDef[] = [
  { id: 'checkin', kind: 'checkin', name: tt('值机 · 出发大厅', 'Check-in Hall'), x: -350, y: -190, w: 200, h: 290, color: '#E0E7FF' },
  { id: 'security', kind: 'security', name: tt('安全检查', 'Security Check'), x: -175, y: -190, w: 150, h: 290, color: '#FBD9B8' },
  { id: 'emig', kind: 'imm', name: tt('出境边检', 'Emigration'), x: -25, y: -190, w: 150, h: 290, color: '#F4D8A8' },
  { id: 'concourse', kind: 'concourse', name: tt('国际候机厅 · 登机口', 'Intl Concourse · Gates'), x: 250, y: -190, w: 400, h: 290, color: '#E2E8F0' },
  { id: 'r3', kind: 'retail', name: tt('商业服务带', 'Retail & Services'), x: 0, y: 100, w: 900, h: 90, color: '#FBEFC9' },
];

const l3Pois: PoiDef[] = [
  // 陆侧（值机/安检前）
  { id: 'info-checkin', category: 'info', x: -400, y: -160, name: tt('问询台', 'Information'), tall: true },
  { id: 'wc-land', category: 'toilet', x: -400, y: -60, name: tt('洗手间', 'Restroom'), tall: true },
  { id: 'charge-land', category: 'charge', x: -300, y: -150, name: tt('充电桩', 'Charging'), tall: true },
  { id: 'cvs-land', category: 'shop', x: -370, y: 145, name: tt('便利店', 'Convenience'), tall: true },
  { id: 'luckin-land', category: 'drink', x: -270, y: 145, name: tt('瑞幸咖啡', 'luckin coffee'), tall: true },
  { id: 'food-land', category: 'food', x: -170, y: 145, name: tt('安检前快餐', 'Pre-security Food'), tall: true },
  // 空侧（出境边检后）
  { id: 'tax-refund', category: 'tax', x: 75, y: -110, name: tt('空侧退税点', 'Tax Refund (Airside)'), tall: true },
  { id: 'cdf1', category: 'shop', x: 130, y: 145, name: tt('中免免税店', 'CDF Duty Free'), tall: true },
  { id: 'cdf2', category: 'shop', x: 250, y: 145, name: tt('免税精品', 'Duty-free Boutique'), tall: true },
  { id: 'cdf3', category: 'shop', x: 350, y: 145, name: tt('免税甄选', 'Duty-free Selection'), tall: true },
  { id: 'starbucks', category: 'drink', x: 140, y: -130, name: tt('星巴克', 'Starbucks'), tall: true },
  { id: 'noodle', category: 'food', x: 260, y: -130, name: tt('本帮面馆', 'Noodle House'), tall: true },
  { id: 'bakery', category: 'food', x: 370, y: -130, name: tt('烘焙坊', 'Bakery'), tall: true },
  { id: 'wc1', category: 'toilet', x: 100, y: -40, name: tt('洗手间', 'Restroom'), tall: true },
  { id: 'wc2', category: 'toilet', x: 240, y: -40, name: tt('洗手间', 'Restroom'), tall: true },
  { id: 'wc3', category: 'toilet', x: 370, y: -40, name: tt('洗手间', 'Restroom'), tall: true },
  { id: 'charge1', category: 'charge', x: 160, y: 35, name: tt('充电桩', 'Charging'), tall: true },
  { id: 'charge2', category: 'charge', x: 330, y: 35, name: tt('充电桩', 'Charging'), tall: true },
  { id: 'charge-gate', category: 'charge', x: 410, y: 75, name: tt('登机口充电', 'Gate Charging'), tall: true },
];

// 出发服务点（西→东）：值机岛、安检、出境边检（自助在南、人工在北）。队列全部朝西（queueDir -1）。
const l3Sp: ServicePointDef[] = [
  { id: 'checkin', name: tt('值机岛 · 行李托运', 'Check-in & Bag Drop'), x: -270, y: -190, lanes: 5, serviceRatePerHour: 140, queueX: -278, queueDir: -1, color: '#6366F1', queueModel: 'pooled' },
  { id: 'security', name: tt('安全检查', 'Security Check'), x: -120, y: -190, lanes: 4, serviceRatePerHour: 220, queueX: -128, queueDir: -1, color: '#F59E0B', queueModel: 'pooled' },
  { id: 'emig_ego', name: tt('出境自助边检', 'Emigration e-Gate'), x: 30, y: -230, lanes: 4, serviceRatePerHour: 360, queueX: 22, queueDir: -1, color: '#0EA5E9', queueModel: 'lanes', mode: 'ego' },
  { id: 'emig_manual', name: tt('出境人工边检', 'Emigration Manual'), x: 30, y: -90, lanes: 2, serviceRatePerHour: 80, queueX: 22, queueDir: -1, color: '#EF4444', queueModel: 'lanes', mode: 'manual' },
];

// 出境边检分流点：外籍（无自助资格）走人工，中国公民大多走自助。
const l3DecisionPoints: DecisionPointDef[] = [
  { id: 'emig_split', name: tt('出境边检分流点', 'Emigration Fork'), x: -100, y: -190, options: ['emig_ego', 'emig_manual'] },
];

// 国际登机口（G101–G112，东端纵向一列，共 12 个）；与出港波次每波 12 班一一对应，
// 一个登机口在同一出港波内只服务一个航班，避免机位冲突。
const l3Gates: GateDef[] = [];
for (let i = 0; i < 12; i += 1) {
  l3Gates.push({ no: 101 + i, prefix: 'G', x: 436, y: -160 + i * 26 });
}
const intlG: number[] = l3Gates.map((g) => g.no);

// 出发流线：陆侧值机区出生 → 值机 → 安检 → 出境边检分流 → 空侧候机 → 登机口（登机由 cohort 引擎驱动）。
const l3Flows: FlowDef[] = [
  {
    id: 'departure', spawnZoneKind: 'checkin', mix: 1,
    steps: [
      { servicePointId: 'checkin' },
      { servicePointId: 'security' },
      { decisionPointId: 'emig_split' },
    ],
  },
];

// 航班 cohort 时刻表：出港波次（每 60 分钟一个波，波峰 20 分钟内密集 12 班、约 480 人，
// 波谷 40 分钟），波前人群集中进入空侧、商铺/餐饮/厕所出现明显排队，波谷散去。
const l3FlightSchedule = {
  enabled: true,
  intervalMin: 8,
  paxRange: [34, 46] as [number, number],
  wave: { periodMin: 60, peakMin: 20, flights: 12 },
};

const t2Floors: Record<string, FloorDef> = {
  L1: { level: 'L1', name: tt('L1 行李/到达', 'L1 Arrivals'), lod: 0, zones: withArea(l1Zones), pois: [], servicePoints: [], bounds: FLOOR_BOUNDS },
  L2: {
    level: 'L2', name: tt('L2 国际到达 · 迎客', 'L2 Intl Arrivals'), lod: 1,
    zones: withArea(l2Zones), pois: l2Pois, servicePoints: l2Sp,
    decisionPoints: l2DecisionPoints,
    carousels: l2Carousels, gates: l2Gates,
    gateRange: { range: [58, 90], groups: { intl_D: intlD } },
    apmPoint: { x: 430, y: 78 }, flows: l2Flows, bounds: FLOOR_BOUNDS,
  },
  L3: {
    level: 'L3', name: tt('L3 国际出发', 'L3 Intl Departures'), lod: 1,
    zones: withArea(l3Zones), pois: l3Pois, servicePoints: l3Sp,
    decisionPoints: l3DecisionPoints,
    gates: l3Gates,
    gateRange: { range: [101, 112], groups: { intl_G: intlG } },
    apmPoint: { x: 60, y: 70 }, flows: l3Flows, flightSchedule: l3FlightSchedule, bounds: FLOOR_BOUNDS,
  },
};

/* ------------------------------ T2 垂直交通（电梯/扶梯，各层同位置） ------------------------------ */
const t2Verticals: VerticalNodeDef[] = [
  { id: 'lift-imm', kind: 'elevator', x: 150, y: -70, floors: ['L1', 'L2', 'L3'], name: tt('中央电梯', 'Central Elevator') },
  { id: 'lift-east', kind: 'elevator', x: 340, y: -150, floors: ['L1', 'L2', 'L3'], name: tt('东翼电梯', 'East Elevator') },
  { id: 'esc-retail', kind: 'escalator', x: -150, y: 40, floors: ['L1', 'L2', 'L3'], name: tt('商业区扶梯', 'Retail Escalator') },
  { id: 'esc-meet', kind: 'escalator', x: -430, y: -100, floors: ['L1', 'L2', 'L3'], name: tt('迎客区扶梯', 'Meet Escalator') },
];

/* ------------------------------ 航站楼 ------------------------------ */
const terminalRows = [
  { id: 'T1', cx: -900, cy: 300, w: 850, h: 340, pop: 0.22, name: tt('T1 航站楼', 'Terminal 1') },
  { id: 'T2', cx: -900, cy: -300, w: 900, h: 380, pop: 0.34, name: tt('T2 航站楼', 'Terminal 2') },
  { id: 'S1', cx: 1100, cy: 300, w: 680, h: 300, pop: 0.2, name: tt('卫星厅 S1', 'Satellite S1') },
  { id: 'S2', cx: 1100, cy: -300, w: 680, h: 300, pop: 0.24, name: tt('卫星厅 S2', 'Satellite S2') },
];
const terminals: Record<string, TerminalDef> = {};
terminalRows.forEach((r) => {
  terminals[r.id] = {
    id: r.id, name: r.name, cx: r.cx, cy: r.cy, w: r.w, h: r.h,
    footprintSize: [r.w, r.h], popShare: r.pop,
    localOrigin: r.id === 'T2' ? T2_ORIGIN : [r.cx, r.cy],
    floors: r.id === 'T2' ? t2Floors : {},
    verticals: r.id === 'T2' ? t2Verticals : undefined,
  };
});

/* ------------------------------ 捷运 ------------------------------ */
const apmLines: [number, number][][] = [
  [[-475, 300], [760, 300]],
  [[-450, -300], [760, -300]],
];

/* ------------------------------ 场所 ------------------------------ */
export const pvgVenue: VenueConfig = {
  id: 'pvg',
  name: tt('上海浦东国际机场', 'Shanghai Pudong Intl.'),
  origin: [121.8083, 31.1443],
  geo: { h3DefaultRes: 10, h3HotspotRes: 11, nearbyRadiusM: 100, nearbySameFloorOnly: true },
  categories,
  terminals,
  terminalOrder: terminalRows.map((r) => r.id),
  apm: { lines: apmLines, connectsTo: 'S2', oneWayMin: 2.5, headwayMin: 5 },
  sim: {
    walkerScale: 10000,
    flows: ['intl_departure', 'domestic_departure', 'intl_arrival', 'domestic_arrival', 'transfer', 'apm_transfer'],
    arrivalLevels: ARR,
    simRate: SIM_RATE,
    serviceRate: { security_manual: 180, security_smart: 260, immigration_manual: 120, immigration_egate: 300 },
  },
  social: { shards: ['zh-CN', 'en-US'], messageCooldownSec: 5, channelKeepMessages: 200, bubbleTtlSec: 30 },
};

export default pvgVenue;

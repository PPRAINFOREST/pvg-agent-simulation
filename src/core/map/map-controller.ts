// MapController：封装 MapLibre 地图实例、样式图层、场所几何与 DOM 标记、相机。
// 静态场所渲染（总览/楼层/POI）全部 venue 驱动。
// 人群：总览用本地 SimEngine 装饰；T2 楼层纯消费后端权威 env（consumeIndividuals/Heat/Queue），不跑本地仿真。
import maplibregl from 'maplibre-gl';
import type { VenueConfig, FloorDef, PoiDef, VerticalNodeDef } from '../../config/venue.types';
import { createProjector, type Projector, type LngLat } from '../geo';
import { SimEngine, buildOverviewFloor } from '../sim';
import type { NpcDto, HeatCellDto, QueueStateDto } from '../api/types';
import {
  termMarkerEl, apmLabelEl, zoneMarkerEls, gateMarkerEl, apmGateEl, poiMarkerEl,
  verticalMarkerEl, decisionPointMarkerEl, type Locale,
} from './markers';
import { UI_STRINGS } from '../i18n';
import type { MapEngine, MapView, CameraLocalOptions } from './map-engine';
import { clusterPoints, queueSlot, gateCrowdDef, type QueueCrowdDef } from './crowd-geometry';
export type { MapView };

const QC: Record<string, string> = { green: '#22C55E', amber: '#F59E0B', red: '#EF4444' };
const SHOP_CATS = ['drink', 'food', 'shop'];
const OV_IDS = ['ovB-fill', 'ovB-line', 'ovApm-l', 'ov-heat'];
const FLOOR_IDS = ['z-fill', 'z-line', 'q-fill', 'q-line', 'caro-l', 'pf-fill', 'pf-line', 'p3d', 't2-heat', 'npc-c', 'npc-qc', 'focus-halo', 'focus-core', 'route-l'];

const GATE_CROWD_COLOR = '#6D28D9'; // 登机口长龙：靛紫，区别于陆侧通道
const FLOW_COLOR = '#5B6B86';       // 流动背景点：灰蓝
const FOCUS_COLOR = '#06B6D4';      // 焦点旅客：亮青，独立图层加脉冲光环

export interface MapControllerOptions {
  container: string;
  venue: VenueConfig;
  onPoiClick?: (categoryId: string) => void;
}

interface Markers {
  zone: maplibregl.Marker[]; ov: maplibregl.Marker[]; gate: maplibregl.Marker[];
  poi: Map<string, maplibregl.Marker>; human: maplibregl.Marker[]; bubble: maplibregl.Marker[];
  vertical: maplibregl.Marker[];
}

export class MapController implements MapEngine {
  readonly map: maplibregl.Map;
  readonly ready: Promise<MapController>;
  readonly venue: VenueConfig;
  readonly projector: Projector;
  private onPoiClick?: (categoryId: string) => void;

  view: MapView = 't2';
  terminal = 'T2';
  floor = 'L2';
  category: string | null = null;
  locale: Locale = 'zh-CN';
  queueLevels: Record<string, string> = {};
  private MK: Markers = { zone: [], ov: [], gate: [], poi: new Map(), human: [], bubble: [], vertical: [] };

  private engine: SimEngine | null = null;
  private engineKey = '';
  private frame = 0;
  private timer: ReturnType<typeof setInterval> | null = null;
  private scale = 1200;
  private arrIdx = 2;      // 0-based 到达档（总览本地装饰用）
  private opsLanes = 12;   // 后台显示用通道
  private me: { x: number; y: number } = { x: -380, y: -70 };
  private trains: Array<{ u: number; dir: number }> = [{ u: 0, dir: 1 }, { u: .5, dir: -1 }];
  private trainMK: maplibregl.Marker[] = [];

  // 后端权威环境缓冲（T2 楼层纯消费）
  private wsNpc: NpcDto[] = [];
  private wsHeat: HeatCellDto[] = [];
  private wsQueue: Record<string, QueueStateDto> = {};
  private npcFruit = new Map<string, { m: maplibregl.Marker; cone: HTMLElement; el: HTMLElement }>();

  constructor(opts: MapControllerOptions) {
    this.venue = opts.venue;
    this.onPoiClick = opts.onPoiClick;
    this.projector = createProjector(opts.venue.origin);

    this.map = new maplibregl.Map({
      container: opts.container,
      style: { version: 8, sources: {}, layers: [
        { id: 'bg', type: 'background', paint: { 'background-color': '#E9EDF3' } } ] },
      center: opts.venue.origin, zoom: 13.5, pitch: 55, bearing: -18,
      attributionControl: false, cooperativeGestures: false,
    });
    this.map.addControl(
      new maplibregl.NavigationControl({ showCompass: false, visualizePitch: true }), 'bottom-right');
    this.map.doubleClickZoom.disable(); // 双击用于放置"我"，缩放走双指捏合

    this.ready = new Promise<MapController>((resolve, reject) => {
      this.map.once('load', () => {
        try { this.buildLayers(); resolve(this); }
        catch (e) { reject(e); }
      });
    });
  }

  /* ---------- 后端 env 消费（T2 楼层） ---------- */
  consumeIndividuals(floor: string, npcs: NpcDto[]): void {
    if (floor !== this.floor) return; // 只接受当前楼层，杜绝别层坐标错叠
    this.wsNpc = npcs;
  }
  consumeHeat(floor: string, cells: HeatCellDto[]): void {
    if (floor !== this.floor) return;
    this.wsHeat = cells;
  }
  consumeQueue(q: QueueStateDto): void { this.wsQueue[q.servicePointId] = q; }

  /* ---------- 状态设置 ---------- */
  setView(v: MapView): void { this.view = v; }
  setLocale(l: Locale): void { this.locale = l; }
  setQueueLevels(m: Record<string, string>): void { this.queueLevels = m; }
  gotoOverview(): void { this.view = 'overview'; this.clearNpcFruit(); this.renderOverviewView(); }
  gotoFloor(terminal: string, level: string): void {
    this.view = 't2'; this.terminal = terminal; this.floor = level;
    // 切换楼层立即清空别层动态缓冲，避免首帧残留
    this.wsNpc = []; this.wsHeat = []; this.wsQueue = {};
    const emptyFc = { type: 'FeatureCollection', features: [] } as GeoJSON.FeatureCollection;
    this.setData('npc', emptyFc); this.setData('qc', emptyFc);
    this.setData('focus', emptyFc); this.setData('heat', emptyFc);
    this.clearNpcFruit();
    this.updateOpsPanel();
    this.renderFloor();
  }

  /** 工作人员后台按楼层切换：L2 到达边检（可拉通道/强度），L3 出发链（值机/安检/出境边检）。 */
  private updateOpsPanel(): void {
    const set = (id: string, text: string) => { const el = document.getElementById(id); if (el) el.textContent = text; };
    const show = (id: string, on: boolean) => { const el = document.getElementById(id); if (el) el.hidden = !on; };
    const isL3 = this.floor === 'L3';
    set('opsTitle', isL3 ? '工作人员后台 · 国际出发链' : '工作人员后台 · 国际到达边检');
    show('opsRowLanes', !isL3);
    show('opsRowArrival', !isL3);
    show('qDeparture', isL3);
    if (isL3) {
      set('opsQueueManual', '出境人工边检 Emig. Manual');
      set('opsQueueEgo', '出境自助边检 Emig. e-Gate');
    } else {
      set('opsQueueManual', '人工通道 Staffed');
      set('opsQueueEgo', '自助通关 e-Gate');
    }
  }
  /** 经电梯/扶梯到目标层：切楼层；「我」落到该节点位置。 */
  goToFloorAt(node: VerticalNodeDef, level: string): void {
    this.gotoFloor(this.terminal, level);
    this.setMe(node.x, node.y);
  }
  setCategory(cat: string | null): void {
    this.category = cat;
    this.buildPoiFootprints(); this.buildPoi3d();
    this.clear(['poi']);
    this.floorDef().pois.forEach((p) => this.addPoiMarker(p));
  }

  /* ---------- 渲染循环 ---------- */
  start(): void {
    if (this.timer) return;
    this.timer = setInterval(() => this.tick(), 50);
  }
  setMe(x: number, y: number): void { this.me = { x, y }; }
  getBearing(): number { return this.map.getBearing(); }
  setArrivalIndex(i: number): void { this.arrIdx = i; if (this.engine) this.engine.setArrivalIndex(i); }
  setOpsLanes(n: number): void {
    this.opsLanes = n;
    // 总览本地装饰用；T2 楼层队列由后端权威。按 6:8 基础比例把总通道数分给人工/自助。
    const F = this.floorDef();
    const m = F.servicePoints.find((x) => x.id === 'imm_manual');
    const e = F.servicePoints.find((x) => x.id === 'imm_ego');
    if (m && e) {
      const ml = Math.max(1, Math.round((n * 6) / 14));
      m.lanes = ml;
      e.lanes = Math.max(1, n - ml);
    }
  }
  setPopulationScale(n: number): void { this.scale = n; this.engineKey = ''; this.ensureEngine(); }

  private ensureEngine(): void {
    if (this.view !== 'overview') return;
    const key = 'overview';
    if (this.engine && this.engineKey === key) return;
    this.engineKey = key;
    this.engine = new SimEngine({ floor: buildOverviewFloor(this.venue), sim: this.venue.sim,
      populationScale: this.scale, floorShare: 1, arrivalIndex: this.arrIdx });
    this.drawTrains();
  }

  private tick(): void {
    if (!this.map || !this.map.isStyleLoaded()) return;
    this.ensureDynLayers();
    this.frame++;
    if (this.view === 'overview') {
      this.ensureEngine();
      if (!this.engine) return;
      this.engine.step();
      this.maybeTrain();
      if (this.frame % 24 === 0) this.renderOverviewHeat();
      return;
    }
    // T2 楼层：纯消费后端权威 env，不跑本地仿真
    if (this.frame % 3 === 0) { this.renderWsNpc(); this.renderFocus(); }
    this.updateFocusPulse();
    if (this.frame % 12 === 0) this.renderWsHeat();
    if (this.frame % 6 === 0) { this.renderWsQueue(); this.renderQueueCrowd(); }
  }

  /** 按当前状态完整渲染（图层可见性 + 几何 + markers）。 */
  render(): void {
    if (this.view === 'overview') this.renderOverviewView(); else this.renderFloor();
  }

  private floorDef(): FloorDef {
    return this.venue.terminals[this.terminal].floors[this.floor];
  }
  private floorAnchor(): LngLat {
    const o = this.venue.terminals[this.terminal].localOrigin;
    return this.projector.ll(o[0], o[1]);
  }

  private applyLayerVisibility(): void {
    const ov = this.view === 'overview';
    OV_IDS.forEach((id) => this.map.setLayoutProperty(id, 'visibility', ov ? 'visible' : 'none'));
    FLOOR_IDS.forEach((id) => {
      const l = this.map.getLayer(id);
      if (l) l.setLayoutProperty('visibility', ov ? 'none' : 'visible');
    });
  }

  /* ---------- 总览 ---------- */
  private renderOverviewView(): void {
    const { map, projector, venue } = this;
    this.applyLayerVisibility();
    const order = venue.terminalOrder;
    const feats = order.map((id) => {
      const t = venue.terminals[id];
      return { type: 'Feature', properties: { c: id === 'T2' ? '#BFD7F2' : '#CBD8E8' },
        geometry: { type: 'Polygon', coordinates: projector.rectRing(t.cx, t.cy, t.w, t.h) } };
    });
    this.setData('ovB', { type: 'FeatureCollection', features: feats } as GeoJSON.FeatureCollection);
    const apmFeats = venue.apm.lines.map((a) => ({ type: 'Feature', properties: {},
      geometry: { type: 'LineString', coordinates: a.map(([x, y]) => projector.ll(x, y)) } }));
    this.setData('ovApm', { type: 'FeatureCollection', features: apmFeats } as GeoJSON.FeatureCollection);
    this.clear(['ov']);
    order.forEach((id) => {
      const t = venue.terminals[id];
      this.MK.ov.push(new maplibregl.Marker({ element: termMarkerEl(t), anchor: 'center' })
        .setLngLat(projector.ll(t.cx, t.cy)).addTo(map));
    });
    venue.apm.lines.forEach((a) => {
      const mx = (a[0][0] + a[1][0]) / 2, my = a[0][1];
      this.MK.ov.push(new maplibregl.Marker({ element: apmLabelEl(), anchor: 'center' })
        .setLngLat(projector.ll(mx, my + 26)).addTo(map));
    });
  }

  /* ---------- 楼层 ---------- */
  private renderFloor(): void {
    const { map, projector } = this;
    this.applyLayerVisibility();
    const F = this.floorDef(), A = this.floorAnchor();

    this.setData('zones', { type: 'FeatureCollection', features: F.zones.map((z) => ({
      type: 'Feature', properties: { c: z.color },
      geometry: { type: 'Polygon', coordinates: projector.rectRing(z.x, z.y, z.w, z.h, A) } })) } as GeoJSON.FeatureCollection);

    const qz = F.zones.filter((z) => ['imm', 'customs', 'security', 'checkin'].includes(z.kind));
    this.setData('queue', { type: 'FeatureCollection', features: qz.map((z) => ({
      type: 'Feature', properties: { qc: QC[this.queueLevels[z.kind] || 'green'] },
      geometry: { type: 'Polygon', coordinates: projector.rectRing(z.x, z.y, z.w, z.h, A) } })) } as GeoJSON.FeatureCollection);

    if (F.carousels && F.carousels.length) {
      this.setData('caro', { type: 'FeatureCollection', features: F.carousels.map((c) => {
        const cs: LngLat[] = [];
        for (let a = 0; a <= Math.PI * 2 + .1; a += .3) cs.push(projector.ll(c.x + 13 * Math.cos(a), c.y + 7 * Math.sin(a), A));
        return { type: 'Feature', properties: {}, geometry: { type: 'LineString', coordinates: cs } };
      }) } as GeoJSON.FeatureCollection);
    } else this.setData('caro', { type: 'FeatureCollection', features: [] });

    this.buildPoiFootprints(); this.buildPoi3d();
    this.clear(['zone', 'gate', 'poi', 'vertical']);

    F.zones.forEach((z) => {
      const { label, loTag } = zoneMarkerEls(z, this.locale, F.lod);
      this.MK.zone.push(new maplibregl.Marker({ element: label, anchor: 'center' })
        .setLngLat(projector.ll(z.x, z.kind === 'retail' ? z.y + 8 : z.y - 40, A)).addTo(map));
      if (loTag) this.MK.zone.push(new maplibregl.Marker({ element: loTag, anchor: 'center' })
        .setLngLat(projector.ll(z.x + z.w / 2 - 30, z.y + z.h / 2 - 14, A)).addTo(map));
    });

    if (F.gates) {
      F.gates.forEach((g) => this.MK.gate.push(new maplibregl.Marker({ element: gateMarkerEl(g), anchor: 'center' })
        .setLngLat(projector.ll(g.x, g.y, A)).addTo(map)));
      if (F.apmPoint) this.MK.gate.push(new maplibregl.Marker({ element: apmGateEl(), anchor: 'center' })
        .setLngLat(projector.ll(F.apmPoint.x, F.apmPoint.y, A)).addTo(map));
    }

    F.pois.forEach((p) => this.addPoiMarker(p));

    const term = this.venue.terminals[this.terminal];
    (term.verticals || [])
      .filter((v) => v.floors.includes(this.floor))
      .forEach((v) => {
        this.MK.vertical.push(new maplibregl.Marker({ element: verticalMarkerEl(v, this.locale), anchor: 'bottom', offset: [0, 2] })
          .setLngLat(this.projector.ll(v.x, v.y, A)).addTo(this.map));
      });

    (F.decisionPoints || []).forEach((dp) => {
      this.MK.zone.push(new maplibregl.Marker({ element: decisionPointMarkerEl(dp, this.locale), anchor: 'center' })
        .setLngLat(this.projector.ll(dp.x, dp.y, A)).addTo(this.map));
    });
  }

  private addPoiMarker(p: PoiDef): void {
    const cat = this.venue.categories.find((c) => c.id === p.category);
    const hot = this.category === p.category;
    const element = poiMarkerEl(p, cat ? cat.icon : '', hot, this.locale);
    element.onclick = () => { if (this.onPoiClick) this.onPoiClick(p.category); };
    const m = new maplibregl.Marker({ element, anchor: 'bottom', offset: [0, 2] })
      .setLngLat(this.projector.ll(p.x, p.y, this.floorAnchor())).addTo(this.map);
    this.MK.poi.set(p.id, m);
  }

  /* ---------- POI footprint / 3D ---------- */
  private poiRect(p: PoiDef): { x: number; y: number; w: number; h: number } {
    const shop = SHOP_CATS.includes(p.category);
    return { x: p.x, y: p.y, w: shop ? 24 : 9, h: shop ? 13 : 9 };
  }
  private buildPoiFootprints(): void {
    const F = this.floorDef(), A = this.floorAnchor(), pr = this.projector;
    const feats = F.pois.map((po) => {
      const r = this.poiRect(po);
      const cat = this.venue.categories.find((c) => c.id === po.category);
      return { type: 'Feature', properties: { show: !this.category || this.category !== po.category, color: cat ? cat.color : '#888888' },
        geometry: { type: 'Polygon', coordinates: pr.rectRing(r.x, r.y, r.w, r.h, A) } };
    });
    this.setData('poiFoot', { type: 'FeatureCollection', features: feats } as GeoJSON.FeatureCollection);
  }
  private buildPoi3d(): void {
    const F = this.floorDef(), A = this.floorAnchor(), pr = this.projector;
    let feats: unknown[] = [];
    if (this.category) {
      feats = F.pois.filter((x) => x.category === this.category).map((po) => {
        const r = this.poiRect(po), shop = SHOP_CATS.includes(po.category);
        const cat = this.venue.categories.find((c) => c.id === po.category);
        return { type: 'Feature', properties: { color: cat ? cat.color : '#888888', h: shop ? 14 : 62 },
          geometry: { type: 'Polygon', coordinates: pr.rectRing(r.x, r.y, r.w, r.h, A) } };
      });
    }
    this.setData('poi3d', { type: 'FeatureCollection', features: feats } as GeoJSON.FeatureCollection);
  }

  /* ---------- 总览热力（本地 engine） ---------- */
  private renderOverviewHeat(): void {
    if (!this.engine) return;
    const feats = this.engine.walkers.map((w) => ({ type: 'Feature', properties: { w: 1 },
      geometry: { type: 'Point', coordinates: this.projector.ll(w.x, w.y) } }));
    this.setData('ovHeat', { type: 'FeatureCollection', features: feats } as GeoJSON.FeatureCollection);
  }

  /* ---------- T2 楼层：后端 env 渲染 ---------- */

  /**
   * 背景旅客（后端已按连接者位置裁剪 220m、cap150）：
   * - 流动中的个体（q=0）渲染为灰点，每个逻辑点视觉放大成 2~3 个紧密小点（代表 2~3 个真人）；
   * - 排队中的个体（q=1）不在此画——由 renderQueueCrowd 按队列几何权威排满，避免重复；
   * - 好友/同行/自己是真人，走 overlay 的 DOM 水果标记（见 addHumanMarker），不在本层；
   * - 远处人流走 renderWsHeat 热力。
   */
  private renderWsNpc(): void {
    const A = this.floorAnchor();
    const feats: GeoJSON.Feature<GeoJSON.Point>[] = [];
    for (const n of this.wsNpc) {
      if (n.q === 1 || n.focus === 1) continue; // 排队者交给长队层，焦点旅客交给独立图层
      for (const [cx, cy] of clusterPoints(n.x, n.y, n.id, 2.4)) {
        feats.push({ type: 'Feature', properties: { c: FLOW_COLOR },
          geometry: { type: 'Point', coordinates: this.projector.ll(cx, cy, A) } });
      }
    }
    this.setData('npc', { type: 'FeatureCollection', features: feats } as GeoJSON.FeatureCollection);
  }

  /**
   * 焦点旅客独立图层：亮青核心点加脉冲光环，点击可看经历与决策。
   * 不做 cluster 放大，每个焦点就是一个点，位置与后端权威坐标一致。
   */
  private renderFocus(): void {
    const A = this.floorAnchor();
    const feats: GeoJSON.Feature<GeoJSON.Point>[] = [];
    for (const n of this.wsNpc) {
      if (n.focus !== 1) continue;
      feats.push({ type: 'Feature', properties: { id: n.id, awaiting: n.awaiting === 1 ? 1 : 0 },
        geometry: { type: 'Point', coordinates: this.projector.ll(n.x, n.y, A) } });
    }
    this.setData('focus', { type: 'FeatureCollection', features: feats } as GeoJSON.FeatureCollection);
  }

  /** 脉冲光环呼吸：半径与描边透明度随帧周期变化，等待决策的旅客节奏更快。 */
  private updateFocusPulse(): void {
    const halo = this.map.getLayer('focus-halo');
    if (!halo) return;
    const period = 48; // 约 2.4 秒一个呼吸周期
    const phase = (this.frame % period) / period * Math.PI * 2;
    const pulse = (Math.sin(phase) + 1) / 2; // 0..1
    this.map.setPaintProperty('focus-halo', 'circle-radius', 8 + pulse * 8);
    this.map.setPaintProperty('focus-halo', 'circle-stroke-opacity', 0.65 - pulse * 0.45);
  }

  /**
   * 排队长龙（纯渲染层）：以 wsQueue.length 为权威队长，按服务点/登机口的队列几何
   * （queueX/queueDir/lanes + 间距 4.2，与后端排位一致）把人沿队列排满；每个逻辑
   * 槽位再放大成 2~3 个小点。队列纵深只随逻辑队长走，视觉放大只增加密度、不拉长队列。
   * 不依赖被 cap150 裁剪的个体点，因此长队始终完整可见。
   */
  private renderQueueCrowd(): void {
    const F = this.floorDef(), A = this.floorAnchor();
    const feats: GeoJSON.Feature<GeoJSON.Point>[] = [];
    const defs: QueueCrowdDef[] = [
      ...F.servicePoints.map((s) => ({ id: s.id, x: s.x, y: s.y, lanes: s.lanes, queueX: s.queueX, queueDir: s.queueDir ?? 1, color: s.color })),
      ...(F.gates || []).map((g) => gateCrowdDef(g.no, g.x, g.y, GATE_CROWD_COLOR)),
    ];
    for (const d of defs) {
      const q = this.wsQueue[d.id];
      if (!q || q.length <= 0) continue;
      for (let i = 0; i < q.length; i++) {
        const slot = queueSlot(d, i);
        for (const [cx, cy] of clusterPoints(slot.x, slot.y, d.id + ':' + i, 1.7)) {
          feats.push({ type: 'Feature', properties: { c: d.color },
            geometry: { type: 'Point', coordinates: this.projector.ll(cx, cy, A) } });
        }
      }
    }
    this.setData('qc', { type: 'FeatureCollection', features: feats } as GeoJSON.FeatureCollection);
  }

  private clearNpcFruit(): void {
    this.npcFruit.forEach((r) => r.m.remove());
    this.npcFruit.clear();
  }

  /** 远处人流：按后端 zone density 在各分区内撒点喂热力图。 */
  private renderWsHeat(): void {
    const F = this.floorDef(), A = this.floorAnchor();
    const feats: GeoJSON.Feature<GeoJSON.Point>[] = [];
    this.wsHeat.forEach((c) => {
      const z = F.zones.find((zz) => zz.id === c.cell);
      if (!z) return;
      const n = Math.min(Math.round(c.density * 0.45), 34);
      for (let i = 0; i < n; i++) {
        const x = z.x + (Math.random() - .5) * z.w;
        const y = z.y + (Math.random() - .5) * z.h;
        feats.push({ type: 'Feature', properties: { w: .8 },
          geometry: { type: 'Point', coordinates: this.projector.ll(x, y, A) } });
      }
    });
    this.setData('heat', { type: 'FeatureCollection', features: feats } as GeoJSON.FeatureCollection);
  }

  /** 队列：分区着色（人工/自助/海关各一）+ 人工/自助两组 DOM，全部后端权威。 */
  private renderWsQueue(): void {
    const F = this.floorDef(), A = this.floorAnchor();
    const rank: Record<string, number> = { green: 0, amber: 1, red: 2 };
    // 一个分区对应多个服务点时（L3 出境边检区 = 人工 + 自助），取较拥堵的一档上色。
    const zoneLevel = (z: { id: string }): string => {
      if (z.id === 'emig') {
        const a = this.wsQueue['emig_manual']?.level || 'green';
        const b = this.wsQueue['emig_ego']?.level || 'green';
        return rank[a] >= rank[b] ? a : b;
      }
      return this.wsQueue[z.id]?.level || 'green';
    };
    const qz = F.zones.filter((z) => ['imm', 'customs', 'security', 'checkin'].includes(z.kind));
    const feats = qz.map((z) => ({
      type: 'Feature',
      properties: { qc: QC[zoneLevel(z)] },
      geometry: { type: 'Polygon', coordinates: this.projector.rectRing(z.x, z.y, z.w, z.h, A) },
    }));
    this.setData('queue', { type: 'FeatureCollection', features: feats } as GeoJSON.FeatureCollection);
    // 后台面板按楼层填充不同服务点：L2 到达边检（imm_*），L3 出发链（值机/安检/出境边检）。
    if (this.floor === 'L3') {
      this.fillQueueGroup('checkin', 'qLenCheckin', 'qWaitCheckin', 'qLvCheckin');
      this.fillQueueGroup('security', 'qLenSecurity', 'qWaitSecurity', 'qLvSecurity');
      this.fillQueueGroup('emig_manual', 'qLenManual', 'qWaitManual', 'qLvManual');
      this.fillQueueGroup('emig_ego', 'qLenEgo', 'qWaitEgo', 'qLvEgo');
    } else {
      this.fillQueueGroup('imm_manual', 'qLenManual', 'qWaitManual', 'qLvManual');
      this.fillQueueGroup('imm_ego', 'qLenEgo', 'qWaitEgo', 'qLvEgo');
    }
  }

  private fillQueueGroup(spId: string, lenId: string, waitId: string, lvId: string): void {
    const q = this.wsQueue[spId];
    if (!q) return;
    const u = UI_STRINGS[this.locale];
    const qLen = document.getElementById(lenId);
    if (qLen) qLen.textContent = q.length + u.personUnit;
    const qWait = document.getElementById(waitId);
    if (qWait) qWait.textContent = this.fmt(q.p50) + ' / ' + this.fmt(q.p90);
    const qLv = document.getElementById(lvId);
    if (qLv) {
      qLv.textContent = ({ green: u.qLvGreen, amber: u.qLvAmber, red: u.qLvRed } as Record<string, string>)[q.level];
      qLv.style.color = QC[q.level];
    }
  }

  private fmt(s: number): string {
    if (!isFinite(s)) return '∞';
    return s < 60 ? Math.round(s) + 's' : Math.round(s / 60) + 'min';
  }

  /* ---------- 捷运小车（总览装饰） ---------- */
  private clearTrainMarkers(): void { this.trainMK.forEach((m) => m.remove()); this.trainMK = []; }
  private drawTrains(): void {
    this.clearTrainMarkers();
    this.trains.forEach(() => {
      const d = document.createElement('div');
      d.style.cssText = 'width:16px;height:16px;border-radius:5px;background:#0EA5E9;border:2px solid #fff;box-shadow:0 0 10px rgba(14,165,233,.8)';
      this.trainMK.push(new maplibregl.Marker({ element: d, anchor: 'center' }).setLngLat(this.projector.ll(0, 0)).addTo(this.map));
    });
  }
  private maybeTrain(): void {
    const lines = this.venue.apm.lines;
    this.trains.forEach((tr, i) => {
      tr.u += tr.dir * .0022;
      if (tr.u > 1) { tr.u = 1; tr.dir = -1; } if (tr.u < 0) { tr.u = 0; tr.dir = 1; }
      const a = lines[i]; if (!a || !this.trainMK[i]) return;
      this.trainMK[i].setLngLat(this.projector.ll(a[0][0] + (a[1][0] - a[0][0]) * tr.u, a[0][1]));
    });
  }

  /* ---------- 样式图层（地图 load 后一次性创建） ---------- */
  private buildLayers(): void {
    const map = this.map;
    /* 总览图层 */
    map.addSource('ovB', { type: 'geojson', data: { type: 'FeatureCollection', features: [] } });
    map.addLayer({ id: 'ovB-fill', type: 'fill', source: 'ovB', paint: { 'fill-color': ['get', 'c'], 'fill-opacity': .78 }, layout: { visibility: 'none' } });
    map.addLayer({ id: 'ovB-line', type: 'line', source: 'ovB', paint: { 'line-color': '#FFFFFF', 'line-width': 2 }, layout: { visibility: 'none' } });
    map.addSource('ovApm', { type: 'geojson', data: { type: 'FeatureCollection', features: [] } });
    map.addLayer({ id: 'ovApm-l', type: 'line', source: 'ovApm', paint: { 'line-color': '#0EA5E9', 'line-width': 3, 'line-dasharray': [2, 1] }, layout: { visibility: 'none' } });
    map.addSource('ovHeat', { type: 'geojson', data: { type: 'FeatureCollection', features: [] } });
    map.addLayer({ id: 'ov-heat', type: 'heatmap', source: 'ovHeat', layout: { visibility: 'none' }, paint: {
      'heatmap-weight': ['get', 'w'], 'heatmap-intensity': 1.1,
      'heatmap-radius': ['interpolate', ['linear'], ['zoom'], 12, 20, 14, 40],
      'heatmap-color': ['interpolate', ['linear'], ['heatmap-density'], 0, 'rgba(56,189,248,0)', .2, 'rgba(56,189,248,.3)', .5, 'rgba(245,158,11,.55)', .8, 'rgba(239,68,68,.7)'] } }, 'ovB-fill');
    /* T2 楼层图层 */
    map.addSource('zones', { type: 'geojson', data: { type: 'FeatureCollection', features: [] } });
    map.addLayer({ id: 'z-fill', type: 'fill', source: 'zones', paint: { 'fill-color': ['get', 'c'], 'fill-opacity': .9 } });
    map.addLayer({ id: 'z-line', type: 'line', source: 'zones', paint: { 'line-color': '#FFFFFF', 'line-width': 1.6 } });
    map.addSource('queue', { type: 'geojson', data: { type: 'FeatureCollection', features: [] } });
    map.addLayer({ id: 'q-fill', type: 'fill', source: 'queue', paint: { 'fill-color': ['get', 'qc'], 'fill-opacity': .28 } });
    map.addLayer({ id: 'q-line', type: 'line', source: 'queue', paint: { 'line-color': ['get', 'qc'], 'line-width': 2.4, 'line-dasharray': [3, 1] } });
    map.addSource('caro', { type: 'geojson', data: { type: 'FeatureCollection', features: [] } });
    map.addLayer({ id: 'caro-l', type: 'line', source: 'caro', paint: { 'line-color': '#3B82F6', 'line-width': 2 } });
    map.addSource('poiFoot', { type: 'geojson', data: { type: 'FeatureCollection', features: [] } });
    map.addLayer({ id: 'pf-fill', type: 'fill', source: 'poiFoot', paint: { 'fill-color': ['get', 'color'], 'fill-opacity': .22 }, filter: ['==', ['get', 'show'], true] });
    map.addLayer({ id: 'pf-line', type: 'line', source: 'poiFoot', paint: { 'line-color': ['get', 'color'], 'line-width': 1, 'line-opacity': .5 }, filter: ['==', ['get', 'show'], true] });
    map.addSource('poi3d', { type: 'geojson', data: { type: 'FeatureCollection', features: [] } });
    map.addLayer({ id: 'p3d', type: 'fill-extrusion', source: 'poi3d',
      paint: { 'fill-extrusion-color': ['get', 'color'], 'fill-extrusion-height': ['get', 'h'], 'fill-extrusion-opacity': .82, 'fill-extrusion-base': 0 } });
    map.addSource('npc', { type: 'geojson', data: { type: 'FeatureCollection', features: [] } });
    map.addSource('qc', { type: 'geojson', data: { type: 'FeatureCollection', features: [] } });
    map.addSource('focus', { type: 'geojson', data: { type: 'FeatureCollection', features: [] } });
    map.addSource('heat', { type: 'geojson', data: { type: 'FeatureCollection', features: [] } });
    this.ensureDynLayers();
    map.addSource('route', { type: 'geojson', data: { type: 'FeatureCollection', features: [] } });
    map.addLayer({ id: 'route-l', type: 'line', source: 'route', paint: { 'line-color': '#0EA5E9', 'line-width': 4, 'line-dasharray': [2, .8], 'line-opacity': .95 } });
  }

  /** 人群圆点 / 热力图层在样式完全稳定后幂等补建（规避 load 瞬间 circle/heatmap 被静默拒绝）。 */
  ensureDynLayers(): void {
    const map = this.map;
    if (!map || !map.isStyleLoaded || !map.isStyleLoaded()) return;
    const vis: 'none' | 'visible' = this.view === 'overview' ? 'none' : 'visible';
    if (!map.getLayer('npc-c')) {
      try { map.addLayer({ id: 'npc-c', type: 'circle', source: 'npc', layout: { visibility: vis }, paint: {
        'circle-color': ['get', 'c'],
        'circle-radius': ['interpolate', ['linear'], ['zoom'], 15, 2.4, 17, 4.6],
        'circle-stroke-color': '#FFFFFF', 'circle-stroke-width': .6, 'circle-opacity': .95 } });
      } catch (e) { console.warn('npc-c layer error:', e); }
    }
    if (map.getLayer('npc-c') && !map.getLayer('npc-qc')) {
      try { map.addLayer({ id: 'npc-qc', type: 'circle', source: 'qc', layout: { visibility: vis }, paint: {
        'circle-color': ['get', 'c'],
        'circle-radius': ['interpolate', ['linear'], ['zoom'], 15, 3.2, 17, 6.2],
        'circle-stroke-color': '#FFFFFF', 'circle-stroke-width': .7, 'circle-opacity': .95 } });
      } catch (e) { console.warn('npc-qc layer error:', e); }
    }
    if (map.getLayer('npc-qc') && !map.getLayer('t2-heat')) {
      try { map.addLayer({ id: 't2-heat', type: 'heatmap', source: 'heat', layout: { visibility: vis }, paint: {
        'heatmap-weight': ['interpolate', ['linear'], ['get', 'w'], 0, .4, 1, 1], 'heatmap-intensity': 1.5,
        'heatmap-radius': ['interpolate', ['linear'], ['zoom'], 14, 16, 16.4, 42],
        'heatmap-color': ['interpolate', ['linear'], ['heatmap-density'], 0, 'rgba(56,189,248,0)', .18, 'rgba(56,189,248,.3)', .45, 'rgba(245,158,11,.55)', .75, 'rgba(239,68,68,.7)'],
        'heatmap-opacity': ['interpolate', ['linear'], ['zoom'], 15.2, .9, 16.2, .45, 17, .28] } }, 'npc-c');
      } catch (e) { console.warn('t2-heat layer error:', e); }
    }
    if (map.getLayer('t2-heat') && !map.getLayer('focus-halo')) {
      try {
        map.addLayer({ id: 'focus-halo', type: 'circle', source: 'focus', layout: { visibility: vis }, paint: {
          'circle-radius': 9, 'circle-color': FOCUS_COLOR, 'circle-opacity': 0,
          'circle-stroke-color': FOCUS_COLOR, 'circle-stroke-width': 1.8,
          'circle-stroke-opacity': .6 } });
        map.addLayer({ id: 'focus-core', type: 'circle', source: 'focus', layout: { visibility: vis }, paint: {
          'circle-radius': ['interpolate', ['linear'], ['zoom'], 15, 4, 17, 7],
          'circle-color': FOCUS_COLOR, 'circle-stroke-color': '#FFFFFF',
          'circle-stroke-width': 1.2, 'circle-opacity': 1 } });
      } catch (e) { console.warn('focus layer error:', e); }
    }
  }

  /* ---------- 相机 ---------- */
  flyTo(immediate?: boolean): void {
    const { map, projector, venue } = this;
    if (this.view === 'overview') {
      const cam = { center: venue.origin, zoom: 13.4, pitch: 58, bearing: -18 };
      if (immediate) map.jumpTo(cam); else map.easeTo(Object.assign({ duration: 1400 }, cam));
    } else {
      const F = this.floorDef();
      const xs = F.zones.flatMap((z) => [z.x - z.w / 2, z.x + z.w / 2]);
      const ys = F.zones.flatMap((z) => [z.y - z.h / 2, z.y + z.h / 2]);
      const b = projector.bounds(
        [[Math.min(...xs), Math.min(...ys)], [Math.max(...xs), Math.max(...ys)]], this.floorAnchor());
      const { pad, bearing, maxZoom } = this.viewPad();
      const opt = { padding: pad, pitch: 52, bearing, maxZoom };
      if (immediate) {
        const cam = map.cameraForBounds(b, opt as never);
        if (cam) map.jumpTo(cam);
      } else map.fitBounds(b, Object.assign({ duration: 1400 }, opt) as never);
    }
  }
  private viewPad(): { pad: maplibregl.PaddingOptions; bearing: number; maxZoom: number } {
    const w = window.innerWidth, h = window.innerHeight;
    if (w > 860) return { pad: { top: 84, bottom: 48, left: 96, right: 372 }, bearing: -14, maxZoom: 16.6 };
    return { pad: { top: 64, bottom: Math.round(h * .52) + 22, left: 62, right: 18 }, bearing: -6, maxZoom: 16.2 };
  }

  /* ---------- 叠加层原语（shell OverlayController 使用） ---------- */
  inverseLocal(lng: number, lat: number): [number, number] {
    return this.projector.inverse(lng, lat, this.floorAnchor());
  }
  /** 经纬度 → 全场所统一局部坐标（相对全场所 origin；GPS 航位推算用）。 */
  inverseVenue(lng: number, lat: number): [number, number] {
    return this.projector.inverse(lng, lat);
  }
  localCenter(x: number, y: number): LngLat {
    return this.projector.ll(x, y, this.floorAnchor());
  }
  /** 相机飞到楼层局部点（替代直接操作底层 map.easeTo）。 */
  flyToLocal(x: number, y: number, o: CameraLocalOptions = {}): void {
    this.map.easeTo({
      center: this.projector.ll(x, y, this.floorAnchor()),
      zoom: o.zoom ?? 16.6, pitch: o.pitch ?? 58, bearing: o.bearing ?? -20,
      duration: o.duration ?? 1600,
    });
  }
  /** 底图点击（引擎无关，回传经纬度）。 */
  onMapClick(handler: (lng: number, lat: number) => void): void {
    this.map.on('click', (e) => handler(e.lngLat.lng, e.lngLat.lat));
  }
  /** 点击拾取：命中焦点核心点返回其 walker id，否则返回 null。 */
  pickFocusAt(point: maplibregl.Point): number | null {
    if (this.view !== 't2') return null;
    const feats = this.map.queryRenderedFeatures(point, { layers: ['focus-core'] });
    if (!feats.length) return null;
    const id = feats[0].properties?.id;
    return id != null ? Number(id) : null;
  }
  addHumanMarker(x: number, y: number, element: HTMLElement): maplibregl.Marker {
    const m = new maplibregl.Marker({ element, anchor: 'bottom', pitchAlignment: 'viewport', rotationAlignment: 'viewport' })
      .setLngLat(this.projector.ll(x, y, this.floorAnchor())).addTo(this.map);
    this.MK.human.push(m); return m;
  }
  clearHumans(): void { this.clear(['human']); }
  addBubbleMarker(x: number, y: number, element: HTMLElement, ttlMs = 11000): maplibregl.Marker {
    const m = new maplibregl.Marker({ element, anchor: 'bottom', offset: [0, -6] })
      .setLngLat(this.projector.ll(x, y, this.floorAnchor())).addTo(this.map);
    this.MK.bubble.push(m);
    setTimeout(() => { m.remove(); const i = this.MK.bubble.indexOf(m); if (i >= 0) this.MK.bubble.splice(i, 1); }, ttlMs);
    return m;
  }
  setRoute(points: Array<[number, number]>): void {
    const coords = points.map(([x, y]) => this.projector.ll(x, y, this.floorAnchor()));
    this.setData('route', { type: 'FeatureCollection', features: [{ type: 'Feature', properties: {},
      geometry: { type: 'LineString', coordinates: coords } }] } as GeoJSON.FeatureCollection);
  }
  clearRoute(): void {
    this.setData('route', { type: 'FeatureCollection', features: [] } as GeoJSON.FeatureCollection);
  }

  /* ---------- source / markers 基础 ---------- */
  setData(sourceId: string, fc: GeoJSON.FeatureCollection): void {
    const src = this.map.getSource(sourceId) as maplibregl.GeoJSONSource | undefined;
    if (src) src.setData(fc);
  }
  private clear(keys: string[]): void {
    keys.forEach((k) => {
      if (k === 'poi') { this.MK.poi.forEach((m) => m.remove()); this.MK.poi.clear(); }
      else { (this.MK as unknown as Record<string, maplibregl.Marker[]>)[k].forEach((m) => m.remove());
        (this.MK as unknown as Record<string, maplibregl.Marker[]>)[k] = []; }
    });
  }

  stop(): void { if (this.timer) { clearInterval(this.timer); this.timer = null; } }
  dispose(): void { this.stop(); this.clearTrainMarkers(); this.map.remove(); }
}

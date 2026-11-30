// 地图引擎抽象：shell 只依赖此接口，不感知底层是 MapLibre 还是高德 JS SDK。
// 坐标口径：局部米坐标（东=x,北=y），inverseLocal 相对楼层锚点，inverseVenue 相对全场所 origin。
import type { VenueConfig, VerticalNodeDef } from '../../config/venue.types';
import type { NpcDto, HeatCellDto, QueueStateDto } from '../api/types';
import type { LngLat } from '../geo';
import type { Locale } from './markers';

export type MapView = 'overview' | 't2';

export interface MapMarkerHandle {
  remove(): void;
}

export interface CameraLocalOptions {
  zoom?: number;
  pitch?: number;
  bearing?: number;
  duration?: number;
}

export interface MapEngine {
  readonly ready: Promise<MapEngine>;
  readonly venue: VenueConfig;

  // 状态（shell 会读 terminal 等）
  view: MapView;
  terminal: string;
  floor: string;
  category: string | null;
  locale: Locale;
  queueLevels: Record<string, string>;

  // 后端权威环境消费
  consumeIndividuals(floor: string, npcs: NpcDto[]): void;
  consumeHeat(floor: string, cells: HeatCellDto[]): void;
  consumeQueue(q: QueueStateDto): void;

  // 状态切换
  setView(v: MapView): void;
  setLocale(l: Locale): void;
  setQueueLevels(m: Record<string, string>): void;
  gotoOverview(): void;
  gotoFloor(terminal: string, level: string): void;
  goToFloorAt(node: VerticalNodeDef, level: string): void;
  setCategory(cat: string | null): void;

  // 仿真 / 我
  start(): void;
  setMe(x: number, y: number): void;
  getBearing(): number;
  setArrivalIndex(i: number): void;
  setOpsLanes(n: number): void;
  setPopulationScale(n: number): void;

  // 渲染 / 相机
  render(): void;
  flyTo(immediate?: boolean): void;
  flyToLocal(x: number, y: number, o?: CameraLocalOptions): void;
  onMapClick(handler: (lng: number, lat: number) => void): void;

  // 坐标换算
  inverseLocal(lng: number, lat: number): [number, number];
  inverseVenue(lng: number, lat: number): [number, number];
  localCenter(x: number, y: number): LngLat;

  // 自定义覆盖物（人 / 气泡 / 路线）
  addHumanMarker(x: number, y: number, element: HTMLElement): MapMarkerHandle;
  clearHumans(): void;
  addBubbleMarker(x: number, y: number, element: HTMLElement, ttlMs?: number): MapMarkerHandle;
  setRoute(points: Array<[number, number]>): void;
  clearRoute(): void;

  // 生命周期
  stop(): void;
  dispose(): void;
}

// 总览（全机场 L0）虚拟楼层：把各航站楼作为 building zone（坐标相对全机场 origin），无 POI/服务点/流线。
import type { VenueConfig, FloorDef, ZoneDef } from '../../config/venue.types';

export function buildOverviewFloor(venue: VenueConfig): FloorDef {
  const zones: ZoneDef[] = venue.terminalOrder.map((id) => {
    const t = venue.terminals[id];
    return { id, kind: 'building', name: t.name, x: t.cx, y: t.cy, w: t.w, h: t.h, color: '#CBD8E8' };
  });
  return { level: '_overview', name: venue.name, lod: 0, zones, pois: [], servicePoints: [] };
}

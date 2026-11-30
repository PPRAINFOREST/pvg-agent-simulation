// 纯渲染层人群几何：把"逻辑人"放大为 2~3 个视觉小点，并沿队列几何排满长龙。
// 只服务视觉，不参与任何逻辑统计（队长 length、p50/p90、ρ 一律以逻辑人数为准）。
// 不依赖 maplibre，可单测。

export const QUEUE_SPACING = 4.2;          // 与后端 engine QUEUE_SPACING 一致（队列纵深每格）
export const LANE_SPAN_DEN = 180;          // lane_span = 180 / lanes（通道横向展开宽度）
export const GATE_QUEUE_OFFSET = 8;        // 登机口排队起点 = 登机口 x - 8

export interface QueueCrowdDef {
  id: string; x: number; y: number; lanes: number;
  queueX: number; queueDir: number; color: string;
}

/** 稳定的字符串哈希 → [0,1)，用于确定性偏移，避免每帧 Math.random 闪烁。 */
export function hash01(s: string): number {
  let h = 2166136261;
  for (let i = 0; i < s.length; i++) { h ^= s.charCodeAt(i); h = Math.imul(h, 16777619); }
  return ((h >>> 0) % 100000) / 100000;
}

/**
 * 一个逻辑点代表 2~3 个真人：围绕逻辑坐标生成 2~3 个紧密、确定性的小点。
 * spread 为散布半径（坐标单位）。排队槽位内取 ~1.7（小于 QUEUE_SPACING，不串格），
 * 流动个体取 ~2.4（人群更松散）。
 */
export function clusterPoints(x: number, y: number, seed: string, spread: number): Array<[number, number]> {
  const n = 2 + (hash01(seed + '|n') < 0.5 ? 1 : 0); // 2 或 3，平均 2.5
  const out: Array<[number, number]> = [];
  for (let k = 0; k < n; k++) {
    const a = hash01(seed + '|a' + k) * Math.PI * 2;
    const r = spread * (0.45 + hash01(seed + '|r' + k) * 0.55);
    out.push([x + Math.cos(a) * r, y + Math.sin(a) * r]);
  }
  return out;
}

/** 第 i 个逻辑排队者所在的队列槽位（与后端 pooled/lanes 排位一致：纵深 i//lanes、横向 i%lanes）。 */
export function queueSlot(d: QueueCrowdDef, i: number): { x: number; y: number } {
  const depth = Math.floor(i / d.lanes);
  const lane = i % d.lanes;
  const laneSpan = LANE_SPAN_DEN / d.lanes;
  return {
    x: d.queueX + d.queueDir * depth * QUEUE_SPACING,
    y: d.y + (lane - (d.lanes - 1) / 2) * laneSpan,
  };
}

/** 登机口队列几何：单列、朝西（queueDir -1），排队起点在登机口西侧 8 单位。 */
export function gateCrowdDef(no: number, x: number, y: number, color: string): QueueCrowdDef {
  return { id: 'gate_' + no, x, y, lanes: 1, queueX: x - GATE_QUEUE_OFFSET, queueDir: -1, color };
}

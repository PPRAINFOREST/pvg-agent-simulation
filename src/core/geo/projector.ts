// 投影：局部米坐标（东=x,北=y）↔ 经纬度。纯数学、无副作用。
export type LngLat = [number, number];
export type LocalPoint = [number, number];

export interface Projector {
  readonly origin: LngLat;
  readonly mlat: number;
  readonly mlng: number;
  /** 米 → 经纬度（anchor 默认全场所 origin） */
  ll(x: number, y: number, anchor?: LngLat): LngLat;
  /** 矩形（中心+宽高，米）→ Polygon coordinates [[ring]] */
  rectRing(cx: number, cy: number, w: number, h: number, anchor?: LngLat): LngLat[][];
  /** 一组局部点 → 经纬度包围盒 [SW, NE] */
  bounds(points: LocalPoint[], anchor?: LngLat): [LngLat, LngLat];
  /** 经纬度 → 米（相对 anchor） */
  inverse(lng: number, lat: number, anchor?: LngLat): LocalPoint;
}

const DEG = Math.PI / 180;

export function createProjector(origin: LngLat): Projector {
  const mlat = 111320;
  const mlng = 111320 * Math.cos(origin[1] * DEG);

  const ll = (x: number, y: number, anchor: LngLat = origin): LngLat => [
    anchor[0] + x / mlng,
    anchor[1] + y / mlat,
  ];

  function rectRing(cx: number, cy: number, w: number, h: number, anchor: LngLat = origin): LngLat[][] {
    const x0 = cx - w / 2;
    const x1 = cx + w / 2;
    const y0 = cy - h / 2;
    const y1 = cy + h / 2;
    return [[
      ll(x0, y0, anchor), ll(x1, y0, anchor), ll(x1, y1, anchor),
      ll(x0, y1, anchor), ll(x0, y0, anchor),
    ]];
  }

  function bounds(points: LocalPoint[], anchor: LngLat = origin): [LngLat, LngLat] {
    let a: LngLat = [Infinity, Infinity];
    let b: LngLat = [-Infinity, -Infinity];
    points.forEach(([x, y]) => {
      const p = ll(x, y, anchor);
      a = [Math.min(a[0], p[0]), Math.min(a[1], p[1])];
      b = [Math.max(b[0], p[0]), Math.max(b[1], p[1])];
    });
    return [a, b];
  }

  function inverse(lng: number, lat: number, anchor: LngLat = origin): LocalPoint {
    return [(lng - anchor[0]) * mlng, (lat - anchor[1]) * mlat];
  }

  return { origin, mlat, mlng, ll, rectRing, bounds, inverse };
}

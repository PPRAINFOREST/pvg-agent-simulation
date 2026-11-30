import { describe, test, expect } from 'vitest';
import {
  hash01, clusterPoints, queueSlot, gateCrowdDef,
  QUEUE_SPACING, LANE_SPAN_DEN, GATE_QUEUE_OFFSET, type QueueCrowdDef,
} from './crowd-geometry';

describe('hash01', () => {
  test('deterministic and within [0,1)', () => {
    expect(hash01('abc')).toBe(hash01('abc'));
    for (let i = 0; i < 500; i++) {
      const v = hash01('seed-' + i);
      expect(v).toBeGreaterThanOrEqual(0);
      expect(v).toBeLessThan(1);
    }
  });
});

describe('clusterPoints（一个逻辑点放大为 2~3 个视觉点）', () => {
  test('每个逻辑点产出 2 或 3 个点，平均约 2.5', () => {
    let total = 0;
    const N = 2000;
    for (let i = 0; i < N; i++) {
      const pts = clusterPoints(0, 0, 'n' + i, 2);
      expect(pts.length).toBeGreaterThanOrEqual(2);
      expect(pts.length).toBeLessThanOrEqual(3);
      total += pts.length;
    }
    expect(total / N).toBeGreaterThan(2.4);
    expect(total / N).toBeLessThan(2.6);
  });

  test('确定性：同 seed 多次结果一致（不闪烁）', () => {
    expect(clusterPoints(10, -5, 'gate_101:7', 1.7))
      .toEqual(clusterPoints(10, -5, 'gate_101:7', 1.7));
  });

  test('偏移不超出散布半径（排队槽位内不串格）', () => {
    for (let i = 0; i < 500; i++) {
      const spread = 1.7;
      for (const [cx, cy] of clusterPoints(100, 200, 'sp:' + i, spread)) {
        const d = Math.hypot(cx - 100, cy - 200);
        expect(d).toBeLessThanOrEqual(spread + 1e-9);
      }
    }
  });
});

describe('queueSlot（队列几何，与后端排位一致）', () => {
  test('单列朝东：纵深沿 +x，y 恒为服务点 y', () => {
    const d: QueueCrowdDef = { id: 'g', x: 400, y: -160, lanes: 1, queueX: 392, queueDir: 1, color: '#000' };
    expect(queueSlot(d, 0)).toEqual({ x: 392, y: -160 });
    expect(queueSlot(d, 1)).toEqual({ x: 392 + QUEUE_SPACING, y: -160 });
    expect(queueSlot(d, 2).x).toBeCloseTo(392 + 2 * QUEUE_SPACING);
  });

  test('双通道朝西：横向左右展开，纵深沿 -x', () => {
    const d: QueueCrowdDef = { id: 'emig_manual', x: 30, y: -90, lanes: 2, queueX: 22, queueDir: -1, color: '#F00' };
    const laneSpan = LANE_SPAN_DEN / 2; // 90
    expect(queueSlot(d, 0)).toEqual({ x: 22, y: -90 - laneSpan / 2 });
    expect(queueSlot(d, 1)).toEqual({ x: 22, y: -90 + laneSpan / 2 });
    expect(queueSlot(d, 2)).toEqual({ x: 22 - QUEUE_SPACING, y: -90 - laneSpan / 2 });
    expect(queueSlot(d, 3).x).toBeCloseTo(22 - QUEUE_SPACING);
  });

  test('四通道 lane 对称分布在服务点 y 两侧', () => {
    const d: QueueCrowdDef = { id: 'emig_ego', x: 30, y: -230, lanes: 4, queueX: 22, queueDir: -1, color: '#0AF' };
    const laneSpan = LANE_SPAN_DEN / 4; // 45
    const ys = [0, 1, 2, 3].map((i) => queueSlot(d, i).y);
    expect(ys).toEqual([-230 - 1.5 * laneSpan, -230 - 0.5 * laneSpan, -230 + 0.5 * laneSpan, -230 + 1.5 * laneSpan]);
    // 对称
    expect(ys[0] + ys[3]).toBeCloseTo(-460);
    expect(ys[1] + ys[2]).toBeCloseTo(-460);
  });

  test('gateCrowdDef：单列、朝西、起点在登机口西侧', () => {
    const d = gateCrowdDef(105, 436, -56, '#6D28D9');
    expect(d.id).toBe('gate_105');
    expect(d.lanes).toBe(1);
    expect(d.queueDir).toBe(-1);
    expect(d.queueX).toBe(436 - GATE_QUEUE_OFFSET);
    expect(queueSlot(d, 3).x).toBeCloseTo(436 - GATE_QUEUE_OFFSET - 3 * QUEUE_SPACING);
    expect(queueSlot(d, 3).y).toBe(-56);
  });
});

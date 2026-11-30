// SimEngine：人群生成/游走/排队/离场，纯 TS、无 DOM/地图。读 FloorDef + SimConfig，通用场所配置化。
// 时间口径：每个 step（约 50ms 视觉帧）代表 sim.simRate 个「模拟秒」；到达/放行/驻留按模拟秒计，
// walker 移动 speed 是米/tick（纯视觉）。排队与队长由 λ、μ 驱动、物理可解释。
import type { FloorDef, SimConfig } from '../../config/venue.types';
import { poisson, rand, pick } from './rng';
import type { Walker } from './types';

const QUEUE_SPACING = 4.2; // 队列前后人间距（米）

export interface EngineOptions {
  floor: FloorDef;
  sim: SimConfig;
  populationScale?: number; // 画面总人数基数（对应 legacy S.scale），默认 1200
  floorShare?: number;      // 本层占比，默认 .55
  arrivalIndex?: number;    // 到达强度档（0-based），默认 2
}

export class SimEngine {
  walkers: Walker[] = [];
  private nextId = 1;
  private enqueueCounter = 0;
  private readonly scale: number;
  private readonly share: number;
  private arrIdx: number;

  constructor(private readonly o: EngineOptions) {
    this.scale = o.populationScale ?? 1200;
    this.share = o.floorShare ?? 0.55;
    this.arrIdx = o.arrivalIndex ?? 2;
    this.reset();
  }

  private get floor(): FloorDef { return this.o.floor; }
  private get simCfg(): SimConfig { return this.o.sim; }

  quota(): number { return Math.round(this.scale * this.share); }

  setArrivalIndex(i: number): void { this.arrIdx = i; }

  reset(): void {
    this.walkers = [];
    for (let i = 0; i < this.quota(); i++) this.walkers.push(this.makeWander());
  }

  /* ---------------- 取点 ---------------- */

  private zoneByKind(kind: string) {
    return this.floor.zones.find((z) => z.kind === kind) || this.floor.zones[0];
  }

  private pointInZone(kind: string): [number, number] {
    const z = this.zoneByKind(kind);
    return [z.x - z.w / 2 + Math.random() * z.w, z.y - z.h / 2 + Math.random() * z.h];
  }

  private carouselPoint(): [number, number] {
    const cs = this.floor.carousels;
    if (cs && cs.length) {
      const c = pick(cs);
      return [c.x + rand(-10, 10), c.y + rand(-5, 5)];
    }
    return this.pointInZone('baggage');
  }

  private spById(id: string) {
    const sp = this.floor.servicePoints.find((s) => s.id === id);
    if (!sp) throw new Error('service point not found: ' + id);
    return sp;
  }

  private flowById(id: string) {
    const f = (this.floor.flows || []).find((x) => x.id === id);
    if (!f) throw new Error('flow not found: ' + id);
    return f;
  }

  /* ---------------- wander（闲逛） ---------------- */

  private pointInRect(z: { x: number; y: number; w: number; h: number }): [number, number] {
    return [z.x - z.w / 2 + Math.random() * z.w, z.y - z.h / 2 + Math.random() * z.h];
  }

  /** 闲逛目标：T2 有完整设施时按原偏好分布；否则（L0 楼层 / 总览）按 zone 面积与 POI 通用取点。 */
  private wanderTarget(): [number, number] {
    interface Cand { w: number; fn: () => [number, number]; }
    const pref: Cand[] = [];
    const addPoi = (cat: string, w: number) => {
      const ps = this.floor.pois.filter((p) => p.category === cat);
      if (ps.length) pref.push({ w, fn: () => { const p = pick(ps); return [p.x + rand(-10, 10), p.y + rand(-10, 10)]; } });
    };
    const addZone = (kind: string, w: number) => {
      const zs = this.floor.zones.filter((z) => z.kind === kind);
      const area = zs.reduce((a, z) => a + z.w * z.h, 0) || 1;
      zs.forEach((z) => pref.push({ w: (w * z.w * z.h) / area, fn: () => this.pointInRect(z) }));
    };
    addPoi('drink', 0.3); addPoi('sim', 0.2); addPoi('charge', 0.12);
    addZone('retail', 0.18); addZone('meet', 0.2);
    const pickW = (list: Cand[], total: number): [number, number] => {
      let r = Math.random() * (total || 1);
      for (const c of list) { r -= c.w; if (r <= 0) return c.fn(); }
      return list[0].fn();
    };
    const pw = pref.reduce((a, c) => a + c.w, 0);
    if (pw >= 0.4) return pickW(pref, pw);
    // fallback：非服务/通行 zone 按面积 + POI 基础权重
    const skip = new Set(['imm', 'customs', 'security', 'corridor']);
    const fb: Cand[] = [];
    const zs = this.floor.zones.filter((z) => !skip.has(z.kind));
    (zs.length ? zs : this.floor.zones).forEach((z) => fb.push({ w: z.w * z.h, fn: () => this.pointInRect(z) }));
    this.floor.pois.forEach((p) => fb.push({ w: 300, fn: () => [p.x + rand(-10, 10), p.y + rand(-10, 10)] }));
    return pickW(fb, fb.reduce((a, c) => a + c.w, 0));
  }

  private poiPoint(cat: string): [number, number] {
    const ps = this.floor.pois.filter((p) => p.category === cat);
    if (ps.length) {
      const p = pick(ps);
      return [p.x + rand(-10, 10), p.y + rand(-10, 10)];
    }
    return this.pointInZone('meet');
  }

  private makeWander(): Walker {
    const w: Walker = {
      id: this.nextId++, x: 0, y: 0, tx: 0, ty: 0,
      speed: rand(1.4, 3), dwell: 0, kind: 'wander',
    };
    [w.x, w.y] = this.wanderTarget();
    this.chooseWander(w);
    return w;
  }

  private chooseWander(w: Walker): void {
    [w.tx, w.ty] = this.wanderTarget();
    w.dwell = 0;
  }

  /* ---------------- flow（流线旅客） ---------------- */

  private currentStep(w: Walker) {
    return this.flowById(w.flowId!).steps[w.stepIndex!];
  }

  private aimAtCurrentStep(w: Walker): void {
    const step = this.currentStep(w);
    let spId = step.servicePointId;
    if (!spId && step.decisionPointId) {
      const dp = (this.floor.decisionPoints || []).find((d) => d.id === step.decisionPointId);
      if (dp && dp.options.length) {
        // 本地装饰用：分流点随机选道（约 55% 自助），真机 T2 由后端人格引擎权威决定。
        spId = Math.random() < 0.55 && dp.options.includes('imm_ego')
          ? 'imm_ego'
          : (dp.options.find((o) => o === 'imm_manual') || dp.options[0]);
      }
    }
    if (!spId) { this.startExit(w); return; }
    const sp = this.spById(spId);
    w.queuedAt = spId;
    w.tx = sp.queueX;
    w.ty = sp.y + rand(-20, 20);
    w.phase = 'toQueue';
  }

  private makeFlow(flowId: string): Walker {
    const w: Walker = {
      id: this.nextId++, x: 0, y: 0, tx: 0, ty: 0,
      speed: rand(2, 4), dwell: 0, kind: 'flow',
      flowId, stepIndex: 0, phase: 'toQueue',
    };
    [w.x, w.y] = this.pointInZone(this.flowById(flowId).spawnZoneKind);
    this.aimAtCurrentStep(w);
    return w;
  }

  /* ---------------- 主推进 ---------------- */

  step(): void {
    const simTimeSec = this.simCfg.simRate; // 每 tick 模拟秒
    this.spawnFlow(simTimeSec);
    this.moveAll();
    this.updateQueues(simTimeSec);
    this.cleanup();
  }

  private spawnFlow(simTimeSec: number): void {
    const flows = this.floor.flows || [];
    if (!flows.length) return;
    const mixSum = flows.reduce((a, f) => a + f.mix, 0) || 1;
    const flowCap = this.quota() * 0.85;
    const levels = this.simCfg.arrivalLevels;
    const perHour = levels[Math.min(this.arrIdx, levels.length - 1)];

    flows.forEach((flow) => {
      const current = this.walkers.filter((w) => w.kind === 'flow').length;
      if (current >= flowCap) return;
      const lambda = ((perHour / 3600) * simTimeSec * flow.mix) / mixSum;
      const n = Math.min(poisson(lambda), Math.floor(flowCap - current));
      for (let i = 0; i < n; i++) this.walkers.push(this.makeFlow(flow.id));
    });
  }

  private moveAll(): void {
    this.walkers.forEach((w) => {
      if (w.phase === 'queue') return; // 队列位置由 updateQueues 决定
      const dx = w.tx - w.x;
      const dy = w.ty - w.y;
      const d = Math.hypot(dx, dy) || 1;
      if (d <= Math.max(w.speed, 1.5)) {
        w.x = w.tx;
        w.y = w.ty;
        this.onArrive(w);
      } else {
        const s = Math.min(d, w.speed);
        w.x += (dx / d) * s;
        w.y += (dy / d) * s;
      }
    });
  }

  private onArrive(w: Walker): void {
    if (w.kind === 'wander') {
      w.dwell++;
      if (w.dwell > 30) this.chooseWander(w);
      return;
    }
    if (w.phase === 'toQueue') {
      w.phase = 'queue';
      // queuedAt 已在 aimAtCurrentStep 选定（分流点可能已选道）。
      w.queuedAt = w.queuedAt ?? this.currentStep(w).servicePointId;
      w.enqueueSeq = this.enqueueCounter++;
    } else if (w.phase === 'toDwell') {
      w.phase = 'dwell';
      w.dwell = 0;
    }
    // dwell / toExit 到达后无需即时动作
  }

  private updateQueues(simTimeSec: number): void {
    this.floor.servicePoints.forEach((sp) => {
      const q = this.walkers
        .filter((w) => w.phase === 'queue' && w.queuedAt === sp.id)
        .sort((a, b) => a.enqueueSeq! - b.enqueueSeq!);

      const laneSpan = 180 / Math.max(1, sp.lanes);
      q.forEach((w, i) => {
        const lane = i % sp.lanes;
        const depth = Math.floor(i / sp.lanes);
        w.x = sp.queueX + depth * QUEUE_SPACING;
        w.y = sp.y + (lane - (sp.lanes - 1) / 2) * laneSpan;
      });

      const mu = sp.serviceRatePerHour / 3600; // 单台 人/秒
      const released = poisson(mu * sp.lanes * simTimeSec);
      for (let i = 0; i < released && i < q.length; i++) this.advanceAfterService(q[i]);
    });

    // flow 驻留计时 + 进入下一步
    this.walkers.forEach((w) => {
      if (w.kind !== 'flow' || w.phase !== 'dwell') return;
      w.dwell++;
      const st = this.currentStep(w);
      if (w.dwell > (st.dwellTicks ?? 50)) {
        w.stepIndex = (w.stepIndex ?? 0) + 1;
        const flow = this.flowById(w.flowId!);
        if ((w.stepIndex ?? 0) >= flow.steps.length) this.startExit(w, flow.exitX);
        else this.aimAtCurrentStep(w);
      }
    });
  }

  private advanceAfterService(w: Walker): void {
    const st = this.currentStep(w);
    w.queuedAt = undefined;
    if (st.afterCarousel) {
      [w.tx, w.ty] = this.carouselPoint();
      w.phase = 'toDwell';
    } else if (st.afterZoneKind) {
      [w.tx, w.ty] = this.pointInZone(st.afterZoneKind);
      w.phase = 'toDwell';
    } else {
      w.stepIndex = (w.stepIndex ?? 0) + 1;
      const flow = this.flowById(w.flowId!);
      if ((w.stepIndex ?? 0) >= flow.steps.length) this.startExit(w, flow.exitX);
      else this.aimAtCurrentStep(w);
    }
  }

  private startExit(w: Walker, exitX?: number): void {
    w.phase = 'toExit';
    if (exitX !== undefined) {
      w.tx = exitX;
      w.ty = w.y;
    }
  }

  private cleanup(): void {
    // 移除走到出口的 flow
    this.walkers = this.walkers.filter((w) => {
      if (w.kind === 'flow' && w.phase === 'toExit') {
        const exitX = this.flowById(w.flowId!).exitX;
        if (exitX !== undefined) return exitX < 0 ? w.x > exitX : w.x < exitX;
      }
      return true;
    });

    // wander 作为弹性填充：维持总数 = quota（flow 动态，wander 多退少补）
    const flowCount = this.walkers.filter((w) => w.kind === 'flow').length;
    const targetWander = Math.max(0, this.quota() - flowCount);
    let wanderCount = this.walkers.filter((w) => w.kind === 'wander').length;
    if (wanderCount > targetWander) {
      let remove = wanderCount - targetWander;
      this.walkers = this.walkers.filter((w) => {
        if (w.kind === 'wander' && remove > 0) { remove--; return false; }
        return true;
      });
    } else {
      let guard = 0;
      while (wanderCount < targetWander && guard++ < this.quota()) {
        this.walkers.push(this.makeWander());
        wanderCount++;
      }
    }
  }

  queueLengths(): Record<string, number> {
    const out: Record<string, number> = {};
    this.floor.servicePoints.forEach((sp) => {
      out[sp.id] = this.walkers.filter((w) => w.phase === 'queue' && w.queuedAt === sp.id).length;
    });
    return out;
  }
}

// Walker：仿真中的一个人（局部米坐标）。引擎只产出状态，渲染由 shell/map 负责。

export type WalkerKind = 'flow' | 'wander';

// flow 旅客状态机
export type FlowPhase = 'toQueue' | 'queue' | 'toDwell' | 'dwell' | 'toExit';

export interface Walker {
  id: number;
  x: number; y: number;
  tx: number; ty: number;
  speed: number; // 米/tick（视觉速度）
  dwell: number;
  kind: WalkerKind;
  // flow 专用
  flowId?: string;
  stepIndex?: number;
  phase?: FlowPhase;
  queuedAt?: string;   // 当前排队服务点 id
  enqueueSeq?: number; // 入队顺序（先到先排）
}

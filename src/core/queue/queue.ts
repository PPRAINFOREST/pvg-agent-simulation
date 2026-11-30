// 排队模型（纯数学、无副作用）：M/M/s 稳态（Erlang C）+ Little's Law + 等级判定。
// 单位统一用「人 / 秒」；服务点配置是人/小时，调用处自行换算。

export type QueueLevel = 'green' | 'amber' | 'red';

export interface QueueMetrics {
  arrivalPerSec: number;
  servicePerSec: number;
  servers: number;
  offeredLoad: number;   // a = λ/μ（Erlang）
  utilization: number;   // ρ = a/s
  waitProb: number;      // Erlang C：到达需等待的概率
  queueLength: number;   // Lq：队列中平均人数
  systemLength: number;  // L：系统中平均人数
  waitSec: number;       // Wq：平均等待
  sojournSec: number;    // W：平均逗留
  waitP90Sec: number;    // 等待 90 分位
}

// Erlang C：等待概率
function erlangC(a: number, s: number): number {
  let sum = 0;
  let term = 1; // a^0 / 0!
  for (let n = 0; n < s; n++) {
    sum += term;
    term *= a / (n + 1);
  }
  // term = a^s / s!
  const rho = a / s;
  const tail = term / (1 - rho);
  const p0 = 1 / (sum + tail);
  return tail * p0;
}

export function mmc(arrivalPerSec: number, servicePerSec: number, servers: number): QueueMetrics {
  const lambda = Math.max(0, arrivalPerSec);
  const mu = Math.max(1e-9, servicePerSec);
  const s = Math.max(1, Math.round(servers));
  const a = lambda / mu;
  const rho = a / s;

  if (rho >= 1) {
    // 不稳定：到达 ≥ 容量，队长无界
    return {
      arrivalPerSec: lambda, servicePerSec: mu, servers: s,
      offeredLoad: a, utilization: rho, waitProb: 1,
      queueLength: Infinity, systemLength: Infinity,
      waitSec: Infinity, sojournSec: Infinity, waitP90Sec: Infinity,
    };
  }

  const c = erlangC(a, s);
  const lq = c * (rho / (1 - rho));
  const wq = lambda > 0 ? lq / lambda : 0;
  const w = wq + 1 / mu;
  const l = lambda * w;
  const serveRate = s * mu - lambda; // 条件等待的指数率
  let p90 = 0;
  if (c > 0.1 && serveRate > 0) p90 = Math.log(10 * c) / serveRate;

  return {
    arrivalPerSec: lambda, servicePerSec: mu, servers: s,
    offeredLoad: a, utilization: rho, waitProb: c,
    queueLength: lq, systemLength: l,
    waitSec: wq, sojournSec: w, waitP90Sec: p90,
  };
}

// Little's Law：由系统中现有人数与总服务能力反推平均等待（legacy updateQueueStats 口径）。
export function littleWait(systemPeople: number, servers: number, servicePerHour: number): number {
  const capacityPerSec = (servers * servicePerHour) / 3600;
  if (capacityPerSec <= 0) return Infinity;
  return systemPeople / capacityPerSec;
}

export function levelForWait(waitSec: number, amberSec = 300, redSec = 900): QueueLevel {
  if (waitSec >= redSec) return 'red';
  if (waitSec >= amberSec) return 'amber';
  return 'green';
}

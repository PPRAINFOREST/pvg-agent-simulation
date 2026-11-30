// 随机工具（确定性可选种子后续扩展；当前用 Math.random）。

// 泊松随机数（CDF 逆变换）：mean=期望发生数
export function poisson(mean: number): number {
  if (mean <= 0) return 0;

  // 大均值：正态近似（同时避免 exp(-mean) 下溢导致 CDF 恒 0）
  if (mean > 100) {
    const u = Math.random() || 1e-9;
    const v = Math.random();
    const z = Math.sqrt(-2 * Math.log(u)) * Math.cos(2 * Math.PI * v);
    return Math.max(0, Math.round(mean + Math.sqrt(mean) * z));
  }

  // CDF 逆变换：cdf 累加 P(X=k)，单调趋向 1，必退出
  let k = 0;
  let pmf = Math.exp(-mean); // P(0)
  let cdf = pmf;
  const r = Math.random();
  while (cdf < r) {
    k++;
    pmf *= mean / k; // P(k)
    cdf += pmf;
  }
  return k;
}

export function rand(a: number, b: number): number {
  return a + Math.random() * (b - a);
}

export function pick<T>(arr: readonly T[]): T {
  return arr[Math.floor(Math.random() * arr.length)];
}

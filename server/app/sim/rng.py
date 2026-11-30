"""随机工具（移植自前端 core/sim/rng.ts）。

同时提供模块级函数（全局随机流）与可种子化的 RNG 类（仿真引擎用，保证可复现）。
"""
import math
import random


def poisson(mean: float, r: random.Random | None = None) -> int:
    r = r or random
    if mean <= 0:
        return 0
    # 大均值：正态近似（避免 exp(-mean) 下溢）
    if mean > 100:
        u = r.random() or 1e-9
        v = r.random()
        z = math.sqrt(-2 * math.log(u)) * math.cos(2 * math.pi * v)
        return max(0, round(mean + math.sqrt(mean) * z))
    # CDF 逆变换
    k = 0
    pmf = math.exp(-mean)
    cdf = pmf
    x = r.random()
    while cdf < x:
        k += 1
        pmf *= mean / k
        cdf += pmf
    return k


def rand(a: float, b: float, r: random.Random | None = None) -> float:
    return a + (r or random).random() * (b - a)


def pick(arr, r: random.Random | None = None):
    return (r or random).choice(arr)


class RNG:
    """绑定独立随机流的仿真随机源（可注入 seed，便于复现与单测）。"""

    def __init__(self, seed=None):
        self._r = random.Random(seed)

    def poisson(self, mean: float) -> int:
        return poisson(mean, self._r)

    def rand(self, a: float, b: float) -> float:
        return rand(a, b, self._r)

    def pick(self, arr):
        return self._r.choice(arr)

    def gauss(self, mu: float, sigma: float) -> float:
        return self._r.gauss(mu, sigma)

    def random(self) -> float:
        return self._r.random()

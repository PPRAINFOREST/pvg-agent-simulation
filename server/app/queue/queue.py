"""排队模型（M/M/s Erlang C + Little's Law + 等级判定），移植自前端 core/queue/queue.ts。

单位：人 / 秒；服务点配置是人/小时，调用处换算。
"""
import math


def _erlang_c(a: float, s: int) -> float:
    total = 0.0
    term = 1.0  # a^0 / 0!
    for n in range(s):
        total += term
        term *= a / (n + 1)
    # term = a^s / s!
    rho = a / s
    tail = term / (1 - rho)
    p0 = 1 / (total + tail)
    return tail * p0


def mmc(arrival_per_sec: float, service_per_sec: float, servers: int) -> dict:
    lam = max(0.0, arrival_per_sec)
    mu = max(1e-9, service_per_sec)
    s = max(1, round(servers))
    a = lam / mu
    rho = a / s
    base = {"arrivalPerSec": lam, "servicePerSec": mu, "servers": s, "offeredLoad": a, "utilization": rho}
    if rho >= 1:
        return base | {
            "waitProb": 1, "queueLength": math.inf, "systemLength": math.inf,
            "waitSec": math.inf, "sojournSec": math.inf, "waitP90Sec": math.inf,
        }
    c = _erlang_c(a, s)
    lq = c * rho / (1 - rho)
    wq = lq / lam if lam > 0 else 0
    w = wq + 1 / mu
    l = lam * w
    serve_rate = s * mu - lam
    p90 = math.log(10 * c) / serve_rate if c > 0.1 and serve_rate > 0 else 0
    return base | {
        "waitProb": c, "queueLength": lq, "systemLength": l,
        "waitSec": wq, "sojournSec": w, "waitP90Sec": p90,
    }


def little_wait(system_people: float, servers: int, service_per_hour: float) -> float:
    capacity = (servers * service_per_hour) / 3600
    if capacity <= 0:
        return math.inf
    return system_people / capacity


def level_for_wait(wait_sec: float, amber_sec: float = 300, red_sec: float = 900) -> str:
    if wait_sec >= red_sec:
        return "red"
    if wait_sec >= amber_sec:
        return "amber"
    return "green"

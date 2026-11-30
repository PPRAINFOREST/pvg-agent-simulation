"""自动评估报告的确定性指标采集。

所有数字均来自仿真引擎的事件日志与实时状态，不做任何外部假设。
仅依赖标准库与既有队列工具，保证可复现、可在无大模型环境运行。
"""
from __future__ import annotations

from app.queue.queue import level_for_wait


def _percentile(sorted_values, p):
    """线性插值分位数，口径与 numpy.percentile 默认方法一致。"""
    n = len(sorted_values)
    if n == 0:
        return 0.0
    if n == 1:
        return float(sorted_values[0])
    k = (n - 1) * p
    lo = int(k)
    hi = min(lo + 1, n - 1)
    if lo == hi:
        return float(sorted_values[lo])
    return sorted_values[lo] + (sorted_values[hi] - sorted_values[lo]) * (k - lo)


def _wait_stats(values):
    if not values:
        return {"samples": 0, "mean": 0.0, "median": 0.0,
                "p90": 0.0, "max": 0.0}
    sv = sorted(values)
    n = len(sv)
    return {
        "samples": n,
        "mean": round(sum(sv) / n, 1),
        "median": round(_percentile(sv, 0.5), 1),
        "p90": round(_percentile(sv, 0.9), 1),
        "max": round(sv[-1], 1),
    }


def collect_metrics(engine, seed=None):
    """遍历一次事件日志，聚合等待、分流、换队、推荐遵从等全部指标。"""
    records = engine.events.records()
    sim_rate = engine.sim.get("simRate", 1)

    sp_defs = engine.service_point_defs()
    sp_mode = {sp["id"]: sp.get("mode", "manual") for sp in sp_defs}

    spawned = exited = enqueued = completed = jockeys = 0
    waits_all = []
    waits_by_sp = {}
    chosen_by_sp = {}
    jockey_by_sp = {}
    rec_received = rec_followed = 0

    for r in records:
        t = r["type"]
        if t == "spawn":
            spawned += 1
        elif t == "exit":
            exited += 1
        elif t == "enqueue":
            enqueued += 1
        elif t == "service_complete":
            completed += 1
            sp = r.get("sp")
            w = r.get("wait_sec", 0)
            waits_all.append(w)
            waits_by_sp.setdefault(sp, []).append(w)
        elif t == "jockey":
            jockeys += 1
            sp = r.get("sp")
            jockey_by_sp[sp] = jockey_by_sp.get(sp, 0) + 1
        elif t == "choose_channel":
            chosen = r.get("chosen")
            chosen_by_sp[chosen] = chosen_by_sp.get(chosen, 0) + 1
            rec = r.get("recommendation")
            if rec:
                rec_received += 1
                if rec == chosen:
                    rec_followed += 1

    current_queues = []
    ql = engine.queue_lengths()
    for sp in sp_defs:
        sid = sp["id"]
        length = ql.get(sid, 0)
        lanes = sp.get("lanes", 1)
        rate = sp.get("serviceRatePerHour", 120)
        capacity = (rate / 3600) * lanes
        est_wait = length / capacity if capacity > 0 else 0.0
        current_queues.append({
            "sp": sid,
            "mode": sp_mode.get(sid, "manual"),
            "length": length,
            "lanes": lanes,
            "rate_per_hour": rate,
            "estimated_wait_sec": round(est_wait, 1),
            "level": level_for_wait(est_wait),
        })

    bottleneck = max(current_queues, key=lambda q: q["estimated_wait_sec"],
                     default=None)

    total_choices = sum(chosen_by_sp.values())
    mode_split = {}
    for sid, cnt in chosen_by_sp.items():
        m = sp_mode.get(sid, "manual")
        mode_split.setdefault(m, {"count": 0})["count"] += cnt
    for d in mode_split.values():
        d["share"] = round(d["count"] / total_choices, 3) if total_choices else 0.0

    channels_by_sp = [
        {"sp": sid, "mode": sp_mode.get(sid, "manual"), "count": cnt,
         "share": round(cnt / total_choices, 3) if total_choices else 0.0}
        for sid, cnt in sorted(chosen_by_sp.items(), key=lambda kv: -kv[1])
    ]

    return {
        "meta": {
            "floor_id": engine.floor.get("level") or engine.floor.get("id"),
            "floor_name": (engine.floor.get("name") or {}).get("zh"),
            "tick": engine.tick,
            "sim_rate": sim_rate,
            "elapsed_sec": round(engine.tick * sim_rate, 1),
            "quota": engine.quota(),
            "seed": seed,
            "population_scale": engine.population_scale,
            "floor_share": engine.floor_share,
            "arrival_index": engine.arrival_index,
        },
        "counts": {
            "spawned": spawned,
            "enqueued": enqueued,
            "services_completed": completed,
            "exited": exited,
            "jockeys": jockeys,
        },
        "wait": {
            "overall": _wait_stats(waits_all),
            "by_sp": {sid: _wait_stats(v) for sid, v in waits_by_sp.items()},
        },
        "channels": {
            "total_choices": total_choices,
            "mode_split": mode_split,
            "by_sp": channels_by_sp,
        },
        "recommendation": {
            "received": rec_received,
            "followed": rec_followed,
            "compliance_rate": round(rec_followed / rec_received, 3)
            if rec_received else 0.0,
        },
        "jockey": {
            "total": jockeys,
            "rate_per_enqueue": round(jockeys / enqueued, 3)
            if enqueued else 0.0,
            "by_sp": jockey_by_sp,
        },
        "current_queues": current_queues,
        "bottleneck": bottleneck,
    }

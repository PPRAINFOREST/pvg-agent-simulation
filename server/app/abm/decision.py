"""旅客决策：资格判定、JSQ 推荐、多重 logit 选道、组内换队。

全部为纯函数（rng 注入），不含网络与全局状态，方便单测与在 rl/ 训练环境复用。
通道 channel 结构：
    {"id": str, "mode": "manual" | "ego" | None, "queue_len": int,
     "lanes": int, "service_sec": float}
"""
from __future__ import annotations

import math
import random


def expected_wait_sec(queue_len: int, lanes: int, service_sec: float) -> float:
    """Little 法则粗估：队列人数 ÷ 总服务率（秒）。"""
    cap = max(1, lanes) / max(1.0, service_sec)
    return max(0.0, queue_len) / cap if cap > 0 else math.inf


def _logit(p: float) -> float:
    p = min(0.98, max(0.02, p))
    return math.log(p / (1.0 - p))


def _softmax_sample(utils: list[float], rng: random.Random) -> int:
    m = max(utils)
    exps = [math.exp(u - m) for u in utils]
    total = sum(exps) or 1.0
    r = rng.random() * total
    acc = 0.0
    for i, e in enumerate(exps):
        acc += e
        if r <= acc:
            return i
    return len(exps) - 1


def jsq_recommend(channels: list[dict]) -> str | None:
    """最短队（Join the Shortest Queue）推荐：返回预计等待最短的通道 id。"""
    if not channels:
        return None
    best = min(channels, key=lambda c: expected_wait_sec(c["queue_len"], c["lanes"], c["service_sec"]))
    return best["id"]


def feasible_channels(persona, channels: list[dict]) -> list[dict]:
    """资格过滤：无自助资格者，自助通道不可选。"""
    out = []
    for c in channels:
        if c.get("mode") == "ego" and not persona.ego_eligible:
            continue
        out.append(c)
    return out or list(channels)


def _channel_cn(mode: str | None) -> str:
    return "自助通关" if mode == "ego" else "人工通道"


def choose_channel_explained(persona, channels: list[dict], recommendation: str | None,
                             weights: dict, rng: random.Random):
    """同 choose_channel，但额外返回一条可解释决策轨迹 trace（信息输入/效用分解/中文思考）。

    真机热路径用 choose_channel 即可；trace 用于离线留档、演示与评审，解释每位旅客
    「看到了哪些信息 → 如何权衡 → 最终选哪条道」。
    """
    feas = feasible_channels(persona, channels)
    feas_ids = {c["id"] for c in feas}
    beta_wait = weights.get("betaWait", 1.4)
    beta_rec = weights.get("betaRecommend", 1.8)
    # 分流点物理紧急度：越赶飞机对排队越敏感（等待权重随 urgency 放大），
    # 高峰人工长、自助短时，高紧急旅客会无需引导就自主涌向更快的自助通道。
    beta_urg = weights.get("betaUrgency", 1.5)
    urg = max(0.0, min(1.0, getattr(persona, "urgency", 0.0) or 0.0))
    beta_wait_eff = beta_wait * (1.0 + beta_urg * urg)
    rec_received = bool(persona.app_use and recommendation)

    rows, utils = [], []
    for c in channels:
        wait = expected_wait_sec(c["queue_len"], c["lanes"], c["service_sec"])
        ok = c["id"] in feas_ids
        wait_term = -beta_wait_eff * (wait / 60.0) if ok else 0.0
        pref_term = _logit(persona.ego_preference) if (ok and c.get("mode") == "ego") else 0.0
        rec_term = beta_rec * persona.compliance if (
            ok and persona.app_use and recommendation == c["id"]) else 0.0
        total = wait_term + pref_term + rec_term if ok else None
        rows.append({
            "id": c["id"], "mode": c.get("mode"), "feasible": ok,
            "queue_len": c["queue_len"], "lanes": c["lanes"],
            "service_sec": round(c["service_sec"], 1), "wait_sec": round(wait, 1),
            "infeasible_reason": "无自助通关资格" if (not ok and c.get("mode") == "ego") else None,
            "wait_term": round(wait_term, 2), "preference_term": round(pref_term, 2),
            "recommend_term": round(rec_term, 2),
            "total": round(total, 2) if total is not None else None, "prob": 0.0,
        })
        if ok:
            utils.append(total)

    m = max(utils)
    exps = [math.exp(u - m) for u in utils]
    total_exp = sum(exps) or 1.0
    probs = [e / total_exp for e in exps]
    pi = 0
    for r in rows:
        if r["feasible"]:
            r["prob"] = round(probs[pi], 3)
            pi += 1

    chosen = feas[_softmax_sample(utils, rng)]["id"]
    reason = _build_reason(persona, rows, recommendation, rec_received, chosen)

    trace = {
        "archetype": persona.archetype,
        "persona_name": persona.name_i18n,
        "persona": {
            "ego_eligible": persona.ego_eligible, "app_use": persona.app_use,
            "ego_preference": round(persona.ego_preference, 2),
            "compliance": round(persona.compliance, 2),
            "urgency": round(persona.urgency, 2),
            "patience_sec": round(persona.patience_sec, 1),
            "jockey_prob": round(persona.jockey_prob, 2),
        },
        "recommendation": recommendation,
        "recommendation_received": rec_received,
        "split_urgency": round(urg, 3),
        "beta_wait_eff": round(beta_wait_eff, 3),
        "channels": rows,
        "chosen": chosen,
        "chosen_name": _channel_cn(next(r["mode"] for r in rows if r["id"] == chosen)),
        "reason_zh": reason,
    }
    return chosen, trace


def choose_channel(persona, channels: list[dict], recommendation: str | None,
                   weights: dict, rng: random.Random) -> str:
    """在分流点选道（多重 logit）。

    效用 = 等待成本（越短越好）+ 自助基础意愿（仅自助通道）+ 推荐增益（仅用 App 且被推荐，
    增益乘遵从度）。不用 App 时推荐项消失；无资格时自助通道已被过滤。
    """
    chosen, _ = choose_channel_explained(persona, channels, recommendation, weights, rng)
    return chosen


def _build_reason(persona, rows: list[dict], recommendation: str | None,
                  rec_received: bool, chosen: str) -> str:
    """把一次规则决策转写成第一人称的中文「思考」，用于可解释留档。"""
    byid = {r["id"]: r for r in rows}
    ego = next((r for r in rows if r["mode"] == "ego"), None)
    man = next((r for r in rows if r["mode"] == "manual"), None)
    name = persona.name_i18n.get("zh", "旅客")
    s = [f"我是{name}。"]

    if ego and not ego["feasible"]:
        s.append("我的护照或情况不满足自助通关条件，自助闸机走不了，只能排人工通道。")
    elif ego:
        s.append("我符合自助通关条件。")

    if persona.app_use and ego and man:
        s.append(f"手机小程序显示，人工约{round(man['wait_sec'])}秒、自助约{round(ego['wait_sec'])}秒。")
    elif ego and man:
        s.append(f"我没开小程序，只凭眼睛看：人工约{man['queue_len']}人、自助约{ego['queue_len']}人。")

    if rec_received:
        rec_cn = _channel_cn(byid[recommendation]["mode"]) if recommendation in byid else "较短的通道"
        listen = "我比较听这类建议" if persona.compliance >= 0.6 else "我一般不太爱听这类建议"
        s.append(f"小程序推荐我走{rec_cn}，{listen}。")
    elif persona.app_use:
        s.append("小程序这次没特别推荐，我自己判断。")

    ego_id = ego["id"] if ego else None
    man_id = man["id"] if man else None
    pushed_to_ego = bool(ego and ego["feasible"] and chosen == ego_id
                         and persona.ego_preference <= 0.4)
    fell_to_manual = bool(ego and ego["feasible"] and chosen == man_id
                          and persona.ego_preference >= 0.6)

    if not pushed_to_ego and persona.ego_preference <= 0.4:
        s.append("我更习惯到人工柜台，觉得更踏实。")
    if not fell_to_manual and persona.ego_preference >= 0.6:
        s.append("我自己平时就爱用自助机，省事。")
    if persona.urgency >= 0.8:
        s.append("我下一段时间很紧，只想尽快过去。")

    chosen_cn = _channel_cn(byid[chosen]["mode"])
    if pushed_to_ego:
        s.append("虽然我更习惯人工柜台，但人工排得实在太久、等不起，为了省时间还是走自助。")
    elif fell_to_manual:
        s.append("虽然我平时爱用自助，但这会儿自助也要等，我还是先排了人工。")
    elif rec_received and recommendation != chosen:
        s.append(f"但我还是按自己的判断，选了{chosen_cn}。")
    else:
        s.append(f"综合下来，我选{chosen_cn}。")
    return "".join(s)


def choose_initial_lane(lane_lengths: list[int], rng: random.Random, beta: float = 0.5) -> int:
    """进组后选一条具体通道（柜台/自助机）：偏向更短的队，带概率扰动。"""
    if not lane_lengths:
        return 0
    utils = [-beta * n for n in lane_lengths]
    return _softmax_sample(utils, rng)


def maybe_jockey(persona, current_lane: int, lane_waits: list[float],
                 waited_sec: float, gap_min_sec: float, rng: random.Random) -> int | None:
    """组内换队：等过耐心、且某条邻道预计至少快 gap_min_sec，才以 jockey_prob 换。

    返回新 lane 编号；不换返回 None。换队的移动代价（约 10 秒）由调用方计入。
    """
    if waited_sec < persona.patience_sec or len(lane_waits) <= 1:
        return None
    my_wait = lane_waits[current_lane]
    candidates = [
        (i, w) for i, w in enumerate(lane_waits)
        if i != current_lane and my_wait - w >= gap_min_sec
    ]
    if not candidates:
        return None
    if rng.random() >= persona.jockey_prob:
        return None
    return min(candidates, key=lambda t: t[1])[0]

"""旅客动作池：仅模拟旅客叶子使用，包装 abm 纯函数。

感知计算工具 perceive、estimate_wait、check_feasible、find_poi、plan_trip 只给事实，
不替大模型选择。执行工具 move、select_channel、run_errand、wait 在大模型拍板后调用，
负责更新旅客情境状态。模式 A 下不调用任何含 softmax 或概率掷骰的决策函数。
"""
from __future__ import annotations

import math
import random

from app.abm.decision import expected_wait_sec
from app.abm.errands import (
    DEPARTURE_HARD,
    DEPARTURE_RATE_PER_SEC,
    DEPARTURE_SAFE,
    NEED_CATEGORIES,
    POI_CATEGORY_MAP,
    grow,
    nearest_poi,
    sample_errand_timing,
    timing_mid,
)
from app.agent.registry import CapabilityRegistry, ToolContext


# ----------------------------------------------------------------------
# 辅助函数
# ----------------------------------------------------------------------
def _state(ctx: ToolContext):
    if ctx.passenger_state is None:
        raise ValueError("缺少旅客情境状态")
    return ctx.passenger_state


def _env(ctx: ToolContext):
    if ctx.environment is None:
        raise ValueError("缺少环境上下文")
    return ctx.environment


def _rng(ctx: ToolContext) -> random.Random:
    return ctx.rng or random.Random()


def _sp(ctx: ToolContext, sp_id: str) -> dict | None:
    return next((s for s in _env(ctx).service_points if s["id"] == sp_id), None)


def _poi(ctx: ToolContext, poi_id: str) -> dict | None:
    return next((p for p in _env(ctx).pois if p["id"] == poi_id), None)


def _advance(ctx: ToolContext, dt_sec: float) -> dict:
    """推进时间，四类需求与紧急度同涨。环境侧随机由 rng 控制，大模型决策不在这里。"""
    state = _state(ctx)
    archetype = ctx.persona.get("archetype", "young_student")
    new_dep = grow(state.needs, state.departure, archetype, max(0.0, dt_sec))
    state.departure = new_dep
    state.elapsed_sec += max(0.0, dt_sec)
    if state.departure >= DEPARTURE_HARD:
        state.finished = True
        state.current_phase = "hard_exit"
    return state.public_view()


def _distance(x1, y1, x2, y2) -> float:
    return math.hypot(x2 - x1, y2 - y1)


# ----------------------------------------------------------------------
# 感知计算工具
# ----------------------------------------------------------------------
async def perceive(args: dict, ctx: ToolContext) -> dict:
    state = _state(ctx)
    points = [
        {
            "id": s["id"],
            "mode": s.get("mode"),
            "queue_len": s.get("queue_len", 0),
            "lanes": s.get("lanes", 1),
            "service_sec": round(s.get("service_sec", 30.0), 1),
        }
        for s in _env(ctx).service_points
    ]
    return {
        "position": {"x": round(state.x, 1), "y": round(state.y, 1)},
        "phase": state.current_phase,
        "departure": round(state.departure, 1),
        "needs": {k: round(v, 2) for k, v in state.needs.items()},
        "service_points": points,
    }


async def estimate_wait(args: dict, ctx: ToolContext) -> dict:
    sp = _sp(ctx, args["channel_id"])
    if sp is None:
        raise ValueError(f"通道不存在：{args['channel_id']}")
    wait = expected_wait_sec(
        sp.get("queue_len", 0), sp.get("lanes", 1), sp.get("service_sec", 30.0)
    )
    return {
        "channel_id": sp["id"],
        "mode": sp.get("mode"),
        "estimated_wait_sec": round(wait, 1),
    }


async def check_feasible(args: dict, ctx: ToolContext) -> dict:
    ego_eligible = bool(ctx.persona.get("ego_eligible", False))
    rows = []
    for s in _env(ctx).service_points:
        ok = True
        reason = None
        if s.get("mode") == "ego" and not ego_eligible:
            ok = False
            reason = "无自助通关资格"
        rows.append({"id": s["id"], "mode": s.get("mode"),
                     "feasible": ok, "infeasible_reason": reason})
    return {"ego_eligible": ego_eligible, "channels": rows}


async def find_poi(args: dict, ctx: ToolContext) -> dict:
    state = _state(ctx)
    category = args["category"]
    if category not in NEED_CATEGORIES:
        raise ValueError(f"未知需求类别：{category}")
    poi = nearest_poi(category, state.x, state.y, _env(ctx).pois)
    if poi is None:
        return {"category": category, "found": None}
    dist = _distance(state.x, state.y, poi["x"], poi["y"])
    return {
        "category": category,
        "found": {
            "id": poi["id"],
            "poi_category": poi.get("category"),
            "position": {"x": poi["x"], "y": poi["y"]},
            "distance_m": round(dist, 1),
            "walk_sec": round(dist / max(0.1, state.speed), 1),
        },
    }


async def plan_trip(args: dict, ctx: ToolContext) -> dict:
    state = _state(ctx)
    env = _env(ctx)
    poi = _poi(ctx, args["poi_id"])
    if poi is None:
        raise ValueError(f"点位不存在：{args['poi_id']}")
    anchor = env.anchor or {"x": 0.0, "y": 0.0}
    pc = poi.get("category", "toilet")
    mid = timing_mid(pc)
    walk_to = _distance(state.x, state.y, poi["x"], poi["y"]) / max(0.1, state.speed)
    walk_back = _distance(poi["x"], poi["y"], anchor["x"], anchor["y"]) / max(0.1, state.speed)
    dwell = mid["pre"] + mid["service"] + mid["post"]
    total = walk_to + dwell + walk_back
    dep_after = state.departure + DEPARTURE_RATE_PER_SEC * total
    return {
        "poi_id": poi["id"],
        "walk_to_sec": round(walk_to, 1),
        "dwell_sec": round(dwell, 1),
        "walk_back_sec": round(walk_back, 1),
        "total_sec": round(total, 1),
        "departure_after": round(dep_after, 1),
        "time_ok": dep_after <= DEPARTURE_SAFE,
    }


# ----------------------------------------------------------------------
# 执行工具
# ----------------------------------------------------------------------
async def move(args: dict, ctx: ToolContext) -> dict:
    state = _state(ctx)
    if "poi_id" in args:
        poi = _poi(ctx, args["poi_id"])
        if poi is None:
            raise ValueError(f"点位不存在：{args['poi_id']}")
        tx, ty = poi["x"], poi["y"]
    else:
        tx, ty = float(args["target_x"]), float(args["target_y"])
    dist = _distance(state.x, state.y, tx, ty)
    dt = dist / max(0.1, state.speed)
    state.x, state.y = tx, ty
    state.current_phase = "moving"
    view = _advance(ctx, dt)
    return {"moved_m": round(dist, 1), "elapsed_sec": round(dt, 1), "state": view}


async def select_channel(args: dict, ctx: ToolContext) -> dict:
    state = _state(ctx)
    sp = _sp(ctx, args["channel_id"])
    if sp is None:
        raise ValueError(f"通道不存在：{args['channel_id']}")
    wait = expected_wait_sec(
        sp.get("queue_len", 0), sp.get("lanes", 1), sp.get("service_sec", 30.0)
    )
    state.selected_channel = sp["id"]
    state.current_phase = "channel_passed"
    view = _advance(ctx, wait)
    return {
        "selected_channel": sp["id"],
        "mode": sp.get("mode"),
        "waited_sec": round(wait, 1),
        "state": view,
    }


async def run_errand(args: dict, ctx: ToolContext) -> dict:
    state = _state(ctx)
    category = args["category"]
    poi = _poi(ctx, args["poi_id"])
    if poi is None:
        raise ValueError(f"点位不存在：{args['poi_id']}")

    # 走到点位的时间计入
    approach = _distance(state.x, state.y, poi["x"], poi["y"]) / max(0.1, state.speed)
    state.x, state.y = poi["x"], poi["y"]
    if approach > 0:
        _advance(ctx, approach)

    timing = sample_errand_timing(poi.get("category", category), _rng(ctx))
    dwell = timing["pre"] + timing["service"] + timing["post"]
    state.current_phase = "errand"
    _advance(ctx, dwell)

    # 对应需求满足后清零
    if category in state.needs:
        state.needs[category] = 0.0
    if category not in state.errand_done:
        state.errand_done.append(category)
    state.current_phase = "errand_done"
    return {
        "category": category,
        "poi_id": poi["id"],
        "approach_sec": round(approach, 1),
        "dwell_sec": round(dwell, 1),
        "timing": timing,
        "state": state.public_view(),
    }


async def wait_tool(args: dict, ctx: ToolContext) -> dict:
    state = _state(ctx)
    duration = max(0.0, float(args.get("duration_sec", 0)))
    state.current_phase = "waiting"
    view = _advance(ctx, duration)
    return {"waited_sec": round(duration, 1), "state": view}


# ----------------------------------------------------------------------
# 注册
# ----------------------------------------------------------------------
def register_passenger_tools(registry: CapabilityRegistry) -> None:
    registry.register(
        "perceive",
        "观察当前所处环境，返回自身位置、阶段、紧急度、需求以及各通道的排队情况。这是你能获得的全部环境信息。",
        {"type": "object", "properties": {}, "required": []},
        perceive,
    )
    registry.register(
        "estimate_wait",
        "基于某通道当前排队人数、通道数和服务时长，精确计算预计等待秒数。",
        {
            "type": "object",
            "properties": {
                "channel_id": {"type": "string", "description": "通道 id"},
            },
            "required": ["channel_id"],
        },
        estimate_wait,
    )
    registry.register(
        "check_feasible",
        "根据自身资格判断哪些通道合法，无自助通关资格时自助通道不可选。",
        {"type": "object", "properties": {}, "required": []},
        check_feasible,
    )
    registry.register(
        "find_poi",
        "按需求类别查找距离当前位置最近的差事点位及其步行耗时。",
        {
            "type": "object",
            "properties": {
                "category": {
                    "type": "string",
                    "enum": list(NEED_CATEGORIES),
                    "description": "需求类别",
                },
            },
            "required": ["category"],
        },
        find_poi,
    )
    registry.register(
        "plan_trip",
        "估算前往某点位办事再返回离场点的完整时间预算，以及办完后的紧急度，判断是否来得及。",
        {
            "type": "object",
            "properties": {
                "poi_id": {"type": "string", "description": "差事点位 id"},
            },
            "required": ["poi_id"],
        },
        plan_trip,
    )
    registry.register(
        "move",
        "步行移动到指定点位或坐标，按步行速度消耗时间。poi_id 与 target_x/target_y 二选一。",
        {
            "type": "object",
            "properties": {
                "poi_id": {
                    "type": "string",
                    "description": (
                        "目标差事点位 id，必须来自 find_poi 或 plan_trip 返回的 "
                        "POI id，不能填通道 id 如 imm_ego"
                    ),
                },
                "target_x": {"type": "number", "description": "目标 x 坐标"},
                "target_y": {"type": "number", "description": "目标 y 坐标"},
            },
            "required": [],
        },
        move,
    )
    registry.register(
        "select_channel",
        "在你做出决定后执行选择某通道，记录选择并完成排队通过，不做内部决策。",
        {
            "type": "object",
            "properties": {
                "channel_id": {"type": "string", "description": "要选择的通道 id"},
            },
            "required": ["channel_id"],
        },
        select_channel,
    )
    registry.register(
        "run_errand",
        "在你做出决定后前往某点位执行差事，完成停留并满足对应需求，消耗时间。",
        {
            "type": "object",
            "properties": {
                "poi_id": {"type": "string", "description": "差事点位 id"},
                "category": {
                    "type": "string",
                    "enum": list(NEED_CATEGORIES),
                    "description": "要满足的需求类别",
                },
            },
            "required": ["poi_id", "category"],
        },
        run_errand,
    )
    registry.register(
        "wait",
        "原地等待一段时间，时间推进，需求和紧急度随之变化。",
        {
            "type": "object",
            "properties": {
                "duration_sec": {"type": "number", "description": "等待秒数"},
            },
            "required": ["duration_sec"],
        },
        wait_tool,
    )

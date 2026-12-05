"""Walker：仿真中的一个人（局部米坐标）。移植自前端 core/sim/types.ts。"""
from dataclasses import dataclass, field

QUEUE_SPACING = 4.2  # 队列前后人间距（米）


@dataclass
class Walker:
    id: int
    x: float = 0
    y: float = 0
    tx: float = 0
    ty: float = 0
    speed: float = 1
    dwell: int = 0
    kind: str = "wander"
    # flow 专用
    flow_id: str | None = None
    step_index: int | None = None
    phase: str | None = None
    queued_at: str | None = None
    enqueue_seq: int | None = None
    # 人格与分流（ABM）
    persona: object | None = None
    archetype: str | None = None
    chosen_sp: str | None = None   # 分流步骤选定的服务点
    lane: int | None = None       # lanes 独立队列模型下所在通道
    wait_start_tick: int | None = None
    last_jockey_tick: int = -999
    # 边检后需求状态机（路径绕行）
    needs: dict | None = None       # {toilet, shop, food, charge} 0~1
    departure: float = 0.0         # 离场紧急度 0~100（全程同速倒计时）
    errand_phase: str | None = None  # decide / toErrand / errandPreFree / errandQueue / errandService / errandPostFree / errandDwell / toVertical / verticalWait
    errand_cat: str | None = None    # 当前差事需求类别
    errand_poi_id: str | None = None
    errand_dwell_sec: float = 0.0    # 当前差事在点位的计划停留秒数（L2 到达层用）
    # 空侧三阶段差事（切片⑧）：pre 自由活动 / service 瓶颈服务（占 server 排队）/ post 自由活动
    errand_pre_sec: float = 0.0
    errand_service_sec: float = 0.0
    errand_post_sec: float = 0.0
    errand_done: list = field(default_factory=list)  # 已满足的需求类别
    exit_via: str | None = None      # 'exit'（普通出口）/ 'vertical'（电梯扶梯）
    exit_x: float = 0.0             # 选定的离场点坐标（差事回程锚点）
    exit_y: float = 0.0
    # 出发航班 cohort（L3 国际出发）
    flight_id: str | None = None      # 所属航班
    gate_id: str | None = None       # 绑定登机口（如 gate_101）
    gate_x: float = 0.0              # 登机口服务台坐标
    gate_y: float = 0.0
    gate_queue_x: float = 0.0        # 登机口队首（队列排布锚点）
    plan_board_tick: int | None = None  # 计划起身前往登机口的时刻
    clearance_type: str | None = None   # 通关类型：ego（自助）/ manual（人工），切片③用
    airside: bool = False               # 是否已通过出境边检进入空侧（L3 出发）
    # 焦点旅客运行时大模型（常驻固定，模型只在离散决策点介入意图）
    is_focus: bool = False
    decision_seq: int = 0               # 单调递增，模型结果不匹配即丢弃，防过期
    decision_state: str | None = None   # 等待模型期间的挂起状态：awaitChannel / awaitErrand
    focus_history: list = field(default_factory=list)  # 精简经历，限长 20，作模型上下文

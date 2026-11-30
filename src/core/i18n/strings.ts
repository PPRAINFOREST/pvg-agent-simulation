// i18n：按语言服切换的 UI 文案 + NPC 生成素材。
// 引导页在进入前由 onboard-controller 用 ONBOARD_STRINGS 渲染（随引导页语言选择切换）；
// 主交互界面（含后台 / 图例 / 演示菜单）文案全部在此。
export interface UiStrings {
  /* 频道 */
  channelName: string;
  channelDual: string;
  channelTag: string;
  input: string;
  you: string;
  nearby: string;
  send: string;
  /* 右侧面板 tab */
  tabChannel: string;
  tabNearby: string;
  tabFriends: string;
  tabAi: string;
  /* 顶栏：视图 / 楼层 / 语言服 / 人流 */
  viewOverview: string;
  viewT2: string;
  floorLab: string;
  shardLab: string;
  flowLab: string;
  floorL1: string;
  floorL2: string;
  floorL3: string;
  /* 各页说明 */
  hintNearby: string;
  hintFriends: string;
  hintAi: string;
  /* 工作人员后台 */
  opsTitle: string;
  opsLanesLab: string;
  opsLaneUnit: string;
  opsArrivalLab: string;
  opsArrLevels: string[];   // 5 档，index 0..4 对应滑块 1..5
  opsQueueNow: string;
  opsQueueWait: string;
  demoFriendSpawn: string;
  demoFriendClear: string;
  logoutDemo: string;
  personUnit: string;
  qLvGreen: string;
  qLvAmber: string;
  qLvRed: string;
  /* 图例 */
  lgGreen: string;
  lgAmber: string;
  lgRed: string;
  lgHeat: string;
  legendToggle: string;
  /* GPS 跟随 */
  gpsTitle: string;
  gpsOn: string;
  gpsOff: string;
  gpsDenied: string;
  gpsWeak: string;
  gpsOutside: string;
  gpsFloorHint: string;
  gpsNeedPlace: string;
  elevatorNear: string;
  escalatorNear: string;
  /* 顶栏演示剧本菜单 */
  demoTitle: string;
  demoATitle: string;
  demoADesc: string;
  demoBTitle: string;
  demoBDesc: string;
  demoCTitle: string;
  demoCDesc: string;
}

export const UI_STRINGS: Record<string, UiStrings> = {
  'zh-CN': {
    channelName: 'T2 · L2 国际到达 大厅频道',
    channelDual: '双通道：约 100 米同层消息以气泡浮现，其余只进频道列表；气泡与频道均不跨语言服。',
    channelTag: '频道',
    input: '在本楼层频道说点什么…',
    you: '我', nearby: '附近', send: '发送',
    tabChannel: '频道', tabNearby: '附近', tabFriends: '好友', tabAi: 'AI 助手',
    viewOverview: '机场总览', viewT2: 'T2 样板',
    floorLab: '楼层', shardLab: '语言服', flowLab: '人流',
    floorL1: 'L1 行李', floorL2: 'L2 国际到达·迎客', floorL3: 'L3 出发',
    hintNearby: '同语言服、同楼层、约 100 米内的真实旅客。远处的人只显示为人流，不在此列。',
    hintFriends: '好友关系与私信跟随账号，可跨语言服送达；位置与频道永不跨服。',
    hintAi: '旅行问答：退税、流量卡、支付、交通、设施与排队，回答带来源，设施问题可在地图带路。',
    opsTitle: '工作人员后台 · 国际到达边检',
    opsLanesLab: '开放查验通道', opsLaneUnit: ' 条',
    opsArrivalLab: '到达旅客强度（λ）',
    opsArrLevels: ['低', '较低', '中', '较高', '高峰'],
    opsQueueNow: '当前排队', opsQueueWait: '预计等待 p50/p90',
    demoFriendSpawn: '投放模拟好友', demoFriendClear: '清除模拟好友',
    logoutDemo: '退出登录（演示新用户）',
    personUnit: ' 人',
    qLvGreen: '● 顺畅', qLvAmber: '● 繁忙', qLvRed: '● 拥堵',
    lgGreen: '顺畅 <5 分钟', lgAmber: '繁忙 5–15 分钟', lgRed: '拥堵 >15 分钟',
    lgHeat: '人流热力（全服共享）',
    legendToggle: '图例',
    gpsTitle: 'GPS 定位跟随',
    gpsOn: '已开启 GPS 定位，“我”将跟随你的真实位置',
    gpsOff: '已关闭 GPS 定位',
    gpsDenied: '定位权限被拒绝，请到系统“设置”开启定位',
    gpsWeak: '定位信号弱、精度差，已暂停跟随',
    gpsOutside: '你当前不在 T2 楼层范围内',
    gpsFloorHint: 'GPS 只确定平面位置，楼层请手动切换',
    gpsNeedPlace: '请先点右下角准星，在地图上放置你的位置',
    elevatorNear: '附近有电梯',
    escalatorNear: '附近有扶梯',
    demoTitle: '演示剧本',
    demoATitle: '全机场 → 落到样板层', demoADesc: '四栋楼人流热力与捷运，镜头推近 T2 国际到达',
    demoBTitle: '切换语言服', demoBDesc: '地图人流不变，身边的人与频道整批更换',
    demoCTitle: '关查验通道 + AI 带路', demoCDesc: '边检排队变红，问流量卡，地图高亮带路',
  },
  'en-US': {
    channelName: 'T2 · L2 Intl Arrivals Hall',
    channelDual: 'Dual channel: messages within ~100 m on this floor appear as bubbles; the rest only list here. Neither crosses shards.',
    channelTag: 'Channel',
    input: 'Say something to this floor…',
    you: 'You', nearby: 'Nearby', send: 'Send',
    tabChannel: 'Channel', tabNearby: 'Nearby', tabFriends: 'Friends', tabAi: 'AI Assistant',
    viewOverview: 'Airport Overview', viewT2: 'T2 Sample',
    floorLab: 'Floor', shardLab: 'Language', flowLab: 'Crowd',
    floorL1: 'L1 Arrivals', floorL2: 'L2 Intl Arrivals · Greet', floorL3: 'L3 Departures',
    hintNearby: 'Real travelers on the same shard and floor within ~100 m. People farther away show only as crowd, not here.',
    hintFriends: 'Friends and direct messages follow your account and reach across shards; location and channels never cross shards.',
    hintAi: 'Travel Q&A: tax refund, SIM cards, payment, transport, facilities and queues. Answers cite sources; facility questions can route you on the map.',
    opsTitle: 'Staff Console · Intl Arrivals Immigration',
    opsLanesLab: 'Open immigration lanes', opsLaneUnit: ' lanes',
    opsArrivalLab: 'Arrival intensity (λ)',
    opsArrLevels: ['Low', 'Below avg', 'Medium', 'High', 'Peak'],
    opsQueueNow: 'Queue now', opsQueueWait: 'Est. wait p50/p90',
    demoFriendSpawn: 'Spawn demo friends', demoFriendClear: 'Clear demo friends',
    logoutDemo: 'Sign out (demo new user)',
    personUnit: ' people',
    qLvGreen: '● Smooth', qLvAmber: '● Busy', qLvRed: '● Congested',
    lgGreen: 'Smooth <5 min', lgAmber: 'Busy 5–15 min', lgRed: 'Congested >15 min',
    lgHeat: 'Crowd heat (shared across shards)',
    legendToggle: 'Legend',
    gpsTitle: 'GPS follow',
    gpsOn: 'GPS on — “Me” follows your real position',
    gpsOff: 'GPS off',
    gpsDenied: 'Location permission denied. Enable Location in system Settings.',
    gpsWeak: 'Weak GPS accuracy; following paused',
    gpsOutside: 'You are currently outside the T2 floor',
    gpsFloorHint: 'GPS sets the plan position only; switch floors manually',
    gpsNeedPlace: 'Tap the crosshair button and place your spot on the map first',
    elevatorNear: 'Elevator nearby',
    escalatorNear: 'Escalator nearby',
    demoTitle: 'Demo script',
    demoATitle: 'Whole airport → sample floor', demoADesc: 'Heat & APM across four buildings, then zoom into T2 arrivals',
    demoBTitle: 'Switch language shard', demoBDesc: 'Crowd unchanged; people & channel fully swap',
    demoCTitle: 'Close lanes + AI routing', demoCDesc: 'Immigration queue turns red; ask about SIM and the map routes you',
  },
};

export interface OnboardStrings {
  obTitle: string;
  obSub1: string;
  obSub2: string;
  obDemos: Array<{ title: string; desc: string }>; // A B C
  obNickLab: string;
  obShardLab: string;
  obShardZh: string;
  obShardEn: string;
  obFoot: string;
  obEnter: string;
}

export const ONBOARD_STRINGS: Record<string, OnboardStrings> = {
  'zh-CN': {
    obTitle: '浦东机场 · 多语言在场社交地图',
    obSub1: '蛋仔式在场感：近处是具体的人、远处是人流；语言服频道、好友私信、排队预测与入境问答。',
    obSub2: '当前为 T2 国际到达·迎客大厅 精细样板（L1），其余楼层与 T1/S1/S2 为程序化骨架（L0）。数据为示意，非测绘 / 非实时。',
    obDemos: [
      { title: '全机场 → 样板层', desc: '看 L0 骨架与捷运，再落到 T2' },
      { title: '切换语言服', desc: '环境不变，社交世界整批更换' },
      { title: '关通道 + AI 带路', desc: '排队变红，问流量卡即带路' },
    ],
    obNickLab: '昵称（即玩）',
    obShardLab: '语言服',
    obShardZh: '中文服', obShardEn: 'English',
    obFoot: '建议在桌面浏览器打开；可点地图放置“我的位置”，点左侧类别显示 3D 图标。',
    obEnter: '进入地图',
  },
  'en-US': {
    obTitle: 'Pudong Airport · Multilingual On-Site Social Map',
    obSub1: 'Party-style presence: people up close, crowd far away; language-shard channels, friend DMs, queue forecasts and arrival Q&A.',
    obSub2: 'The T2 Intl Arrivals greet hall is the detailed sample (L1); other floors and T1/S1/S2 are procedural skeletons (L0). Data is illustrative, not surveyed or live.',
    obDemos: [
      { title: 'Whole airport → sample floor', desc: 'L0 skeletons & APM, then drop into T2' },
      { title: 'Switch language shard', desc: 'Environment unchanged; the social world swaps' },
      { title: 'Close lanes + AI routing', desc: 'Queue turns red; ask about SIM to route' },
    ],
    obNickLab: 'Nickname (instant play)',
    obShardLab: 'Language shard',
    obShardZh: 'Chinese', obShardEn: 'English',
    obFoot: 'Best on a desktop browser; tap the map to place yourself, tap a left-rail category to show 3D icons.',
    obEnter: 'Enter the map',
  },
};

export const NPC_NAMES: Record<string, string[]> = {
  'zh-CN': ['一位旅客', '背包客', '刚落地的人', '接机的朋友', '转机中', '拖着箱子的人'],
  'en-US': ['Traveler', 'Backpacker', 'Just landed', 'Here to pick up', 'In transit', 'Rolling suitcase'],
};

export const NPC_COLORS: string[] = [
  '#94A3B8', '#7C93B5', '#A78BFA', '#FB923C', '#2DD4BF', '#F472B6', '#60A5FA', '#FBBF24',
];

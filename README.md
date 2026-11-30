# PVG 在场社交地图 · 移动 App（Capacitor 套壳）

浦东机场围栏内多语言「在场社交 + 智能服务」2.5D 室内地图。Web 资源（MapLibre 内核）本地打进安装包，全屏原生壳、无浏览器边框；定位/通知等走 Capacitor 原生插件。

前端按「**可嵌入的能力内核 Core + 薄宿主适配层 Host + 可替换外壳 Shell**」组织（见技术方案 10.6/10.7）：同一内核既能套 Capacitor 出独立 App，也能嵌入携程等宿主，换宿主只改适配层。

> **答辩演示**：完整自检清单、固定 2.5–3 分钟动线与应急预案见 **[彩排手册.md](./彩排手册.md)**；决策留档见 [B6-真机验收留档.md](./B6-真机验收留档.md)（B8 章）。
> **角色形象**：「我」与「好友 / 同行」显示为 Q 版水果小人，陌生真人与模拟旅客为小点（远景收敛为热力）；支持随机分配、换装、待机眨眼与脚下方向锥，设计与接口见 [水果形象与换装功能说明.md](./水果形象与换装功能说明.md)。
> **同行匹配**：去往同一目的地的旅客可在地图上高亮、一键招呼、临时结伴（小点变身水果小人 + 同色连线/气泡 + 临时私聊），到点即散，设计见 [同行匹配功能设计.md](./同行匹配功能设计.md)。
> **参赛想法 / 整体思路**：思考、目标、价值、关键功能（区分必须/可选）与技术思路的一页纸，见 [参赛想法.md](./参赛想法.md)。

## 工程结构

```
pvg-app/
├── index.html          # Vite 入口（含全部 <style> 样式与静态骨架 DOM）
├── vite.config.ts      # base './'（本地/离线相对加载），构建到 dist/
├── tsconfig.json       # strict 已开启
├── capacitor.config.ts # webDir=dist；ios contentInset:'never'、scrollEnabled:false
├── src/
│   ├── main.ts         # 入口：createHost + createApp(host, pvgVenue)
│   ├── vite-env.d.ts
│   ├── config/        # 场所配置：venue.types（通用 schema）、pvg-venue（PVG 自包含 VenueConfig）
│   ├── core/          # 可嵌入能力内核（不依赖外壳/DOM 框架）
│   │   ├── geo/        # 投影：局部米 ⇄ 经纬度（createProjector）
│   │   ├── icons/      # 22 个 SVG 图标（svgIcon）
│   │   ├── i18n/       # 全量文案 UI_STRINGS + NPC 名/色（zh-CN/en-US）
│   │   ├── api/        # ApiClient/RealtimeClient 契约 + DTO；Mock/Http 双实现
│   │   ├── queue/      # 排队模型：M/M/s（Erlang C）+ Little's Law + 等级判定
│   │   ├── sim/        # 人群仿真 SimEngine：生成/游走/排队/离场；overview 全机场骨架
│   │   ├── social/     # SocialController：频道/附近/好友/私信，api 为唯一数据源
│   │   ├── ai/         # AiController：RAGFlow 问答（原型内置）+ POI/来源
│   │   └── map/        # MapController（MapLibre 封装）+ markers（DOM 标记纯函数）
│   ├── host/          # HostPort 契约 + mock/web/capacitor/ctrip 适配 + createHost
│   └── shell/         # 可替换外壳：dom/toast/app-state + 各 *-controller + app 组装
├── dist/              # 构建产物 = Capacitor webDir（打进安装包）
├── assets/            # 图标 / 启动屏源图
└── ios/               # Capacitor 生成的 Xcode 工程；插件全走 SPM，无需 CocoaPods
```

- 已装 Capacitor 插件：app、browser、geolocation、haptics、local-notifications、preferences、share、splash-screen、status-bar、toast。
- shell 各控制器职责：`Rail`（左侧场所类别）、`Topbar`（总览/楼层/语言服/人流档位 + 图例）、`Side`（频道/附近/好友·私信/AI 四页签，手机端底部弹出可收起）、`Ops`（工作人员后台滑块）、`Overlay`（地图上真人/气泡/步行路线/放置“我”）、`Onboard`（引导页）；`app.ts` 负责组装与演示剧本编排。

## 环境要求

- Node 18+（本机 v22）、Xcode（本机 26.2）。首次拉依赖：`npm install`。

## 开发、构建与同步

- 浏览器开发：`npm run dev`（Vite dev server；宿主能力在浏览器走 WebHost 降级）。
- 构建：`npm run build`（`tsc --noEmit` 类型检查 + Vite 打包到 `dist/`）。
- 单测：`npm test`（Vitest 单次跑完，共 25 个；`npm run test:watch` 监听）。覆盖 `core/api`、`core/queue`、`core/sim`、`core/social`。
- 同步进原生工程：`npm run sync:ios`（等同 `npx cap sync ios`，把 `dist` 拷进 iOS）。
- 改动落地顺序：改 `src/` 或 `index.html` → `npm run build` → `npm run sync:ios` → Xcode `⌘R`。

## 装到自己 iPhone（首次，约 5 分钟）

1. 数据线把 iPhone 连到 Mac，手机上点「信任此电脑」。
2. Xcode 添加 Apple ID（免费）：`Xcode > Settings > Accounts > + > Apple ID`。
3. 打开工程：`npm run open:ios`（等同 `npx cap open ios`）。
4. Xcode 左侧最上方蓝色 **App** 图标 → 中间选 **Signing & Capabilities**：
   - **Team** 选你的 Personal Team（个人 Apple ID）；
   - Bundle Identifier 保持 `com.shiqile.pvgsocial`；若报红/被占用，改成如 `com.shiqile.pvgsocial2`。
5. 顶部设备下拉选你的 iPhone，点左上角运行 ▶（或 `⌘R`）。
6. 手机首次打开提示「不受信任的开发者」：iPhone **设置 → 通用 → VPN与设备管理 → 点你的 Apple ID → 信任**。
7. 回桌面点开 App。

## 免费签名须知

- 证书 **7 天过期**，过期后 App 闪退/打不开：重连 Mac、Xcode 再 `⌘R` 即可（**答辩前一天重签**）。
- 免费账号单设备 App 数量有限（约 3 个），不影响演示。
- 免费账号不支持远程推送（APNs）：本期前台走 WebSocket 实时 + `local-notifications` 本地通知。

## iOS 版本匹配（重要预警）

- 真机为 **iOS 26.6.1**，Xcode 26.2 自带 **iOS 26.2** SDK。
- 若选中真机后 Xcode 提示「iOS 26.6 不受支持 / 需要下载」：先按提示下载 device support；仍不支持则去 App Store 把 **Xcode 更新到最新**，再重复上述流程。

## 模拟器（可选）

- 已建模拟器 **PVGTest**（iPhone 17 Pro Max / iOS 26.3）。
- 注意：该模拟器 runtime **未内置简体中文字体**（按需下载），中文可能显示为方块，属模拟器环境问题；**真机有 PingFang、不受影响**。
- 编译：`npm run build:sim`，再在 Xcode 选 PVGTest 运行。

## 安卓（后置）

`npm install @capacitor/android` 后 `npm run add:android`（等同 `npx cap add android`），业务代码零改动。

## 品牌外观（图标 / 启动屏 / 安全区）

- App 图标：`ios/App/App/Assets.xcassets/AppIcon.appiconset/`（单张 1024 universal，Xcode 自动出各尺寸）；由官方 `@capacitor/assets` 生成，源图 `assets/icon-only.png`，重新生成命令 `npx capacitor-assets generate --ios`。
- 启动屏：`Assets.xcassets/Splash.imageset/`（`Default@1x/2x/3x` 三张 2732，LaunchScreen 以 scaleAspectFill 铺满，根视图背景已设为 #0E1726）；源图 `assets/splash.png`。
- 全屏/安全区：`index.html` viewport 含 `viewport-fit=cover`，地图铺满到刘海下；顶栏、左右栏、底部后台/图例、toast、引导页用 `env(safe-area-inset-*)` 抬进安全区。
- 启动首帧：用 `simctl launch` 冷启动模拟器时最初可能有不到 0.3s 黑帧，属模拟器进程冷启动时序（改 LaunchScreen 背景无效）；真机点图标走系统预取快照、首帧即深蓝启动屏。真机若仍见黑闪再反馈。
- 重新构建后若桌面图标仍是旧图：先删手机上的 App 再 `⌘R`（覆盖安装偶尔不刷新图标缓存）。
- 真机重点确认：桌面新图标、启动屏居中 logo、进地图后顶部文字不被灵动岛挡、底部面板不被横条挡。

## 去浏览器手势（让 WebView 像原生）

- 网页层（`index.html`）：viewport 加 `maximum-scale=1, user-scalable=no` 禁网页缩放；`html,body` 与内部滚动区 `.rail/.side-body/#dmThread` 加 `overscroll-behavior` 去橡皮筋；输入框字号设 16px 防聚焦自动放大；`src/shell/app.ts` 的 installGestureGuard 拦截 iOS `gesturestart` 兜底。
- 原生层（`capacitor.config.ts`）：`ios.contentInset:'never'`（安全区交 CSS 管）、`ios.scrollEnabled:false`（关 WKWebView 主滚动）。
- 移动端（`@media max-width:860px`）：底部上滑频道面板与顶栏同样使用安全区变量。
- 注意：地图自身的双指缩放/旋转、双击放大是正常地图交互，已保留（只禁“网页整体被浏览器缩放”）。
- 真机手势验收：双击空白/捏合不缩放整页、点输入框聚焦不放大、上下滑无橡皮筋；同时确认地图双指/双击仍能缩放、频道消息列表能正常上下滚动。

## 真机定位（手动锚点 + 相对位移）与电梯/扶梯

室内屋顶遮挡 + 多径，GPS **绝对位置**会持续漂移。因此不直接用 GPS 给绝对坐标，而是：

1. 先点右下角「准星」按钮（`#locateBtn`），在地图上点一个你**已知**的位置（比如"我现在就在中央电梯口"）作为起点；
2. 再点「导航箭头」按钮（`#gpsBtn`）开启跟随。GPS 只量"从起点往前走了多少"的**相对位移**，地图上「我」就从手动点开始跟着移动；
3. 重新点准星换起点会自动重新锚定；未手动放置就开 GPS 会提示先放置。

- 链路：宿主定位（Capacitor `@capacitor/geolocation`，浏览器走 W3C）→ `LocationFollower`（精度门限 + 经纬度域指数平滑 + 漂移抑制）→ 投影转 EN → 与首个定位点（锚点）求差、叠加到手动起点 → clamp 到楼层 bounds → 移动「我」并 WS 上报。
- **GPS 只确定平面位置、不给楼层**；纯自绘几何、无 GCJ02 瓦片，WGS84 直接用、无需纠偏。
- iOS 已在 `Info.plist` 加 `NSLocationWhenInUseUsageDescription`。
- **精度上限**：纯 GPS 室内绝对精度已到顶（数十米）；手动锚点 + 相对位移是最实际的提升。再往上需 iPhone 加速度/陀螺仪做步态+航向（PDR），或机场部署 iBeacon（需硬件、个人做不了）——均后置。

### 电梯 / 扶梯与楼层切换

- 垂直节点定义在 **Terminal 层**（`verticals`），各楼层同一 x/y、贯通 `floors`。T2 共 4 个：中央电梯、东翼电梯（elevator，青色）、商业区扶梯、迎客区扶梯（escalator，紫色）。
- 「我」接近某节点 **≤16m** 弹出楼层选择浮层（列出该节点可达的其他楼层），点目标楼层即切层、「我」落在该节点；离开 **>26m** 浮层关闭（滞回，避免边界抖动）。
- 切层后手动起点 / 锚点重置，可继续以电梯口为新起点跟随。

## 后端（已完成：FastAPI + PostGIS + Redis，Docker Compose）

现场跑「真后端」，不做 Mock 兜底。网络拓扑：**iPhone 开个人热点 → Mac 连热点 → 后端容器跑在 Mac、绑 0.0.0.0:8000 → App 填 Mac 热点 IP**。手机与 Mac 同处热点网段即可直连，无需公网 / 备案 / HTTPS。

> **CORS（B8）**：真机 WebView 不受同源策略限制；桌面浏览器跨端口（如 4173→8000）需要 CORS。
> `main.py` 已加 `CORSMiddleware`（内网演示：allow_origins=['*']、不用 cookie 凭证、JWT 走 Authorization 头）。
> **图例（B8）**：宽屏常驻右下角；窄屏（≤860px，含 iPhone）折叠为右下角「图例/Legend」小按钮，点击展开、再点收起。

### 一键现场流程（scripts/）

| 脚本 | 作用 |
|---|---|
| `scripts/demo-up.sh` | 启动 / 重建 db·redis·api 三容器、等健康、打印 Mac 地址 / 加入页 / 二维码 |
| `scripts/set-backend-ip.sh` | 自动取 Mac 当前热点 IP、写入 `src/config/api-config.ts`、`npm run build` + `cap sync`（热点给 Mac 分配的地址每次可能变） |
| `scripts/ios-install.sh` | 命令行 xcodebuild 真机构建（免费签名）+ devicectl 自动安装 |
| `scripts/pull-ragflow-images.sh` | 国内镜像源拉 RAGFlow v0.27.2 全套镜像（daocloud/阿里云/华为自动回退） |
| `scripts/setup-ragflow-providers.py` | 一键配置 RAGFlow 模型供应商（SiliconFlow + DeepSeek，密钥走环境变量） |
| `scripts/load-ragflow-docs.py` | 上传 `ragflow/docs` 文档、触发解析并等待（幂等） |

典型顺序：iPhone 开热点、Mac 连上 → `bash scripts/demo-up.sh` → 若 App 连不上（地址变了）跑 `bash scripts/set-backend-ip.sh` → `bash scripts/ios-install.sh`。防睡眠另开终端执行 `caffeinate -dimsu`。

### server/ 结构

```
server/
├── Dockerfile             # python:3.12-slim，pip 走清华源，uvicorn 启动
├── requirements.txt
├── db/init.sql            # CREATE EXTENSION postgis
└── app/
    ├── main.py            # FastAPI：lifespan 建表/seed、起 hub + 仿真循环；include 各路由
    ├── core/config.py     # DATABASE_URL / REDIS_URL（pydantic-settings）
    ├── data/pvg-venue.json# 与前端共享的场所数据（前端 TS 经 Vite SSR 导出，零误差）
    ├── geo/projector.py   # 局部米 ⇄ 经纬度（移植前端投影）
    ├── venues/            # 场所加载（venue_store，lru_cache）+ 路由
    ├── db/                # async SQLAlchemy + init_db（users/pois/friend_requests、空间表+GiST、seed）
    ├── spatial/           # GET /pois/near：ST_DWithin(geography) 真空间检索 + 距离排序
    ├── auth/              # 昵称即玩注册、JWT(HS256,30d)、GET /auth/me、current_user 依赖
    ├── queue/queue.py     # M/M/s Erlang C + Little's Law
    ├── sim/               # rng（泊松/正态）+ engine（服务器权威人群仿真，移植前端 SimEngine）
    ├── realtime/          # hub（Redis presence/频道/DM/附近）+ env_service（仿真循环+下发）+ ws 路由
    ├── ai/                # knowledge（内置知识库）/ ragflow_client（RAGFlow 检索）/ llm（DeepSeek 生成）+ /ai/ask
    ├── join/              # 轻量加入网页（自包含移动 HTML）+ /join、/join/qr.png
    └── friends/           # 好友请求/接受/拒绝/列表（REST + WS 推送）
```

### 主要接口

- REST：`POST /auth/register`、`GET /auth/me`、`GET /pois/near`、`POST /ai/ask`、`GET/POST /friends/*`、`GET /join`、`GET /join/qr.png`、`GET /health`。
- WebSocket：`/ws?token=...`，消息 `{type,payload,ts,v}`。下行 `hello.ack`、`env.individuals/heat/queue`、`presence.human/leave`、`bubble.new`、`channel.history/message`、`dm.message`、`friend.request/update`、`error`；上行 `hello`、`location.update`、`channel.join/message`、`dm.send`、`bubble.send`。鉴权失败 close 4401。
- 隔离规则：环境层（NPC/热力/排队）全服共享；位置 / 频道 / 气泡按语言服（shard）隔离、不跨服；好友与 1v1 私信可跨服。

### 轻量加入网页（现场加新用户）

浏览器打开 `http://<Mac IP>:8000/join`（或扫 `/join/qr.png`）：填昵称、选语言、在平面图点位置、上线，即作为真人出现在 App 同语言服「附近」，可发附近气泡；保持页面打开即在线（10s 自动续期）。网页完全自包含、无外部依赖。

### 仿真

- 服务器权威：Python 移植 SimEngine，按区域密度与服务点 λ(t) 生成 / 游走 / 排队 / 离场；每 0.5s 下发近景个体（220m 内）、分区热力、排队 p50/p90。前端 T2 楼层纯消费、不再跑本地仿真。

### AI：真 RAGFlow + DeepSeek（RAG，已接入）

问答走完整 RAG：**RAGFlow 检索（bge-m3 向量 + 关键词混合，未配 reranker）→ DeepSeek 生成自然语言答案**，带来源与「动作」（定位 POI + 实时排队、一键带路）。RAGFlow 管知识库 / 文档 / 分块 / 向量，DeepSeek 只做生成，后端用 httpx 编排。模型（均已验证）：

| 角色 | 模型 | 供应商 |
|---|---|---|
| Chat 生成 | `deepseek-v4-flash` | DeepSeek（api.deepseek.com） |
| Embedding | `BAAI/bge-m3` | SiliconFlow（免费、多语言） |
| Rerank | 未启用（早期 bge-reranker-v2-m3 已移除，靠向量 + 关键词混合） | — |

部署与初始化（RAGFlow v0.27.2，目录 `ragflow/docker`）：

```bash
bash scripts/pull-ragflow-images.sh            # 1. 国内源拉全套镜像（约 10GB）
(cd ragflow/docker && docker compose up -d)    # 2. 起 es/mysql/minio/valkey/ragflow 五容器
RAGFLOW_API_KEY=<ragflow-...> SILICONFLOW_API_KEY=<sf-key> DEEPSEEK_API_KEY=<ds-key> \
  python3 scripts/setup-ragflow-providers.py   # 3. 配置供应商
RAGFLOW_API_KEY=<ragflow-...> DATASET_ID=<dataset id> \
  python3 scripts/load-ragflow-docs.py         # 4. 上传并解析文档
```

- 长期 RAGFlow API key：登录 `http://localhost`（admin@ragflow.io / admin）后 `POST /api/v1/system/tokens` 生成；建数据集时 embedding 标识格式 `BAAI/bge-m3@SILICONFLOW`。
- 网络：pvg `api` 容器经 `http://host.docker.internal:9380` 调 RAGFlow（compose 已加 `extra_hosts`），DeepSeek 由容器直连公网。
- 端口：RAGFlow Web 80、HTTP API 9380、ES 1200、MySQL 3307、MinIO 9000/9001、RAGFlow Valkey 6380（避开自有 Redis 6379）。
- 平台：v0.27.2 公共镜像仅 linux/amd64，Apple Silicon 经 Rosetta 模拟（约 35s 启动、演示可接受）；arm64 原生需换源重拉约 8.5GB。
- 开关：根目录 `.env` 的 `RETRIEVER=ragflow`（默认）走真 RAG；改 `builtin` 用内置关键词知识库。RAGFlow 出错时 `/ai/ask` 明确返回 502，不偷偷降级；模型被约束为"资料没有就说不确定"，不编造。
- 种子文档在 `ragflow/docs/`（退税 / 流量卡、中英对照 4 篇），增删后重跑 load 脚本即可。

### 后端构建切片（B0–B6）

- B0 compose 三服务 + 健康检查；B1 共享场所数据 + PostGIS 空间落库 / 检索；B2 注册 / JWT；B3 仿真移植（11 测试）；B4 WS 实时（presence/频道/DM/附近 + 仿真下发）；B5 AI 知识库 + 加入网页 / 二维码 + 好友 + 前端切真后端；B6 热点真机总验收（17 项端到端全过、真机安装启动成功）；B7 真 RAGFlow v0.27.2 接入（供应商 / 数据集 / 文档解析，RAGFlow 检索 + DeepSeek 生成，中英 e2e 全过）。
- 容器日常：`docker compose logs -f api`、`docker compose restart api`、`docker compose down`（加 `-v` 连同数据卷一起清）。

## 许可证

本项目基于 GNU Affero 通用公共许可证第 3 版（AGPL-3.0）发布，完整许可证文本见 [LICENSE](./LICENSE)。

版权所有（C）2026 PPRAINFOREST

根据 AGPL-3.0 条款：

- 任何通过网络使用本服务的用户都有权获取完整源代码
- 对本项目的修改和衍生代码必须继续以 AGPL-3.0 开放
- 再分发时需保留原始版权与许可声明

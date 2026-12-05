// App 组装：创建 core 服务 + shell 控制器，绑定事件，启动。
import type { HostPort } from '../host';
import type { VenueConfig, VerticalNodeDef } from '../config/venue.types';
import { createApi } from '../core/api';
import { AiController } from '../core/ai';
import { SocialController } from '../core/social';
import { MapController } from '../core/map';
import { LocationFollower } from '../core/geo';
import { randomFruit, type FruitId } from '../core/avatars/fruit-skins';
import { UI_STRINGS } from '../core/i18n/strings';
import { AppState } from './app-state';
import { RailController } from './rail-controller';
import { TopbarController } from './topbar-controller';
import { SideController } from './side-controller';
import { OpsController } from './ops-controller';
import { OverlayController } from './overlay-controller';
import { OnboardController } from './onboard-controller';
import { WardrobeController } from './wardrobe-controller';
import { FocusCardController } from './focus-card-controller';
import type { ShellContext } from './types';
import { toast } from './toast';
import { $$ } from './dom';
import { installHuatuBridge, reportHuatuMapError, type HuatuBridge } from './huatu-bridge';

function installGestureGuard(): void {
  const stop = (e: Event) => e.preventDefault();
  document.addEventListener('gesturestart', stop, { passive: false });
  document.addEventListener('gesturechange', stop, { passive: false });
  document.addEventListener('gestureend', stop, { passive: false });
}

function degrade(ctx: ShellContext, err: unknown): void {
  const d = document.getElementById('map');
  if (d) {
    d.innerHTML = '<div style="position:absolute;inset:0;display:flex;align-items:center;justify-content:center;text-align:center;padding:30px;color:#334155;background:#E9EDF3;font-size:14px;line-height:1.9">' +
      ctx.state.t('当前浏览器环境未启用 WebGL，地图无法渲染。<br>请用桌面版 Chrome / Edge / Safari 打开本原型。',
        'WebGL is unavailable in this browser.<br>Please open the prototype in desktop Chrome / Edge / Safari.') +
      '</div>';
  }
  console.error(err);
}

function bindDemo(ctx: ShellContext): void {
  const demoBtn = document.getElementById('demoBtn');
  const demoMenu = document.getElementById('demoMenu');
  if (demoBtn) {
    demoBtn.onclick = (e) => { e.stopPropagation(); demoMenu?.classList.toggle('open'); };
  }
  document.addEventListener('click', (e) => {
    if (!(e.target as HTMLElement).closest('.demo-wrap')) demoMenu?.classList.remove('open');
  });
  $$('[data-demo]').forEach((b) => {
    b.onclick = () => {
      runDemo(ctx, b.dataset.demo || '');
      demoMenu?.classList.remove('open');
    };
  });
}

function runDemo(ctx: ShellContext, k: string): void {
  const { state, map, side, topbar, onboard } = ctx;
  onboard.close();
  if (k === 'A') {
    topbar.setView('overview');
    toast(state.t('L0 全机场骨架：四栋楼人流热力与捷运…', 'L0 whole-airport skeleton: crowd heat & APM…'));
    setTimeout(() => { topbar.setView('t2'); topbar.setFloor('L2'); }, 3400);
  } else if (k === 'B') {
    const other = state.shard === 'zh-CN' ? 'en-US' : 'zh-CN';
    topbar.setShard(other);
    side.switchTab('channel');
    toast(state.t('地图人流、排队完全不变，只有身边的人与频道换了一批',
      'Crowd & queues unchanged; only people & channel swapped'));
  } else if (k === 'C') {
    const lane = document.getElementById('laneRange') as HTMLInputElement | null;
    if (lane) lane.value = '6';
    map.setOpsLanes(6);
    const arr = document.getElementById('arrRange') as HTMLInputElement | null;
    if (arr) arr.value = '5';
    map.setArrivalIndex(4);
    ctx.ops.applyI18n();
    topbar.setView('t2'); topbar.setFloor('L2');
    setTimeout(() => map.map.easeTo({
      center: map.localCenter(60, -40), zoom: 16.6, pitch: 58, bearing: -20, duration: 1600,
    }), 500);
    setTimeout(() => { side.switchTab('ai'); void side.askAi('sim'); }, 2600);
  }
}

export async function createApp(host: HostPort, venue: VenueConfig): Promise<void> {
  installGestureGuard();
  const state = new AppState();
  const api = createApi();
  const ai = new AiController(api);
  let huatuBridge: HuatuBridge | null = null;

  const ctx = {
    host, venue, api, ai, state,
    social: null as never, map: null as never,
    rail: null as never, topbar: null as never, side: null as never,
    ops: null as never, overlay: null as never, onboard: null as never,
    wardrobe: null as never, focusCard: null as never,
  } as ShellContext;

  const social = new SocialController(api, {
    shard: state.shard,
    onChange: () => {
      ctx.side.renderMessages();
      ctx.side.renderNearby();
      ctx.side.renderFriends();
      ctx.overlay.renderHumans();
      huatuBridge?.refreshBackendStatus();
    },
    onMe: (u) => {
      if (u.fruit_skin && u.fruit_skin !== state.myFruit) {
        state.myFruit = u.fruit_skin as FruitId;
        void host.kvSet('pvg:fruit', u.fruit_skin);
        ctx.overlay.renderHumans();
      }
    },
    onBubble: (b) => ctx.overlay.addBubble(b.x, b.y, b.name, b.body, b.npc),
    onError: (code, msg) => { if (code === 'cooldown') toast(msg); },
    onIndividuals: (f, n) => ctx.map?.consumeIndividuals(f, n),
    onHeat: (f, c) => ctx.map?.consumeHeat(f, c),
    onQueue: (q) => ctx.map?.consumeQueue(q),
    onFocusDetail: (d) => ctx.focusCard?.show(d),
  });
  let map: MapController;
  try {
    map = new MapController({
      container: 'map', venue,
      onPoiClick: (cat) => ctx.rail.select(cat),
    });
  } catch (error) {
    reportHuatuMapError(error);
    throw error;
  }
  ctx.social = social;
  ctx.map = map;

  const rail = new RailController(ctx);
  const topbar = new TopbarController(ctx);
  const side = new SideController(ctx);
  const ops = new OpsController(ctx);
  const overlay = new OverlayController(ctx);
  const onboard = new OnboardController(ctx);
  const wardrobe = new WardrobeController(ctx);
  const focusCard = new FocusCardController(ctx);
  ctx.rail = rail; ctx.topbar = topbar; ctx.side = side;
  ctx.ops = ops; ctx.overlay = overlay; ctx.onboard = onboard;
  ctx.wardrobe = wardrobe; ctx.focusCard = focusCard;

  ai.onChange = () => side.drawAi();

  // 地图点击 → 放置“我”；GPS 以手动点为起点做“相对位移”跟随
  let placing = false;
  let mePlaced = false;
  const follower = new LocationFollower(host);
  let gpsOn = false;
  let gpsAnchorEN: [number, number] | null = null;
  let manualStart: [number, number] = [state.me.x, state.me.y];
  let gpsNoteTs = 0;
  const gpsBtn = document.getElementById('gpsBtn');
  const locate = document.getElementById('locateBtn');

  const gpsToast = (s: string): void => {
    const now = Date.now();
    if (now - gpsNoteTs > 7000) { gpsNoteTs = now; toast(s); }
  };

  /* 电梯/扶梯接近 → 楼层选择浮层（16m 触发、26m 关闭，滞回防抖动） */
  const floorPick = document.getElementById('floorPick');
  let activeVertical: VerticalNodeDef | null = null;
  const floorLabel = (level: string): string => {
    const fl = venue.terminals[map.terminal].floors[level];
    return state.shard === 'zh-CN' ? fl.name.zh : fl.name.en;
  };
  const hideFloorPick = (): void => { activeVertical = null; if (floorPick) floorPick.hidden = true; };
  const showFloorPick = (v: VerticalNodeDef): void => {
    activeVertical = v;
    const s = UI_STRINGS[state.shard];
    const nm = state.shard === 'zh-CN' ? v.name.zh : v.name.en;
    const fpName = document.getElementById('fpName');
    if (fpName) fpName.textContent = (v.kind === 'elevator' ? s.elevatorNear : s.escalatorNear) + ' · ' + nm;
    const btns = document.getElementById('fpBtns');
    if (btns) {
      btns.innerHTML = '';
      v.floors.filter((f) => f !== state.floor).forEach((f) => {
        const b = document.createElement('button');
        b.className = 'fp-btn'; b.textContent = floorLabel(f);
        b.onclick = () => {
          state.floor = f;
          map.goToFloorAt(v, f);
          state.me = { x: v.x, y: v.y };
          state.heading = null;
          manualStart = [v.x, v.y]; mePlaced = true;
          if (gpsOn) gpsAnchorEN = null;
          hideFloorPick();
          overlay.moveMeQuiet(v.x, v.y);
        };
        btns.appendChild(b);
      });
    }
    if (floorPick) floorPick.hidden = false;
  };
  const checkVerticalProximity = (): void => {
    if (state.view !== 't2' || !mePlaced) { hideFloorPick(); return; }
    const vs = (venue.terminals[map.terminal].verticals || [])
      .filter((v) => v.floors.includes(state.floor));
    let best: VerticalNodeDef | null = null; let bd = Infinity;
    vs.forEach((v) => {
      const d = Math.hypot(v.x - state.me.x, v.y - state.me.y);
      if (d < bd) { bd = d; best = v; }
    });
    if (activeVertical) {
      if (best !== activeVertical || bd > 26) hideFloorPick();
    } else if (best && bd <= 16) showFloorPick(best);
  };
  document.getElementById('fpClose')?.addEventListener('click', hideFloorPick);

  map.map.on('click', (e) => {
    const focusId = map.pickFocusAt(e.point);
    if (focusId != null) {
      api.realtime.queryFocus(focusId);
      return; // 命中焦点旅客只看详情，不触发放置"我"
    }
    if (placing) {
      placing = false;
      locate?.classList.remove('armed');
      const ok = overlay.placeMe(e.lngLat);
      if (ok) {
        mePlaced = true;
        manualStart = [state.me.x, state.me.y];
        if (gpsOn) gpsAnchorEN = null; // 新起点：GPS 重新锚定
        checkVerticalProximity();
      }
    }
  });

  if (locate) {
    locate.onclick = () => {
      if (state.view !== 't2') topbar.setView('t2');
      placing = !placing;
      locate.classList.toggle('armed', placing);
      toast(placing
        ? state.t('点一下地图选择你的位置；再点本按钮取消', 'Tap the map to choose your spot; tap this button to cancel')
        : state.t('已取消', 'Cancelled'));
    };
  }

  if (gpsBtn) {
    gpsBtn.onclick = async () => {
      if (gpsOn) {
        gpsOn = false; follower.stop();
        gpsBtn.classList.remove('armed');
        toast(UI_STRINGS[state.shard].gpsOff);
        return;
      }
      if (!mePlaced) { toast(UI_STRINGS[state.shard].gpsNeedPlace); return; }
      if (placing) { placing = false; locate?.classList.remove('armed'); }
      gpsAnchorEN = null;
      const started = await follower.start(
        (f) => {
          if (state.view !== 't2' || !gpsOn) return;
          const en = map.projector.inverse(f.lng, f.lat); // 相对全场所 origin（东,北）
          if (!gpsAnchorEN) { gpsAnchorEN = en; return; } // 首个 fix 作为 GPS 基准
          const nx = manualStart[0] + (en[0] - gpsAnchorEN[0]);
          const ny = manualStart[1] + (en[1] - gpsAnchorEN[1]);
          overlay.moveMeQuiet(nx, ny);
          checkVerticalProximity();
        },
        (stt) => { if (stt.kind === 'weak') gpsToast(UI_STRINGS[state.shard].gpsWeak); },
      );
      if (!started) { toast(UI_STRINGS[state.shard].gpsDenied); return; }
      gpsOn = true;
      gpsBtn.classList.add('armed'); gpsNoteTs = 0;
      toast(UI_STRINGS[state.shard].gpsOn);
    };
  }

  rail.render();
  topbar.bind();
  side.bind();
  ops.bind();
  onboard.bind();
  wardrobe.bind();
  bindDemo(ctx);
  huatuBridge = installHuatuBridge(ctx);

  // 频道冷却 / 发送
  setInterval(() => {
    const cd = social.getSnapshot().cooldown;
    const cdEl = document.getElementById('cdTxt');
    if (cdEl) cdEl.textContent = cd ? cd + 's' : '';
    const send = document.getElementById('sendBtn') as HTMLButtonElement | null;
    if (send) send.disabled = cd > 0;
  }, 1000);
  const sendBtn = document.getElementById('sendBtn');
  if (sendBtn) sendBtn.onclick = () => side.sendChat();
  const chatInput = document.getElementById('chatInput');
  chatInput?.addEventListener('keydown', (e) => {
    if ((e as KeyboardEvent).key === 'Enter') side.sendChat();
  });

  // 右侧面板默认收起
  document.getElementById('side')?.classList.add('collapsed');

  // 先恢复上次的登录与语言（必须在首次 applyI18n 前，否则界面与 state.shard 不同步）
  let savedToken: string | null = null;
  let savedShard: string | null = null;
  try {
    savedToken = await host.kvGet('pvg:token');
    savedShard = await host.kvGet('pvg:shard');
    if (savedShard) state.shard = savedShard;
  } catch (e) { /* 忽略，默认中文、显示引导页 */ }
  // 我的水果皮肤：恢复或首次随机并持久化
  const savedFruit = await host.kvGet('pvg:fruit');
  if (savedFruit) state.myFruit = savedFruit as FruitId;
  else { const f = randomFruit(); state.myFruit = f; void host.kvSet('pvg:fruit', f); }
  map.setLocale(state.shard);

  // 初始 i18n + 各面板渲染（此时 state.shard 已是恢复值）
  topbar.applyI18n();
  side.applyI18n();
  ops.applyI18n();
  rail.render();
  side.renderMessages();
  side.renderNearby();
  side.renderFriends();
  side.renderAi();
  topbar.updateLegend();

  map.ready
    .then(() => {
      map.setQueueLevels(state.queueLevel);
      map.setMe(state.me.x, state.me.y);
      map.render();
      map.flyTo(true);
      overlay.renderHumans();
      map.start();
      huatuBridge?.ready();
    })
    .catch((e) => { degrade(ctx, e); huatuBridge?.error(e); });

  if (savedToken) {
    document.getElementById('onboard')?.classList.add('hide');
    void social.connect(savedShard || 'zh-CN', savedToken).catch((error) => {
      if (huatuBridge) huatuBridge.backendUnavailable(error);
      else console.warn('Airport live service could not connect:', error);
    });
  }
}

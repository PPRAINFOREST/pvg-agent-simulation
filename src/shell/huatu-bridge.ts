import type { PoiDef } from '../config/venue.types';
import type { ShellContext } from './types';
import { toast } from './toast';

interface AirportPoi {
  id: string;
  title: string;
  category: string;
  floor: string;
  terminal: string;
  poi: PoiDef;
}
interface ContextPayload { language: 'zh' | 'en'; sessionId: string; }
interface Envelope {
  namespace?: string;
  version?: string;
  type?: string;
  requestId?: string | number;
  payload?: Record<string, unknown>;
}
export interface HuatuBridge {
  ready(): void;
  error(error: unknown): void;
  refreshBackendStatus(): void;
  backendUnavailable(error?: unknown): void;
}

export function isHuatuEmbedded(): boolean {
  return typeof window !== 'undefined' && window.parent !== window
    && new URLSearchParams(window.location.search).get('huatu') === '1';
}

function post(type: string, payload: Record<string, unknown>, extra: Record<string, unknown> = {}): void {
  if (!isHuatuEmbedded() || window.location.origin === 'null') return;
  window.parent.postMessage({ namespace: 'huatu.airport', version: '1.0', type, payload, ...extra }, window.location.origin);
}

export function reportHuatuMapError(_error: unknown): void {
  post('error', { message: '机场三维地图加载失败，请检查 WebGL 与地图资源。' });
}

/** Optional shell adapter. The standalone web/iOS entry keeps its existing behavior. */
export function installHuatuBridge(ctx: ShellContext): HuatuBridge | null {
  if (!isHuatuEmbedded()) return null;

  document.documentElement.classList.add('huatu-embedded');
  document.getElementById('onboard')?.classList.add('hide');
  document.getElementById('ops')?.classList.add('collapsed');
  const pois: AirportPoi[] = [];
  Object.entries(ctx.venue.terminals).forEach(([terminal, terminalDef]) => {
    Object.entries(terminalDef.floors).forEach(([floor, floorDef]) => {
      floorDef.pois.forEach((poi) => pois.push({ id: poi.id, title: poi.name.zh, category: poi.category, terminal, floor, poi }));
    });
  });

  let loaded = false;
  let pendingContext: ContextPayload | null = null;
  let lastBackendState = '';
  let routePoi: AirportPoi | null = null;
  let disposed = false;
  const serviceStatus = document.createElement('div');
  serviceStatus.className = 'huatu-service-status';
  serviceStatus.setAttribute('role', 'status');
  const statusText = document.createElement('span');
  const login = document.createElement('button');
  login.type = 'button';
  login.onclick = () => document.getElementById('onboard')?.classList.remove('hide');
  serviceStatus.append(statusText, login);
  document.body.append(serviceStatus);
  const closeLogin = document.createElement('button');
  closeLogin.type = 'button';
  closeLogin.className = 'huatu-login-close';
  closeLogin.textContent = '×';
  closeLogin.setAttribute('aria-label', '返回机场地图');
  closeLogin.onclick = () => document.getElementById('onboard')?.classList.add('hide');
  document.querySelector('#onboard .ob-card')?.prepend(closeLogin);

  const routeStatus = document.createElement('div');
  routeStatus.className = 'huatu-route-status';
  routeStatus.hidden = true;
  const routeTitle = document.createElement('span');
  const askRoute = document.createElement('button');
  askRoute.type = 'button';
  const clearRoute = document.createElement('button');
  clearRoute.type = 'button';
  clearRoute.textContent = '×';
  clearRoute.setAttribute('aria-label', '清除示意路线');
  clearRoute.onclick = () => { ctx.map.clearRoute(); ctx.state.route = null; routePoi = null; routeStatus.hidden = true; document.documentElement.classList.remove('huatu-routing'); };
  askRoute.onclick = () => {
    if (routePoi) ask(ctx.state.t('请介绍浦东机场的“' + routePoi.poi.name.zh + '”，以及前往该设施的注意事项。',
      'Tell me about ' + routePoi.poi.name.en + ' at PVG and what to know before going there.'), routePoi.id);
  };
  routeStatus.append(routeTitle, askRoute, clearRoute);
  document.body.append(routeStatus);

  // The floor engine already consumes the backend. Disable the overview's optional
  // decorative crowd and the demo-friend entry while embedded in the real App.
  ctx.state.scale = 0;
  ctx.map.setPopulationScale(0);

  function reply(requestId: Envelope['requestId'], status: 'ok' | 'error', message: string, poiId?: string): void {
    if (typeof requestId !== 'string' && typeof requestId !== 'number') return;
    post('result', { message, ...(poiId ? { poiId } : {}) }, { requestId, status });
  }

  function refreshBackendStatus(): void {
    if (disposed) return;
    const connected = ctx.social.getSnapshot().connected;
    const message = connected
      ? ctx.state.t('本地地图已就绪 · 机场实时服务已连接', 'Map ready · airport live service connected')
      : ctx.state.t('本地地图可用 · 机场实时服务未连接', 'Local map available · airport live service disconnected');
    statusText.textContent = message;
    login.textContent = ctx.state.t('登录机场', 'Airport sign-in');
    login.hidden = connected;
    serviceStatus.classList.toggle('connected', connected);
    if (loaded) {
      if (ctx.map.map.getLayer('q-fill')) ctx.map.map.setPaintProperty('q-fill', 'fill-opacity', connected ? .28 : 0);
      if (ctx.map.map.getLayer('q-line')) ctx.map.map.setPaintProperty('q-line', 'line-opacity', connected ? 1 : 0);
      ['npc-c', 'npc-qc', 't2-heat'].forEach((id) => {
        if (ctx.map.map.getLayer(id)) ctx.map.map.setLayoutProperty(id, 'visibility', connected && ctx.map.view === 't2' ? 'visible' : 'none');
      });
    }
    const input = document.getElementById('chatInput') as HTMLInputElement | null;
    const aiOpen = document.querySelector('.side-head .tab.on')?.getAttribute('data-page') === 'ai';
    if (input && aiOpen) input.placeholder = ctx.state.t('向小途提问机场问题…', 'Ask Xiaotu about the airport…');
    const aiHint = document.querySelector('#page-ai .hint');
    if (aiHint) aiHint.textContent = ctx.state.t('机场问题将交给华途小途回答。', 'Airport questions are answered by Huatu Xiaotu.');
    askRoute.textContent = ctx.state.t('问小途', 'Ask Xiaotu');
    if (routePoi) routeTitle.textContent = ctx.state.t('示意路线：', 'Illustrative route: ') + ctx.state.t(routePoi.poi.name.zh, routePoi.poi.name.en);
    routeStatus.hidden = !routePoi || ctx.map.view === 'overview' || ctx.map.floor !== routePoi.floor;
    document.documentElement.classList.toggle('huatu-routing', !routeStatus.hidden);
    if (!connected) {
      ['qLenCheckin', 'qWaitCheckin', 'qLvCheckin', 'qLenSecurity', 'qWaitSecurity', 'qLvSecurity',
        'qLenManual', 'qWaitManual', 'qLvManual', 'qLenEgo', 'qWaitEgo', 'qLvEgo'].forEach((id) => {
        const node = document.getElementById(id);
        if (node) node.textContent = '—';
      });
    }
    const next = String(connected) + ':' + ctx.state.shard;
    if (loaded && next !== lastBackendState) {
      lastBackendState = next;
      post('backend', { connected, message });
    }
  }

  function backendUnavailable(error?: unknown): void {
    if (error) console.warn('Airport live service is unavailable:', error);
    refreshBackendStatus();
  }

  // setShard is fire-and-forget in the original topbar. Contain a failed reconnect
  // in this optional adapter without blocking the independently loaded local map.
  const originalSetShard = ctx.social.setShard.bind(ctx.social);
  ctx.social.setShard = async (shard: string): Promise<void> => {
    try { await originalSetShard(shard); } catch (error) { backendUnavailable(error); }
  };

  function fitEmbedded(immediate = false): void {
    const small = window.innerWidth <= 860;
    const terminal = ctx.venue.terminals[ctx.map.terminal];
    let bounds: [[number, number], [number, number]];
    if (ctx.map.view === 'overview') {
      const terminals = Object.values(ctx.venue.terminals);
      bounds = [
        ctx.map.projector.ll(Math.min(...terminals.map((item) => item.cx - item.w / 2)), Math.min(...terminals.map((item) => item.cy - item.h / 2))),
        ctx.map.projector.ll(Math.max(...terminals.map((item) => item.cx + item.w / 2)), Math.max(...terminals.map((item) => item.cy + item.h / 2))),
      ];
    } else {
      const zones = terminal.floors[ctx.map.floor].zones;
      bounds = [
        ctx.map.localCenter(Math.min(...zones.map((zone) => zone.x - zone.w / 2)), Math.min(...zones.map((zone) => zone.y - zone.h / 2))),
        ctx.map.localCenter(Math.max(...zones.map((zone) => zone.x + zone.w / 2)), Math.max(...zones.map((zone) => zone.y + zone.h / 2))),
      ];
    }
    const side = document.getElementById('side');
    const panelHeight = side && !side.classList.contains('collapsed') ? Math.min(side.getBoundingClientRect().height, window.innerHeight * .55) : 0;
    const bottom = Math.max(94, panelHeight + 18);
    ctx.map.map.fitBounds(bounds, {
      padding: { top: 58, bottom: Math.min(bottom, window.innerHeight * .52), left: small ? 60 : 88, right: small ? 22 : 350 },
      bearing: small ? -46 : -14, pitch: small ? 34 : 46, maxZoom: 17.1, duration: immediate ? 0 : 550,
    });
  }
  ctx.map.flyTo = fitEmbedded;

  function applyContext(context: ContextPayload): void {
    const shard = context.language === 'en' ? 'en-US' : 'zh-CN';
    if (ctx.state.shard !== shard) ctx.topbar.setShard(shard);
    refreshBackendStatus();
  }

  function findCategoryFloor(category: string): AirportPoi | undefined {
    return pois.find((poi) => poi.category === category && poi.floor === ctx.state.floor && poi.terminal === ctx.map.terminal)
      || pois.find((poi) => poi.category === category);
  }

  function goToFloor(poi: AirportPoi): void {
    if (ctx.state.view === 'overview') ctx.topbar.setView('t2');
    if (poi.terminal === 'T2') ctx.topbar.setFloor(poi.floor);
    else {
      ctx.state.floor = poi.floor;
      ctx.map.gotoFloor(poi.terminal, poi.floor);
      ctx.api.realtime.setView({ terminal: poi.terminal, floor: poi.floor });
      ctx.overlay.renderHumans();
    }
  }

  function ask(question: string, poiId?: string): void {
    if (!question.trim()) return;
    post('ask', { question: question.trim(), ...(poiId ? { poiId } : {}) });
    document.getElementById('side')?.classList.add('collapsed');
    toast(ctx.state.t('已交给华途小途', 'Sent to Huatu Xiaotu'));
  }

  function onMessage(event: MessageEvent): void {
    if (event.source !== window.parent || event.origin !== window.location.origin) return;
    const data = event.data as Envelope | null;
    if (!data || data.namespace !== 'huatu.airport' || data.version !== '1.0') return;
    const payload = data.payload;
    if (!payload || typeof payload !== 'object' || Array.isArray(payload)) { reply(data.requestId, 'error', '地图请求参数格式错误'); return; }
    if (data.type === 'context') {
      if (!['zh', 'en'].includes(String(payload.language)) || typeof payload.sessionId !== 'string' || payload.sessionId.length > 200) {
        reply(data.requestId, 'error', '上下文需要 language 与 sessionId'); return;
      }
      pendingContext = { language: payload.language as 'zh' | 'en', sessionId: payload.sessionId };
      if (loaded) applyContext(pendingContext);
      reply(data.requestId, 'ok', loaded ? '机场上下文已更新' : '上下文已缓存，地图正在加载');
      return;
    }
    if (!loaded) { reply(data.requestId, 'error', '机场地图尚未就绪'); return; }
    try {
      if (data.type === 'filter') {
        const category = payload.category === null || payload.category === '' || payload.category === 'all' ? null : payload.category;
        if (category !== null && (typeof category !== 'string' || !ctx.venue.categories.some((item) => item.id === category))) {
          reply(data.requestId, 'error', '未找到设施类别'); return;
        }
        const floor = category ? findCategoryFloor(category) : undefined;
        if (floor) goToFloor(floor);
        // RailController.select toggles: only invoke it when the requested value differs.
        if (ctx.state.cat !== category) {
          if (category) ctx.rail.select(category);
          else if (ctx.state.cat) ctx.rail.select(ctx.state.cat);
        } else ctx.map.setCategory(category);
        ctx.map.flyTo();
        reply(data.requestId, 'ok', category ? '已筛选机场设施' : '已显示全部机场设施');
      } else if (data.type === 'navigate') {
        if ((payload.terminal !== undefined && typeof payload.terminal !== 'string')
          || (payload.floor !== undefined && typeof payload.floor !== 'string')) {
          reply(data.requestId, 'error', '航站楼与楼层参数格式错误'); return;
        }
        const matches = pois.filter((item) => item.id === payload.poiId
          && (payload.terminal === undefined || item.terminal === payload.terminal)
          && (payload.floor === undefined || item.floor === payload.floor));
        if (!matches.length) { reply(data.requestId, 'error', '未找到目标机场设施'); return; }
        if (matches.length > 1) { reply(data.requestId, 'error', '该设施位于多个楼层，请指定航站楼与楼层'); return; }
        const poi = matches[0];
        goToFloor(poi);
        if (ctx.state.cat !== poi.category) ctx.rail.select(poi.category);
        ctx.overlay.showRoute(poi.poi);
        routePoi = poi;
        routeStatus.hidden = false;
        document.getElementById('side')?.classList.add('collapsed');
        refreshBackendStatus();
        ctx.map.flyTo();
        reply(data.requestId, 'ok', '已显示机场内示意步行路线，请以现场标识为准', poi.id);
      } else reply(data.requestId, 'error', '不支持的机场地图动作');
    } catch (error) {
      console.warn('Airport bridge action failed:', error);
      reply(data.requestId, 'error', '机场地图操作失败，请重试');
    }
  }

  function onClick(event: MouseEvent): void {
    const target = event.target as Element | null;
    const quick = target?.closest<HTMLButtonElement>('#aiQuick [data-ask]');
    if (quick) {
      event.preventDefault(); event.stopImmediatePropagation();
      const question = ctx.ai.quick().find(([key]) => key === quick.dataset.ask)?.[1];
      if (question) ask(question, pois.find((poi) => poi.category === quick.dataset.ask)?.id);
      return;
    }
    if (target?.closest('#sendBtn') && document.querySelector('.side-head .tab.on')?.getAttribute('data-page') === 'ai') {
      event.preventDefault(); event.stopImmediatePropagation();
      const input = document.getElementById('chatInput') as HTMLInputElement | null;
      if (input?.value.trim()) { ask(input.value, routePoi?.id); input.value = ''; }
      return;
    }
    if (target?.closest('.side-head .tab')) Promise.resolve().then(() => { refreshBackendStatus(); if (loaded) fitEmbedded(); });
  }

  function onKeyDown(event: KeyboardEvent): void {
    if (event.key !== 'Enter' || (event.target as HTMLElement | null)?.id !== 'chatInput'
      || document.querySelector('.side-head .tab.on')?.getAttribute('data-page') !== 'ai') return;
    event.preventDefault(); event.stopImmediatePropagation();
    const input = event.target as HTMLInputElement;
    if (input.value.trim()) { ask(input.value, routePoi?.id); input.value = ''; }
  }

  function updateLabelDensity(): void {
    document.documentElement.classList.toggle('huatu-compact-labels', window.innerWidth <= 860 && ctx.map.map.getZoom() < 16.9);
  }
  function onResize(): void { if (loaded) { ctx.map.map.resize(); fitEmbedded(true); updateLabelDensity(); } }

  window.addEventListener('message', onMessage);
  document.addEventListener('click', onClick, true);
  document.addEventListener('keydown', onKeyDown, true);
  window.addEventListener('resize', onResize);
  ctx.map.map.on('zoomend', updateLabelDensity);
  ctx.map.map.on('error', (event) => { if (!loaded) reportHuatuMapError(event.error); });
  const statusTimer = setInterval(() => {
    refreshBackendStatus();
    if (routePoi && ctx.state.route !== routePoi.poi) { routePoi = null; routeStatus.hidden = true; document.documentElement.classList.remove('huatu-routing'); }
  }, 1500);
  refreshBackendStatus();
  window.addEventListener('pagehide', () => {
    disposed = true;
    clearInterval(statusTimer);
    window.removeEventListener('message', onMessage);
    document.removeEventListener('click', onClick, true);
    document.removeEventListener('keydown', onKeyDown, true);
    window.removeEventListener('resize', onResize);
  }, { once: true });

  return {
    ready(): void {
      loaded = true;
      if (pendingContext) applyContext(pendingContext);
      fitEmbedded(true); updateLabelDensity();
      post('ready', {
        capabilities: ['context', 'filter', 'navigate'],
        pois: pois.map(({ id, title, category, floor, terminal }) => ({ id, title, category, floor, terminal })),
        backendConnected: ctx.social.getSnapshot().connected,
      });
      refreshBackendStatus();
    },
    error: reportHuatuMapError,
    refreshBackendStatus,
    backendUnavailable,
  };
}

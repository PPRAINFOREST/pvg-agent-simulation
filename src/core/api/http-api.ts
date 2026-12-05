// HttpApi：连接真实后端。REST 走 fetch，Realtime 走 WebSocket；本文件是前后端形状的防腐/适配层
// （后端 snake_case + 嵌套对象 → 前端 camelCase DTO）。
import type {
  ApiClient, RealtimeClient, RealtimeHandlers, ViewSubscription, LocationUpdate, AuthUser,
} from './client';
import type {
  VenueMetaDto, FloorGeoDto, PoiDto, RouteDto, ServicePointDto,
  ChannelDto, MessageDto, Page, FriendDto, DmDto, NpcDto, BubbleDto, QueueStateDto,
  AiAskReq, AiAnswerDto, FocusDetailDto,
} from './types';

export interface HttpApiOptions {
  baseURL: string;
  wsURL: string;
  token?: string;
}

/* ---------------- Realtime (WebSocket) ---------------- */

class HttpRealtime implements RealtimeClient {
  private ws: WebSocket | null = null;
  private hb: ReturnType<typeof setInterval> | null = null;
  private view: ViewSubscription = { terminal: 'T2', floor: 'L2' };
  private meId: string | null = null;

  private h: RealtimeHandlers;
  constructor(private o: HttpApiOptions, h: RealtimeHandlers) { this.h = h; }
  setHandlers(h: RealtimeHandlers): void { this.h = h; }
  setMeId(id: string): void { this.meId = id; }

  connect(token: string, shard: string): Promise<void> {
    return new Promise<void>((resolve, reject) => {
      const ws = new WebSocket(this.o.wsURL + '?token=' + encodeURIComponent(token));
      this.ws = ws;
      const timer = setTimeout(() => { ws.close(); reject(new Error('ws connect timeout')); }, 10000);
      ws.onopen = () => {
        clearTimeout(timer);
        this.send({ type: 'hello', payload: { shard } });
        this.hb = setInterval(() => this.send({ type: 'ping', payload: {} }), 25000);
        this.h.onOpen?.();
        resolve();
      };
      ws.onmessage = (ev) => this.dispatch(String(ev.data));
      ws.onclose = (ev) => {
        if (this.hb) clearInterval(this.hb);
        this.hb = null;
        this.h.onClose?.();
        if (ev.code === 4401) reject(new Error('unauthorized (4401)'));
      };
    });
  }

  private send(env: { type: string; payload: unknown }): void {
    if (this.ws && this.ws.readyState === 1) {
      this.ws.send(JSON.stringify({ ...env, ts: Date.now(), v: 1 }));
    }
  }

  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  private dispatch(raw: string): void {
    let m: { type: string; payload: any };
    try { m = JSON.parse(raw); } catch { return; }
    const p = m.payload || {};
    switch (m.type) {
      case 'hello.ack':
        this.meId = p.user?.id ?? this.meId;
        if (p.user) this.h.onMe?.(p.user);
        break;
      case 'env.heat':
        this.h.onHeat?.(p.floor as string, p.cells as never);
        break;
      case 'env.individuals':
        this.h.onIndividuals?.(p.floor as string, p.npcs as NpcDto[]);
        break;
      case 'env.queue':
        (p.queues as Array<Record<string, unknown>> || []).forEach((q) => this.h.onQueue?.({
          servicePointId: q.service_point_id as string, length: q.length as number,
          p50: q.p50 as number, p90: q.p90 as number, level: q.level as QueueStateDto['level'],
        }));
        break;
      case 'presence.human':
        this.h.onNearby?.(p.users as never);
        break;
      case 'presence.leave':
        this.h.onLeave?.(p.user_id as string);
        break;
      case 'bubble.new':
        (p.bubbles as BubbleDto[] || []).forEach((b) => this.h.onBubble?.(b));
        break;
      case 'channel.history':
        (p.messages as Array<Record<string, unknown>> || []).slice().reverse().forEach((r) => {
          this.h.onChannelMessage?.({
            id: r.id as string, channelId: r.channel_id as string, sender: r.sender as MessageDto['sender'],
            body: r.body as string, createdAt: r.created_at as number,
          });
        });
        break;
      case 'channel.message':
        this.h.onChannelMessage?.({
          id: p.id, channelId: p.channel_id, sender: p.sender,
          body: p.body, createdAt: p.created_at,
        });
        break;
      case 'dm.message':
        this.h.onDm?.({
          id: p.id,
          fromUser: typeof p.from_user === 'object' ? p.from_user.id : p.from_user,
          toUser: this.meId ?? 'me',
          body: p.body, createdAt: p.created_at,
        });
        break;
      case 'friend.request':
        this.h.onFriendRequest?.({ requestId: p.request_id, from: p.from });
        break;
      case 'friend.update':
        this.h.onFriendUpdate?.(p.friends as FriendDto[]);
        break;
      case 'focus.detail': {
        const d = p.detail as Record<string, unknown> | null;
        if (d) {
          this.h.onFocusDetail?.({
            walkerId: d.walker_id as number,
            archetype: d.archetype as string,
            name: d.name as FocusDetailDto['name'],
            phase: d.phase as string,
            awaiting: d.awaiting as boolean,
            departure: d.departure as number,
            needs: d.needs as FocusDetailDto['needs'],
            history: d.history as FocusDetailDto['history'],
          });
        }
        break;
      }
      case 'error':
        this.h.onError?.(p.code as string, p.msg as string);
        break;
      default:
        break;
    }
  }

  setView(v: ViewSubscription): void { this.view = v; this.send({ type: 'subscribe.view', payload: v }); }
  sendLocation(loc: LocationUpdate): void { this.send({ type: 'location.update', payload: loc }); }
  updateMe(x: number, y: number): void { this.send({ type: 'location.update', payload: { x, y } }); }
  joinChannel(id: string): void { this.send({ type: 'channel.join', payload: { channel_id: id } }); }
  leaveChannel(id: string): void { this.send({ type: 'channel.leave', payload: { channel_id: id } }); }
  postChannelMessage(channelId: string, body: string): void {
    this.send({ type: 'channel.message', payload: { channel_id: channelId, body } });
  }
  sendDm(toUser: string, body: string): void {
    this.send({ type: 'dm.send', payload: { to_user: toUser, body } });
  }
  queryPresence(): void { this.send({ type: 'presence.query', payload: {} }); }
  queryFocus(walkerId: number): void {
    this.send({ type: 'focus.query', payload: { walker_id: walkerId } });
  }
  disconnect(): void {
    if (this.hb) clearInterval(this.hb);
    this.hb = null;
    try { this.ws?.close(); } catch { /* ignore */ }
    this.ws = null;
  }
}

/* ---------------- REST ---------------- */

export class HttpApi implements ApiClient {
  realtime: RealtimeClient;
  private token: string;

  constructor(private o: HttpApiOptions, handlers: RealtimeHandlers = {}) {
    this.token = o.token || '';
    this.realtime = new HttpRealtime(o, handlers);
  }

  async register(name: string, shard: string): Promise<{ token: string; user: AuthUser }> {
    const d = await this.req<{ token: string; user: AuthUser }>('/auth/register', {
      method: 'POST', body: JSON.stringify({ name, shard }),
    });
    this.setToken(d.token);
    (this.realtime as HttpRealtime).setMeId(d.user.id);
    return d;
  }
  setToken(t: string): void { this.token = t; }
  async setMyFruit(fruit: string): Promise<void> {
    await this.req('/auth/me/fruit', { method: 'PUT', body: JSON.stringify({ fruit }) });
  }
  setRealtimeHandlers(h: RealtimeHandlers): void { (this.realtime as HttpRealtime).setHandlers(h); }

  private async req<T>(path: string, init: RequestInit = {}): Promise<T> {
    const res = await fetch(this.o.baseURL + path, {
      ...init,
      headers: {
        'Content-Type': 'application/json',
        ...(this.token ? { Authorization: 'Bearer ' + this.token } : {}),
        ...(init.headers || {}),
      },
    });
    if (!res.ok) {
      let detail = '';
      try { detail = String((await res.json()).detail || ''); } catch { /* ignore */ }
      throw new Error('HTTP ' + res.status + ' ' + detail);
    }
    if (res.status === 204) return undefined as T;
    return (await res.json()) as T;
  }

  getVenueMeta(): Promise<VenueMetaDto> { return this.req<VenueMetaDto>('/venues/pvg/meta'); }
  getFloorGeo(id: string): Promise<FloorGeoDto> {
    return this.req<FloorGeoDto>('/floors/' + encodeURIComponent(id) + '/geo');
  }
  searchPois(q: { floor?: string; category?: string; keyword?: string }): Promise<PoiDto[]> {
    const ps = new URLSearchParams();
    if (q.floor) ps.set('floor', q.floor);
    if (q.category) ps.set('category', q.category);
    if (q.keyword) ps.set('q', q.keyword);
    return this.req<PoiDto[]>('/pois?' + ps.toString());
  }
  getRoute(r: { from: [number, number]; to: [number, number]; floor: string }): Promise<RouteDto> {
    return this.req<RouteDto>('/route?from=' + r.from.join(',') + '&to=' + r.to.join(',') + '&floor=' + r.floor);
  }
  getServicePoints(floor: string): Promise<ServicePointDto[]> {
    return this.req<ServicePointDto[]>('/service-points?floor=' + floor);
  }
  getChannels(q: { terminal?: string; floor?: string }): Promise<ChannelDto[]> {
    const ps = new URLSearchParams();
    if (q.terminal) ps.set('terminal', q.terminal);
    if (q.floor) ps.set('floor', q.floor);
    return this.req<ChannelDto[]>('/channels?' + ps.toString());
  }
  getChannelMessages(id: string): Promise<Page<MessageDto>> {
    return this.req<Page<MessageDto>>('/channels/' + encodeURIComponent(id) + '/messages');
  }
  postChannelMessage(id: string, body: string): Promise<MessageDto> {
    return this.req<MessageDto>('/channels/' + encodeURIComponent(id) + '/messages', {
      method: 'POST', body: JSON.stringify({ body }),
    });
  }
  getFriends(): Promise<FriendDto[]> { return this.req<FriendDto[]>('/friends'); }
  friendRequest(toUserId: string): Promise<void> {
    return this.req<void>('/friends/request', {
      method: 'POST', body: JSON.stringify({ to_user_id: toUserId }),
    });
  }
  friendAccept(requestId: string): Promise<void> {
    return this.req<void>('/friends/accept', {
      method: 'POST', body: JSON.stringify({ request_id: requestId }),
    });
  }
  sendDm(toUser: string, body: string): Promise<DmDto> {
    return this.req<DmDto>('/dm', { method: 'POST', body: JSON.stringify({ to_user_id: toUser, body }) });
  }
  getDmHistory(userId: string): Promise<Page<DmDto>> {
    return this.req<Page<DmDto>>('/dm/with/' + encodeURIComponent(userId));
  }
  askAi(r: AiAskReq): Promise<AiAnswerDto> {
    return this.req<{ answer: string; citations: { title: string }[]; action: never; session_id: string }>(
      '/ai/ask', { method: 'POST', body: JSON.stringify(r) },
    ).then((d) => {
      const action = d.action as unknown as {
        poi_id?: string; queue?: { p50_sec?: number; p90_sec?: number };
      } | null;
      return {
        answer: d.answer,
        sources: (d.citations || []).map((c) => c.title),
        poiId: action?.poi_id,
        queueP50: action?.queue?.p50_sec,
        queueP90: action?.queue?.p90_sec,
        sessionId: d.session_id,
      };
    });
  }
}

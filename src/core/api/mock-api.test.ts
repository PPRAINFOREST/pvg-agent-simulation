import { describe, test, expect } from 'vitest';
import { MockApi } from './mock-api';
import type { QueueStateDto, MessageDto, DmDto, NearbyUserDto } from './types';

describe('MockApi REST', () => {
  test('getVenueMeta: 4 terminals, T2 has 3 floors', async () => {
    const m = await new MockApi().getVenueMeta();
    expect(m.id).toBe('pvg');
    expect(m.terminals).toHaveLength(4);
    const t2 = m.terminals.find((t) => t.id === 'T2')!;
    expect(t2.floors).toHaveLength(3);
  });

  test('getFloorGeo: geometry is lng/lat near Shanghai', async () => {
    const g = await new MockApi().getFloorGeo('T2/L2');
    expect(g.zones.length).toBeGreaterThan(0);
    expect(g.pois.length).toBeGreaterThan(0);
    expect(g.servicePoints).toHaveLength(4);
    const rings = g.zones[0].geometry.coordinates as [number, number][][];
    const [lng, lat] = rings[0][0];
    expect(lng).toBeGreaterThan(121); expect(lng).toBeLessThan(122);
    expect(lat).toBeGreaterThan(30); expect(lat).toBeLessThan(32);
  });

  test('searchPois filters by category', async () => {
    const drinks = await new MockApi().searchPois({ category: 'drink' });
    expect(drinks.length).toBeGreaterThan(0);
    expect(drinks.every((p) => p.category === 'drink')).toBe(true);
  });

  test('askAi returns canned answer with sources', async () => {
    const a = await new MockApi().askAi({ question: '流量卡怎么办', shard: 'zh-CN', floor: 'L2' });
    expect(a.answer.length).toBeGreaterThan(5);
    expect(a.sources.length).toBeGreaterThan(0);
  });
});

describe('MockApi realtime', () => {
  test('pushes queue state and enforces message cooldown', async () => {
    const queues: QueueStateDto[] = [];
    const errors: string[] = [];
    const api = new MockApi({
      onQueue: (q) => queues.push(q),
      onError: (code) => errors.push(code),
    });
    await api.realtime.connect('tok', 'zh-CN');
    await new Promise((r) => setTimeout(r, 2300));
    expect(queues.length).toBeGreaterThan(0);

    api.realtime.postChannelMessage('T2/L2', '第一条');
    api.realtime.postChannelMessage('T2/L2', '第二条');
    expect(errors).toContain('cooldown');

    api.realtime.disconnect();
  });
});

describe('MockApi social', () => {
  test('pushes nearby humans on connect', async () => {
    let nearby: NearbyUserDto[] = [];
    const api = new MockApi({ onNearby: (u) => (nearby = u) });
    await api.realtime.connect('tok', 'zh-CN');
    expect(nearby).toHaveLength(8);
    expect(nearby[0].name).toBe('小航');
    api.realtime.disconnect();
  });

  test('chatter: NPC channel message, near ones carry x/y', async () => {
    const msgs: MessageDto[] = [];
    const api = new MockApi({ onChannelMessage: (m) => msgs.push(m) });
    await api.realtime.connect('tok', 'zh-CN');
    await new Promise((r) => setTimeout(r, 3200)); // 首次 chatter 在 2.6s
    const npcMsgs = msgs.filter((m) => m.npc);
    expect(npcMsgs.length).toBeGreaterThan(0);
    msgs.filter((m) => m.npc && m.near).forEach((m) => {
      expect(m.x).not.toBeUndefined();
      expect(m.y).not.toBeUndefined();
    });
    api.realtime.disconnect();
  });

  test('dm: recipient replies after ~1-2s', async () => {
    const dms: DmDto[] = [];
    const api = new MockApi({ onDm: (d) => dms.push(d) });
    await api.realtime.connect('tok', 'zh-CN');
    api.realtime.sendDm('f1', '你在哪');
    await new Promise((r) => setTimeout(r, 2600));
    expect(dms.some((d) => d.fromUser === 'f1')).toBe(true);
    api.realtime.disconnect();
  });

  test('friendRequest: adds real human identity', async () => {
    const api = new MockApi();
    await api.realtime.connect('tok', 'zh-CN');
    await api.friendRequest('h5');
    const f = (await api.getFriends()).find((x) => x.id === 'h5');
    expect(f?.name).toBe('老王');
    expect(f?.avatar).toBe('#FB923C');
    api.realtime.disconnect();
  });
});

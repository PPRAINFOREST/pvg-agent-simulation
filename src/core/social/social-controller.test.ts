import { describe, it, expect, beforeEach, afterEach } from 'vitest';
import { MockApi } from '../api/mock-api';
import { SocialController } from './social-controller';
import type { MapBubble } from './social-controller';

describe('SocialController', () => {
  let api: MockApi;
  let social: SocialController;
  let bubbles: MapBubble[];

  beforeEach(() => {
    api = new MockApi();
    bubbles = [];
    social = new SocialController(api, {
      shard: 'zh-CN',
      onBubble: (b) => bubbles.push(b),
    });
  });
  afterEach(() => { social.dispose(); });

  it('connect 后加载 8 附近真人与 3 好友', async () => {
    await social.connect();
    const snap = social.getSnapshot();
    expect(snap.connected).toBe(true);
    expect(snap.nearby.length).toBe(8);
    expect(snap.friends.length).toBe(3);
  });

  it('sendChannel 经回推显示消息、触发自身气泡并进入冷却', async () => {
    await social.connect();
    social.sendChannel('你好呀');
    const snap = social.getSnapshot();
    expect(snap.messages.length).toBe(1);
    expect(snap.messages[0].sender.id).toBe('me');
    expect(snap.messages[0].body).toBe('你好呀');
    expect(snap.cooldown).toBe(5);
    expect(bubbles.length).toBe(1);
    expect(bubbles[0].body).toBe('你好呀');
  });

  it('冷却期间不能再发', async () => {
    await social.connect();
    social.sendChannel('第一条');
    social.sendChannel('第二条');
    expect(social.getSnapshot().messages.length).toBe(1);
  });

  it('addFriend(h5) 加入老王身份', async () => {
    await social.connect();
    await social.addFriend('h5');
    const f = social.getSnapshot().friends.find((x) => x.id === 'h5');
    expect(f).toBeTruthy();
    expect(f!.name).toBe('老王');
    expect(f!.shard).toBe('zh-CN');
  });

  it('openDm + sendDm：立即见我发的，约 2s 后见对方回复', async () => {
    await social.connect();
    await social.openDm('f1');
    expect(social.getSnapshot().activeDm).toBe('f1');
    social.sendDm('在吗');
    expect(social.getSnapshot().dm.length).toBe(1);
    await new Promise((r) => setTimeout(r, 2200));
    const dm = social.getSnapshot().dm;
    expect(dm.length).toBe(2);
    expect(dm[0].fromUser).toBe('me');
    expect(dm[1].fromUser).toBe('f1');
  });

  it('setShard 后 nearby 切换为该语言服', async () => {
    await social.connect();
    await social.setShard('en-US');
    const snap = social.getSnapshot();
    expect(snap.shard).toBe('en-US');
    expect(snap.nearby[0].name).toBe('Emma');
  });
});

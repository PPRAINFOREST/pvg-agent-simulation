// 右侧面板：频道 / 附近 / 好友(+私信) / AI 四个页签；手机端底部弹出、可收起。
import type { ShellContext } from './types';
import type { PoiDef } from '../config/venue.types';
import { $$, hmTime } from './dom';
import { UI_STRINGS } from '../core/i18n';
import { svgIcon } from '../core/icons';
import { toast } from './toast';
import { getFruit, fruitForSeed } from '../core/avatars/fruit-skins';

export class SideController {
  constructor(private ctx: ShellContext) {}

  bind(): void {
    $$('.side-head .tab').forEach((b) => {
      b.onclick = () => this.onTabClick(b.dataset.page || '');
    });
  }

  private onTabClick(p: string): void {
    if (matchMedia('(max-width:860px)').matches) {
      const side = document.getElementById('side');
      const on = document.querySelector('.side-head .tab.on') as HTMLElement | null;
      if (side && on && on.dataset.page === p && !side.classList.contains('collapsed')) {
        side.classList.add('collapsed');
        return;
      }
    }
    this.switchTab(p);
  }

  switchTab(p: string): void {
    const side = document.getElementById('side');
    if (side) side.classList.remove('collapsed');
    $$('.side-head .tab').forEach((b) => b.classList.toggle('on', b.dataset.page === p));
    $$('.side-body .page').forEach((x) => x.classList.toggle('on', x.id === 'page-' + p));
    const foot = document.getElementById('sideFoot');
    if (foot) {
      foot.style.display = (p === 'friend' && this.ctx.social.getSnapshot().activeDm) ? 'none' : 'flex';
    }
  }

  /* ---------- i18n（tab 文本 / 频道头 / 各页提示） ---------- */
  applyI18n(): void {
    const u = UI_STRINGS[this.ctx.state.shard];
    $$('.side-head .tab').forEach((b) => {
      const p = b.dataset.page;
      if (p === 'nearby') {
        const badge = document.getElementById('nearBadge');
        b.textContent = u.tabNearby;
        if (badge) b.appendChild(badge);
      } else {
        b.textContent = ({ channel: u.tabChannel, friend: u.tabFriends, ai: u.tabAi } as Record<string, string>)[p || ''];
      }
    });
    const ch = document.getElementById('channelHint');
    if (ch) ch.innerHTML = u.channelName + '<br>' + u.channelDual;
    const inp = document.getElementById('chatInput') as HTMLInputElement | null;
    if (inp) inp.placeholder = u.input;
    const send = document.getElementById('sendBtn');
    if (send) send.textContent = u.send;
    const setHint = (sel: string, text: string) => {
      const e = document.querySelector(sel);
      if (e) e.textContent = text;
    };
    setHint('#page-nearby .hint', u.hintNearby);
    setHint('#page-friend .hint', u.hintFriends);
    setHint('#page-ai .hint', u.hintAi);
  }

  /**
   * 列表小头像：水果小图。me 用当前皮肤；其他人优先用后端下发 fruit（#4），
   * 否则按 id 稳定派生，保证与地图上的水果一致。
   */
  private avatar(personId: string, me: boolean, fruitOverride?: string): string {
    const fid = me
      ? (this.ctx.state.myFruit ?? 'strawberry')
      : (fruitOverride || fruitForSeed(personId));
    return '<div class="av fruit-av' + (me ? ' me' : '') +
      '"><img src="' + getFruit(fid).open + '" alt=""></div>';
  }

  /* ---------- 频道 ---------- */
  renderMessages(): void {
    const { social, state } = this.ctx;
    const u = UI_STRINGS[state.shard];
    const list = document.getElementById('msgList');
    if (!list) return;
    list.innerHTML = social.getSnapshot().messages.map((m) => {
      const me = m.sender.id === 'me';
      const tag = me ? ''
        : (m.near ? '<span class="tag-near">' + u.nearby + '</span>'
          : '<span class="tag-npc">' + u.channelTag + '</span>');
      return '<div class="msg' + (me ? ' me' : '') + '">' +
        this.avatar(m.sender.id, me, m.sender.fruit) +
        '<div class="body"><div class="meta"><b>' + (me ? u.you : m.sender.name) + '</b>' +
        tag + '<time>' + hmTime(m.createdAt) + '</time></div>' +
        '<div class="bubble-txt">' + m.body + '</div></div></div>';
    }).join('');
    list.scrollTop = list.scrollHeight;
  }

  sendChat(): void {
    const inp = document.getElementById('chatInput') as HTMLInputElement | null;
    if (!inp) return;
    const v = inp.value.trim();
    if (!v) return;
    this.ctx.social.sendChannel(v);
    inp.value = '';
  }

  /* ---------- 附近 ---------- */
  renderNearby(): void {
    const box = document.getElementById('nearList');
    if (!box) return;
    const { state, social } = this.ctx;
    if (state.view !== 't2' || state.floor !== 'L2') {
      box.innerHTML = '<div class="hint">' +
        state.t('切到 T2 样板楼层可查看附近真实旅客。', 'Switch to the T2 sample floor to see nearby travelers.') +
        '</div>';
      const badge = document.getElementById('nearBadge');
      if (badge) badge.textContent = '0';
      return;
    }
    const snap = social.getSnapshot();
    const list = snap.nearby
      .map((u) => ({ u, d: Math.round(Math.hypot(u.x - state.me.x, u.y - state.me.y)) }))
      .sort((a, b) => a.d - b.d);
    const nearN = list.filter((x) => x.d <= 120).length;
    const badge = document.getElementById('nearBadge');
    if (badge) badge.textContent = String(nearN);
    box.innerHTML = list.map(({ u, d }) => {
      const isF = snap.friends.some((f) => f.id === u.id);
      return '<div class="person">' + this.avatar(u.id, false, u.fruit) +
        '<div class="info"><b>' + u.name + '</b><small>' +
        (d <= 120
          ? state.t('约 ' + d + ' 米 · 同层', '~' + d + ' m · same floor')
          : state.t(d + ' 米 · 仅人流中可见', d + ' m · crowd only')) +
        '</small></div>' +
        (d <= 120 ? '<span class="dist">' + d + 'm</span>' : '') +
        (isF
          ? '<button class="added">' + state.t('已加', 'Added') + '</button>'
          : '<button data-add="' + u.id + '">' + state.t('加好友', 'Add') + '</button>') +
        '</div>';
    }).join('');
    $$('[data-add]', box).forEach((b) => {
      b.onclick = () => void this.addFriend(b.dataset.add || '');
    });
  }

  async addFriend(id: string): Promise<void> {
    const u = this.ctx.social.getSnapshot().nearby.find((x) => x.id === id);
    await this.ctx.social.addFriend(id);
    if (u) toast(this.ctx.state.t('已添加好友 ', 'Added ') + u.name);
  }

  /* ---------- 好友 / 私信 ---------- */
  renderFriends(): void {
    const list = document.getElementById('friendList');
    if (!list) return;
    const { social, state } = this.ctx;
    const snap = social.getSnapshot();
    const reqs = snap.friendRequests.map((r) =>
      '<div class="friend freq"><span class="dot"></span><b>' + r.from.name +
      '</b><button class="faccept" data-fraccept="' + r.requestId + '">' +
      state.t('接受', 'Accept') + '</button></div>').join('');
    list.innerHTML = reqs + snap.friends.map((f) =>
      '<div class="friend" data-dm="' + f.id + '"><span class="dot' +
      (f.online ? '' : ' off') + '"></span><b>' + f.name + '</b>' +
      '<span class="srv">' + (f.shard === 'zh-CN' ? '中' : 'EN') +
      (f.note ? ' · ' + state.t('跨服', 'cross') : '') + '</span></div>').join('');
    $$('[data-fraccept]', list).forEach((b) => {
      b.onclick = (ev) => {
        ev.stopPropagation();
        void this.ctx.social.acceptFriendRequest(b.dataset.fraccept || '');
      };
    });
    $$('[data-dm]', list).forEach((b) => {
      b.onclick = () => void this.openDm(b.dataset.dm || '', false);
    });
    const active = snap.activeDm;
    if (active) void this.openDm(active, true);
  }

  async openDm(id: string, keep: boolean): Promise<void> {
    const { social, state } = this.ctx;
    if (!keep) await social.openDm(id);
    const f = social.getSnapshot().friends.find((x) => x.id === id);
    if (!f) return;
    const title = document.getElementById('dmTitle');
    if (title) {
      title.textContent = f.name + ' · ' + (f.shard === 'zh-CN' ? '中文服' : 'English') +
        (f.note ? ' · ' + state.t('跨服私信', 'cross-shard DM') : '');
    }
    const thread = document.getElementById('dmThread');
    if (!thread) return;
    const arr = social.getSnapshot().dm;
    thread.innerHTML =
      '<div style="max-height:220px;overflow-y:auto;margin-bottom:8px">' +
      arr.map((m) => {
        const me = m.fromUser === 'me';
        return '<div class="msg' + (me ? ' me' : '') + '">' +
          this.avatar(f.id, me, f.fruit) +
          '<div class="body"><div class="meta"><b>' +
          (me ? state.t('我', 'You') : f.name) + '</b><time>' +
          hmTime(m.createdAt) + '</time></div><div class="bubble-txt">' +
          m.body + '</div></div></div>';
      }).join('') + '</div>' +
      '<div style="display:flex;gap:6px"><input id="dmInput" style="flex:1;background:var(--panel2);border:1px solid var(--line);border-radius:8px;padding:8px 10px;color:var(--txt);font-size:16px" placeholder="' +
      state.t('私信（可跨服送达）…', 'Direct message (cross-shard)…') +
      '"><button id="dmSend" style="background:var(--cyan-d);color:#fff;border-radius:8px;padding:8px 12px;font-size:12px">' +
      state.t('发送', 'Send') + '</button></div>';
    const inp = document.getElementById('dmInput') as HTMLInputElement;
    const send = document.getElementById('dmSend');
    if (send) {
      send.onclick = () => {
        const v = inp.value.trim();
        if (!v) return;
        social.sendDm(v);
        inp.value = '';
      };
    }
    thread.scrollIntoView({ block: 'nearest' });
  }

  /* ---------- AI ---------- */
  renderAi(): void {
    const { ai, state } = this.ctx;
    ai.setShard(state.shard);
    const quick = document.getElementById('aiQuick');
    if (quick) {
      quick.innerHTML = ai.quick()
        .map(([k, q]) => '<button data-ask="' + k + '">' + q + '</button>')
        .join('');
      $$('[data-ask]', quick).forEach((b) => {
        b.onclick = () => void this.askAi(b.dataset.ask || '');
      });
    }
    this.drawAi();
  }

  private findPoi(id: string): PoiDef | undefined {
    return this.ctx.venue.terminals.T2.floors.L2.pois.find((x) => x.id === id);
  }

  drawAi(): void {
    const list = document.getElementById('aiList');
    if (!list) return;
    const { state, venue } = this.ctx;
    list.innerHTML = this.ctx.ai.log.map((m) => {
      if (m.q) {
        return '<div class="ai-msg" style="text-align:right"><div class="bubble-txt" style="display:inline-block;background:var(--cyan-d);border-radius:11px 3px 11px 11px">' +
          m.t + '</div></div>';
      }
      let card = '';
      if (m.poi) {
        const p = this.findPoi(m.poi);
        if (p) {
          const cat = venue.categories.find((c) => c.id === p.category);
          const hasWait = m.queueP50 != null && isFinite(m.queueP50);
          const qTxt = hasWait
            ? ((m.queueP50 as number) < 60 ? Math.round(m.queueP50 as number) + 's'
              : Math.round((m.queueP50 as number) / 60) + 'min')
            : state.t('未知', 'Unknown');
          const locTxt = hasWait
            ? state.t('已定位 · 预计等 ' + qTxt, 'Located · ~wait ' + qTxt)
            : state.t('已在地图为你定位', 'Located on map');
          card = '<div class="poi-card"><div class="pc-h">' + svgIcon(cat ? cat.icon : '') +
            '<b>' + state.t(p.name.zh, p.name.en) + '</b><span class="q">' + qTxt + '</span></div>' +
            '<div class="pc-b"><span>' + locTxt +
            '</span><button data-goto="' + p.id + '">' + state.t('带我去', 'Route') +
            '</button></div></div>';
        }
      }
      return '<div class="ai-msg"><div class="bot"><div class="ai-bot-ic">' + svgIcon('bot') +
        '</div><div class="ai-card">' + m.t + card +
        '<cite>' + state.t('来源：', 'Sources: ') + (m.sources || []).join('；') +
        '</cite></div></div></div>';
    }).join('');
    $$('[data-goto]', list).forEach((b) => {
      b.onclick = () => this.gotoPoi(b.dataset.goto || '');
    });
    list.scrollTop = list.scrollHeight;
  }

  async askAi(k: string): Promise<void> {
    const poi = await this.ctx.ai.ask(k);
    if (poi) {
      const p = this.findPoi(poi);
      if (p) this.ctx.overlay.showRoute(p);
    }
  }

  gotoPoi(id: string): void {
    const p = this.findPoi(id);
    if (p) {
      this.ctx.overlay.showRoute(p);
      toast(this.ctx.state.t('已规划步行路线（蓝色虚线）', 'Walking route added (blue dashed line)'));
      this.switchTab('channel');
    }
  }
}

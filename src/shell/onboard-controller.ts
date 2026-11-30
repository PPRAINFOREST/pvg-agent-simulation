// 引导页：昵称即玩注册 → 持久化 token/user → 连接社交。引导页文案随所选语言实时切换。
import type { ShellContext } from './types';
import { toast } from './toast';
import { ONBOARD_STRINGS } from '../core/i18n';
import { $$ } from './dom';
import type { FruitId } from '../core/avatars/fruit-skins';

export class OnboardController {
  private rnd = Math.floor(100 + Math.random() * 900);
  constructor(private ctx: ShellContext) {}

  bind(): void {
    const enter = document.getElementById('enterBtn');
    if (enter) enter.onclick = () => void this.enter();

    const isEn = (navigator.language || '').toLowerCase().startsWith('en');
    const shardSel = document.getElementById('obShard') as HTMLSelectElement | null;
    if (shardSel) {
      shardSel.value = isEn ? 'en-US' : 'zh-CN';
      shardSel.onchange = () => this.applyI18n();
    }
    this.applyI18n();
  }

  private currentShard(): string {
    return (document.getElementById('obShard') as HTMLSelectElement | null)?.value || 'zh-CN';
  }

  applyI18n(): void {
    const s = ONBOARD_STRINGS[this.currentShard()];
    const set = (id: string, t: string): void => {
      const e = document.getElementById(id);
      if (e) e.textContent = t;
    };
    set('obTitle', s.obTitle);
    const sub = document.getElementById('obSub');
    if (sub) sub.innerHTML = s.obSub1 + '<br>' + s.obSub2;
    set('obNickLab', s.obNickLab);
    set('obShardLab', s.obShardLab);
    set('obFoot', s.obFoot);
    set('enterBtn', s.obEnter);
    const nick = document.getElementById('nickInput') as HTMLInputElement | null;
    if (nick) nick.placeholder = (this.currentShard() === 'en-US' ? 'Traveler' : '旅客') + this.rnd;
    $$('#obShard option').forEach((o) => {
      o.textContent = o.getAttribute('value') === 'zh-CN' ? s.obShardZh : s.obShardEn;
    });
    $$('.ob-demos [data-demo]').forEach((b, i) => {
      const d = s.obDemos[i];
      const t = b.querySelector('b');
      const sm = b.querySelector('small');
      if (t && d) t.textContent = d.title;
      if (sm && d) sm.textContent = d.desc;
    });
  }

  async enter(): Promise<void> {
    const { ctx } = this;
    const shard = (document.getElementById('obShard') as HTMLSelectElement).value;
    const nickEl = document.getElementById('nickInput') as HTMLInputElement;
    const name = nickEl.value.trim() || nickEl.placeholder;
    try {
      const r = await ctx.api.register(name, shard);
      await ctx.host.kvSet('pvg:token', r.token);
      await ctx.host.kvSet('pvg:user', JSON.stringify(r.user));
      await ctx.host.kvSet('pvg:shard', shard);
      await ctx.host.kvSet('pvg:onboarded', '1');
      ctx.state.shard = shard;
      // 以后端为新账号分配的水果为准（皮肤跟随账号）
      if (r.user.fruit_skin) {
        ctx.state.myFruit = r.user.fruit_skin as FruitId;
        void ctx.host.kvSet('pvg:fruit', r.user.fruit_skin);
        ctx.overlay.renderHumans();
      }
      document.getElementById('onboard')?.classList.add('hide');
      void ctx.social.connect(shard, r.token);
    } catch (e) {
      console.error(e);
      toast(shard === 'zh-CN' ? '连不上服务器，请确认后端已启动' : 'Cannot reach the server');
    }
  }

  /** 工作人员后台“退出登录”后重置引导页（新随机号）。 */
  resetForDemo(): void {
    this.rnd = Math.floor(100 + Math.random() * 900);
    this.applyI18n();
  }

  /** 兼容旧调用（演示剧本）：走正常进入。 */
  close(): void { void this.enter(); }
}

// 工作人员后台：开放查验通道 / 到达旅客强度滑块；全部文案随语言服切换。
import type { ShellContext } from './types';
import { UI_STRINGS } from '../core/i18n';

export class OpsController {
  constructor(private ctx: ShellContext) {}

  bind(): void {
    const lane = document.getElementById('laneRange') as HTMLInputElement | null;
    if (lane) {
      lane.oninput = () => {
        const n = +lane.value;
        this.ctx.map.setOpsLanes(n);
        this.writeLane(n);
      };
    }
    const arr = document.getElementById('arrRange') as HTMLInputElement | null;
    if (arr) {
      arr.oninput = () => {
        const i = +arr.value;
        this.ctx.map.setArrivalIndex(i - 1);
        this.writeArr(i);
      };
    }
    const h = document.getElementById('opsH');
    if (h) h.onclick = () => document.getElementById('ops')?.classList.toggle('collapsed');
    const df = document.getElementById('demoFriendBtn') as HTMLButtonElement | null;
    if (df) {
      df.onclick = () => {
        const on = this.ctx.overlay.toggleDemoFriends();
        df.textContent = on
          ? UI_STRINGS[this.ctx.state.shard].demoFriendClear
          : UI_STRINGS[this.ctx.state.shard].demoFriendSpawn;
      };
    }
    const lo = document.getElementById('logoutBtn');
    if (lo) {
      lo.onclick = async () => {
        await this.ctx.host.kvSet('pvg:token', '');
        this.ctx.social.disconnect();
        this.ctx.overlay.clearDemoFriends();
        this.ctx.onboard.resetForDemo();
        document.getElementById('onboard')?.classList.remove('hide');
      };
    }
  }

  private writeLane(n: number): void {
    const v = document.getElementById('laneVal');
    if (v) v.textContent = n + UI_STRINGS[this.ctx.state.shard].opsLaneUnit;
  }

  private writeArr(i: number): void {
    const v = document.getElementById('arrVal');
    if (v) v.textContent = UI_STRINGS[this.ctx.state.shard].opsArrLevels[i - 1];
  }

  applyI18n(): void {
    const u = UI_STRINGS[this.ctx.state.shard];
    const set = (id: string, t: string): void => {
      const e = document.getElementById(id);
      if (e) e.textContent = t;
    };
    set('opsTitle', u.opsTitle);
    set('opsLanesLab', u.opsLanesLab);
    set('opsArrivalLab', u.opsArrivalLab);
    set('opsQueueNow', u.opsQueueNow);
    set('opsQueueWait', u.opsQueueWait);
    const lane = document.getElementById('laneRange') as HTMLInputElement | null;
    if (lane) this.writeLane(+lane.value);
    const arr = document.getElementById('arrRange') as HTMLInputElement | null;
    if (arr) this.writeArr(+arr.value);
    const df = document.getElementById('demoFriendBtn') as HTMLButtonElement | null;
    if (df) df.textContent = this.ctx.overlay.demoActive ? u.demoFriendClear : u.demoFriendSpawn;
    const lo = document.getElementById('logoutBtn');
    if (lo) lo.textContent = u.logoutDemo;
  }
}

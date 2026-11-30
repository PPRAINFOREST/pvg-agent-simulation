// 顶栏：总览/楼层、楼层、语言服、人流档位切换；图例；相关 i18n。
import type { ShellContext } from './types';
import type { ViewKind } from './app-state';
import { $$ } from './dom';
import { UI_STRINGS } from '../core/i18n';

export class TopbarController {
  constructor(private ctx: ShellContext) {}

  segOn(sel: string, attr: string, v: string | number): void {
    $$(sel + ' button').forEach((b) => b.classList.toggle('on', b.getAttribute(attr) === String(v)));
  }

  bind(): void {
    $$('#viewSeg button').forEach((b) => {
      b.onclick = () => this.setView((b.dataset.view === 'overview' ? 'overview' : 't2') as ViewKind);
    });
    $$('#floorSeg button').forEach((b) => {
      b.onclick = () => {
        if (this.ctx.state.view === 'overview') this.setView('t2');
        this.setFloor(b.dataset.floor || 'L2');
      };
    });
    $$('#shardSeg button').forEach((b) => {
      b.onclick = () => this.setShard(b.dataset.shard || 'zh-CN');
    });
    $$('#scaleSeg button').forEach((b) => {
      b.onclick = () => this.setScale(+(b.dataset.scale || 1200));
    });
    const lt = document.getElementById('legendToggle');
    if (lt) {
      lt.onclick = () => {
        const box = document.getElementById('legendBox');
        if (box) {
          const open = box.classList.toggle('open');
          lt.setAttribute('aria-expanded', String(open));
        }
      };
    }
  }

  setView(v: ViewKind): void {
    const { state, map } = this.ctx;
    state.view = v;
    this.segOn('#viewSeg', 'data-view', v);
    map.setView(v);
    map.setQueueLevels(state.queueLevel);
    map.render();
    map.flyTo();
    this.ctx.overlay.renderHumans();
  }

  setFloor(f: string): void {
    const { state, map } = this.ctx;
    state.floor = f;
    this.segOn('#floorSeg', 'data-floor', f);
    map.setQueueLevels(state.queueLevel);
    map.gotoFloor('T2', f);
    map.flyTo();
    // 通知后端切换权威仿真楼层（L2 到达 / L3 出发各持独立引擎），避免别层人流错叠。
    this.ctx.api.realtime.setView({ terminal: 'T2', floor: f });
    this.ctx.overlay.renderHumans();
    this.ctx.side.renderNearby();
  }

  setShard(s: string): void {
    const { state, map } = this.ctx;
    state.shard = s;
    this.segOn('#shardSeg', 'data-shard', s);
    map.setLocale(s as 'zh-CN' | 'en-US');
    map.setQueueLevels(state.queueLevel);
    map.render();
    this.applyI18n();
    this.ctx.side.applyI18n();
    this.ctx.ops.applyI18n();
    this.ctx.rail.render();
    this.ctx.side.renderAi();
    this.updateLegend();
    this.ctx.overlay.renderHumans();
    void this.ctx.social.setShard(s);
  }

  setScale(n: number): void {
    const { state, map } = this.ctx;
    state.scale = n;
    this.segOn('#scaleSeg', 'data-scale', n);
    map.setPopulationScale(n);
    this.updateLegend();
  }

  applyI18n(): void {
    const u = UI_STRINGS[this.ctx.state.shard];
    $$('#viewSeg button').forEach((b) => {
      b.textContent = b.dataset.view === 'overview' ? u.viewOverview : u.viewT2;
    });
    const floorLab = document.getElementById('floorLab');
    if (floorLab) floorLab.textContent = u.floorLab;
    $$('#floorSeg button').forEach((b) => {
      b.textContent = ({ L1: u.floorL1, L2: u.floorL2, L3: u.floorL3 } as Record<string, string>)[b.dataset.floor || ''];
    });
    const shardLab = document.getElementById('shardLab');
    if (shardLab) shardLab.textContent = u.shardLab;
    const scaleLab = document.getElementById('scaleLab');
    if (scaleLab) scaleLab.textContent = u.flowLab;

    // 图例：排队三档 + 热力
    const lg = [u.lgGreen, u.lgAmber, u.lgRed, u.lgHeat];
    $$('.legend .lg-txt').forEach((e, i) => { e.textContent = lg[i]; });
    const ltLab = document.getElementById('legendToggleLab');
    if (ltLab) ltLab.textContent = u.legendToggle;
    const ltBtn = document.getElementById('legendToggle');
    if (ltBtn) ltBtn.setAttribute('title', u.legendToggle);

    // 顶栏演示剧本菜单 + 按钮 title
    const demoBtn = document.getElementById('demoBtn');
    if (demoBtn) demoBtn.setAttribute('title', u.demoTitle);
    const demos: Array<[string, string]> = [
      [u.demoATitle, u.demoADesc], [u.demoBTitle, u.demoBDesc], [u.demoCTitle, u.demoCDesc],
    ];
    $$('#demoMenu [data-demo]').forEach((b, i) => {
      const t = b.querySelector('b');
      const d = b.querySelector('small');
      if (t && demos[i]) t.textContent = demos[i][0];
      if (d && demos[i]) d.textContent = demos[i][1];
    });
  }

  updateLegend(): void {
    const { state } = this.ctx;
    const zh = state.shard === 'zh-CN';
    const dot = document.getElementById('shardDot');
    if (dot) dot.style.background = zh ? 'var(--zh)' : 'var(--en)';
    const lg = document.getElementById('shardLegend');
    if (lg) lg.textContent = zh ? '中文服 · 中文频道' : 'English shard';
    const pop = document.getElementById('popLegend');
    if (pop) pop.textContent = '≈' + (state.scale >= 1000 ? (state.scale / 1000).toFixed(1) + 'k' : state.scale);
  }
}

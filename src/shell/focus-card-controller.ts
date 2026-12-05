// 焦点旅客详情卡片：点击焦点旅客后展示其身份、当前决策状态与经历列表。
import type { ShellContext } from './types';
import type { FocusDetailDto } from '../core/api/types';
import { $ } from './dom';

const PHASE_LABEL: Record<string, { zh: string; en: string }> = {
  awaitChannel: { zh: '等待选择通道', en: 'Choosing channel' },
  awaitErrand: { zh: '等待决定差事', en: 'Choosing errand' },
  toQueue: { zh: '前往排队', en: 'Heading to queue' },
  toDwell: { zh: '前往停留', en: 'Heading to dwell' },
  toExit: { zh: '前往离开', en: 'Heading to exit' },
  wander: { zh: '自由活动', en: 'Wandering' },
};

function pickName(name: FocusDetailDto['name'], shard: string): string {
  if (typeof name === 'string') return name;
  return shard === 'zh-CN' ? name.zh : name.en;
}

export class FocusCardController {
  private card: HTMLElement | null = null;

  constructor(private ctx: ShellContext) {}

  /** 按后端返回的详情渲染并显示卡片。 */
  show(d: FocusDetailDto): void {
    const { state } = this.ctx;
    const shard = state.shard;
    this.ensureCard();
    if (!this.card) return;

    $('.fc-name', this.card)!.textContent = pickName(d.name, shard);
    $('.fc-archetype', this.card)!.textContent = d.archetype;

    const phaseLabel = PHASE_LABEL[d.phase]?.[shard === 'zh-CN' ? 'zh' : 'en'] ?? d.phase;
    $('.fc-phase', this.card)!.textContent = phaseLabel;
    const waitEl = $('.fc-await', this.card)!;
    waitEl.hidden = !d.awaiting;
    waitEl.textContent = state.t('大模型决策中', 'LLM deciding');

    $('.fc-departure', this.card)!.textContent =
      state.t('离港 ', 'Departure ') + Math.round(d.departure / 60) + ' min';

    const list = $('.fc-history', this.card)!;
    list.innerHTML = '';
    d.history.slice().reverse().forEach((h) => {
      const row = document.createElement('div');
      row.className = 'fc-row';
      const tick = document.createElement('span');
      tick.className = 'fc-tick';
      tick.textContent = 'T' + h.tick;
      const text = document.createElement('span');
      text.className = 'fc-text';
      text.textContent = h.text;
      row.appendChild(tick);
      row.appendChild(text);
      list.appendChild(row);
    });

    this.card.classList.add('show');
  }

  close(): void {
    this.card?.classList.remove('show');
  }

  private ensureCard(): void {
    if (this.card) return;
    const card = document.createElement('div');
    card.className = 'focus-card';
    card.innerHTML =
      '<div class="fc-head"><div><b class="fc-name"></b>' +
      '<span class="fc-archetype"></span></div>' +
      '<button class="fc-close" aria-label="close">×</button></div>' +
      '<div class="fc-status"><span class="fc-phase"></span>' +
      '<span class="fc-await"></span></div>' +
      '<div class="fc-departure"></div>' +
      '<div class="fc-history-title"></div>' +
      '<div class="fc-history"></div>';
    document.body.appendChild(card);
    $('.fc-close', card)!.addEventListener('click', () => this.close());
    const title = $('.fc-history-title', card)!;
    title.textContent = this.ctx.state.t('决策经历', 'Decision history');
    this.card = card;
  }
}

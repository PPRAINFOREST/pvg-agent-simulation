// 左侧场所类别条：点击切换类别高亮（驱动地图 3D / 过滤）。
import type { ShellContext } from './types';
import { $, $$ } from './dom';
import { svgIcon } from '../core/icons';
import { toast } from './toast';

export class RailController {
  constructor(private ctx: ShellContext) {}

  render(): void {
    const { venue, state } = this.ctx;
    const rail = $('#rail');
    if (!rail) return;
    rail.innerHTML = venue.categories
      .map((c) => '<button class="cat" data-cat="' + c.id + '">' + svgIcon(c.icon) +
        '<span>' + state.t(c.name.zh, c.name.en) + '</span></button>')
      .join('');
    $$('#rail .cat').forEach((b) => { b.onclick = () => this.select(b.dataset.cat || ''); });
  }

  select(id: string): void {
    const { state, map, venue } = this.ctx;
    state.cat = state.cat === id ? null : id;
    $$('#rail .cat').forEach((b) => b.classList.toggle('on', b.dataset.cat === state.cat));
    map.setCategory(state.cat);
    if (state.cat) {
      const cat = venue.categories.find((c) => c.id === state.cat);
      if (cat) toast(state.t('已突出显示：', 'Highlighted: ') + state.t(cat.name.zh, cat.name.en));
    }
  }
}

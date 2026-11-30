// 换装画廊：底部抽屉，6 款水果横排，点选实时更换「我」并持久化；后端同步在 #4。
import type { ShellContext } from './types';
import { FRUIT_IDS, FRUIT_SKINS, type FruitId } from '../core/avatars/fruit-skins';
import { toast } from './toast';

export class WardrobeController {
  private root!: HTMLElement;
  private scrim!: HTMLElement;
  constructor(private ctx: ShellContext) {}

  bind(): void {
    this.scrim = document.createElement('div');
    this.scrim.className = 'wardrobe-scrim';
    this.scrim.addEventListener('click', () => this.close());
    this.root = document.createElement('div');
    this.root.className = 'wardrobe';
    document.body.append(this.scrim, this.root);
  }

  private isEn(): boolean { return this.ctx.state.shard !== 'zh-CN'; }

  open(): void {
    const en = this.isEn();
    this.root.innerHTML = '';

    const head = document.createElement('div'); head.className = 'wd-head';
    const title = document.createElement('span'); title.className = 'wd-title';
    title.textContent = en ? 'Wardrobe' : '换装';
    const close = document.createElement('button'); close.className = 'wd-close';
    close.textContent = '✕'; close.onclick = () => this.close();
    head.append(title, close);

    const grid = document.createElement('div'); grid.className = 'wd-grid';
    FRUIT_IDS.forEach((id) => {
      const skin = FRUIT_SKINS[id];
      const item = document.createElement('button');
      item.className = 'wd-item' + (this.ctx.state.myFruit === id ? ' selected' : '');
      const img = document.createElement('img'); img.src = skin.open; img.draggable = false;
      const nm = document.createElement('span'); nm.textContent = en ? skin.en : skin.zh;
      item.append(img, nm);
      item.onclick = () => this.pick(id);
      grid.appendChild(item);
    });

    this.root.append(head, grid);
    this.scrim.classList.add('show');
    this.root.classList.add('open');
  }

  close(): void {
    this.scrim.classList.remove('show');
    this.root.classList.remove('open');
  }

  private pick(id: FruitId): void {
    const { state, host, overlay } = this.ctx;
    if (state.myFruit === id) { this.close(); return; }
    state.myFruit = id;
    void host.kvSet('pvg:fruit', id);
    overlay.renderHumans();
    this.root.querySelectorAll('.wd-item').forEach((it, i) => {
      it.classList.toggle('selected', FRUIT_IDS[i] === id);
    });
    const skin = FRUIT_SKINS[id];
    toast(this.isEn() ? 'Changed to ' + skin.en : '已换装为「' + skin.zh + '」');
    // 同步后端：皮肤跟随账号、跨服一致（离线/mock 时静默失败，本地已即时生效）
    void this.ctx.api.setMyFruit(id).catch(() => {});
  }
}

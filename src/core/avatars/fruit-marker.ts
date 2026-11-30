// 构造地图上的水果角色 DOM（投影 + 睁眼/闭眼两帧 + 方向锥 + 名字），core 内复用。
import { getFruit, type FruitSkin } from './fruit-skins';

export interface FruitMarkerOpts {
  fruit?: string;
  name: string;
  me?: boolean;
  /** 屏幕系航向角（世界罗盘 heading 已减地图 bearing）；null/undefined 时隐藏方向锥。 */
  headingDeg?: number | null;
  blink?: boolean;
  size?: number;
  tap?: () => void;
  extraClass?: string;
}

export function makeFruitEl(o: FruitMarkerOpts): HTMLElement {
  const skin: FruitSkin = getFruit(o.fruit);
  const root = document.createElement('div');
  root.className = 'human-marker fruit' + (o.me ? ' me' : '') +
    (o.extraClass ? ' ' + o.extraClass : '');
  root.style.setProperty('--fc-size', (o.size ?? (o.me ? 56 : 48)) + 'px');

  const hm = document.createElement('div'); hm.className = 'hm';
  const stack = document.createElement('div'); stack.className = 'fc-stack';
  const shadow = document.createElement('div'); shadow.className = 'fc-shadow';
  const fc = document.createElement('div'); fc.className = 'fc';
  fc.style.setProperty('--bob-dly', '-' + (Math.random() * 3.4).toFixed(2) + 's');

  const imgO = document.createElement('img'); imgO.className = 'fc-o'; imgO.src = skin.open; imgO.draggable = false;
  const imgC = document.createElement('img'); imgC.className = 'fc-c'; imgC.src = skin.closed; imgC.draggable = false;
  imgC.style.setProperty('--blink-dly', '-' + (Math.random() * 6).toFixed(2) + 's');
  if (!o.blink) imgC.classList.add('no-blink');
  fc.append(imgO, imgC);

  if (o.headingDeg != null && isFinite(o.headingDeg)) {
    const ground = document.createElement('div'); ground.className = 'fc-ground';
    const ring = document.createElement('div'); ring.className = 'fc-ring';
    const cone = document.createElement('div'); cone.className = 'fc-cone';
    cone.style.setProperty('--head', Math.round(o.headingDeg) + 'deg');
    const arrow = document.createElement('div'); arrow.className = 'fc-arrow';
    cone.appendChild(arrow);
    ground.append(ring, cone);
    stack.append(shadow, ground, fc);
  } else {
    stack.append(shadow, fc);
  }
  const nm = document.createElement('div'); nm.className = 'nm'; nm.textContent = o.name;
  hm.append(stack, nm);
  root.appendChild(hm);

  if (o.tap) {
    root.classList.add('tappable');
    root.addEventListener('click', (e) => { e.stopPropagation(); o.tap!(); });
  }
  return root;
}

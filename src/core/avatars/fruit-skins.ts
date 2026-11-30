// 水果皮肤资源：集中 import 12 张角色图，提供随机/确定性分配与多语言名称。
import strawberryOpen from '../../assets/fruits/strawberry_open.png';
import strawberryClosed from '../../assets/fruits/strawberry_closed.png';
import watermelonOpen from '../../assets/fruits/watermelon_open.png';
import watermelonClosed from '../../assets/fruits/watermelon_closed.png';
import orangeOpen from '../../assets/fruits/orange_open.png';
import orangeClosed from '../../assets/fruits/orange_closed.png';
import grapeOpen from '../../assets/fruits/grape_open.png';
import grapeClosed from '../../assets/fruits/grape_closed.png';
import peachOpen from '../../assets/fruits/peach_open.png';
import peachClosed from '../../assets/fruits/peach_closed.png';
import pineappleOpen from '../../assets/fruits/pineapple_open.png';
import pineappleClosed from '../../assets/fruits/pineapple_closed.png';

export type FruitId =
  | 'strawberry' | 'watermelon' | 'orange' | 'grape' | 'peach' | 'pineapple';

export interface FruitSkin {
  id: FruitId;
  open: string;
  closed: string;
  zh: string;
  en: string;
}

export const FRUIT_IDS: FruitId[] = [
  'strawberry', 'watermelon', 'orange', 'grape', 'peach', 'pineapple',
];

export const FRUIT_SKINS: Record<FruitId, FruitSkin> = {
  strawberry: { id: 'strawberry', open: strawberryOpen, closed: strawberryClosed, zh: '草莓', en: 'Strawberry' },
  watermelon: { id: 'watermelon', open: watermelonOpen, closed: watermelonClosed, zh: '西瓜', en: 'Watermelon' },
  orange: { id: 'orange', open: orangeOpen, closed: orangeClosed, zh: '橙子', en: 'Orange' },
  grape: { id: 'grape', open: grapeOpen, closed: grapeClosed, zh: '葡萄', en: 'Grape' },
  peach: { id: 'peach', open: peachOpen, closed: peachClosed, zh: '桃子', en: 'Peach' },
  pineapple: { id: 'pineapple', open: pineappleOpen, closed: pineappleClosed, zh: '菠萝', en: 'Pineapple' },
};

export function getFruit(id?: string | null): FruitSkin {
  if (id && (FRUIT_SKINS as Record<string, FruitSkin>)[id]) return FRUIT_SKINS[id as FruitId];
  return FRUIT_SKINS.strawberry;
}

export function randomFruit(): FruitId {
  return FRUIT_IDS[Math.floor(Math.random() * FRUIT_IDS.length)];
}

/** 由字符串稳定派生一款水果（真人在后端未下发 skin 时兜底，保证不每次变）。 */
export function fruitForSeed(seed: string): FruitId {
  let h = 0;
  for (let i = 0; i < seed.length; i++) h = (h * 31 + seed.charCodeAt(i)) | 0;
  return FRUIT_IDS[Math.abs(h) % FRUIT_IDS.length];
}

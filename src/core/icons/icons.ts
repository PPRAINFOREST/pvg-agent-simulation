// 通用入口使用华途原图，机场设施保留线性符号；业务层统一引用 svgIcon。
const ICON_IMAGES: Record<string, string> = {
  bot: new URL('../../assets/huatu-icons/ai-xiaotu.svg', import.meta.url).href,
  people: new URL('../../assets/huatu-icons/companions.svg', import.meta.url).href,
  chat: new URL('../../assets/huatu-icons/help.svg', import.meta.url).href,
  pin: new URL('../../assets/huatu-icons/location.svg', import.meta.url).href,
  route: new URL('../../assets/huatu-icons/route.svg', import.meta.url).href,
  food: new URL('../../assets/huatu-icons/menu-translation.svg', import.meta.url).href,
};

const ICON_PATHS: Record<string, string> = {
  drink: '<path d="M5 8h11v6a5 5 0 0 1-5 5H10a5 5 0 0 1-5-5z"/><path d="M16 9h2.5a2.5 2.5 0 0 1 0 5H16"/><path d="M8 4c0 1-1 1.2-1 2.5M11.5 4c0 1-1 1.2-1 2.5"/>',
  food: '<path d="M6 3v7a2.5 2.5 0 0 0 5 0V3M8.5 3v18M17 3c-1.5 1.5-2 4-2 7s.5 4 2 4v7"/>',
  shop: '<path d="M6 8h12l-1 12H7z"/><path d="M9 8V6.5a3 3 0 0 1 6 0V8"/>',
  charge: '<path d="M9 3v5M15 3v5M6.5 8h11v3.5a4.5 4.5 0 0 1-9 0z"/><path d="M11 16v5"/>',
  toilet: '<circle cx="12" cy="6" r="2.4"/><path d="M8.5 21l1-7H10l2 3 2-3h.5l1 7M10 14l-1-4h6l-1 4"/>',
  sim: '<path d="M6 3h8l4 4v14H6z"/><path d="M9.5 12h5M9.5 15.5h5"/>',
  tax: '<circle cx="8.5" cy="8.5" r="2.3"/><circle cx="15.5" cy="15.5" r="2.3"/><path d="M17 7 7 17"/>',
  info: '<circle cx="12" cy="12" r="9"/><path d="M12 11v5M12 7.6h.01"/>',
  gate: '<path d="M5 21V5a2 2 0 0 1 2-2h7v18"/><path d="M14 10h3.2L19 13v8"/>',
  baggage: '<rect x="7" y="8" width="13" height="12" rx="1.5"/><path d="M10 8V6a2 2 0 0 1 2-2h3a2 2 0 0 1 2 2v2"/><path d="M7 12h13"/>',
  imm: '<path d="M12 3l8 4v5c0 5-3.5 8-8 9-4.5-1-8-4-8-9V7z"/><path d="M9 12l2 2 4-4.5"/>',
  people: '<path d="M15 20v-1.5a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4V20"/><circle cx="8.5" cy="7.5" r="3.2"/><path d="M22 20v-1.4a4 4 0 0 0-3-3.8"/><path d="M15.5 4.6a3.2 3 0 0 1 0 5.9"/>',
  chat: '<path d="M20 12a8 8 0 0 1-8 8H5l1.8-2.6A8 8 0 1 1 20 12z"/>',
  bot: '<rect x="5" y="8" width="14" height="11" rx="3"/><path d="M12 5v3M9 13h.01M15 13h.01M9 16h6"/><circle cx="12" cy="4" r="1.2"/>',
  send: '<path d="M4 11l16-7-7 16-2.5-6.5z"/>',
  pin: '<path d="M12 21s7-6.2 7-11a7 7 0 1 0-14 0c0 4.8 7 11 7 11z"/><circle cx="12" cy="10" r="2.5"/>',
  route: '<circle cx="6" cy="6" r="2.5"/><circle cx="18" cy="18" r="2.5"/><path d="M8.5 6H14a3 3 0 0 1 0 6H10a3 3 0 0 0 0 6h5.5"/>',
  plus: '<path d="M12 5v14M5 12h14"/>',
  plane: '<path d="M10 3l3 8 8 2-8 1-3 7-1.5-7L2 13l8-2z"/>',
  card: '<rect x="3" y="6" width="18" height="13" rx="2"/><path d="M3 10h18M7 15h4"/>',
  train: '<rect x="6" y="4" width="12" height="13" rx="3"/><path d="M6 11h12M9 4V3M15 4V3"/><circle cx="9.5" cy="14.5" r=".8"/><circle cx="14.5" cy="14.5" r=".8"/><path d="M9 20l-2 2M15 20l2 2"/>',
  cart: '<circle cx="9" cy="20" r="1.4"/><circle cx="17" cy="20" r="1.4"/><path d="M3 4h2l2.2 11h11l1.6-7H6"/>',
  elevator: '<rect x="4.5" y="3" width="15" height="18" rx="1.5"/><path d="M12 7.5v9M9.5 10 12 7.5 14.5 10M9.5 14 12 16.5 14.5 14"/>',
  escalator: '<path d="M3 18h4l9-9h4"/><circle cx="14.5" cy="5" r="1.5"/><path d="M14.5 6.5v3l-2.5 2.5"/><path d="M6 18l-1.5 2M17 9l1.5 2"/>',
};

export function svgIcon(name: string, cls = 'ic', size = 18): string {
  if (ICON_IMAGES[name]) {
    return '<img src="' + ICON_IMAGES[name] + '" class="' + cls + '" width="' + size
      + '" height="' + size + '" alt="" aria-hidden="true" style="width:' + size
      + 'px;height:' + size + 'px;object-fit:contain;flex-shrink:0;vertical-align:middle">';
  }
  return '<svg viewBox="0 0 24 24" class="' + cls + '" width="' + size + '" height="' + size
    + '" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">'
    + (ICON_PATHS[name] || '') + '</svg>';
}

export { ICON_PATHS };

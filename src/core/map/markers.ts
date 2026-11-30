// 地图 DOM 标记元素构建（纯函数）：航站楼 / 分区 / 登机口 / POI。样式 class 复用 index.html。
import type { TerminalDef, ZoneDef, PoiDef, VerticalNodeDef, DecisionPointDef, GateDef } from '../../config/venue.types';
import { svgIcon } from '../icons';

export type Locale = string;

export function el(html: string, cls?: string): HTMLDivElement {
  const d = document.createElement('div');
  if (cls) d.className = cls;
  d.innerHTML = html;
  return d;
}
const tx = (name: { zh: string; en: string }, l: Locale): string => (l === 'zh-CN' ? name.zh : name.en);

/* 航站楼（总览） */
export function termMarkerEl(term: TerminalDef): HTMLDivElement {
  const d = el('<b>' + term.name.zh + '</b><small>' + term.name.en + ' · L0 示意骨架</small>', 'term-label');
  d.style.color = term.id === 'T2' ? '#0E7490' : '#1E3A5F';
  return d;
}
export function apmLabelEl(): HTMLDivElement {
  return el('<span style="font-family:var(--mono);font-size:10px;color:#0369A1;background:rgba(255,255,255,.85);padding:1px 6px;border-radius:5px">APM 2.5min</span>', 'term-label');
}

/* 分区（楼层）：zone-label；L0 楼层额外小标签 */
export function zoneMarkerEls(z: ZoneDef, l: Locale, lod: number): { label: HTMLDivElement; loTag?: HTMLDivElement } {
  const label = el('<span class="zone-label">' + tx(z.name, l) + '</span>', 'map-label');
  let loTag: HTMLDivElement | undefined;
  if (lod === 0) loTag = el('<span style="font-size:9px;color:#94A3B8">L0 示意</span>', 'map-label');
  return { label, loTag };
}

/* 登机口 / 捷运接驳 */
export function gateMarkerEl(g: GateDef): HTMLDivElement {
  return el('<span class="gate-label">' + (g.prefix || '') + g.no + '</span>', 'map-label');
}
export function apmGateEl(): HTMLDivElement {
  return el('<span class="gate-label" style="color:#0369A1;font-weight:700">APM → S2</span>', 'map-label');
}

/* POI 标签 */
export function poiMarkerEl(p: PoiDef, icon: string, hot: boolean, l: Locale): HTMLDivElement {
  // 该类别未被选中时只显示图标；选中后才显示名称。
  const label = hot ? '<span>' + tx(p.name, l) + '</span>' : '';
  const d = el(
    '<div class="poi-label' + (hot ? ' hot' : '') + '" style="' + (hot ? '' : 'opacity:.9') + '">' +
    svgIcon(icon, '', hot ? 13 : 12) + label + '</div>');
  return d;
}

/* 电梯 / 扶梯（楼层垂直交通） */
export function verticalMarkerEl(v: VerticalNodeDef, l: Locale): HTMLDivElement {
  const icon = v.kind === 'elevator' ? 'elevator' : 'escalator';
  return el(
    '<div class="vt-label"><span class="vt-ic" style="color:' + (v.kind === 'elevator' ? '#0E7490' : '#7C3AED') + '">'
    + svgIcon(icon, '', 14) + '</span><small>' + tx(v.name, l) + '</small></div>');
}

/* 分流点：菱形对半色（人工橙 / 自助蓝），旅客在此自主选道 */
export function decisionPointMarkerEl(dp: DecisionPointDef, l: Locale): HTMLDivElement {
  const label = l === 'zh-CN' ? '边检分流' : 'Immigration Fork';
  return el(
    '<div style="display:flex;flex-direction:column;align-items:center;gap:2px;pointer-events:none">' +
    '<div style="width:15px;height:15px;transform:rotate(45deg);border:2px solid #fff;border-radius:3px;' +
    'background:linear-gradient(90deg,#F59E0B 50%,#0EA5E9 50%);box-shadow:0 1px 3px rgba(15,42,75,.4)"></div>' +
    '<small style="font-size:10px;font-weight:700;color:#1E3A5F;background:rgba(255,255,255,.88);' +
    'padding:1px 6px;border-radius:5px;white-space:nowrap">' + label + '</small></div>');
}

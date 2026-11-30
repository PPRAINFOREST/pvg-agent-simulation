// Shell 通用 DOM 小工具。
export const $ = <T extends HTMLElement = HTMLElement>(sel: string, root: ParentNode = document): T | null =>
  root.querySelector(sel) as T | null;
export const $$ = (sel: string, root: ParentNode = document): HTMLElement[] =>
  Array.from(root.querySelectorAll(sel)) as HTMLElement[];
export function el(html: string, cls?: string): HTMLDivElement {
  const d = document.createElement('div');
  if (cls) d.className = cls;
  d.innerHTML = html;
  return d;
}
export function hmTime(ts: number): string {
  const d = new Date(ts);
  return ('0' + d.getHours()).slice(-2) + ':' + ('0' + d.getMinutes()).slice(-2);
}

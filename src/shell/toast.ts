// 轻提示（屏幕顶部居中）。
let timer: ReturnType<typeof setTimeout> | null = null;
export function toast(msg: string): void {
  const d = document.getElementById('toast');
  if (!d) return;
  d.textContent = msg;
  d.classList.add('show');
  if (timer) clearTimeout(timer);
  timer = setTimeout(() => d.classList.remove('show'), 2200);
}

/** A native customizable select is a top-layer popup inside a Radix dialog.
 * Radix's document Escape handler must not dismiss its parent on the first Escape.
 * Blur closes the picker; restore keyboard focus after that close.
 */
export function closeSelectBeforeDialog(event: KeyboardEvent): void {
  if (!CSS.supports("appearance", "base-select")) return;
  const select = document.querySelector<HTMLSelectElement>("select:open");
  if (!select) return;
  event.preventDefault();
  select.blur();
  requestAnimationFrame(() => { if (select.isConnected) select.focus({ preventScroll: true }); });
}

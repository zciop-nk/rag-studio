/** Keep native top-layer picker Escape separate from Radix dialog Escape.
 * Window capture runs before Radix's document capture listener. Do not prevent
 * the browser default action, which closes the native picker.
 */
export function installSelectEscapeBoundary(): void {
  if (!CSS.supports("appearance", "base-select")) return;
  window.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && document.querySelector("select:open")) {
      event.stopPropagation();
    }
  }, true);
}

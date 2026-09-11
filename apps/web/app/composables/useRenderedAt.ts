/**
 * The instant this page was rendered, shared by everything that prints an age.
 *
 * Every "vor 3 Stunden" is a subtraction from *now*, and the server's now and
 * the browser's now are minutes apart — enough for a tile to render "vor 2
 * Stunden" on the server and "vor 3 Stunden" on hydration, which Vue reports as
 * a mismatch and repairs by re-rendering. `useState` carries the server's
 * instant across in the payload, so both sides subtract from the same number.
 *
 * One key, claimed in six places before this existed: a second key would
 * reintroduce the drift between two components on one page.
 */
export function useRenderedAt() {
  return useState<number>('rendered-at', () => Date.now())
}

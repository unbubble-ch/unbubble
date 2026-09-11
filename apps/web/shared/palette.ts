/**
 * The handful of ink/paper values that have to exist as literals.
 *
 * `app/assets/css/main.css` is where the palette lives and the only place a
 * colour is *decided*. Two renderers cannot read it: satori draws the social
 * cards from a plain object tree with no stylesheet behind it, and the
 * `theme-color` meta tag is read by the browser chrome before any CSS is
 * parsed, so a `var()` there is simply ignored.
 *
 * They had drifted, which is why this file exists rather than a second set of
 * constants next to satori: the card's muted grey was still #7A776F, the value
 * main.css moved off when it turned out to fail WCAG AA at 4.32:1 on the most
 * read small text. Nothing on the site was that colour any more except the
 * thing we send to Slack and X.
 */
export const PALETTE = {
  ink: '#161513',
  /** 4.99:1 on paper -- the contrast-corrected muted grey. */
  ink500: '#706D66',
  ink300: '#BDB9AE',
  paper: '#FCFBF8',
  marker: '#F5E15A'
} as const

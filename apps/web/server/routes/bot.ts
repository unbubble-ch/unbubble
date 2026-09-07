/**
 * `/bot`, the URL inside UnbubbleBot's user agent string.
 *
 * A publisher who sees the crawler in their logs follows this link to find out
 * what it is. It lands on the crawler section of the Impressum, in German --
 * the language of most of the publishers we read, and the x-default of the
 * site; the language switch is one click away.
 */
export default defineEventHandler((event) => {
  return sendRedirect(event, '/de/impressum#unbubblebot', 302)
})

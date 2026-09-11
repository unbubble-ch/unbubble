/**
 * `/robots.txt`, which was a 404.
 *
 * Small thing, but a pointed one: unbubble requires `UnbubbleBot` to honour
 * every publisher's robots.txt, and treats that as a licence condition rather
 * than good manners — RTS and RSI permit retrieval-augmented access only "provided
 * that such access complies with the technical directives specified in this
 * file" (docs/legal.md 2.1). Serving none ourselves would read badly on the very
 * transparency page that explains the crawler.
 *
 * Everything is allowed. There is nothing here we would rather a crawler did not
 * see: no user content, no paywalled text, and full article text has no route at
 * all by design (docs/legal.md 2.2). The exception is the Nuxt payload files, which
 * are duplicate JSON of pages a crawler already has in HTML.
 */
export default defineEventHandler((event) => {
  const site = siteOrigin(event)
  setHeader(event, 'content-type', 'text/plain; charset=utf-8')
  setHeader(event, 'cache-control', 'public, max-age=3600')
  return [
    'User-agent: *',
    'Allow: /',
    '# Duplicate JSON of pages already served as HTML.',
    'Disallow: /_payload.json',
    'Disallow: /*/_payload.json',
    '',
    `Sitemap: ${site}/sitemap.xml`,
    '',
    '# Machine-readable overview of the site, for language-model agents.',
    `# ${site}/llms.txt`,
    ''
  ].join('\n')
})

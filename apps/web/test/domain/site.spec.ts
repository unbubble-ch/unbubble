import { IncomingMessage, ServerResponse } from 'node:http'
import { Socket } from 'node:net'
import { createEvent, getRequestURL } from 'h3'
import { describe, expect, it } from 'vitest'
import { parseSiteUrl, siteOriginFrom } from '../../shared/site'

/**
 * The request Nitro hands to an SWR-cached route: a copy carrying only the
 * headers named in `varies` (none, for our routes), so no Host and no
 * X-Forwarded-*. This is what every cached page in production was rendered
 * from when its canonical link read `http://localhost/de`.
 */
function cachedStyleEvent(path: string) {
  const req = new IncomingMessage(new Socket())
  req.url = path
  req.method = 'GET'
  req.headers = {}
  return createEvent(req, new ServerResponse(req))
}

describe('the origin of a cached render', () => {
  it('is localhost when read off the request, which is the defect', () => {
    expect(getRequestURL(cachedStyleEvent('/de')).origin).toBe('http://localhost')
  })

  it('is the configured origin, whatever the request lacks', () => {
    const event = cachedStyleEvent('/de/story/some-story')
    expect(siteOriginFrom('https://unbubble.ch', () => getRequestURL(event).origin)).toBe('https://unbubble.ch')
  })

  it('falls back to the request only when nothing is configured', () => {
    const event = cachedStyleEvent('/de')
    expect(siteOriginFrom('', () => getRequestURL(event).origin)).toBe('http://localhost')
  })
})

describe('parseSiteUrl', () => {
  it('reduces a configured URL to its origin', () => {
    expect(parseSiteUrl('https://unbubble.ch')).toBe('https://unbubble.ch')
    expect(parseSiteUrl(' https://unbubble.ch/ ')).toBe('https://unbubble.ch')
    expect(parseSiteUrl('http://localhost:3000')).toBe('http://localhost:3000')
  })

  it('treats an empty value as not configured', () => {
    expect(parseSiteUrl('')).toBeNull()
    expect(parseSiteUrl(undefined)).toBeNull()
    expect(parseSiteUrl('   ')).toBeNull()
  })

  it('refuses anything that is not a bare http(s) origin', () => {
    // A bare domain is the likeliest mistake: SITE_DOMAIN holds exactly that.
    expect(() => parseSiteUrl('unbubble.ch')).toThrow(/not a URL|bare/)
    expect(() => parseSiteUrl('https://unbubble.ch/de')).toThrow(/bare/)
    expect(() => parseSiteUrl('https://unbubble.ch/?x=1')).toThrow(/bare/)
    expect(() => parseSiteUrl('ftp://unbubble.ch')).toThrow(/bare/)
  })
})

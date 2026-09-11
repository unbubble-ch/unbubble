import type { StorySummary } from '~/client'
import { listStories } from '~/client/sdk.gen'

/** `/llms.txt`: what the site is and where its Markdown lives, for agents. */
export default defineEventHandler(async (event) => {
  const site = siteOrigin(event)
  let stories: StorySummary[] = []
  try {
    const { data } = await listStories({
      client: apiClient(),
      query: { lang: 'de', limit: 50 },
      throwOnError: true
    })
    stories = data.items ?? []
  } catch {
    // The description alone is still a valid llms.txt.
  }
  setHeader(event, 'content-type', 'text/plain; charset=utf-8')
  setHeader(event, 'cache-control', 'public, max-age=900')
  return llmsTxt(stories, site)
})

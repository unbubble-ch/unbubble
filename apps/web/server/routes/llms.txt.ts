import type { StorySummary } from '~/client'

/** `/llms.txt`: what the site is and where its Markdown lives, for agents. */
export default defineEventHandler(async (event) => {
  const site = siteOrigin(event)
  const config = useRuntimeConfig()
  let stories: StorySummary[] = []
  try {
    const page = await $fetch<{ items: StorySummary[] }>('/stories', {
      baseURL: config.apiInternalBase,
      query: { language: 'de', limit: 50 }
    })
    stories = page.items ?? []
  } catch {
    // The description alone is still a valid llms.txt.
  }
  setHeader(event, 'content-type', 'text/plain; charset=utf-8')
  setHeader(event, 'cache-control', 'public, max-age=900')
  return llmsTxt(stories, site)
})

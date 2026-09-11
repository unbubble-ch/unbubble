import { memberArticles } from '#shared/domain/story'
import type { StoryDetail } from '~/client'

/**
 * JSON-LD for a story page.
 *
 * The type matters more than the fields here. A story page is **not** a
 * `NewsArticle`: we did not report the news, and marking our synthesis up as an
 * article would claim authorship of reporting that belongs to eleven newsrooms.
 * It is a `CollectionPage` — a page *about* coverage — whose members are the
 * real articles, each under its own publisher. That is both the accurate
 * description and the one that lets a search engine understand the relationship
 * the whole product exists to show: one event, many newsrooms, three languages.
 *
 * `isBasedOn` on each member points back at the publisher's URL, and `publisher`
 * is the newsroom rather than the masthead, matching the count the page displays
 * (docs/sources.md 3.3). Nothing here asserts a rating, a lean or a quality score:
 * those are third-party research with citations attached, and repeating them as
 * bare structured data would strip exactly the provenance that makes them
 * defensible (docs/product.md 1.3).
 */
export function useStoryJsonLd(story: Ref<StoryDetail | null | undefined>, site: Ref<string>) {
  const { locale } = useI18n()

  const graph = computed(() => {
    const value = story.value
    if (!value) return null

    const url = `${site.value}/${locale.value}/story/${value.slug}`
    const members = (value.sources ?? []).flatMap(source =>
      memberArticles(source).map(article => ({
        '@type': 'NewsArticle',
        'headline': article.title,
        'url': article.url,
        'inLanguage': article.language,
        'datePublished': article.published_at ?? undefined,
        'isBasedOn': article.url,
        'publisher': {
          '@type': 'NewsMediaOrganization',
          // The newsroom, not the masthead: seven Tamedia titles carrying one
          // text are one publisher, and saying otherwise here would reproduce
          // the illusion of plural coverage the product exists to expose.
          'name': source.newsroom?.name ?? source.outlet?.name,
          'url': source.outlet?.url
        }
      })))

    return {
      '@context': 'https://schema.org',
      '@type': 'CollectionPage',
      '@id': url,
      'url': url,
      'name': value.title,
      'inLanguage': locale.value,
      'datePublished': value.first_published_at ?? undefined,
      'description': value.synthesis?.shared_facts ?? value.summary ?? undefined,
      'isPartOf': {
        '@type': 'WebSite',
        'name': 'unbubble.ch',
        'url': site.value
      },
      // `about` rather than `mainEntity`: the page is about the event, and the
      // event is not something we can name as an entity without inventing one.
      'hasPart': members,
      'mentions': members.length
    }
  })

  useHead(() => ({
    script: graph.value
      ? [{ type: 'application/ld+json', innerHTML: JSON.stringify(graph.value) }]
      : []
  }))
}

<script setup lang="ts">
import type { OutletRead } from '~/client'

/**
 * The lead text: what happened, then where the coverage divides.
 *
 * Newsroom names inside the text link to that newsroom's own article on this
 * story (owner, 2026-09-07; the profile page is one click further), so a
 * reader can check who is claimed to frame the story which way against the
 * piece itself. That is the whole point of the section: "the German-language
 * newsrooms emphasise the political angle" is unfalsifiable by a reader, and
 * the guardrails reject one, so every insight names newsrooms.
 *
 * Set as a labelled paragraph, not a tinted box: on a page with two voices,
 * the label «Was auffällt» in the measured grotesk over a paragraph in the
 * reading grotesk already says this is unbubble's reading and not a
 * newsroom's; a box on top of that was one emphasis too many.
 */
const props = defineProps<{
  insight: string
  outlets: OutletRead[]
  /** Outlet slug -> that newsroom's article on this story. A name links there, not to the profile. */
  articleUrls?: Record<string, string>
}>()

const localePath = useLocalePath()

type Segment = { kind: 'text' | 'outlet', value: string, outlet?: OutletRead }

/** Leading articles a newsroom's name may be written without. */
const ARTICLE = /^(die|der|das|le|la|il|lo|the)\s+/i

/**
 * Words that identify nobody on their own, so a bare match on one would put
 * SRF's link on any sentence containing "News".
 *
 * The same list, and the same alias rules, live in `_mentions_outlet` in
 * `unbubble_core.llm.validation`. Kept in step deliberately rather than
 * shared: the server decides whether an insight named enough newsrooms to be
 * publishable, this only decides what to decorate.
 */
const GENERIC = new Set([
  'news', 'info', 'zeitung', 'neue', 'der', 'die', 'das', 'le', 'la', 'il', 'lo', 'the', 'del',
  // A region, not a masthead: «die Romandie-Redaktionen» linked to Blick Romandie.
  'romandie'
])

/** Every spelling a model plausibly uses for one outlet, longest first. */
function aliasesFor(outlet: OutletRead): string[] {
  const forms = new Set<string>([outlet.name])
  const stripped = outlet.name.replace(ARTICLE, '')
  if (stripped) forms.add(stripped)
  for (const part of [outlet.slug, ...outlet.slug.split('-')]) {
    if (part.length >= 3 && !GENERIC.has(part.toLowerCase())) forms.add(part.toUpperCase())
  }
  for (const word of outlet.name.split(/\s+/)) {
    if (word.length >= 4 && !GENERIC.has(word.toLowerCase())) forms.add(word)
  }
  return [...forms].filter(Boolean)
}

function escapeRegExp(value: string) {
  return value.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
}

const segments = computed<Segment[]>(() => {
  const text = props.insight ?? ''
  const outlets = props.outlets ?? []
  if (!text || !outlets.length) return text ? [{ kind: 'text', value: text }] : []

  const aliases: { alias: string, outlet: OutletRead }[] = []
  for (const outlet of outlets) {
    for (const alias of aliasesFor(outlet)) aliases.push({ alias, outlet })
  }
  aliases.sort((a, b) => b.alias.length - a.alias.length)
  if (!aliases.length) return [{ kind: 'text', value: text }]

  const pattern = new RegExp(
    `(?<![\\p{L}\\d])(${aliases.map(a => escapeRegExp(a.alias)).join('|')})(?![\\p{L}\\d])`,
    'giu'
  )

  const out: Segment[] = []
  const decorated = new Set<string>()
  let cursor = 0
  for (const match of text.matchAll(pattern)) {
    const at = match.index ?? 0
    const hit = match[0]
    const found = aliases.find(a => a.alias.toLowerCase() === hit.toLowerCase())
    if (!found || decorated.has(found.outlet.slug)) continue
    decorated.add(found.outlet.slug)
    if (at > cursor) out.push({ kind: 'text', value: text.slice(cursor, at) })
    out.push({ kind: 'outlet', value: hit, outlet: found.outlet })
    cursor = at + hit.length
  }
  if (cursor < text.length) out.push({ kind: 'text', value: text.slice(cursor) })
  return out
})
</script>

<template>
  <section
    v-if="insight"
    class="section-bar pt-3"
  >
    <h2 class="section-tag mb-4">
      {{ $t('story.insight') }}
    </h2>
    <!-- Each segment carries its own surrounding spaces from the source text,
         so the newlines between these elements must not add any of their own. -->
    <p class="text-[16px] leading-relaxed text-default">
      <span
        v-for="(segment, index) in segments"
        :key="index"
      >
        <a
          v-if="segment.outlet && articleUrls?.[segment.outlet.slug]"
          :href="articleUrls[segment.outlet.slug]"
          target="_blank"
          rel="noopener"
          class="font-semibold underline decoration-[var(--color-hairline)] underline-offset-3 hover:decoration-current"
        >{{ segment.value }}</a>
        <ULink
          v-else-if="segment.outlet"
          :to="localePath(`/outlet/${segment.outlet.slug}`)"
          class="font-semibold underline decoration-[var(--color-hairline)] underline-offset-3 hover:decoration-current"
        >{{ segment.value }}</ULink>
        <span v-else>{{ segment.value }}</span>
      </span>
    </p>
  </section>
</template>

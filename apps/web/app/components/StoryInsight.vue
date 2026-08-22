<script setup lang="ts">
import type { OutletRead } from '~/client'

/**
 * The lead text: what happened, then where the coverage divides.
 *
 * Newsroom names inside the text are rendered with the publisher's own
 * favicon beside them, so a reader scanning the paragraph can see *who* is
 * claimed to frame the story which way without reading it word by word. That
 * is the whole point of the section -- a sentence like "the German-language
 * newsrooms emphasise the political angle" is unfalsifiable by a reader, and
 * the guardrails reject one, so every insight names at least two newsrooms.
 *
 * Only the first mention of each outlet is decorated. Chipping every
 * occurrence turned a five-sentence paragraph into a row of icons and made it
 * harder to read, not easier.
 */
const props = defineProps<{
  insight: string
  outlets: OutletRead[]
}>()

const localePath = useLocalePath()

type Segment = { kind: 'text' | 'outlet', value: string, outlet?: OutletRead }

/** Leading articles a newsroom's name may be written without. */
const ARTICLE = /^(die|der|das|le|la|il|lo|the)\s+/i

/**
 * Words that identify nobody on their own, so a bare match on one would put
 * SRF's icon on any sentence containing "News".
 *
 * The same list, and the same alias rules, live in `_mentions_outlet` in
 * `unbubble_core.llm.validation`. Kept in step deliberately rather than
 * shared: the server decides whether an insight named enough newsrooms to be
 * publishable, this only decides what to decorate, and a mismatch here shows
 * up as a missing icon rather than as wrong output.
 */
const GENERIC = new Set([
  'news', 'info', 'zeitung', 'neue', 'der', 'die', 'das', 'le', 'la', 'il', 'lo', 'the', 'del'
])

/** Every spelling a model plausibly uses for one outlet, longest first. */
function aliasesFor(outlet: OutletRead): string[] {
  const forms = new Set<string>([outlet.name])
  const stripped = outlet.name.replace(ARTICLE, '')
  if (stripped) forms.add(stripped)
  // "RSI News" is written "RSI", "Neue Zürcher Zeitung" is written "NZZ" --
  // the slug carries the short form readers actually use.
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

  // Longest alias first, so "Die Weltwoche" is matched as a whole rather than
  // leaving a stray "Die " behind from the shorter "Weltwoche".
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
  <!-- The highlighted box on the page, because this is the point of the site:
       what the coverage looks like, who framed it which way, and what none of
       them said. It previously sat as plain text while a one-line blind-spot
       note had the box, which put the emphasis exactly the wrong way round. -->
  <section
    v-if="insight"
    class="flex gap-3 rounded-xl border border-default bg-[var(--color-pine-50)] p-4 sm:p-5"
  >
    <UIcon
      name="i-lucide-scan-eye"
      class="mt-1 size-5 shrink-0 text-[var(--color-pine-600)]"
    />
    <div class="min-w-0 space-y-1.5">
      <p class="eyebrow">
        {{ $t('story.insight') }}
      </p>
      <!-- Each segment carries its own surrounding spaces from the source text,
         so the newlines between these elements must not add any of their own.
         Vue's default whitespace handling drops a whitespace-only text node
         that contains a newline, which is exactly what keeps this readable in
         the template and correct on the page. -->
      <p class="leading-relaxed text-default">
        <span
          v-for="(segment, index) in segments"
          :key="index"
        >
          <ULink
            v-if="segment.outlet"
            :to="localePath(`/outlet/${segment.outlet.slug}`)"
            class="inline-flex items-baseline gap-1 font-semibold hover:underline"
          >
            <OutletFavicon
              :src="segment.outlet.favicon_url"
              :name="segment.outlet.name"
              :size="17"
              class="translate-y-0.5"
            />{{ segment.value }}
          </ULink>
          <span v-else>{{ segment.value }}</span>
        </span>
      </p>
    </div>
  </section>
</template>

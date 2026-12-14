<script setup lang="ts">
import { qualityRating, scaleMax } from '#shared/domain/quality'
import { getPublisherQuery } from '~/client/@pinia/colada.gen'

/**
 * A publishing house: who controls it, in what form, and what it owns.
 *
 * The outlet profile answers "who are you to call NZZ right-leaning" — the
 * study did, and here is the citation. This page answers the other half of the
 * transparency claim: Swiss media is heavily concentrated, the same text is
 * syndicated across many mastheads, and making that visible is itself a
 * media-literacy feature (docs/product.md 1.2).
 *
 * Every ownership claim is rendered with its source link for the same reason
 * every rating carries a citation: unbubble does not assert who owns a
 * newspaper in its own voice, it reports what the register and the publisher's
 * own disclosures say (docs/product.md 1.3).
 */
const route = useRoute()
const { t } = useI18n()
const localePath = useLocalePath()

const { data: publisher, isPending, error, refresh } = useQuery(
  () => transportIndependentQuery(
    getPublisherQuery({ path: { slug: String(route.params.slug) } })
  )
)
useNotFound(error, refresh, 'Publisher not found')

usePageHead({ data: publisher, error, refresh }, (value) => {
  const description = clampDescription(markdownToPlain(value.notes_md)) ?? t('site.description')
  return { seo: { title: value.name, description, ogTitle: value.name, ogDescription: description } }
})

/** The facts a reader can also filter the feed by, in one row. */
const badges = computed(() => {
  const value = publisher.value
  if (!value) return []
  const out: { label: string, tone: 'neutral' | 'primary' }[] = []
  if (value.ownership_type) {
    out.push({ label: t(`ownership.${value.ownership_type}`), tone: 'primary' })
  }
  if (value.for_profit === false) out.push({ label: t('ownership.non_profit'), tone: 'neutral' })
  if (value.publicly_traded) out.push({ label: t('ownership.listed'), tone: 'neutral' })
  return out
})

/**
 * `notes_md` comes from a YAML block scalar, so it arrives with a newline every
 * eighty characters. Rendered as-is it wrapped at the seed file's line width
 * instead of the container's, which looked like a bug rather than prose.
 *
 * Single newlines collapse to spaces; blank lines still separate paragraphs.
 * That is how the source text is meant to read, and it works whether the seed
 * used a literal or a folded scalar.
 */
const paragraphs = computed(() =>
  (publisher.value?.notes_md ?? '')
    .split(/\n\s*\n/)
    // `\s+` rather than `\s*\n\s*`: a newline is itself whitespace, so the
    // second pattern lets the engine split the same run three ways and backtrack
    // through them. Blocks are already cut at blank lines, so collapsing every
    // whitespace run to one space is the same join. Checked against all ten
    // publisher notes: 25 paragraphs, identical output.
    .map(block => block.replace(/\s+/g, ' ').trim())
    .filter(Boolean)
)

/**
 * A person's Commons portrait, typed once here rather than cast in the
 * template. A union in a mustache or a binding is read by the Vue parser as a
 * filter, and inline `as` casts in markup are unreadable besides.
 */
type Portrait = { url?: string, author?: string, licence?: string, source?: string }

function portraitOf(person: Record<string, unknown>): Portrait | undefined {
  const image = person.image
  return image && typeof image === 'object' ? (image as Portrait) : undefined
}

const outletCount = computed(() =>
  (publisher.value?.newsrooms ?? []).reduce((n, room) => n + (room.outlets?.length ?? 0), 0)
)
</script>

<template>
  <div class="mx-auto max-w-3xl space-y-8 py-8">
    <USkeleton
      v-if="isPending"
      class="h-40 w-full"
    />
    <UAlert
      v-else-if="error"
      color="error"
      variant="subtle"
      :title="$t('common.error')"
    />

    <template v-else-if="publisher">
      <header class="space-y-3">
        <h1 class="headline text-3xl sm:text-4xl">
          {{ publisher.name }}
        </h1>
        <div class="flex flex-wrap items-center gap-1.5">
          <UBadge
            v-for="badge in badges"
            :key="badge.label"
            :color="badge.tone"
            variant="subtle"
            size="sm"
          >
            {{ badge.label }}
          </UBadge>
          <span
            v-if="publisher.legal_form"
            class="text-sm text-muted"
          >{{ publisher.legal_form }}</span>
        </div>
      </header>

      <!-- Who holds what, as a bar. The same fact as a sentence is accurate and
           unread; proportioned, it lands before the paragraph beneath it has
           been started. -->
      <section
        v-if="publisher.shareholders?.length"
        class="border-t border-default pt-4"
      >
        <p class="eyebrow mb-3">
          {{ $t('ownership.controlledBy') }}
        </p>
        <OwnershipBar :holders="publisher.shareholders" />
      </section>
      <!-- Fallback for a house whose split is not published at all: the
           sentence is still better than nothing. -->
      <section
        v-else-if="publisher.controlled_by"
        class="border-t border-default pt-4"
      >
        <p class="eyebrow">
          {{ $t('ownership.controlledBy') }}
        </p>
        <p class="mt-1 text-default">
          {{ publisher.controlled_by }}
        </p>
      </section>

      <!-- The people. A house is controlled by someone, and a name with a face
           beside it is remembered where the same name inside a paragraph is
           not. Public record only -- register entries and the company's own
           publications. -->
      <section
        v-if="publisher.key_people?.length"
        class="space-y-3"
      >
        <h2 class="headline text-xl">
          {{ $t('ownership.people') }}
        </h2>
        <div class="grid gap-2 sm:grid-cols-2">
          <div
            v-for="person in publisher.key_people"
            :key="person.name"
            class="flex items-center gap-3 border-t border-default py-3"
          >
            <PersonAvatar
              :name="String(person.name)"
              :image="portraitOf(person)"
            />
            <div class="min-w-0">
              <p class="truncate text-sm font-semibold">
                {{ person.name }}
              </p>
              <p
                class="line-clamp-2 text-xs text-muted"
                :title="String(person.role ?? '')"
              >
                {{ person.role }}
              </p>
              <!-- CC BY and CC BY-SA permit reuse only with credit, so the
                   credit renders wherever the picture does. Small, but not
                   optional. -->
              <p
                v-if="portraitOf(person)?.author"
                class="truncate text-micro text-muted/70"
              >
                {{ portraitOf(person)?.author }} ·
                <a
                  :href="portraitOf(person)?.source"
                  target="_blank"
                  rel="noopener"
                  class="underline"
                >{{ portraitOf(person)?.licence }}</a>
              </p>
            </div>
          </div>
        </div>
      </section>

      <!-- Shown outright, not behind a disclosure. It was collapsed on the
           reasoning that the bar and the faces had already made the point, but
           the paragraph carries what a chart cannot: how the pieces relate, and
           what the ownership means for the titles. Hiding the only part that
           explains is the wrong half to hide. -->
      <section
        v-if="paragraphs.length"
        class="prose-serif space-y-3 text-lede text-default"
      >
        <p
          v-for="(paragraph, index) in paragraphs"
          :key="index"
        >
          {{ paragraph }}
        </p>
      </section>

      <!-- What it owns, grouped by newsroom rather than flat: the distinction
           between a masthead and the desk behind it is the one the story gate
           counts on, and it is exactly what makes "7 Artikel, 3 Redaktionen"
           mean something. -->
      <section class="space-y-3">
        <h2 class="headline text-xl">
          {{ $t('ownership.titlesTracked', { count: outletCount }, outletCount) }}
        </h2>
        <div
          v-for="room in publisher.newsrooms"
          :key="room.id"
          class="border-t border-default pt-3"
        >
          <p class="text-sm font-semibold">
            {{ room.name }}
          </p>
          <ul class="mt-2 space-y-1.5">
            <li
              v-for="outlet in room.outlets"
              :key="outlet.id"
              class="flex items-center gap-2 text-sm"
            >
              <OutletFavicon
                :src="outlet.favicon_url"
                :name="outlet.name"
              />
              <ULink
                :to="localePath(`/outlet/${outlet.slug}`)"
                class="font-medium hover:underline"
              >
                {{ outlet.name }}
              </ULink>
              <span class="text-xs uppercase text-muted">{{ outlet.language }}</span>
              <span
                v-if="qualityRating(outlet.ratings)?.value != null"
                class="text-xs tabular-nums text-muted"
                :title="qualityRating(outlet.ratings)?.citation.study"
              >{{ Math.round(qualityRating(outlet.ratings)!.value!) }} / {{ scaleMax(qualityRating(outlet.ratings)) }}</span>
            </li>
          </ul>
        </div>
      </section>

      <!-- Who it owns things *with*. Concentration is not only what a house
           owns outright: co-holdings with the competition are the part a
           masthead never shows you (docs/product.md 1.2). -->
      <section
        v-if="publisher.ties?.length"
        class="space-y-3"
      >
        <h2 class="headline text-xl">
          {{ $t('ownership.entangledWith') }}
        </h2>
        <div class="space-y-2">
          <div
            v-for="tie in publisher.ties"
            :key="String(tie.publisher)"
            class="flex flex-wrap items-baseline gap-x-2 gap-y-1 border-t border-default py-2 text-sm"
          >
            <ULink
              :to="localePath(`/publisher/${tie.publisher}`)"
              class="font-semibold hover:underline"
            >{{ tie.name ?? tie.publisher }}</ULink>
            <span class="text-xs text-muted">{{ $t('ownership.via') }} {{ tie.via }}</span>
          </div>
        </div>
      </section>

      <!-- The source, always. An ownership claim is an assertion about real
           companies and real people; it travels with where it came from. -->
      <p
        v-if="publisher.source_url"
        class="border-t border-default pt-4 text-xs text-muted"
      >
        {{ $t('ownership.source') }}
        <a
          :href="publisher.source_url"
          target="_blank"
          rel="noopener"
          class="underline"
        >{{ publisher.source_url.replace(/^https?:\/\/(www\.)?/, '').split('/')[0] }}</a>
      </p>
      <p
        v-else
        class="border-t border-default pt-4 text-xs text-muted"
      >
        {{ $t('ownership.noSource') }}
      </p>
    </template>
  </div>
</template>

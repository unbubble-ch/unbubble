<script setup lang="ts">
import type { StorySource } from '~/client'

/**
 * One newsroom's row in the source list.
 *
 * The headline itself is the outbound link. Reading the original is the
 * conversion metric, not time on unbubble (CLAUDE.md 8.2), so the largest
 * clickable thing in the row leaves the site.
 */
const props = defineProps<{
  source: StorySource
  /** Published before every other member of this story. */
  first?: boolean
}>()

const { locale } = useI18n()
const localePath = useLocalePath()

const article = computed(() => props.source.article)
const age = computed(() => relativeAge(article.value.published_at, locale.value))
const more = computed(() => props.source.more_from_newsroom ?? [])
const copies = computed(() => props.source.syndicated_copies ?? [])
</script>

<template>
  <li class="tile space-y-2 p-4">
    <div class="flex flex-wrap items-center gap-x-2 gap-y-1 text-xs">
      <OutletFavicon
        :src="source.outlet.favicon_url"
        :name="source.outlet.name"
      />
      <LeanDot :lean="source.lean ?? null" />
      <ULink
        :to="localePath(`/outlet/${source.outlet.slug}`)"
        class="font-semibold"
      >
        {{ source.outlet.name }}
      </ULink>
      <span class="text-muted">{{ source.newsroom.owner.name }}</span>

      <span class="ms-auto flex items-center gap-2">
        <UBadge
          v-if="first"
          color="primary"
          variant="soft"
          size="sm"
          class="rounded-full"
        >
          {{ $t('story.firstToReport') }}
        </UBadge>
        <span
          v-if="age"
          class="whitespace-nowrap tabular-nums text-muted"
        >{{ age }}</span>
      </span>
    </div>

    <!-- The original headline, deliberately untranslated: seeing the actual
         French or Italian headline is part of the bubble-breaking experience
         (CLAUDE.md 8.2). -->
    <a
      :href="article.url"
      target="_blank"
      rel="noopener"
      class="group block"
    >
      <p
        class="font-medium leading-snug transition-colors group-hover:text-primary-700"
        :lang="article.language"
      >
        {{ article.title }}
        <UIcon
          name="i-lucide-external-link"
          class="ms-0.5 inline size-3.5 align-baseline text-muted"
        />
      </p>
    </a>

    <!-- ...with a one-line gist underneath in the reader's own language. -->
    <p
      v-if="article.gist"
      class="text-[13px] leading-snug text-muted"
    >
      {{ article.gist }}
    </p>

    <!-- Where the publisher's own headers allow it: read without leaving the
         page. Renders nothing at all for the five outlets that refuse framing,
         rather than an iframe that would come back blank. -->
    <ArticleEmbed
      :url="article.url"
      :embeddable="source.outlet.embeddable ?? false"
      :outlet-name="source.outlet.name"
    />

    <div class="flex flex-wrap items-center gap-1">
      <UBadge
        v-if="article.is_opinion"
        color="neutral"
        variant="outline"
        size="sm"
      >
        {{ $t('story.opinion') }}
      </UBadge>
      <UBadge
        v-if="article.paywalled"
        color="neutral"
        variant="soft"
        size="sm"
      >
        {{ $t('story.paywalled') }}
      </UBadge>
    </div>

    <!-- Further pieces from the same newsroom: more reporting, but not another
         voice, so they sit inside this row rather than counting again. -->
    <div
      v-if="more.length"
      class="space-y-1 border-t border-default pt-2"
    >
      <p class="eyebrow">
        {{ $t('story.moreFromNewsroom') }}
      </p>
      <a
        v-for="item in more"
        :key="item.id"
        :href="item.url"
        target="_blank"
        rel="noopener"
        class="block text-xs text-muted hover:text-default"
        :lang="item.language"
      >{{ item.title }}</a>
    </div>

    <!-- Syndication made visible: several mastheads carrying one newsroom's
         text is the illusion of plural coverage this product exists to expose
         (CLAUDE.md 1.2). Each copy still links out, because a reader may only
         have access to one of them. -->
    <p
      v-if="copies.length"
      class="border-t border-default pt-2 text-xs text-muted"
    >
      {{ $t('story.alsoAt') }}
      <span
        v-for="copy in copies"
        :key="copy.id"
        class="repost"
      >
        <a
          :href="copy.url"
          target="_blank"
          rel="noopener"
          class="underline"
        >{{ copy.outlet.name }}</a>
      </span>
    </p>
  </li>
</template>

<style scoped>
/* Separators in CSS rather than in the template: joining the names in markup
   means either a linter fight over line breaks or a space before every comma. */
.repost:not(:last-child)::after {
  content: ', ';
}
</style>

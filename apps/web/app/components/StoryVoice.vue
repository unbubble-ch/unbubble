<script setup lang="ts">
import type { StorySummary } from '~/client'

/**
 * A story only one newsroom carried. The newsroom is the point, so it leads:
 * its icon large, its name, then the headline. No position and no source line
 * here -- the single dot in the tally beneath already says which side, and the
 * profile is one click away.
 *
 * Colours are inherited: the block sits on the page's ink band, so text and
 * marks take the band's paper colour from the parent.
 */
const props = defineProps<{ story: StorySummary }>()
const localePath = useLocalePath()
const { locale } = useI18n()
const renderedAt = useState<number>('rendered-at', () => Date.now())
const age = computed(() => relativeAge(props.story.first_published_at, locale.value, renderedAt.value))
const outlet = computed(() => props.story.outlets?.[0])
const { isStorySeen } = useReadMarks()
const seen = computed(() => isStorySeen(props.story.slug))
</script>

<template>
  <article class="flex h-full flex-col gap-3">
    <div
      v-if="outlet"
      class="flex items-center gap-3"
    >
      <OutletFavicon
        :src="outlet.favicon_url"
        :name="outlet.name"
        :size="36"
      />
      <div class="min-w-0 text-[12.5px] leading-tight">
        <ULink
          :to="localePath(`/outlet/${outlet.slug}`)"
          class="block truncate font-semibold hover:underline"
        >{{ outlet.name }}</ULink>
        <span
          v-if="age"
          class="tabular-nums opacity-70"
        >{{ age }}</span>
      </div>
    </div>
    <NuxtLink
      :to="localePath(`/story/${story.slug}`)"
      class="group block"
    >
      <h3
        class="headline text-[18px] transition-opacity group-hover:opacity-80 line-clamp-3"
        :class="seen ? 'opacity-55' : ''"
      >
        {{ story.title }}
      </h3>
    </NuxtLink>
    <p
      v-if="story.summary"
      class="text-[13px] leading-snug opacity-70 line-clamp-4"
    >
      {{ story.summary }}
    </p>
    <div class="mt-auto flex items-center gap-3 pt-1">
      <LeanDots
        class="min-w-0 flex-1 !text-current"
        :outlets="story.outlets"
        size="sm"
      />
      <RegionMap
        :by-language="story.coverage?.by_language"
        :tracked="story.coverage?.newsrooms_tracked"
        :size="40"
        compact
        on-dark
      />
    </div>
  </article>
</template>

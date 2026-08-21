<script setup lang="ts">
import type { OutletRead, SynthesisClaim, SynthesisRead } from '~/client'

/**
 * One newsroom's framing paragraph, as a card inside a column.
 *
 * Kept as its own component because it renders inside two different layouts —
 * grouped by position and grouped by language region — and a card must look
 * identical in both, or switching views would look like different content
 * rather than a different lens on the same content.
 */
const props = defineProps<{
  perspective: NonNullable<SynthesisRead['perspectives']>[number]
  outlet?: OutletRead
  claims: SynthesisClaim[]
  outlets: OutletRead[]
}>()

const bySlug = computed(() =>
  Object.fromEntries((props.outlets ?? []).map(o => [o.slug, o]))
)
const nameOf = (slug: string) => bySlug.value[slug]?.name ?? slug
</script>

<template>
  <article class="space-y-2 rounded-lg border border-default bg-[var(--color-surface)] p-3">
    <div class="flex items-center gap-1.5">
      <OutletFavicon
        v-if="outlet"
        :src="outlet.favicon_url"
        :name="outlet.name"
      />
      <span class="text-sm font-semibold">{{ outlet?.name ?? perspective.outlet_slug }}</span>
      <LeanBadge
        v-if="outlet"
        :rating="outlet.ratings?.find(r => r.dimension === 'left_right') ?? null"
      />
    </div>

    <p class="text-[13px] leading-relaxed">
      {{ perspective.text }}
    </p>

    <!-- Quotes stay in their original language on purpose. -->
    <blockquote
      v-if="perspective.quote"
      class="border-l-2 border-primary pl-2.5 text-xs italic text-muted"
    >
      {{ perspective.quote }}
    </blockquote>

    <!-- Which other newsrooms made the same claim: the set is smaller than
         "everyone", which is what shows a reader where the coverage divides. -->
    <div
      v-if="claims.length"
      class="flex flex-wrap gap-1 pt-0.5"
    >
      <UTooltip
        v-for="(claim, index) in claims"
        :key="index"
        :text="$t('story.claimBackedBy', {
          outlets: (claim.outlet_slugs ?? []).map(nameOf).join(', ')
        })"
      >
        <UBadge
          variant="soft"
          size="sm"
          class="max-w-full truncate"
        >
          {{ claim.claim }}
        </UBadge>
      </UTooltip>
    </div>
  </article>
</template>

<script setup lang="ts">
import type { OutletRead, SynthesisRead } from '~/client'

const props = defineProps<{
  synthesis: SynthesisRead
  outlets: OutletRead[]
}>()

/**
 * Outlets keyed by slug, so a perspective can show which newsroom it describes
 * with its lean badge and citation rather than a bare slug.
 */
const bySlug = computed(() =>
  Object.fromEntries((props.outlets ?? []).map(o => [o.slug, o]))
)

/** Claims that back a given perspective, for the source chips. */
function claimsFor(slug: string) {
  return (props.synthesis.claims ?? []).filter(c => (c.outlet_slugs ?? []).includes(slug))
}
</script>

<template>
  <div class="space-y-10">
    <section class="space-y-3">
      <h2 class="text-xl font-semibold">
        {{ $t('story.sharedFacts') }}
      </h2>
      <p class="text-lg leading-relaxed text-default">
        {{ synthesis.shared_facts }}
      </p>
    </section>

    <section class="space-y-5">
      <h2 class="text-xl font-semibold">
        {{ $t('story.perspectives') }}
      </h2>

      <!-- One block per newsroom. The lean badge sits next to the name so a
           framing claim is never read without the outlet's measured position
           and its citation. -->
      <article
        v-for="perspective in synthesis.perspectives"
        :key="perspective.outlet_slug"
        class="border-l-2 border-default pl-4 space-y-2"
      >
        <OutletChip
          v-if="bySlug[perspective.outlet_slug]"
          :outlet="bySlug[perspective.outlet_slug]!"
        />
        <span
          v-else
          class="text-sm font-medium"
        >{{ perspective.outlet_slug }}</span>

        <p class="leading-relaxed">
          {{ perspective.text }}
        </p>

        <!-- Quotes stay in their original language on purpose. -->
        <blockquote
          v-if="perspective.quote"
          class="border-l-2 border-primary pl-3 text-sm italic text-muted"
        >
          {{ perspective.quote }}
        </blockquote>

        <div
          v-if="claimsFor(perspective.outlet_slug).length"
          class="flex flex-wrap gap-1 pt-1"
        >
          <UBadge
            v-for="(claim, index) in claimsFor(perspective.outlet_slug)"
            :key="index"
            variant="soft"
            size="sm"
            class="max-w-full truncate"
          >
            {{ claim.claim }}
          </UBadge>
        </div>
      </article>
    </section>

    <!-- The section that makes this unbubble rather than an aggregator. -->
    <section class="space-y-3">
      <h2 class="text-xl font-semibold">
        {{ $t('story.blindSpots') }}
      </h2>
      <p class="leading-relaxed text-default">
        {{ synthesis.blind_spots }}
      </p>
    </section>

    <p class="text-xs text-muted border-l-2 border-default pl-3">
      {{ $t('story.noVerdict') }}
    </p>
  </div>
</template>

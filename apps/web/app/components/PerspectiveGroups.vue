<script setup lang="ts">
import type { OutletRead, SynthesisRead } from '~/client'

/**
 * How each newsroom framed the story, grouped by measured position.
 *
 * Seven paragraphs in a row is a wall of text that reads like an article about
 * the news, which is the one thing this page must not be. Grouped by side, the
 * same words answer the question a reader actually arrives with — does the
 * framing split along political lines, or not? — and a group can be folded away.
 *
 * The groups are a filter, never a verdict: the label is the fög bucket with
 * its citation, and "no fög rating" is a group of its own rather than a
 * remainder quietly folded into the middle.
 */
const props = defineProps<{
  synthesis: SynthesisRead
  outlets: OutletRead[]
}>()

const bySlug = computed(() =>
  Object.fromEntries((props.outlets ?? []).map(outlet => [outlet.slug, outlet]))
)

const nameOf = (slug: string) => bySlug.value[slug]?.name ?? slug

/**
 * Claims worth showing under a perspective: the ones that distinguish this
 * newsroom from the others. A claim every covering newsroom made is a shared
 * fact, and the overview already says it — rendering it again under all seven
 * perspectives repeated one sentence seven times while saying nothing about
 * framing, which is the only thing this section is for.
 */
const distinctive = computed(() => {
  const covering = props.synthesis.perspectives?.length ?? 0
  if (covering < 2) return []
  return (props.synthesis.claims ?? []).filter((claim) => {
    const backing = (claim.outlet_slugs ?? []).length
    return backing > 0 && backing < covering
  })
})

function claimsFor(slug: string) {
  return distinctive.value.filter(c => (c.outlet_slugs ?? []).includes(slug))
}

const ORDER = ['left', 'centre', 'right', 'unrated'] as const

const groups = computed(() =>
  ORDER.map(key => ({
    key,
    perspectives: (props.synthesis.perspectives ?? []).filter((perspective) => {
      const lean = bySlug.value[perspective.outlet_slug]?.lean ?? null
      return key === 'unrated' ? !lean : lean === key
    })
  })).filter(group => group.perspectives.length > 0)
)

const DOT: Record<string, string> = {
  left: 'var(--color-lean-left)',
  centre: 'var(--color-lean-centre)',
  right: 'var(--color-lean-right)',
  unrated: 'var(--color-hairline)'
}
</script>

<template>
  <div class="space-y-3">
    <!-- <details> rather than an accordion component: these are open by
         default, and folding one away is the only interaction they need. -->
    <details
      v-for="group in groups"
      :key="group.key"
      open
      class="group rounded-xl border border-default"
    >
      <summary
        class="flex cursor-pointer items-center gap-2 p-3 text-sm font-semibold marker:content-none"
      >
        <span
          class="size-2 shrink-0 rounded-full ring-1 ring-inset ring-black/10"
          :style="{ backgroundColor: DOT[group.key] }"
          aria-hidden="true"
        />
        {{ $t(`coverage.${group.key}`) }}
        <span class="tabular-nums font-normal text-muted">{{ group.perspectives.length }}</span>
        <UIcon
          name="i-lucide-chevron-down"
          class="ms-auto size-4 text-muted transition-transform group-open:rotate-180"
        />
      </summary>

      <div class="space-y-5 border-t border-default p-4">
        <article
          v-for="perspective in group.perspectives"
          :key="perspective.outlet_slug"
          class="space-y-2"
        >
          <!-- The lean badge sits next to the name so a framing claim is never
               read without the outlet's measured position and its citation. -->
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
            <UTooltip
              v-for="(claim, index) in claimsFor(perspective.outlet_slug)"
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
      </div>
    </details>

    <p class="border-l-2 border-default pl-3 text-xs text-muted">
      {{ $t('story.noVerdict') }}
    </p>
  </div>
</template>

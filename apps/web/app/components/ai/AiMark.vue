<script setup lang="ts">
/**
 * A small muted glyph at the end of a passage a language model wrote.
 *
 * It sits *inside* the text, after the last word, and never beside a section
 * label. Hung off the «Was auffällt» tag it read as a footnote marker bolted
 * onto the rubric, competed with the one element on the page that is
 * paper-on-ink, and made a disclosure look like a defect (owner, 2026-09-16).
 * At the end of the paragraph it belongs to the sentence it describes.
 *
 * Muted and small on purpose. The mark has to be findable, not loud: a reader
 * who wants to know who wrote this will look, and a reader who does not should
 * be able to read the paragraph without a badge in the way. It is absent from
 * the front page entirely, where nearly every headline and abstract would
 * carry one and the mark would therefore distinguish nothing.
 *
 * A focusable link, not a hover effect, so the page behind it is reachable by
 * keyboard and on a touch screen.
 *
 * Fixed sizes, not `em`. Scaling with the surrounding type made the same mark
 * 17px after «Worum es geht» (20px serif) and 13px after «Was auffällt»
 * (15.5px), which read as two different marks rather than one repeated signal.
 * Two steps instead: 14px in the running text of the main column, 11px in the
 * side column and the assessment cards, whose type is 12.5-13.5px and beside
 * which 14px was larger than the words it followed.
 *
 * Not on the story headline at all. A display line carries the same sentence
 * as the text below it, and a mark there was either too big to ignore or too
 * small to mean anything (owner, 2026-09-17).
 */
withDefaults(defineProps<{
  /** What the mark sits on, so the tooltip can name it. */
  kind?: 'text' | 'assessment'
  /** `sm` for the side column and the assessment cards, whose type is 12-13px. */
  size?: 'sm' | 'md'
}>(), { kind: 'text', size: 'md' })

const localePath = useLocalePath()

/**
 * One constant so the glyph can be swapped in a single place. Lucide, which is
 * the only icon set this project bundles.
 */
const ICON = 'i-lucide-sparkles'
</script>

<template>
  <UTooltip :text="$t(`ai.markHint.${kind}`)">
    <NuxtLink
      :to="localePath('/ai')"
      class="ml-1 inline-flex align-baseline text-dimmed transition-colors hover:text-default focus-visible:text-default"
      :class="size === 'sm' ? 'translate-y-[1px]' : 'translate-y-[2px]'"
      :aria-label="$t(`ai.markHint.${kind}`)"
    >
      <UIcon
        :name="ICON"
        :class="size === 'sm' ? 'size-[11px]' : 'size-3.5'"
      />
    </NuxtLink>
  </UTooltip>
</template>

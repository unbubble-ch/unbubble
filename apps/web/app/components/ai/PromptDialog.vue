<script setup lang="ts">
import type { PromptFile } from '~/client'

/**
 * One instruction, in full, in a dialog.
 *
 * Shared by the two places that offer a prompt: the inventory table, where a
 * reader has just read what a step does and wants to see what we actually
 * asked, and the complete list further down. One component so the two can
 * never show the same prompt differently.
 *
 * The reader-facing name and description come from the locale files, keyed by
 * the prompt's file name. `PromptList` guarantees they exist -- a prompt with
 * no entry fails `test/i18n/prompts.spec.ts` -- so the fallback here is for a
 * prompt added and not yet described, never for what ships.
 *
 * The file name and the content digest are deliberately absent. They mean
 * nothing to a reader who came here to see what we ask a model, and they were
 * the first line of the dialog. Both still travel in the API response and are
 * printed in the page's Markdown twin, where the audience can use them.
 */
const open = defineModel<boolean>('open', { required: true })
defineProps<{ prompt: PromptFile | null }>()

const { t, te } = useI18n()

function label(prompt: PromptFile): string {
  const key = `ai.prompts.item.${prompt.name}.title`
  return te(key) ? t(key) : prompt.name
}

function description(prompt: PromptFile): string {
  const key = `ai.prompts.item.${prompt.name}.desc`
  return te(key) ? t(key) : ''
}
</script>

<template>
  <UModal
    v-model:open="open"
    :title="prompt ? label(prompt) : ''"
    :description="prompt ? description(prompt) : ''"
    :ui="{ content: 'max-w-3xl' }"
  >
    <template #body>
      <div
        v-if="prompt"
        class="space-y-3"
      >
        <!-- Verbatim, whitespace and all. A reflowed prompt is a different
             prompt, and the digest stored with every generated text would no
             longer describe the wording shown here. -->
        <pre class="max-h-[60vh] overflow-auto whitespace-pre-wrap break-words border-l border-default pl-4 font-mono text-note leading-relaxed text-default">{{ prompt.text }}</pre>
      </div>
    </template>
  </UModal>
</template>

<script setup lang="ts">
import type { ResolvedSubject } from '#shared/domain/story'

/**
 * Subjects that keep producing stories, as one band directly after the lead
 * (docs/decisions/0032).
 *
 * One band under one heading, a row per subject: the name on the left and
 * its stories on a hairline beside it (`SubjectTimeline`), newest first. The
 * first version gave every subject a full-width block with an abstract; two
 * of them pushed the page's first real section a screen and a half down, and
 * the chronology they existed for did not read.
 */
const props = defineProps<{ subjects: ResolvedSubject[] }>()

const { t } = useI18n()

const rows = computed(() =>
  props.subjects.map(subject => ({
    ...subject,
    more: Math.max(0, (subject.total ?? 0) - subject.entries.length)
  }))
)
</script>

<template>
  <section
    v-if="rows.length"
    class="section-bar pt-3"
    data-section="subjects"
  >
    <header class="flex flex-wrap items-center gap-x-4 gap-y-2 pb-2">
      <h2 class="section-tag">
        {{ t('home.subjects') }}
      </h2>
      <p class="text-note text-muted">
        {{ t('home.subjectsHint') }}
      </p>
    </header>

    <div class="divide-y divide-default">
      <article
        v-for="subject in rows"
        :key="subject.id"
        class="grid gap-x-10 gap-y-4 py-6 lg:grid-cols-[13rem_minmax(0,1fr)]"
      >
        <div class="flex flex-col gap-1">
          <h3 class="headline text-xl">
            {{ subject.label }}
          </h3>
          <!-- Only when the row shows fewer than there are: a count that
               repeats the marks beside it says nothing. -->
          <p
            v-if="subject.more"
            class="text-note tabular-nums"
          >
            {{ t('home.andMore', { count: subject.more }, subject.more) }}
          </p>
        </div>
        <SubjectTimeline :entries="subject.entries" />
      </article>
    </div>
  </section>
</template>

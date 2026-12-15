<script setup lang="ts">
import { REPO_URL } from '#shared/site'
import { getMethodologyReportQuery } from '~/client/@pinia/colada.gen'

/**
 * Impressum, privacy statement (Swiss DSG) and the UnbubbleBot transparency
 * page, in one place: the three things a publisher, a reader or a lawyer
 * would look for under this link (docs/product.md 8.3, Phase 6).
 *
 * The operator's legal name, address and register numbers are runtime
 * configuration rather than copy (`NUXT_PUBLIC_OPERATOR_*`, address lines
 * separated by `|`), so a preview deployment or a change of entity never
 * means editing three locale files. An unset line is left out, not shown as
 * a placeholder.
 *
 * The retention window is read from the running configuration through the
 * methodology endpoint, so this page can never promise a number the pipeline
 * stopped honouring.
 */
const { t, tm, rt } = useI18n()
const config = useRuntimeConfig()

useSeoMeta({
  title: () => t('imprint.title'),
  description: () => t('imprint.intro')
})

const { data: methodology } = useQuery(() => transportIndependentQuery(getMethodologyReportQuery()))

const operator = computed(() => ({
  name: config.public.operatorName,
  address: String(config.public.operatorAddress ?? '').split('|').map(s => s.trim()).filter(Boolean),
  person: config.public.operatorPerson,
  uid: config.public.operatorUid,
  register: config.public.operatorRegister,
  email: config.public.operatorEmail
}))

/** The crawler's exact user agent, read from the running pipeline configuration. */
const userAgent = computed(() =>
  methodology.value?.parameters.ingestion.user_agent ?? 'UnbubbleBot (+https://unbubble.ch/bot)'
)

const params = computed(() => ({
  email: operator.value.email,
  cookie: 'unbubble_lang',
  userAgent: userAgent.value,
  retentionDays: methodology.value?.parameters.ingestion.article_retention_days ?? 30
}))

/** Stable anchors, in the order of `imprint.sections`; `/bot` redirects to the last. */
const SECTION_IDS = ['kontakt', 'inhalte', 'datenschutz', 'unbubblebot'] as const

interface Section { h: string, p: string[] }
const sections = computed<Section[]>(() =>
  (tm('imprint.sections') as unknown[]).map((raw) => {
    const section = raw as { h: unknown, p: unknown[] }
    return {
      h: rt(section.h as string),
      p: (section.p ?? []).map(paragraph => rt(paragraph as string, params.value))
    }
  })
)

/** Split a paragraph around the contact address so it renders as a mailto link. */
function pieces(paragraph: string): { text: string, link: boolean }[] {
  const email = operator.value.email
  if (!email || !paragraph.includes(email)) return [{ text: paragraph, link: false }]
  const out: { text: string, link: boolean }[] = []
  paragraph.split(email).forEach((part, index, all) => {
    if (part) out.push({ text: part, link: false })
    if (index < all.length - 1) out.push({ text: email, link: true })
  })
  return out
}
</script>

<template>
  <UContainer class="max-w-3xl space-y-10 py-10">
    <header class="space-y-3">
      <h1 class="headline text-3xl sm:text-4xl">
        {{ $t('imprint.title') }}
      </h1>
      <p class="text-lg text-muted">
        {{ $t('imprint.intro') }}
      </p>
    </header>

    <!-- Who: the operator block, as a definition list. The same rubric
         grammar as everywhere else -- thick bar, inverted tag. -->
    <section class="section-bar space-y-4 pt-3">
      <h2 class="section-tag">
        {{ $t('imprint.operator.h') }}
      </h2>
      <dl class="grid gap-x-8 gap-y-3 text-read sm:grid-cols-[minmax(0,14rem)_1fr]">
        <template v-if="operator.name || operator.address.length">
          <dt class="text-muted">
            {{ $t('imprint.operator.responsible') }}
          </dt>
          <dd class="text-default">
            <span
              v-if="operator.name"
              class="block font-medium"
            >{{ operator.name }}</span>
            <span
              v-for="line in operator.address"
              :key="line"
              class="block"
            >{{ line }}</span>
          </dd>
        </template>
        <template v-if="operator.person">
          <dt class="text-muted">
            {{ $t('imprint.operator.person') }}
          </dt>
          <dd class="text-default">
            {{ operator.person }}
          </dd>
        </template>
        <template v-if="operator.uid || operator.register">
          <dt class="text-muted">
            {{ $t('imprint.operator.register') }}
          </dt>
          <dd class="text-default">
            <span
              v-if="operator.uid"
              class="block"
            >{{ $t('imprint.operator.uid') }} {{ operator.uid }}</span>
            <span
              v-if="operator.register"
              class="block"
            >{{ $t('imprint.operator.registerNo') }} {{ operator.register }}</span>
          </dd>
        </template>
        <dt class="text-muted">
          {{ $t('imprint.operator.contact') }}
        </dt>
        <dd>
          <a
            :href="`mailto:${operator.email}`"
            class="underline decoration-hairline underline-offset-2 hover:decoration-current"
          >{{ operator.email }}</a>
        </dd>
        <dt class="text-muted">
          {{ $t('imprint.operator.hosting') }}
        </dt>
        <dd class="text-default">
          {{ $t('imprint.operator.hostingValue') }}
        </dd>
        <dt class="text-muted">
          {{ $t('imprint.operator.source') }}
        </dt>
        <dd>
          <a
            :href="REPO_URL"
            target="_blank"
            rel="noopener noreferrer"
            class="underline decoration-hairline underline-offset-2 hover:decoration-current"
          >github.com/unbubble-ch/unbubble</a>
          <span class="text-muted"> (FSL-1.1-ALv2)</span>
        </dd>
      </dl>
    </section>

    <section
      v-for="(section, index) in sections"
      :id="SECTION_IDS[index]"
      :key="section.h"
      class="section-bar scroll-mt-24 space-y-4 pt-3"
    >
      <h2 class="section-tag">
        {{ section.h }}
      </h2>
      <p
        v-for="(paragraph, n) in section.p"
        :key="n"
        class="leading-relaxed text-default"
      >
        <template
          v-for="(piece, i) in pieces(paragraph)"
          :key="i"
        >
          <a
            v-if="piece.link"
            :href="`mailto:${piece.text}`"
            class="underline decoration-hairline underline-offset-2 hover:decoration-current"
          >{{ piece.text }}</a>
          <template v-else>
            {{ piece.text }}
          </template>
        </template>
      </p>
    </section>
  </UContainer>
</template>

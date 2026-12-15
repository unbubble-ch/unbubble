<script setup lang="ts">
import { swissDateFormat, swissLocale } from '#shared/domain/locales'
import { ROW_PROMPTS } from '#shared/domain/aiPrompts'
import { REPO_URL } from '#shared/site'
import { getAiReportQuery } from '~/client/@pinia/colada.gen'
import type { AiReport, PromptFile } from '~/client'

/**
 * What a machine writes here, what we weighed before letting it, and what it
 * cost.
 *
 * Deliberately not a second methodology page. `/methodik` answers "how does
 * this work" and already carries the pipeline, the thresholds and the
 * guardrail statistics; repeating them here would give a reader two documents
 * that drift apart. This page answers a different question -- should a machine
 * be doing this at all, and what do we give up by letting it -- and the
 * argument comes first, before any model name or token count. A reader who
 * arrives by clicking a «KI» mark wants the reasoning, not a specification.
 *
 * Every figure is read from the running system: the models from `Settings`,
 * the tokens and cost from the `llm_call` ledger, the prompts from the same
 * directory the pipeline loads them from. The one exception is the footprint
 * section, which is an estimate and says so in the shape of its own numbers --
 * every one of them a range.
 */
const { t, tm, rt, locale } = useI18n()
const localePath = useLocalePath()

const { data: report, error, refresh } = useQuery(() => transportIndependentQuery(getAiReportQuery()))

const dateFormatter = computed(() =>
  swissDateFormat(locale.value, { dateStyle: 'medium', timeStyle: 'short' })
)
const generatedAt = computed(() =>
  report.value ? dateFormatter.value.format(new Date(report.value.generated_at)) : null
)

const number = computed(() => new Intl.NumberFormat(swissLocale(locale.value)))

/** Millions, to one decimal: raw token counts run to ten digits and read as noise. */
function millions(value: number | undefined): string {
  if (value === undefined) return '…'
  return new Intl.NumberFormat(swissLocale(locale.value), { maximumFractionDigits: 1 }).format(value / 1_000_000)
}

/** A figure with a fixed number of decimals, in Swiss grouping. */
function num(value: number | undefined, digits = 0): string {
  if (value === undefined) return '…'
  return new Intl.NumberFormat(swissLocale(locale.value), {
    maximumFractionDigits: digits,
    minimumFractionDigits: digits
  }).format(value)
}

/** Never divide by zero on a fresh database. */
function stories(r: AiReport): number {
  return Math.max(1, r.corpus?.stories_in_window ?? 1)
}

/** One story's share of a window total. */
function perStory(total: number | undefined, digits: number): string {
  const r = report.value
  if (total === undefined || !r) return '…'
  return (total / stories(r)).toFixed(digits)
}

const cacheShare = computed(() => {
  const usage = report.value?.usage
  if (!usage?.prompt_tokens) return null
  return Math.round((usage.cached_prompt_tokens / usage.prompt_tokens) * 100)
})

/**
 * Every value any paragraph might interpolate, in one bundle -- the same
 * arrangement `MethodikPaper` uses, and for the same reason: `rt()` ignores
 * what a string does not reference, so the template never has to know which
 * paragraph wants which number.
 */
const params = computed<Record<string, string | number>>(() => {
  const r = report.value
  const f = r?.footprint
  const dash = '…'
  /** One story's share of a footprint total, in the unit `factor` scales to. */
  const per = (value: number | undefined, factor: number) =>
    value === undefined || !r ? undefined : (value * factor) / stories(r)
  return {
    windowDays: r?.usage.window_days ?? dash,
    calls: r ? number.value.format(r.usage.calls) : dash,
    promptTokens: millions(r?.usage.prompt_tokens),
    cachedTokens: millions(r?.usage.cached_prompt_tokens),
    completionTokens: millions(r?.usage.completion_tokens),
    cacheShare: cacheShare.value ?? dash,
    paidUsd: r ? r.cost.paid_usd.toFixed(2) : dash,
    alternativeModel: r?.cost.alternative_model ?? dash,
    alternativeChf: r ? r.cost.alternative_chf.toFixed(2) : dash,
    inRate: r ? r.cost.alternative_input_rate_chf.toFixed(2) : dash,
    outRate: r ? r.cost.alternative_output_rate_chf.toFixed(2) : dash,
    retentionDays: r?.fulltext_retention_days ?? dash,
    quoteMaxWords: r?.quote_max_words ?? dash,
    perspectiveMaxPieces: r?.perspective_max_pieces ?? dash,
    billedTokens: millions(f?.billed_prompt_tokens),
    kwh: num(f?.kwh, 1),
    litres: num(f?.litres),
    co2: num(f?.grams_co2 === undefined ? undefined : f.grams_co2 / 1000, 1),
    streamingHours: num(f?.streaming_hours),
    beefGrams: num(f?.beef_grams, 1),
    outlets: r?.corpus?.outlets ?? dash,
    newsrooms: r?.corpus?.newsrooms ?? dash,
    articles7d: r ? number.value.format(r.corpus?.articles_last_7d ?? 0) : dash,
    // The name of the model that answers, which is not always the identifier
    // we send: `deepseek-v4-flash` is an alias DeepSeek serves with V4.1 Flash.
    storiesInWindow: r ? number.value.format(r.corpus?.stories_in_window ?? 0) : dash,
    costPerStory: perStory(r?.cost.paid_usd, 2),
    costPerDay: r && r.usage.window_days ? (r.cost.paid_usd / r.usage.window_days).toFixed(2) : dash,
    // Watt-hours and millilitres rather than kWh and litres: one story's share
    // is a thousandth of the window's, and "0.0-0.1 kWh" reads as zero.
    whPerStory: num(per(f?.kwh, 1000)),
    mlPerStory: num(per(f?.litres, 1000)),
    streamingMinutesPerStory: num(per(f?.streaming_hours, 60)),
    synthesisModel: (() => {
      const use = r?.models?.find(m => m.job === 'synthesis')
      return use?.served_as ?? use?.model ?? dash
    })(),
    promptCount: r?.prompts?.length ?? dash
  }
})

/** Sections, in reading order. The table of contents is derived from this. */
const SECTIONS = [
  'abwaegung',
  'wo',
  'nicht',
  'modelle',
  'kosten',
  'verbrauch',
  'fehler',
  'widerspruch'
] as const

const tocItems = computed(() =>
  SECTIONS.map(id => ({ id, label: t(`ai.${id}.title`) }))
)

/** Paragraphs of one section, with the numbers filled in. */
function paragraphs(section: string): string[] {
  return (tm(`ai.${section}.p`) as string[]).map(p => rt(p, params.value))
}

interface Row { what: string, who: string, group: string }
type InventoryRow = Row & { prompts: PromptFile[] }

/**
 * The inventory, grouped by pipeline stage.
 *
 * One table instead of the two lists this page used to carry: the steps and
 * the instructions behind them described the same pipeline twice. Grouping
 * gives the long list the structure the prompt list had, and every prompt now
 * hangs off the step it belongs to.
 */
const inventory = computed<{ key: string, title: string, note: string, rows: InventoryRow[] }[]>(() => {
  const rows = tm('ai.wo.rows') as unknown[]
  if (rows.length !== ROW_PROMPTS.length) {
    throw new Error(`ai.wo.rows has ${rows.length} entries, ROW_PROMPTS has ${ROW_PROMPTS.length}`)
  }
  const byName = new Map((report.value?.prompts ?? []).map(p => [p.name, p]))
  const groups: { key: string, title: string, note: string, rows: InventoryRow[] }[] = []
  rows.forEach((raw, index) => {
    const row = raw as { what: unknown, who: unknown, group: unknown }
    // `rt()`, not `String()`. On the client `tm()` hands back compiled
    // vue-i18n AST nodes rather than strings, and coercing one yields
    // "[object Object]" at best and throws "Cannot convert object to
    // primitive value" at worst -- which is exactly what it did.
    const key = rt(row.group as string)
    // Rows of one stage are contiguous in the locale files, so a new key
    // opens a new group and the page never reorders what a translator sees.
    if (groups.at(-1)?.key !== key) {
      groups.push({
        key,
        title: t(`ai.wo.group.${key}.title`),
        note: t(`ai.wo.group.${key}.note`),
        rows: []
      })
    }
    groups.at(-1)!.rows.push({
      what: rt(row.what as string, params.value),
      who: rt(row.who as string, params.value),
      group: key,
      prompts: (ROW_PROMPTS[index] ?? []).flatMap(name => byName.get(name) ?? [])
    })
  })
  return groups
})

/** The prompt a row's button opened, shared with the list further down. */
const shownPrompt = ref<PromptFile | null>(null)
const promptOpen = ref(false)

function showPrompt(prompt: PromptFile) {
  shownPrompt.value = prompt
  promptOpen.value = true
}

/**
 * The publication policy actually in force. The page must not describe the
 * arrangement it would prefer: with the triage publishing what it does not
 * object to, no person reads every text, and that is the sentence a reader
 * deserves.
 */
const reviewSentence = computed(() =>
  t(report.value?.human_approves_every_text ? 'ai.fehler.reviewHuman' : 'ai.fehler.reviewTriage')
)

/**
 * With a decision model answering the closed checks (docs/decisions/0035) the
 * language model no longer decides which articles belong together, and the
 * opening sentence says so. Read off the model list, which comes from Settings.
 */
function subtitleFor(value: AiReport | null | undefined): string {
  return t(value?.models?.some(m => m.job === 'decisions') ? 'ai.subtitleDecisions' : 'ai.subtitle')
}
const subtitle = computed(() => subtitleFor(report.value))

// The description depends on the report, so it is written once the report
// has settled, never read from it in a getter (`usePageHead` says why).
usePageHead({ data: report, error, refresh }, (value) => {
  const description = subtitleFor(value)
  return { seo: { title: t('ai.title'), description, ogTitle: t('ai.title'), ogDescription: description } }
})
</script>

<template>
  <UContainer class="py-10">
    <div class="grid gap-10 lg:grid-cols-[14rem_1fr]">
      <PaperTOC
        class="hidden lg:block"
        :heading="$t('ai.toc')"
        :items="tocItems"
      />

      <div class="min-w-0 space-y-14">
        <header class="space-y-3">
          <p class="eyebrow">
            {{ $t('ai.eyebrow') }}
          </p>
          <h1 class="headline text-3xl sm:text-4xl">
            {{ $t('ai.title') }}
          </h1>
          <p class="prose-serif max-w-2xl text-lg text-muted">
            {{ subtitle }}
          </p>
          <p
            v-if="generatedAt"
            class="eyebrow"
          >
            {{ $t('ai.generatedAt', { date: generatedAt }) }}
          </p>
        </header>

        <!-- The argument, first. -->
        <section
          id="abwaegung"
          class="section-bar space-y-4 pt-3 scroll-mt-24"
        >
          <h2 class="section-tag">
            {{ $t('ai.abwaegung.title') }}
          </h2>
          <p
            v-for="(paragraph, i) in paragraphs('abwaegung')"
            :key="i"
            class="leading-relaxed text-default"
          >
            {{ paragraph }}
          </p>
        </section>

        <!-- The inventory the «KI» marks refer to. -->
        <section
          id="wo"
          class="section-bar space-y-4 pt-3 scroll-mt-24"
        >
          <h2 class="section-tag">
            {{ $t('ai.wo.title') }}
          </h2>
          <p
            v-for="(paragraph, i) in paragraphs('wo')"
            :key="i"
            class="leading-relaxed text-default"
          >
            {{ paragraph }}
          </p>
          <section
            v-for="group in inventory"
            :key="group.key"
            class="space-y-2"
          >
            <div>
              <p class="eyebrow">
                {{ group.title }}
              </p>
              <p class="mt-1 text-note text-muted">
                {{ group.note }}
              </p>
            </div>
            <dl class="section-rule divide-y divide-default text-note">
              <div
                v-for="row in group.rows"
                :key="row.what"
                class="grid gap-x-8 gap-y-2 py-3 sm:grid-cols-[minmax(0,17rem)_minmax(0,1fr)]"
              >
                <dt class="font-semibold text-default">
                  {{ row.what }}
                </dt>
                <dd class="text-muted">
                  {{ row.who }}
                  <!-- The instruction behind this step, where the reader has
                       just read what the step does. -->
                  <span
                    v-if="row.prompts.length"
                    class="mt-1.5 flex flex-wrap gap-2"
                  >
                    <button
                      v-for="prompt in row.prompts"
                      :key="prompt.name"
                      type="button"
                      class="whitespace-nowrap border border-default px-2 py-1 text-micro uppercase tracking-[0.08em] text-muted transition-colors hover:border-current hover:text-default"
                      @click="showPrompt(prompt)"
                    >
                      {{ $t('ai.wo.showPrompt', { name: $t(`ai.prompts.item.${prompt.name}.title`) }) }}
                    </button>
                  </span>
                </dd>
              </div>
            </dl>
          </section>
          <PromptDialog
            v-model:open="promptOpen"
            :prompt="shownPrompt"
          />
          <p
            v-for="(paragraph, i) in (tm('ai.wo.instructions') as string[])"
            :key="i"
            class="leading-relaxed text-default"
          >
            {{ rt(paragraph) }}
          </p>
          <p class="leading-relaxed text-default">
            {{ $t('ai.wo.marks') }}
          </p>
          <p class="leading-relaxed text-default">
            {{ $t('ai.wo.bounds') }}
          </p>
        </section>

        <!-- Where we deliberately do not use it. -->
        <section
          id="nicht"
          class="section-bar space-y-4 pt-3 scroll-mt-24"
        >
          <h2 class="section-tag">
            {{ $t('ai.nicht.title') }}
          </h2>
          <p
            v-for="(paragraph, i) in paragraphs('nicht')"
            :key="i"
            class="leading-relaxed text-default"
          >
            {{ paragraph }}
          </p>
        </section>

        <!-- Which models, and the trade we made choosing them. -->
        <section
          id="modelle"
          class="section-bar space-y-4 pt-3 scroll-mt-24"
        >
          <h2 class="section-tag">
            {{ $t('ai.modelle.title') }}
          </h2>
          <p
            v-for="(paragraph, i) in paragraphs('modelle')"
            :key="i"
            class="leading-relaxed text-default"
          >
            {{ paragraph }}
          </p>
          <dl
            v-if="report"
            class="section-rule divide-y divide-default text-note"
          >
            <div
              v-for="use in report.models"
              :key="use.job"
              class="grid gap-x-8 gap-y-1 py-3 sm:grid-cols-[minmax(0,17rem)_minmax(0,1fr)]"
            >
              <dt class="font-semibold text-default">
                {{ $t(`ai.modelle.job.${use.job}`) }}
              </dt>
              <!-- The model that answers comes first. The identifier we send
                   is kept beside it, because `deepseek-v4-flash` is an alias
                   DeepSeek serves with V4.1 Flash and printing only the alias
                   would name a model that never ran. -->
              <dd class="text-muted">
                {{ use.served_as ?? use.model }}<span
                  v-if="use.served_as"
                  class="font-mono text-micro text-dimmed"
                > · {{ use.model }}</span>
              </dd>
            </div>
          </dl>
          <p
            v-if="report?.models?.some(m => m.served_as)"
            class="text-note text-muted"
          >
            {{ $t('ai.modelle.aliasNote') }}
          </p>
        </section>

        <!-- What it costs. -->
        <section
          id="kosten"
          class="section-bar space-y-4 pt-3 scroll-mt-24"
        >
          <h2 class="section-tag">
            {{ $t('ai.kosten.title') }}
          </h2>
          <!-- The window above the figures rather than in a paragraph below
               them: a spend with no period attached cannot be read at all. -->
          <p class="eyebrow">
            {{ $t('ai.kosten.window', params) }}
          </p>
          <section
            v-if="report"
            class="grid grid-cols-2 gap-3 sm:grid-cols-4"
          >
            <PaperNumber
              :value="String(params.calls)"
              :label="$t('ai.kosten.calls')"
            />
            <PaperNumber
              :value="String(params.promptTokens)"
              :label="$t('ai.kosten.promptTokens')"
            />
            <PaperNumber
              :value="String(params.completionTokens)"
              :label="$t('ai.kosten.completionTokens')"
            />
            <PaperNumber
              :value="`$${params.paidUsd}`"
              :label="$t('ai.kosten.paid')"
            />
          </section>
          <p
            v-for="(paragraph, i) in paragraphs('kosten')"
            :key="i"
            class="leading-relaxed text-default"
          >
            {{ paragraph }}
          </p>
        </section>

        <!-- What it consumes, as a range. -->
        <section
          id="verbrauch"
          class="section-bar space-y-4 pt-3 scroll-mt-24"
        >
          <h2 class="section-tag">
            {{ $t('ai.verbrauch.title') }}
          </h2>
          <p
            v-for="(paragraph, i) in paragraphs('verbrauch')"
            :key="i"
            class="leading-relaxed text-default"
          >
            {{ paragraph }}
          </p>
          <p class="eyebrow">
            {{ $t('ai.verbrauch.window', params) }}
          </p>
          <dl
            v-if="report"
            class="section-rule divide-y divide-default text-note"
          >
            <div
              v-for="row in ['kwh', 'streamingHours', 'litres', 'beefGrams', 'co2']"
              :key="row"
              class="grid gap-x-8 gap-y-1 py-3 sm:grid-cols-[minmax(0,17rem)_minmax(0,1fr)]"
            >
              <dt class="font-semibold text-default">
                {{ $t(`ai.verbrauch.row.${row}`) }}
              </dt>
              <dd class="tabular-nums text-muted">
                {{ String(params[row]) }} {{ $t(`ai.verbrauch.unit.${row}`) }}
              </dd>
            </div>
          </dl>
          <p class="leading-relaxed text-default">
            {{ $t('ai.verbrauch.perStory', params) }}
          </p>
          <p class="leading-relaxed text-muted">
            {{ $t('ai.verbrauch.comparisonCaveat') }}
          </p>
          <div>
            <p class="eyebrow">
              {{ $t('ai.verbrauch.sourcesTitle') }}
            </p>
            <ul class="mt-2 space-y-1 text-note text-muted">
              <li
                v-for="(item, i) in (tm('ai.verbrauch.sources') as string[])"
                :key="i"
              >
                {{ rt(item) }}
              </li>
            </ul>
          </div>
        </section>

        <!-- What goes wrong. -->
        <section
          id="fehler"
          class="section-bar space-y-4 pt-3 scroll-mt-24"
        >
          <h2 class="section-tag">
            {{ $t('ai.fehler.title') }}
          </h2>
          <p
            v-for="(paragraph, i) in paragraphs('fehler')"
            :key="i"
            class="leading-relaxed text-default"
          >
            {{ paragraph }}
          </p>
          <p class="leading-relaxed text-default">
            {{ reviewSentence }}
          </p>
        </section>

        <!-- How to contradict us. -->
        <section
          id="widerspruch"
          class="section-bar space-y-4 pt-3 scroll-mt-24"
        >
          <h2 class="section-tag">
            {{ $t('ai.widerspruch.title') }}
          </h2>
          <p
            v-for="(paragraph, i) in paragraphs('widerspruch')"
            :key="i"
            class="leading-relaxed text-default"
          >
            {{ paragraph }}
          </p>
          <p class="flex flex-wrap gap-x-6 gap-y-2">
            <ULink
              :to="localePath('/impressum')"
              class="underline"
            >{{ $t('nav.imprint') }}</ULink>
            <ULink
              :to="localePath('/methodik')"
              class="underline"
            >{{ $t('ai.widerspruch.methodologyLink') }}</ULink>
            <a
              :href="REPO_URL"
              target="_blank"
              rel="noopener noreferrer"
              class="underline"
            >{{ $t('ai.widerspruch.sourceLink') }}</a>
          </p>
        </section>

        <!-- The line every other page ends on, so this one closes the same
             way: the page has just described a machine at length, and the
             last word is still that we render no verdict. -->
        <p class="section-rule pt-4 text-note text-muted">
          {{ $t('story.noVerdict') }}
        </p>
      </div>
    </div>
  </UContainer>
</template>

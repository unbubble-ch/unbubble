import { defineVitestConfig } from '@nuxt/test-utils/config'

/**
 * Two kinds of test, one runner.
 *
 * The domain rules under `shared/domain` are plain functions and are tested as
 * plain functions: no Nuxt, no DOM, no API. That is the point of having moved
 * them there -- the cut, the blind-spot predicate and the locale list can be
 * checked at their boundary values in milliseconds.
 *
 * A component needs the Nuxt environment (auto-imports, i18n, `useState`), which
 * costs a build. Files opt into it per file with a `@vitest-environment nuxt`
 * docblock rather than globally, so adding a domain test never gets slower.
 */
export default defineVitestConfig({
  test: {
    include: ['test/**/*.spec.ts'],
    environment: 'node'
  }
})

import { defineConfig } from 'vitest/config'

/**
 * The smoke test runs the production build, so it is kept out of `vitest run`
 * (`vitest.config.ts` includes `*.spec.ts` only) and needs no Nuxt
 * environment: it talks to `.output/server/index.mjs` over HTTP like a crawler
 * would. `make web-smoke` runs it after `make web-build`.
 */
export default defineConfig({
  test: {
    include: ['test/smoke/**/*.smoke.ts'],
    environment: 'node',
    testTimeout: 15_000
  }
})

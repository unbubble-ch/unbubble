// @ts-check
import withNuxt from './.nuxt/eslint.config.mjs'

export default withNuxt(
  {
    // Generated from openapi.json by `pnpm generate:client`. Committed so the
    // build is reproducible, but never hand-edited and never linted.
    ignores: ['app/client/**']
  }
)

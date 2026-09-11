import { defineConfig } from '@hey-api/openapi-ts'

// The spec is committed at the repo root and regenerated from FastAPI in CI.
// If a backend schema changes and the spec is not regenerated, CI fails; if it
// is regenerated, the client below changes and the frontend typecheck fails.
// That broken build is the feature (docs/ARCHITECTURE.md 5).
export default defineConfig({
  input: '../../openapi.json',
  // Generated code is committed and excluded from lint: it is an artefact of
  // the spec, not something anyone edits.
  output: 'app/client',
  plugins: [
    '@hey-api/client-fetch',
    '@hey-api/typescript',
    '@hey-api/sdk',
    // Generates query options and mutations consumed by Pinia Colada.
    '@pinia/colada'
  ]
})

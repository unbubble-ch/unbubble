# syntax=docker/dockerfile:1
# Build context is the repo root: pnpm workspace files live there.
FROM node:26-bookworm-slim@sha256:28147155d47dc31abe0a46e0d12b59b2fb3d0a2dcc5dc65fce76a074180b16fe AS build

ENV PNPM_HOME=/pnpm PATH=/pnpm:$PATH

WORKDIR /repo

COPY package.json pnpm-lock.yaml pnpm-workspace.yaml ./
# Node 25 stopped bundling corepack, so pnpm comes from npm instead. The
# version is read from `packageManager`, the same field CI's pnpm/action-setup
# reads, so the image, CI and a contributor's machine run one pnpm, and
# changing it stays a one-line edit to package.json.
RUN npm install --global "pnpm@$(node -p 'require("./package.json").packageManager.split("@")[1].split("+")[0]')"
COPY apps/web/package.json apps/web/
RUN --mount=type=cache,id=pnpm,target=/pnpm/store \
    pnpm install --frozen-lockfile --ignore-scripts

# The committed spec is the contract; the client is regenerated here so an
# out-of-date generated client can never reach production.
COPY openapi.json ./
COPY apps/web apps/web
RUN pnpm --filter @unbubble/web run generate:client \
 && pnpm --filter @unbubble/web run build

FROM node:26-bookworm-slim@sha256:28147155d47dc31abe0a46e0d12b59b2fb3d0a2dcc5dc65fce76a074180b16fe AS runtime
# Which commit this image was built from, so a reader -- and whoever is
# debugging a deploy -- can see it in the footer instead of inferring it from
# an asset hash. Nitro maps NUXT_PUBLIC_* onto runtimeConfig.public at start.
ARG GIT_SHA=""
ENV NUXT_PUBLIC_BUILD_SHA=$GIT_SHA
ENV NODE_ENV=production NITRO_PORT=3000 NITRO_HOST=0.0.0.0
WORKDIR /app

COPY --from=build /repo/apps/web/.output ./.output

RUN useradd --create-home --uid 10001 unbubble && chown -R unbubble:unbubble /app
USER unbubble

EXPOSE 3000
CMD ["node", ".output/server/index.mjs"]

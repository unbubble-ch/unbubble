<script setup lang="ts">
import { listOutletsQuery } from '~/client/@pinia/colada.gen'

const { t } = useI18n()
const { data: outlets, isLoading } = useQuery(() => listOutletsQuery())

useSeoMeta({ title: () => t('nav.outlets') })
</script>

<template>
  <UContainer class="py-10 space-y-6">
    <h1 class="text-3xl font-bold tracking-tight">
      {{ $t('nav.outlets') }}
    </h1>

    <div
      v-if="isLoading"
      class="space-y-3"
    >
      <USkeleton
        v-for="n in 6"
        :key="n"
        class="h-14 w-full"
      />
    </div>

    <ul
      v-else
      class="divide-y divide-default"
    >
      <li
        v-for="outlet in outlets"
        :key="outlet.id"
        class="py-3 flex items-center justify-between gap-4"
      >
        <OutletChip :outlet="outlet" />
        <span class="text-sm text-muted">
          {{ outlet.newsroom.name }} · {{ outlet.newsroom.owner.name }}
        </span>
      </li>
    </ul>
  </UContainer>
</template>

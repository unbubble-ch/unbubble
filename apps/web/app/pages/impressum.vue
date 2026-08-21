<script setup lang="ts">
const { t } = useI18n()
useSeoMeta({ title: () => t('nav.imprint') })
</script>

<template>
  <UContainer class="py-10 max-w-3xl space-y-6">
    <h1 class="text-3xl font-bold tracking-tight">
      {{ $t('nav.imprint') }}
    </h1>
    <!--
      Phase 4/6: Impressum, nDSG privacy statement, contact address, a visible
      feedback channel, and the UnbubbleBot transparency page publishers are
      pointed to from the crawler's user agent.
    -->
    <UAlert
      color="neutral"
      variant="subtle"
      title="Phase 4"
      description="Impressum, privacy statement and contact details."
    />
  </UContainer>
</template>

<script setup lang="ts">
import type { OutletRead } from '~/client'

defineProps<{ outlet: OutletRead }>()
const localePath = useLocalePath()
</script>

<template>
  <div class="inline-flex items-center gap-1.5">
    <OutletFavicon
      :src="outlet.favicon_url"
      :name="outlet.name"
      :size="18"
    />
    <ULink
      :to="localePath(`/outlet/${outlet.slug}`)"
      class="text-sm font-medium"
    >
      {{ outlet.name }}
    </ULink>
    <UBadge
      v-if="outlet.paywall_model !== 'free'"
      color="neutral"
      variant="soft"
      size="sm"
    >
      {{ $t('story.paywalled') }}
    </UBadge>
  </div>
</template>

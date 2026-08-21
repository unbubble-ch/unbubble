<script setup lang="ts">
import type { OutletRead } from '~/client'

const props = defineProps<{ outlet: OutletRead }>()
const localePath = useLocalePath()

const leanRating = computed(
  () => props.outlet.ratings?.find(r => r.dimension === 'left_right') ?? null
)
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
    <LeanBadge :rating="leanRating" />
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

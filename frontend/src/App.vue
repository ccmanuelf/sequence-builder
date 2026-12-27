<script setup lang="ts">
import type { Session } from '@/lib/api'
import { onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import AppShell from '@/components/shared/AppShell.vue'
import ProductList from '@/screens/ProductList.vue'
import { api } from '@/lib/api'
import ProductVersions from '@/screens/ProductVersions.vue'

const { t } = useI18n()

// Two screens and no router yet: the product list, and one product's versions.
const open = ref<string | null>(null)

// Who is using the app. In solo mode, the only mode so far, it runs on its user's own machine with no sign-in, and
// that one user is Admin.
const session = ref<Session | null>(null)
onMounted(async () => {
  try {
    session.value = await api.session()
  }
  catch {
    // The app bar's API status already says the backend can't be reached.
  }
})
</script>

<template>
  <AppShell :subtitle="t('app.subtitle')">
    <template #controls>
      <span v-if="session" class="text-label whitespace-nowrap" data-testid="session">
        {{ t(`session.mode.${session.mode}`) }} · {{ t(`session.role.${session.role}`) }}
      </span>
    </template>
    <ProductVersions v-if="open" :key="open" :product-key="open" @back="open = null" />
    <ProductList v-else @open="key => open = key" />
    <template #footer>
      {{ t('app.footer') }}
    </template>
  </AppShell>
</template>

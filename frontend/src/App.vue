<script setup lang="ts">
import type { Session } from '@/lib/api'
import { IconBook, IconDoorEnter } from '@tabler/icons-vue'
import { nextTick, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import AppShell from '@/components/shared/AppShell.vue'
import FrontDoor from '@/screens/FrontDoor.vue'
import ProductList from '@/screens/ProductList.vue'
import { api } from '@/lib/api'
import ProductVersions from '@/screens/ProductVersions.vue'
import UserGuide from '@/screens/UserGuide.vue'

const { t } = useI18n()

// No router: the front door (SPEC S1), the app's first screen, and the engineer screens one tap away, the product list
// and one product's versions. The address's "#products" opens the engineer screens, so a reload or the browser's back
// button keeps the screen.
const ENGINEER = '#products'
const engineer = ref(window.location.hash === ENGINEER)
const open = ref<string | null>(null)
function toEngineer(on: boolean) {
  engineer.value = on
  if (!on)
    open.value = null
  if ((window.location.hash === ENGINEER) !== on)
    window.location.hash = on ? ENGINEER : ''
}
window.addEventListener('hashchange', () => toEngineer(window.location.hash === ENGINEER))

// The User Guide, opened from the app bar. The screens stay mounted under it, hidden, so a step editor left open
// keeps its unsaved changes while the guide is read.
const guideOpen = ref(false)
const guideButton = ref<HTMLButtonElement | null>(null)
async function closeGuide() {
  guideOpen.value = false
  await nextTick()
  guideButton.value?.focus()
}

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
      <!-- On a phone the session words take their own line, so the buttons beside them keep one row. -->
      <span v-if="session" class="min-w-0 text-label @max-[700px]:basis-full" data-testid="session">
        {{ t(`session.mode.${session.mode}`) }} · {{ t(`session.role.${session.role}`) }}
      </span>
      <button
        ref="guideButton"
        type="button"
        class="tbtn"
        :aria-pressed="guideOpen"
        data-testid="guide-button"
        @click="guideOpen ? closeGuide() : guideOpen = true"
      >
        <IconBook class="ic @max-[700px]:hidden" aria-hidden="true" />{{ t('guide.button') }}
      </button>
    </template>
    <UserGuide v-if="guideOpen" @close="closeGuide" />
    <div v-show="!guideOpen">
      <FrontDoor v-if="!engineer" @products="toEngineer(true)" />
      <ProductVersions v-else-if="open" :key="open" :product-key="open" @back="open = null" />
      <template v-else>
        <div class="shell-wrap pt-8">
          <button type="button" class="obtn" data-testid="to-front-door" @click="toEngineer(false)">
            <IconDoorEnter class="ic" aria-hidden="true" />{{ t('frontDoor.back') }}
          </button>
        </div>
        <ProductList @open="key => open = key" />
      </template>
    </div>
    <template #footer>
      {{ t('app.footer') }}
    </template>
  </AppShell>
</template>

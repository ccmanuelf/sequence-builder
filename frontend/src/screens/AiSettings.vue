<script setup lang="ts">
import type { Features, Session } from '@/lib/api'
import { IconSettings } from '@tabler/icons-vue'
import { computed, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { api, ApiError, mayChangeSettings } from '@/lib/api'

// The install's settings (SPEC D8, Where data goes): the AI draft's switch, off by default, which only the install's
// owner turns. The switch says, before it is turned on, what the AI draft sends and where; the Anatomy reveal asks for
// the notice to be confirmed again before the first send (AnatomyPanel). The public demo never calls AI.
const { t } = useI18n()

const features = ref<Features | null>(null)
const session = ref<Session | null>(null)
const errors = ref<string[]>([])
const busy = ref(false)

const ai = computed(() => features.value?.ai_draft ?? null)
const owner = computed(() => mayChangeSettings(session.value))
const state = computed(() => {
  if (!ai.value)
    return ''
  if (!ai.value.on)
    return t('settings.aiOff')
  return ai.value.cli_found ? t('settings.aiOn') : t('settings.aiOnMissing')
})

const flip = async () => {
  if (busy.value)
    return
  busy.value = true
  errors.value = []
  try {
    const settings = await api.switchAiDraft(!ai.value!.on)
    features.value = { ...features.value!, ai_draft: { ...features.value!.ai_draft, on: settings.ai_draft, notice_confirmed_at: settings.ai_notice_confirmed_at } }
  }
  catch (error) {
    errors.value = error instanceof ApiError ? error.messages : [t('products.unreachable')]
  }
  finally {
    busy.value = false
  }
}

onMounted(async () => {
  try {
    features.value = await api.features()
    session.value = await api.session()
  }
  catch (error) {
    errors.value = error instanceof ApiError ? error.messages : [t('products.unreachable')]
  }
})
</script>

<template>
  <section aria-labelledby="settings-heading" class="max-w-3xl flex flex-col gap-3" data-testid="ai-settings">
    <h2 id="settings-heading" class="text-heading-3">{{ t('settings.heading') }}</h2>
    <p v-if="errors.length" role="alert" class="text-destructive">{{ errors.join(' ') }}</p>
    <template v-if="ai">
      <p v-if="ai.demo" data-testid="ai-settings-demo">{{ t('settings.demo') }}</p>
      <template v-else>
        <p>{{ t('settings.aiWhat') }}</p>
        <p role="status" data-testid="ai-settings-state">{{ state }}</p>
        <div v-if="owner">
          <button type="button" class="obtn" :aria-pressed="ai.on" :disabled="busy" data-testid="ai-settings-switch" @click="flip">
            <IconSettings class="ic" aria-hidden="true" />{{ ai.on ? t('settings.switchOff') : t('settings.switchOn') }}
          </button>
        </div>
        <p v-else>{{ t('settings.ownerOnly') }}</p>
      </template>
    </template>
  </section>
</template>

<style scoped>
.obtn:disabled { opacity: 0.55; cursor: not-allowed; }
</style>

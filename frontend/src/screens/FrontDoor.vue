<script setup lang="ts">
import type { ReleasedRow, SequenceFile, VersionMinutes } from '@/lib/api'
import { IconFlame, IconMath, IconPackageImport, IconTools } from '@tabler/icons-vue'
import { computed, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import AnswerCard from '@/components/calc/AnswerCard.vue'
import Field from '@/components/shared/Field.vue'
import { api, ApiError, SAMPLE_KEYS } from '@/lib/api'
import { useCan } from '@/lib/session'
import { showExact } from '@/lib/steps'
import ExportLinks from '@/screens/ExportLinks.vue'
import MathView from '@/screens/MathView.vue'
import WorksWith from '@/screens/WorksWith.vue'

// The front door, the app's first screen, for a line leader (SPEC S1, AC8): pick a released product, then read its
// allowed minutes per piece, its steps in order with their allowed minutes and its slowest steps marked, with the math
// one tap away. Only released versions are offered (GET /api/released); with none, it says so and offers the two
// sample t-shirts, loaded in one tap (POST /api/samples). Every figure is the backend's (api.minutes), shown, never
// worked out here. The engineer screens are one tap away. At its foot, "Works with the other apps" names the other
// apps of the toolset (WorksWith), whatever is picked.
const emit = defineEmits<{ products: [] }>()

const { t, locale } = useI18n()

const released = ref<ReleasedRow[] | null>(null)
const picked = ref('')
const file = ref<SequenceFile | null>(null)
const minutesOf = ref<VersionMinutes | null>(null)
const mathOpen = ref(false)
const errors = ref<string[]>([])
const loadingSamples = ref(false)
// The samples are saved released, so loading them is a PowerUser's or an Admin's (backend/app/access.py).
const mayLoadSamples = useCan('load_samples')

const exact = (value: string) => showExact(value, locale.value)
const row = computed(() => released.value?.find(item => item.key === picked.value) ?? null)
const figures = computed(() => new Map((minutesOf.value?.steps ?? []).map(step => [step.op_id, step])))
const slowest = computed(() => new Set(minutesOf.value?.slowest ?? []))
// The samples are offered while either is missing from the released products.
const samplesMissing = computed(() => released.value !== null
  && SAMPLE_KEYS.some(key => !released.value!.some(item => item.key === key)))

function failed(error: unknown) {
  errors.value = error instanceof ApiError ? error.messages : [t('products.unreachable')]
}

async function loadReleased() {
  try {
    released.value = await api.released()
    errors.value = []
  }
  catch (error) {
    failed(error)
  }
}

async function pick(key: string) {
  picked.value = key
  file.value = null
  minutesOf.value = null
  mathOpen.value = false
  const chosen = row.value
  if (!chosen)
    return
  try {
    const [shown, answer] = await Promise.all([api.version(chosen.key, chosen.version), api.minutes(chosen.key, chosen.version)])
    // A later pick wins over an answer that arrives late.
    if (picked.value !== chosen.key)
      return
    file.value = shown
    minutesOf.value = answer
    errors.value = []
  }
  catch (error) {
    failed(error)
  }
}

async function loadSamples() {
  if (loadingSamples.value)
    return
  loadingSamples.value = true
  try {
    const answer = await api.loadSamples()
    await loadReleased()
    const first = answer.loaded[0]
    if (first && !picked.value)
      await pick(first)
  }
  catch (error) {
    failed(error)
  }
  finally {
    loadingSamples.value = false
  }
}

onMounted(loadReleased)
</script>

<template>
  <div class="shell-wrap flex flex-col gap-6 py-8" data-testid="front-door">
    <div class="flex flex-wrap items-start justify-between gap-3">
      <div class="min-w-0 max-w-2xl">
        <h2 class="mb-1 text-heading-3">{{ t('frontDoor.heading') }}</h2>
        <p class="text-subtle-foreground">{{ t('frontDoor.lead') }}</p>
      </div>
      <button type="button" class="obtn" data-testid="to-products" @click="emit('products')">
        <IconTools class="ic" aria-hidden="true" />{{ t('frontDoor.toProducts') }}
      </button>
    </div>

    <p v-if="errors.length" role="alert" class="text-destructive" data-testid="front-errors">{{ errors.join(' ') }}</p>

    <p v-if="released && released.length === 0" data-testid="none-released">{{ t('frontDoor.none') }}</p>
    <div v-if="samplesMissing && mayLoadSamples" class="flex flex-wrap items-center gap-3">
      <button type="button" class="obtn" :disabled="loadingSamples" data-testid="load-samples" @click="loadSamples">
        <IconPackageImport class="ic" aria-hidden="true" />{{ t('frontDoor.loadSamples') }}
      </button>
      <span class="text-subtle-foreground">{{ t('frontDoor.samplesHelp') }}</span>
    </div>

    <Field v-if="released && released.length" v-slot="{ id }" :label="t('frontDoor.product')" class="max-w-md min-w-0">
      <select :id="id" :value="picked" class="pick w-full" data-testid="front-pick" @change="pick(($event.target as HTMLSelectElement).value)">
        <option value="" disabled>{{ t('frontDoor.pick') }}</option>
        <option v-for="item in released" :key="item.key" :value="item.key">
          {{ t('frontDoor.option', { name: item.product_name, n: item.version }) }}
        </option>
      </select>
    </Field>

    <template v-if="row && file && minutesOf">
      <AnswerCard
        :label="t('frontDoor.perPiece')"
        :value="minutesOf.per_piece_total ? exact(minutesOf.per_piece_total.allowed_min) : null"
        :unit="t('frontDoor.unit')"
        :second="t('frontDoor.second', { name: file.sequence.product_name, n: file.sequence.version, count: file.operations.length })"
        :empty="t('frontDoor.noPerPiece')"
      >
        <template #actions>
          <button type="button" class="obtn" :aria-pressed="mathOpen" data-testid="front-math" @click="mathOpen = !mathOpen">
            <IconMath class="ic" aria-hidden="true" />{{ t('calc.seeTheMath') }}
          </button>
        </template>
      </AnswerCard>

      <MathView v-if="mathOpen" :answer="minutesOf" :operations="file.operations" />

      <section aria-labelledby="front-steps-heading" class="min-w-0">
        <h3 id="front-steps-heading" class="mb-1 text-heading-compact">{{ t('frontDoor.steps') }}</h3>
        <p class="mb-2 text-subtle-foreground">{{ t('frontDoor.slowestHelp') }}</p>
        <!-- The table scrolls inside its own box, which is `relative` so nothing positioned inside it escapes the box. -->
        <div class="relative overflow-x-auto">
          <table class="w-full text-left" data-testid="front-steps">
            <thead>
              <tr>
                <th scope="col" class="num">{{ t('products.step') }}</th>
                <th scope="col">{{ t('products.operation') }}</th>
                <th scope="col" class="num">{{ t('allowances.allowed') }}</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="op in file.operations" :key="op.op_id" :data-op="op.op_id" :class="{ slow: slowest.has(op.op_id) }">
                <td class="num">{{ op.step }}</td>
                <td>
                  {{ op.operation }}
                  <span v-if="slowest.has(op.op_id)" class="flag" data-testid="slowest-mark">
                    <IconFlame class="ic" aria-hidden="true" />{{ t('frontDoor.slowest') }}
                  </span>
                  <span v-if="op.time_basis === 'per_bundle'" class="block text-subtle-foreground" data-testid="bundle-note">{{ t('frontDoor.perBundle') }}</span>
                </td>
                <td class="num">{{ figures.get(op.op_id) ? exact(figures.get(op.op_id)!.allowed_min) : '' }}</td>
              </tr>
            </tbody>
          </table>
        </div>
      </section>

      <section aria-labelledby="front-export-heading">
        <h3 id="front-export-heading" class="mb-2 text-heading-compact">{{ t('exports.heading') }}</h3>
        <ExportLinks :product-key="row.key" :version="row.version" json />
      </section>
    </template>

    <WorksWith />
  </div>
</template>

<style scoped>
th, td { padding: 8px 12px 8px 0; border-bottom: 1px solid var(--border); vertical-align: middle; }
th { font-weight: 600; color: var(--muted-foreground); }
tr.slow td { font-weight: 600; }
.flag { display: inline-flex; align-items: center; gap: 4px; margin-left: 6px; padding: 0 8px; border-radius: 999px; background: var(--warning-soft); color: var(--foreground); font-size: 13px; white-space: nowrap; }
.obtn:disabled { opacity: 0.55; cursor: not-allowed; }
.pick { min-height: 44px; border: 1px solid var(--input); border-radius: var(--radius-md); background: var(--card); color: var(--foreground); padding: 0 12px; }
</style>

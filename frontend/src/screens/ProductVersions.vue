<script setup lang="ts">
import type { SequenceFile, VersionRow } from '@/lib/api'
import { IconArrowLeft, IconDeviceFloppy } from '@tabler/icons-vue'
import { computed, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import Field from '@/components/shared/Field.vue'
import StatusChip from '@/components/shared/StatusChip.vue'
import { Input } from '@/components/ui/input'
import { api, ApiError } from '@/lib/api'

// One product: its versions, newest first, and the one picked, read only. A saved version is never edited (SPEC
// AC1): a change saves the next number, based on the version shown here. Changing the steps comes with the step
// editor; here the change is the note that says why.
const props = defineProps<{ productKey: string }>()
const emit = defineEmits<{ back: [] }>()

const { t, locale } = useI18n()

const versions = ref<VersionRow[]>([])
const shown = ref<SequenceFile | null>(null)
const errors = ref<string[]>([])
const note = ref('')
const saving = ref(false)

const next = computed(() => (versions.value[0]?.version ?? 0) + 1)

function minutes(value: number) {
  return value.toLocaleString(locale.value, { maximumFractionDigits: 6 })
}

function failed(error: unknown) {
  errors.value = error instanceof ApiError ? error.messages : [t('products.unreachable')]
}

async function show(version: number) {
  try {
    shown.value = await api.version(props.productKey, version)
    errors.value = []
  }
  catch (error) {
    failed(error)
  }
}

async function load(pick?: number) {
  try {
    versions.value = await api.versions(props.productKey)
    await show(pick ?? versions.value[0].version)
  }
  catch (error) {
    failed(error)
  }
}

async function saveNext() {
  if (!shown.value || saving.value || note.value.trim() === '')
    return
  saving.value = true
  try {
    const { sequence, settings, phases, operations } = shown.value
    const { version: _version, based_on_version: _basedOn, ...rest } = sequence
    const saved = await api.saveVersion(props.productKey, {
      sequence: { ...rest, status: 'draft', note: note.value.trim() },
      settings,
      phases,
      operations,
    }, sequence.version)
    note.value = ''
    await load(saved.sequence.version)
  }
  catch (error) {
    failed(error)
  }
  finally {
    saving.value = false
  }
}

onMounted(() => load())
</script>

<template>
  <div class="shell-wrap flex flex-col gap-6 py-8">
    <div>
      <button type="button" class="obtn" @click="emit('back')">
        <IconArrowLeft class="ic" aria-hidden="true" />{{ t('products.back') }}
      </button>
    </div>
    <p v-if="errors.length" role="alert" class="text-destructive" data-testid="version-errors">{{ errors.join(' ') }}</p>

    <template v-if="shown">
      <h2 class="text-heading-3" data-testid="product-heading">{{ shown.sequence.product_name }}</h2>

      <section aria-labelledby="versions-heading">
        <h3 id="versions-heading" class="mb-2 text-heading-compact">{{ t('products.versions') }}</h3>
        <div class="seg flex-wrap" role="group" :aria-label="t('products.versions')">
          <button
            v-for="row in versions"
            :key="row.version"
            type="button"
            :aria-pressed="row.version === shown.sequence.version"
            @click="show(row.version)"
          >
            {{ t('products.versionN', { n: row.version }) }}
          </button>
        </div>
      </section>

      <section aria-labelledby="shown-heading" data-testid="shown-version">
        <h3 id="shown-heading" class="mb-1 text-heading-compact">
          {{ t('products.versionN', { n: shown.sequence.version }) }}
        </h3>
        <div class="mb-3 flex flex-wrap items-center gap-3">
          <StatusChip :tone="shown.sequence.status === 'released' ? 'success' : 'neutral'" :label="t(`products.statusWord.${shown.sequence.status}`)" />
          <span data-testid="based-on">{{ shown.sequence.based_on_version === null ? t('products.firstVersion') : t('products.basedOn', { n: shown.sequence.based_on_version }) }}</span>
          <span v-if="shown.sequence.note" data-testid="version-note">{{ shown.sequence.note }}</span>
        </div>
        <div class="overflow-x-auto">
        <table class="w-full text-left" data-testid="step-table">
          <thead>
            <tr>
              <th scope="col" class="num">{{ t('products.step') }}</th>
              <th scope="col">{{ t('products.operation') }}</th>
              <th scope="col">{{ t('products.kind') }}</th>
              <th scope="col" class="num">{{ t('products.basicMinutes') }}</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="op in shown.operations" :key="op.op_id">
              <td class="num">{{ op.step }}</td>
              <td>{{ op.operation }}</td>
              <td>{{ t(`products.kindWord.${op.kind}`) }}</td>
              <td class="num">{{ minutes(op.basic_time_min) }}</td>
            </tr>
          </tbody>
        </table>
        </div>
      </section>

      <section aria-labelledby="next-heading" class="max-w-2xl">
        <h3 id="next-heading" class="mb-1 text-heading-compact">{{ t('products.nextHeading', { n: next }) }}</h3>
        <p class="mb-3 text-subtle-foreground">{{ t('products.nextHelp', { shown: shown.sequence.version, n: next }) }}</p>
        <form class="flex flex-col gap-3" @submit.prevent="saveNext">
          <Field v-slot="{ id }" :label="t('products.note')">
            <Input :id="id" v-model="note" autocomplete="off" />
          </Field>
          <div>
            <button type="submit" class="obtn" :disabled="note.trim() === '' || saving">
              <IconDeviceFloppy class="ic" aria-hidden="true" />{{ t('products.saveNext', { n: next }) }}
            </button>
          </div>
        </form>
      </section>
    </template>
  </div>
</template>

<style scoped>
th, td { padding: 8px 12px 8px 0; border-bottom: 1px solid var(--border); vertical-align: middle; }
th { font-weight: 600; color: var(--muted-foreground); }
.obtn:disabled { opacity: 0.55; cursor: not-allowed; }
</style>

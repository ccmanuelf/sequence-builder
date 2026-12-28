<script setup lang="ts">
import type { Operation, ProductRow } from '@/lib/api'
import { IconFolderOpen, IconPhoto, IconPlus, IconScissors } from '@tabler/icons-vue'
import { computed, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import Field from '@/components/shared/Field.vue'
import StatusChip from '@/components/shared/StatusChip.vue'
import { Input } from '@/components/ui/input'
import { useBuiltinLists } from '@/composables/useBuiltinLists'
import { api, ApiError, DEFAULT_SETTINGS, keyFrom, KINDS, PHASE_LIST_NAMES } from '@/lib/api'
import { entryList, nameIn, phaseEntries } from '@/lib/lists'
import { useCan } from '@/lib/session'
import { isAmbiguous } from '@/lib/steps'
import AiSettings from '@/screens/AiSettings.vue'
import AnatomyPanel from '@/screens/AnatomyPanel.vue'
import TeamPanel from '@/screens/TeamPanel.vue'
import TeardownPanel from '@/screens/TeardownPanel.vue'

// The product list, one tap from the front door: every saved product with its newest version, and a new product saved
// as version 1.
// A new product starts with one step in one phase, because a sequence file always holds at least one of each (format
// v1). The phase is picked from the built-in lists' newest versions (SPEC D5); the step is numbered 10, with id S10, as in the
// format's own examples. A new product's version 1 may come from a table-mode teardown instead (TeardownPanel, SPEC S5),
// its seams as its steps, or from the Anatomy reveal's parts map (AnatomyPanel, SPEC S6), its picks as its steps: the
// product opens once either is saved. The install's settings (AiSettings) hold the AI draft's switch (SPEC D8), and
// team mode and its accounts are the Admin's (TeamPanel). A Reader sees the list; a Creator also starts products.
const emit = defineEmits<{ open: [key: string] }>()

const { t, locale } = useI18n()
const { lists, load: loadLists } = useBuiltinLists()
const mayEdit = useCan('edit')
const mayManage = useCan('manage_accounts')

const products = ref<ProductRow[] | null>(null)
const loadError = ref<string[]>([])

const name = ref('')
const category = ref('')
const phase = ref('')
const firstStep = ref('')
const kind = ref<Operation['kind'] | null>(null)
const basicText = ref('')
const saving = ref(false)
const saveErrors = ref<string[]>([])
const teardownOpen = ref(false)
const anatomyOpen = ref(false)

const key = computed(() => keyFrom(name.value))
// A blank is never read as 0: the number must be typed. A comma that could be thousands or a decimal ("1,000") is
// not read as either, and says so, as in the step editor.
const basicAmbiguous = computed(() => isAmbiguous(basicText.value))
const basic = computed(() => {
  const text = basicText.value.trim().replace(',', '.')
  return text === '' || basicAmbiguous.value || !/^\d+(\.\d+)?$/.test(text) ? null : Number(text)
})
const ready = computed(() => key.value !== '' && phase.value !== '' && firstStep.value.trim() !== ''
  && kind.value !== null && basic.value !== null)

async function load() {
  try {
    products.value = await api.products()
    loadError.value = []
  }
  catch (error) {
    loadError.value = error instanceof ApiError ? error.messages : [t('products.unreachable')]
  }
}

async function create() {
  if (!ready.value || saving.value)
    return
  saving.value = true
  saveErrors.value = []
  try {
    await api.saveVersion(key.value, {
      sequence: {
        key: key.value,
        product_name: name.value.trim(),
        ...(category.value.trim() ? { category: category.value.trim() } : {}),
        status: 'draft',
      },
      settings: { ...DEFAULT_SETTINGS },
      phases: [{ key: phase.value, name: phaseName(phase.value) }],
      operations: [{
        op_id: 'S10',
        step: 10,
        phase: phase.value,
        operation: firstStep.value.trim(),
        kind: kind.value as Operation['kind'],
        predecessors: [],
        method: 'typed',
        basic_time_min: basic.value as number,
        time_basis: 'per_piece',
        source: 'entered',
      }],
    }, null)
    const created = key.value
    name.value = ''
    category.value = ''
    phase.value = ''
    kind.value = null
    firstStep.value = ''
    basicText.value = ''
    await load()
    emit('open', created)
  }
  catch (error) {
    saveErrors.value = error instanceof ApiError
      ? (error.status === 409 ? [t('products.taken', { key: key.value })] : error.messages)
      : [t('products.unreachable')]
  }
  finally {
    saving.value = false
  }
}

// A phase's name in the language on screen.
function phaseName(key: string) {
  const entry = phaseEntries(lists.value).find(item => item.key === key)
  return entry ? nameIn(entry, locale.value) : key
}

onMounted(() => {
  void load()
  void loadLists()
})
</script>

<template>
  <div class="shell-wrap flex flex-col gap-8 py-8">
    <section aria-labelledby="products-heading">
      <h2 id="products-heading" class="mb-3 text-heading-3">{{ t('products.heading') }}</h2>
      <p v-if="loadError.length" role="alert" class="text-destructive">{{ loadError.join(' ') }}</p>
      <p v-else-if="products && products.length === 0" data-testid="no-products">{{ t('products.none') }}</p>
      <!-- On a narrow screen the table scrolls inside its own box, so the page itself never scrolls sideways. -->
      <div v-else-if="products" class="overflow-x-auto">
      <table class="w-full text-left" data-testid="product-table">
        <thead>
          <tr>
            <th scope="col">{{ t('products.product') }}</th>
            <th scope="col">{{ t('products.category') }}</th>
            <th scope="col" class="num">{{ t('products.version') }}</th>
            <th scope="col">{{ t('products.status') }}</th>
            <th scope="col"><span class="sr-only">{{ t('products.open') }}</span></th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="product in products" :key="product.key">
            <td>{{ product.product_name }}</td>
            <td>{{ product.category ?? '' }}</td>
            <td class="num">{{ product.latest_version }}</td>
            <td><StatusChip :tone="product.status === 'released' ? 'success' : 'neutral'" :label="t(`products.statusWord.${product.status}`)" /></td>
            <td>
              <button type="button" class="obtn" :aria-label="t('products.openNamed', { name: product.product_name })" @click="emit('open', product.key)">
                <IconFolderOpen class="ic" aria-hidden="true" />{{ t('products.open') }}
              </button>
            </td>
          </tr>
        </tbody>
      </table>
      </div>
    </section>

    <section v-if="mayEdit" aria-labelledby="new-heading" class="max-w-2xl">
      <h2 id="new-heading" class="mb-1 text-heading-3">{{ t('products.newHeading') }}</h2>
      <p class="mb-4 text-subtle-foreground">{{ t('products.newHelp') }}</p>
      <form class="grid gap-4 sm:grid-cols-2" @submit.prevent="create">
        <Field v-slot="{ id }" :label="t('products.name')">
          <Input :id="id" v-model="name" autocomplete="off" />
        </Field>
        <Field v-slot="{ id }" :label="t('products.categoryOptional')">
          <Input :id="id" v-model="category" autocomplete="off" />
        </Field>
        <Field v-slot="{ id }" :label="t('products.phase')" class="sm:col-span-2">
          <select :id="id" v-model="phase" class="pick">
            <option value="" disabled>{{ t('products.pickPhase') }}</option>
            <optgroup v-for="list in PHASE_LIST_NAMES" :key="list" :label="t(`lists.names.${list}`)">
              <option v-for="item in entryList(lists, list)" :key="item.key" :value="item.key">{{ nameIn(item, locale) }}</option>
            </optgroup>
          </select>
        </Field>
        <Field v-slot="{ id }" :label="t('products.firstStep')">
          <Input :id="id" v-model="firstStep" autocomplete="off" />
        </Field>
        <Field v-slot="{ id }" :label="t('products.basicMinutes')">
          <Input :id="id" v-model="basicText" inputmode="decimal" autocomplete="off" />
        </Field>
        <p v-if="basicAmbiguous" role="alert" class="text-destructive sm:col-span-2" data-testid="basic-ambiguous">{{ t('editor.ambiguous', { step: t('products.firstStep'), raw: basicText.trim() }) }}</p>
        <div class="flex flex-col gap-1 sm:col-span-2">
          <span id="kind-label" class="text-label">{{ t('products.kind') }}</span>
          <div class="seg self-start flex-wrap" role="group" aria-labelledby="kind-label">
            <button v-for="item in KINDS" :key="item" type="button" :aria-pressed="kind === item" @click="kind = item">{{ t(`products.kindWord.${item}`) }}</button>
          </div>
        </div>
        <p v-if="saveErrors.length" role="alert" class="text-destructive sm:col-span-2" data-testid="save-errors">{{ saveErrors.join(' ') }}</p>
        <div class="sm:col-span-2">
          <button type="submit" class="obtn" :disabled="!ready || saving">
            <IconPlus class="ic" aria-hidden="true" />{{ t('products.create') }}
          </button>
        </div>
      </form>
    </section>

    <section v-if="mayEdit" aria-labelledby="new-teardown-heading" class="max-w-3xl">
      <h2 id="new-teardown-heading" class="mb-3 text-heading-3">{{ t('teardown.openNew') }}</h2>
      <button type="button" class="obtn" :aria-pressed="teardownOpen" data-testid="new-teardown-button" @click="teardownOpen = !teardownOpen">
        <IconScissors class="ic" aria-hidden="true" />{{ t('teardown.openNew') }}
      </button>
      <TeardownPanel v-if="teardownOpen" class="mt-4" @saved="(key) => { void load(); emit('open', key) }" />
    </section>

    <section v-if="mayEdit" aria-labelledby="new-anatomy-heading" class="max-w-3xl">
      <h2 id="new-anatomy-heading" class="mb-3 text-heading-3">{{ t('anatomy.openNew') }}</h2>
      <button type="button" class="obtn" :aria-pressed="anatomyOpen" data-testid="new-anatomy-button" @click="anatomyOpen = !anatomyOpen">
        <IconPhoto class="ic" aria-hidden="true" />{{ t('anatomy.openNew') }}
      </button>
      <AnatomyPanel v-if="anatomyOpen" class="mt-4" @saved="(key) => { void load(); emit('open', key) }" />
    </section>

    <AiSettings />
    <TeamPanel v-if="mayManage" />
  </div>
</template>

<style scoped>
th, td { padding: 8px 12px 8px 0; border-bottom: 1px solid var(--border); vertical-align: middle; }
th { font-weight: 600; color: var(--muted-foreground); }
.obtn:disabled { opacity: 0.55; cursor: not-allowed; }
.pick { min-height: 44px; border: 1px solid var(--input); border-radius: var(--radius-md); background: var(--card); color: var(--foreground); padding: 0 12px; max-width: 24rem; }
</style>

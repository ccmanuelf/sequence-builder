<script setup lang="ts">
import { IconArrowLeft } from '@tabler/icons-vue'
import { computed, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'

// The User Guide: static help with no backend (CLAUDE.md › User Guide), one short section per feature built so far.
// Its text lives in the language files under guide.sections, one entry per section, in the order shown: a title,
// paragraphs p1, p2 …, worked examples (keys starting "example") and at most one table. Every worked example is also
// a test (tests/unit/guide.test.ts), which reads it from the same language files.
const emit = defineEmits<{ close: [] }>()

const { t, tm } = useI18n()

interface Section { id: string, paragraphs: string[], examples: string[], rows: string[] | null }

function keysOf(path: string): string[] {
  return Object.keys(tm(path) as Record<string, unknown>)
}

const sections = computed<Section[]>(() => keysOf('guide.sections').map((id) => {
  const keys = keysOf(`guide.sections.${id}`)
  return {
    id,
    paragraphs: keys.filter(key => /^p\d+$/.test(key)),
    examples: keys.filter(key => key.startsWith('example')),
    rows: keys.includes('table') ? keysOf(`guide.sections.${id}.table.rows`) : null,
  }
}))

// Opening the guide moves the reader to its heading, so a keyboard or screen reader starts at the top of it.
const heading = ref<HTMLElement | null>(null)
onMounted(() => heading.value?.focus())
</script>

<template>
  <div class="shell-wrap flex flex-col gap-8 py-8" data-testid="user-guide">
    <div class="max-w-3xl">
      <h2 ref="heading" tabindex="-1" class="mb-1 text-heading-3">{{ t('guide.heading') }}</h2>
      <p class="text-subtle-foreground">{{ t('guide.lead') }}</p>
    </div>

    <section
      v-for="section in sections"
      :key="section.id"
      :aria-labelledby="`guide-${section.id}`"
      class="flex max-w-3xl min-w-0 flex-col gap-3"
      :data-testid="`guide-section-${section.id}`"
    >
      <h3 :id="`guide-${section.id}`" class="text-heading-compact">{{ t(`guide.sections.${section.id}.title`) }}</h3>
      <p v-for="key in section.paragraphs" :key="key">{{ t(`guide.sections.${section.id}.${key}`) }}</p>
      <p v-for="key in section.examples" :key="key" class="example" data-testid="guide-example">
        {{ t(`guide.sections.${section.id}.${key}`) }}
      </p>
      <!-- On a narrow screen the table scrolls inside its own box, so the table does not widen the page. -->
      <div v-if="section.rows" class="overflow-x-auto">
        <table class="text-left" data-testid="guide-table">
          <caption class="mb-1 text-left text-label">{{ t(`guide.sections.${section.id}.table.caption`) }}</caption>
          <thead>
            <tr>
              <th scope="col">{{ t(`guide.sections.${section.id}.table.typed`) }}</th>
              <th scope="col">{{ t(`guide.sections.${section.id}.table.shown`) }}</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="row in section.rows" :key="row">
              <td class="num">{{ t(`guide.sections.${section.id}.table.rows.${row}.typed`) }}</td>
              <td class="num">{{ t(`guide.sections.${section.id}.table.rows.${row}.shown`) }}</td>
            </tr>
          </tbody>
        </table>
      </div>
    </section>

    <div>
      <button type="button" class="obtn" @click="emit('close')">
        <IconArrowLeft class="ic" aria-hidden="true" />{{ t('guide.back') }}
      </button>
    </div>
  </div>
</template>

<style scoped>
.example { padding: 8px 12px; border-left: 4px solid var(--muted-foreground); background: var(--secondary); border-radius: 0 8px 8px 0; }
th, td { padding: 6px 24px 6px 0; border-bottom: 1px solid var(--border); }
th { font-weight: 600; color: var(--muted-foreground); }
</style>

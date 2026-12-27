<script setup lang="ts">
import type { ExportKind } from '@/lib/api'
import { IconFileCode, IconFileTypeCsv, IconFileTypePdf, IconFileTypeXls } from '@tabler/icons-vue'
import { useI18n } from 'vue-i18n'
import { api, EXPORT_KINDS } from '@/lib/api'

// A version's exports (backend/app/exports.py): CSV, XLSX and PDF, with headings in the language on screen, and, where
// `json` is set, its sequence file as stored. Each is a link the browser saves as a file; the figures in each are the
// minutes route's, the same the page shows.
const props = defineProps<{ productKey: string, version: number, json?: boolean }>()

const { t, locale } = useI18n()

const icons = { csv: IconFileTypeCsv, xlsx: IconFileTypeXls, pdf: IconFileTypePdf } as const
const label = (kind: ExportKind | 'json') => t(`exports.kind.${kind}`)
</script>

<template>
  <div class="flex flex-wrap items-center gap-2" role="group" :aria-label="t('exports.group', { n: props.version })" data-testid="export-links">
    <a
      v-for="kind in EXPORT_KINDS"
      :key="kind"
      class="obtn"
      :href="api.exportUrl(props.productKey, props.version, kind, locale)"
      :aria-label="t('exports.named', { n: props.version, kind: label(kind) })"
      :data-export="kind"
      download
    >
      <component :is="icons[kind]" class="ic" aria-hidden="true" />{{ label(kind) }}
    </a>
    <a
      v-if="props.json"
      class="obtn"
      :href="api.fileUrl(props.productKey, props.version)"
      :aria-label="t('exports.named', { n: props.version, kind: label('json') })"
      data-export="json"
      download
    >
      <IconFileCode class="ic" aria-hidden="true" />{{ label('json') }}
    </a>
  </div>
</template>

<style scoped>
a.obtn { text-decoration: none; }
</style>

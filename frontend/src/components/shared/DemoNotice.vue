<script setup lang="ts">
import { useI18n } from 'vue-i18n'
import { useDemoCopyFull, useDemoFull, useDemoRestarted } from '@/lib/demo'
import { useSession } from '@/lib/session'

// The public demo's lines, on every screen (SPEC D1), in the words of the owner's calculators: nothing is kept, and what
// a visitor loads or types goes to the demo's server. When the visitor's earlier copy was discarded
// (backend/app/demo.py), a third line says so, and that a reload shows the fresh copy. When the demo has no room for a
// new copy, a line says so and to try again in a few minutes, even before the session is read (that call is refused
// too); when the visitor's copy is at its limit, a line names the limit. The words wrap, so a phone's narrow screen
// keeps them whole.
const { t } = useI18n()
const session = useSession()
const restarted = useDemoRestarted()
const full = useDemoFull()
const copyFull = useDemoCopyFull()
</script>

<template>
  <div v-if="session?.demo || full" class="border-b border-border bg-muted" data-testid="demo-notice">
    <div class="shell-wrap py-2 text-label">
      <template v-if="session?.demo">
        <p data-testid="demo-line">{{ t('demo.line') }}</p>
        <p data-testid="demo-sent">{{ t('demo.sent') }}</p>
      </template>
      <p v-if="full" role="status" class="font-semibold" data-testid="demo-full">{{ t('demo.full') }}</p>
      <p v-if="restarted" role="status" class="font-semibold" data-testid="demo-restarted">{{ t('demo.restarted') }}</p>
      <p v-if="copyFull" role="status" class="font-semibold" data-testid="demo-copy-full">{{ t('demo.copyFull') }}</p>
    </div>
  </div>
</template>

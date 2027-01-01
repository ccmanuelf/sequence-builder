<script setup lang="ts">
import { IconExternalLink } from '@tabler/icons-vue'
import { useI18n } from 'vue-i18n'
import StatusChip from '@/components/shared/StatusChip.vue'
import { CORE_APPS } from '@/lib/coreApps'

// "Works with the other apps", at the foot of the front door (SPEC › Expectations, the owner's rule of 2027-01-01):
// what each other app of the toolset adds, which file to bring or take, and where to get it. A released app links to
// its public repository; a planned one says so and has no link. Nothing here blocks any use of this app.
const { t } = useI18n()

const groups = (['chain', 'calculators'] as const).map(group => ({ group, apps: CORE_APPS.filter(app => app.group === group) }))
</script>

<template>
  <section aria-labelledby="works-with-heading" class="works min-w-0" data-testid="works-with">
    <h3 id="works-with-heading" class="mb-1 text-heading-compact">{{ t('worksWith.heading') }}</h3>
    <p class="mb-1 text-subtle-foreground">{{ t('worksWith.lead') }}</p>
    <p class="mb-3 text-subtle-foreground" data-testid="works-with-precedence">{{ t('worksWith.precedence') }}</p>
    <div v-for="{ group, apps } in groups" :key="group" class="mb-3" :data-testid="`works-with-${group}`">
      <h4 class="mb-1 text-label">{{ t(`worksWith.group.${group}`) }}</h4>
      <ul class="flex flex-col gap-2">
        <li v-for="app in apps" :key="app.id" class="app" :data-app="app.id">
          <span class="flex flex-wrap items-center gap-2">
            <b>{{ t(`worksWith.apps.${app.id}.name`) }}</b>
            <a
              v-if="app.url"
              :href="app.url"
              class="underline"
              rel="noopener noreferrer"
              target="_blank"
              :aria-label="t('worksWith.getNamed', { name: t(`worksWith.apps.${app.id}.name`) })"
              data-testid="works-with-link"
            >{{ t('worksWith.get', { name: t(`worksWith.apps.${app.id}.name`) }) }}<IconExternalLink class="ic ms-1 inline" aria-hidden="true" /></a>
            <StatusChip v-else tone="neutral" chip :label="t('worksWith.planned')" data-testid="works-with-planned" />
          </span>
          <span class="block">{{ t(`worksWith.apps.${app.id}.adds`) }}</span>
          <span class="block text-subtle-foreground" data-testid="works-with-file">{{ t(`worksWith.apps.${app.id}.file`) }}</span>
        </li>
      </ul>
    </div>
  </section>
</template>

<style scoped>
.works { border-top: 1px solid var(--border); padding-top: 16px; overflow-wrap: anywhere; }
.app { padding: 8px 12px; border-left: 4px solid var(--border); }
</style>

<script setup lang="ts">
import { useI18n } from 'vue-i18n'
import AppShell from '@/components/shared/AppShell.vue'
import CalculatorSample from '@/sample/CalculatorSample.vue'
import WorkloadScreen from '@/sample/WorkloadScreen.vue'

const { t } = useI18n()
</script>

<template>
  <AppShell :subtitle="t('app.subtitle')">
    <CalculatorSample />
    <section class="shell-wrap pt-10" aria-labelledby="workload-section">
      <h2 id="workload-section" class="mb-3 text-heading-3">{{ t('sample.section') }}</h2>
      <WorkloadScreen />
    </section>
    <template #footer>
      {{ t('app.footer') }}
    </template>
  </AppShell>
</template>

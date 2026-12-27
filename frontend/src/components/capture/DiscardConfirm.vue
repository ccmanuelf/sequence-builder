<script setup lang="ts">
import { IconTrash } from '@tabler/icons-vue'
import { ref } from 'vue'

// Discarding an open capture, a Self-doc study or a teardown, after one question: the parent removes it with its
// video, marks and stills on `confirm`.
const props = defineProps<{ prefix: string, busy: boolean, label: string, question: string, yes: string, no: string }>()
const emit = defineEmits<{ confirm: [] }>()

const asking = ref(false)
</script>

<template>
  <div v-if="!asking">
    <button type="button" class="obtn" :disabled="props.busy" :data-testid="`${props.prefix}-discard`" @click="asking = true">
      <IconTrash class="ic" aria-hidden="true" />{{ props.label }}
    </button>
  </div>
  <div v-else role="group" :aria-labelledby="`${props.prefix}-discard-question`" class="flex flex-col gap-2" :data-testid="`${props.prefix}-discard-confirm`">
    <p :id="`${props.prefix}-discard-question`">{{ props.question }}</p>
    <div class="flex flex-wrap gap-2">
      <button type="button" class="obtn" :disabled="props.busy" :data-testid="`${props.prefix}-discard-yes`" @click="emit('confirm')">
        {{ props.yes }}
      </button>
      <button type="button" class="obtn" :disabled="props.busy" @click="asking = false">{{ props.no }}</button>
    </div>
  </div>
</template>

<style scoped>
.obtn:disabled { opacity: 0.55; cursor: not-allowed; }
</style>

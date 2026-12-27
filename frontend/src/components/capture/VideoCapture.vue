<script setup lang="ts">
import { IconArrowBackUp, IconFlag, IconUpload } from '@tabler/icons-vue'
import { ref } from 'vue'
import { useI18n } from 'vue-i18n'

// The video part of a capture made with the phone's own camera, shared by the Self-doc study (SPEC S4) and the
// table-mode teardown (SPEC S5): the upload while there is no video yet, then the player with the mark and undo
// buttons. The parent keeps what a mark means; this only says where in the video it falls (the player, handed back
// on `mark`, from which the parent also takes the still).
const props = defineProps<{
  prefix: string
  open: boolean
  hasVideo: boolean
  uploadOn: boolean
  types: string[]
  maxSize: string
  src: string
  busy: boolean
  canMark: boolean
  canUndo: boolean
  markLabel: string
  undoLabel: string
  playerLabel: string
  status: string
}>()
const emit = defineEmits<{ upload: [file: File], mark: [video: HTMLVideoElement], undo: [] }>()

const { t } = useI18n()
const file = ref<File | null>(null)
const video = ref<HTMLVideoElement | null>(null)

function mark() {
  if (video.value)
    emit('mark', video.value)
}
</script>

<template>
  <!-- Upload: the video recorded with the phone's own camera, from this device. -->
  <div v-if="props.open && !props.hasVideo && props.uploadOn" class="flex flex-wrap items-end gap-2">
    <label class="flex flex-col gap-1">
      <span class="text-label">{{ t('study.video', { size: props.maxSize }) }}</span>
      <input
        type="file"
        :accept="props.types.join(',')"
        :data-testid="`${props.prefix}-file`"
        @change="file = ($event.target as HTMLInputElement).files?.[0] ?? null"
      >
    </label>
    <button type="button" class="obtn" :disabled="props.busy || !file" :data-testid="`${props.prefix}-upload`" @click="file && emit('upload', file)">
      <IconUpload class="ic" aria-hidden="true" />{{ t('study.upload') }}
    </button>
  </div>

  <!-- Marking on playback. -->
  <div v-if="props.open && props.hasVideo" class="flex flex-col gap-2">
    <video ref="video" class="player" :src="props.src" controls playsinline preload="auto" muted :data-testid="`${props.prefix}-video`" :aria-label="props.playerLabel" />
    <p :data-testid="`${props.prefix}-marks`">{{ props.status }}</p>
    <div class="flex flex-wrap gap-2">
      <button type="button" class="obtn" :disabled="props.busy || !props.canMark" :data-testid="`${props.prefix}-mark`" @click="mark">
        <IconFlag class="ic" aria-hidden="true" />{{ props.markLabel }}
      </button>
      <button type="button" class="obtn" :disabled="props.busy || !props.canUndo" @click="emit('undo')">
        <IconArrowBackUp class="ic" aria-hidden="true" />{{ props.undoLabel }}
      </button>
    </div>
  </div>
</template>

<style scoped>
.player { width: 100%; max-width: 640px; background: var(--secondary); border-radius: var(--radius-md); }
.obtn:disabled { opacity: 0.55; cursor: not-allowed; }
</style>

<script setup lang="ts">
import type { Features, Operation, SelfDocStudy as Study, Session } from '@/lib/api'
import type { Rating } from '@/lib/study'
import { IconArrowBackUp, IconCircleCheck, IconFlag, IconTrash, IconUpload } from '@tabler/icons-vue'
import { computed, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { api, ApiError, mayApproveStudy } from '@/lib/api'
import { showExact } from '@/lib/steps'
import { captureStill } from '@/lib/still'
import { missingStills, RATINGS, sizeText, withCycleRating, withMark } from '@/lib/study'

// The line-mode Self-doc study (SPEC S4, AC5), from a version's view. The user picks a step of the version shown and
// starts a study of it, uploads the video recorded with the phone's own camera (kept on this install only, and off in
// demo mode, SPEC D1), plays it and marks each cycle start; the last mark ends the last cycle. Every mark also keeps a
// still, taken here from the video: the one ending the last cycle too, so a count raised later finds the next cycle's
// still there. The backend works out the readings, the spread check and the basic minutes (backend/app/studies.py) and
// saves them; the page shows its figures. Approval saves the next version with the step measured and deletes the
// video; the marks, ratings and stills stay. An open study may be discarded instead, after one question.
const props = defineProps<{ productKey: string, version: number, operations: Operation[], next: number }>()
const emit = defineEmits<{ saved: [version: number] }>()

const { t, locale } = useI18n()

const features = ref<Features | null>(null)
const session = ref<Session | null>(null)
const studies = ref<Study[]>([])
const current = ref<Study | null>(null)
const errors = ref<string[]>([])
const busy = ref(false)
const picked = ref('')
const file = ref<File | null>(null)
const video = ref<HTMLVideoElement | null>(null)
const approvedNow = ref<number | null>(null)
const discarding = ref(false)
const discardedNow = ref<number | null>(null)
// Bumped each time a still is taken, so its picture is fetched again.
const taken = ref(0)

const studiable = computed(() => props.operations.filter(op => op.method !== 'calculator'))
const exact = (text: string) => showExact(text, locale.value)
const ratingWords = Object.keys(RATINGS) as Rating[]
const open = computed(() => current.value?.status === 'open')
const maxSize = computed(() => sizeText(features.value?.max_video_bytes ?? 0))

function failed(error: unknown) {
  errors.value = error instanceof ApiError ? error.messages : [t('products.unreachable')]
}

async function run(work: () => Promise<void>) {
  if (busy.value)
    return
  busy.value = true
  errors.value = []
  try {
    await work()
  }
  catch (error) {
    failed(error)
  }
  finally {
    busy.value = false
  }
}

function keep(study: Study) {
  current.value = study
  const at = studies.value.findIndex(row => row.id === study.id)
  if (at === -1)
    studies.value = [study, ...studies.value]
  else
    studies.value.splice(at, 1, study)
}

const start = () => run(async () => {
  keep(await api.newStudy(props.productKey, props.version, picked.value))
  approvedNow.value = null
  discardedNow.value = null
})

const upload = () => run(async () => {
  if (file.value)
    keep(await api.uploadVideo(current.value!.id, file.value))
})

function marking(study: Study) {
  return { cycles: study.cycles, marks: study.marks, rating: study.rating, cycle_ratings: study.cycle_ratings }
}

// A mark at the video's current time, with its still, taken from the frame shown and numbered as the mark is.
const mark = () => run(async () => {
  const study = current.value!
  const element = video.value
  if (!element)
    return
  const marks = withMark(study.marks, element.currentTime, study.cycles)
  if (!marks) {
    errors.value = [t('study.notAfter')]
    return
  }
  const still = await captureStill(element)
  await api.markStudy(study.id, { ...marking(study), marks })
  const saved = await api.putStill(study.id, marks.length, still)
  taken.value += 1
  keep(saved)
})

const undo = () => run(async () => {
  const study = current.value!
  keep(await api.markStudy(study.id, { ...marking(study), marks: study.marks.slice(0, -1) }))
})

const rate = (rating: Rating) => run(async () => {
  keep(await api.markStudy(current.value!.id, { ...marking(current.value!), rating }))
})

const rateCycle = (cycle: number, value: string) => run(async () => {
  const study = current.value!
  const rating = value === '' ? null : value as Rating
  keep(await api.markStudy(study.id, { ...marking(study), cycle_ratings: withCycleRating(study.cycle_ratings, cycle, rating) }))
})

const moreCycles = (cycles: number) => run(async () => {
  keep(await api.markStudy(current.value!.id, { ...marking(current.value!), cycles }))
})

const approve = () => run(async () => {
  const answer = await api.approveStudy(current.value!.id, current.value!.spread?.wide === true)
  keep(answer.study)
  approvedNow.value = answer.version.sequence.version
  emit('saved', answer.version.sequence.version)
})

const noStill = computed(() => current.value ? missingStills(current.value.cycles, current.value.stills) : [])
const canApprove = computed(() => open.value && current.value!.complete && mayApproveStudy(session.value)
  && !noStill.value.length)
// Why the approve button is not offered on a fully marked open study, said on the page (the backend refuses both).
const approveWhy = computed(() => {
  if (!open.value || !current.value!.complete || canApprove.value)
    return null
  if (!mayApproveStudy(session.value))
    return t('study.approveOwner')
  return t('study.approveStills', { cycles: noStill.value.join(', ') })
})

const discard = () => run(async () => {
  const id = current.value!.id
  await api.discardStudy(id)
  studies.value = studies.value.filter(row => row.id !== id)
  current.value = null
  discarding.value = false
  discardedNow.value = id
})

function choose(row: Study) {
  current.value = row
  discarding.value = false
  discardedNow.value = null
}

onMounted(() => run(async () => {
  const [found, listed] = await Promise.all([api.features(), api.studies(props.productKey)])
  features.value = found
  studies.value = listed
  picked.value = studiable.value[0]?.op_id ?? ''
  try {
    session.value = await api.session()
  }
  catch {
    // No session read, no approve button; marking works as before.
  }
}))
</script>

<template>
  <section aria-labelledby="study-heading" class="study flex flex-col gap-4" data-testid="study-panel">
    <h4 id="study-heading" class="text-heading-compact">{{ t('study.heading') }}</h4>
    <p class="note">{{ t('study.lead') }}</p>
    <p v-if="errors.length" role="alert" class="text-destructive" data-testid="study-errors">{{ errors.join(' ') }}</p>

    <template v-if="features">
      <p v-if="!features.video_upload" data-testid="study-off">{{ t('study.off') }}</p>
      <div v-else-if="studiable.length" class="flex flex-wrap items-end gap-2">
        <label class="flex flex-col gap-1">
          <span class="text-label">{{ t('study.step') }}</span>
          <select v-model="picked" class="field" data-testid="study-step">
            <option v-for="op in studiable" :key="op.op_id" :value="op.op_id">{{ op.op_id }} · {{ op.operation }}</option>
          </select>
        </label>
        <button type="button" class="obtn" :disabled="busy || !picked" data-testid="study-start" @click="start">
          {{ t('study.start', { n: props.version }) }}
        </button>
      </div>
    </template>

    <p v-if="discardedNow !== null" role="status" data-testid="study-discarded">{{ t('study.discarded', { n: discardedNow }) }}</p>

    <div v-if="studies.length" class="relative overflow-x-auto">
      <table class="text-left" data-testid="study-list">
        <caption class="mb-1 text-left text-label">{{ t('study.list') }}</caption>
        <thead>
          <tr>
            <th scope="col">{{ t('study.number') }}</th>
            <th scope="col">{{ t('products.step') }}</th>
            <th scope="col">{{ t('study.status') }}</th>
            <th scope="col"><span class="sr-only">{{ t('study.openColumn') }}</span></th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="row in studies" :key="row.id" :data-study="row.id">
            <td class="num">{{ row.id }}</td>
            <td>{{ row.op_id }} · {{ row.operation }} · {{ t('products.versionN', { n: row.version }) }}</td>
            <td>{{ row.status === 'approved' ? t('study.approvedAs', { n: row.approved_version }) : t('study.openStatus') }}</td>
            <td>
              <button type="button" class="obtn" :aria-pressed="current?.id === row.id" :disabled="busy" @click="choose(row)">
                {{ t('study.openStudy', { n: row.id }) }}
              </button>
            </td>
          </tr>
        </tbody>
      </table>
    </div>

    <section v-if="current" :key="current.id" aria-labelledby="current-study" class="flex flex-col gap-4" data-testid="current-study">
      <h5 id="current-study" class="text-heading-compact">
        {{ t('study.title', { n: current.id, id: current.op_id, operation: current.operation, v: current.version }) }}
      </h5>
      <p v-if="current.status === 'approved'" role="status" data-testid="study-approved">
        {{ t(current.wide_spread ? 'study.approvedWide' : 'study.approved', { n: current.approved_version }) }}
      </p>

      <!-- Upload: the video recorded with the phone's own camera, from this device. -->
      <div v-if="open && !current.video && features?.video_upload" class="flex flex-wrap items-end gap-2">
        <label class="flex flex-col gap-1">
          <span class="text-label">{{ t('study.video', { size: maxSize }) }}</span>
          <input
            type="file"
            :accept="features.video_types.join(',')"
            data-testid="study-file"
            @change="file = ($event.target as HTMLInputElement).files?.[0] ?? null"
          >
        </label>
        <button type="button" class="obtn" :disabled="busy || !file" data-testid="study-upload" @click="upload">
          <IconUpload class="ic" aria-hidden="true" />{{ t('study.upload') }}
        </button>
      </div>

      <!-- Marking on playback. -->
      <div v-if="open && current.video" class="flex flex-col gap-2">
        <video ref="video" class="player" :src="api.videoUrl(current.id)" controls playsinline preload="auto" muted data-testid="study-video" :aria-label="t('study.player')" />
        <p data-testid="study-marks">{{ t('study.marks', { n: current.marks.length, m: current.marks_needed, cycles: current.cycles }) }}</p>
        <div class="flex flex-wrap gap-2">
          <button type="button" class="obtn" :disabled="busy || current.marks.length >= current.marks_needed" data-testid="study-mark" @click="mark">
            <IconFlag class="ic" aria-hidden="true" />{{ t('study.mark') }}
          </button>
          <button type="button" class="obtn" :disabled="busy || !current.marks.length" @click="undo">
            <IconArrowBackUp class="ic" aria-hidden="true" />{{ t('study.undo') }}
          </button>
        </div>
      </div>

      <!-- The rating, with its short guide in words. -->
      <fieldset class="flex flex-col gap-2">
        <legend class="mb-1 text-label">{{ t('study.rating') }}</legend>
        <div class="seg flex-wrap" role="group" :aria-label="t('study.rating')">
          <button
            v-for="word in ratingWords"
            :key="word"
            type="button"
            :aria-pressed="current.rating === word"
            :disabled="busy || !open"
            @click="rate(word)"
          >
            {{ t('study.ratingName', { word: t(`study.ratingWord.${word}`), n: RATINGS[word] }) }}
          </button>
        </div>
        <dl class="grid gap-1" data-testid="rating-guide">
          <template v-for="word in ratingWords" :key="word">
            <dt class="font-semibold">{{ t('study.ratingName', { word: t(`study.ratingWord.${word}`), n: RATINGS[word] }) }}</dt>
            <dd>{{ t(`study.ratingGuide.${word}`) }}</dd>
          </template>
        </dl>
      </fieldset>

      <div v-if="current.readings.length" class="relative overflow-x-auto">
        <table class="text-left" data-testid="study-readings">
          <caption class="mb-1 text-left text-label">{{ t('study.readings') }}</caption>
          <thead>
            <tr>
              <th scope="col" class="num">{{ t('study.cycle') }}</th>
              <th scope="col">{{ t('study.still') }}</th>
              <th scope="col" class="num">{{ t('study.seconds') }}</th>
              <th scope="col" class="num">{{ t('study.minutes') }}</th>
              <th scope="col">{{ t('study.cycleRating') }}</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="row in current.readings" :key="row.cycle" :data-cycle="row.cycle">
              <td class="num">{{ row.cycle }}</td>
              <td>
                <img v-if="current.stills.includes(row.cycle)" class="still" :src="api.stillUrl(current.id, row.cycle, taken)" :alt="t('study.stillOf', { n: row.cycle })">
              </td>
              <td class="num">{{ exact(row.seconds) }}</td>
              <td class="num">{{ exact(row.minutes) }}</td>
              <td>
                <select
                  class="field"
                  :aria-label="t('study.cycleRatingOf', { n: row.cycle })"
                  :value="current.cycle_ratings[String(row.cycle)] ?? ''"
                  :disabled="busy || !open"
                  @change="rateCycle(row.cycle, ($event.target as HTMLSelectElement).value)"
                >
                  <option value="">{{ t('study.asStudy', { n: RATINGS[current.rating] }) }}</option>
                  <option v-for="word in ratingWords" :key="word" :value="word">
                    {{ t('study.ratingName', { word: t(`study.ratingWord.${word}`), n: RATINGS[word] }) }}
                  </option>
                </select>
              </td>
            </tr>
          </tbody>
        </table>
      </div>

      <!-- The spread check and the basic minutes, once every cycle is marked: the backend's figures. -->
      <template v-if="current.spread && current.basic">
        <p class="math" data-testid="study-required">
          {{ t('study.requiredLine', { factor: current.spread.factor, n: current.spread.n, squares: exact(current.spread.sum_of_squares), sum: exact(current.spread.sum), required: exact(current.spread.required) }) }}
        </p>
        <p v-if="current.spread.wide" class="warn" role="status" data-testid="study-wide">
          {{ t('study.wide', { required: exact(current.spread.required), n: current.spread.n, confidence: current.spread.confidence_percent, accuracy: current.spread.accuracy_percent }) }}
        </p>
        <p v-else data-testid="study-even">
          {{ t('study.even', { required: exact(current.spread.required), n: current.spread.n, confidence: current.spread.confidence_percent, accuracy: current.spread.accuracy_percent }) }}
        </p>
        <p class="math" data-testid="study-rated-sum">{{ t('study.ratedSumLine', { sum: exact(current.basic.rated_sum) }) }}</p>
        <p class="math" data-testid="study-basic">{{ t('study.basicLine', { sum: exact(current.basic.rated_sum), n: current.basic.n, basic: exact(current.basic.basic_min) }) }}</p>
        <div v-if="open" class="flex flex-wrap gap-2">
          <button
            v-if="current.spread.wide && current.spread.offer_cycles"
            type="button"
            class="obtn"
            :disabled="busy"
            data-testid="study-more"
            @click="moreCycles(current.spread.offer_cycles)"
          >
            {{ t('study.more', { n: current.spread.offer_cycles }) }}
          </button>
          <button v-if="canApprove" type="button" class="obtn" :disabled="busy" data-testid="study-approve" @click="approve">
            <IconCircleCheck class="ic" aria-hidden="true" />{{ t(current.spread.wide ? 'study.approveWide' : 'study.approve', { n: props.next }) }}
          </button>
        </div>
        <p v-if="approveWhy" role="status" data-testid="study-approve-why">{{ approveWhy }}</p>
      </template>

      <!-- Discard: an open study removed with its video, marks, ratings and stills, after one question. -->
      <template v-if="open">
        <div v-if="!discarding">
          <button type="button" class="obtn" :disabled="busy" data-testid="study-discard" @click="discarding = true">
            <IconTrash class="ic" aria-hidden="true" />{{ t('study.discard') }}
          </button>
        </div>
        <div v-else role="group" aria-labelledby="discard-question" class="flex flex-col gap-2" data-testid="study-discard-confirm">
          <p id="discard-question">{{ t('study.discardConfirm', { n: current.id }) }}</p>
          <div class="flex flex-wrap gap-2">
            <button type="button" class="obtn" :disabled="busy" data-testid="study-discard-yes" @click="discard">
              {{ t('study.discardYes', { n: current.id }) }}
            </button>
            <button type="button" class="obtn" :disabled="busy" @click="discarding = false">{{ t('study.discardNo') }}</button>
          </div>
        </div>
      </template>
      <p v-if="approvedNow !== null && current.status === 'approved'" role="status" data-testid="study-saved">
        {{ t('study.saved', { n: approvedNow, id: current.op_id }) }}
      </p>
    </section>
  </section>
</template>

<style scoped>
.study { border: 1px solid var(--border); border-radius: var(--radius-md); padding: 16px; overflow-wrap: anywhere; }
th, td { padding: 6px 12px 6px 0; border-bottom: 1px solid var(--border); vertical-align: middle; }
th { font-weight: 600; color: var(--muted-foreground); }
.player { width: 100%; max-width: 640px; background: var(--secondary); border-radius: var(--radius-md); }
.still { width: 96px; height: auto; border-radius: 4px; }
.math { font-variant-numeric: tabular-nums; }
.warn { padding: 8px 12px; border-left: 4px solid var(--destructive); background: var(--secondary); border-radius: 0 8px 8px 0; }
.field { min-height: 44px; border: 1px solid var(--input); border-radius: var(--radius-md); background: var(--card); padding: 0 8px; max-width: 100%; }
fieldset { border: 0; padding: 0; margin: 0; min-width: 0; }
.obtn:disabled { opacity: 0.55; cursor: not-allowed; }
</style>

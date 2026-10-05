<script setup>
import { computed, ref } from 'vue'
import { useStore } from '../composables/useStore'
import Icon from './Icon.vue'

const props = defineProps({ job: { type: Object, required: true } })
const { cancel, retry, stop, start, pause, deleteJob } = useStore()
const confirmDel = ref(false)
function del() {
  if (!confirmDel.value) { confirmDel.value = true; setTimeout(() => { confirmDel.value = false }, 3000); return }
  deleteJob(props.job.id).catch(() => {})
}

const held = computed(() => props.job.status === 'held')
const paused = computed(() => props.job.status === 'paused')
const canPause = computed(() => !props.job.live && ['fetching', 'downloading'].includes(props.job.status))
const retrying = computed(() => props.job.retry > 0 && (running.value || props.job.status === 'queued'))
const running = computed(() => ['fetching', 'downloading', 'processing'].includes(props.job.status))
const streaming = computed(() => props.job.indeterminate && props.job.status === 'downloading')
const recording = computed(() => props.job.live && props.job.status === 'downloading')
const live = computed(() => running.value || props.job.status === 'queued')
const thumb = computed(() => props.job.video_id ? `https://i.ytimg.com/vi/${props.job.video_id}/mqdefault.jpg` : '')
const title = computed(() => props.job.title || props.job.url)
const badge = computed(() => ({
  held: ['On hold', 'bg-amber-100 text-amber-800'],
  paused: ['Paused', 'bg-amber-100 text-amber-800'],
  queued: ['Queued', 'bg-navy-100 text-navy-700'],
  fetching: ['Fetching', 'bg-navy-100 text-navy-700'],
  downloading: ['Downloading', 'bg-blue-100 text-blue-800'],
  processing: ['Processing', 'bg-indigo-100 text-indigo-800'],
  done: ['Completed', 'bg-emerald-100 text-emerald-800'],
  error: ['Failed', 'bg-red-100 text-red-800'],
  cancelled: ['Cancelled', 'bg-slate-200 text-slate-700'],
}[props.job.status]))
// Solid colors only: the unlayered .progress-stripes rule overrides any bg-gradient-* utility,
// which is why the fill used to be transparent (grey bar) while downloading.
const barColor = computed(() => ({
  error: 'bg-red-500', cancelled: 'bg-slate-400', paused: 'bg-amber-400',
}[props.job.status] || 'bg-emerald-500'))
const qLabel = computed(() => {
  const q = props.job.quality
  if (['mp3', 'm4a'].includes(props.job.format)) return q === 'best' ? 'Best' : `${q} kbps`
  return q === 'best' ? 'Best' : `${q}p`
})
</script>

<template>
  <article class="overflow-hidden rounded-2xl bg-white p-4 shadow-md shadow-navy-900/5 ring-1 ring-navy-900/5 transition hover:shadow-lg sm:p-5">
    <div class="flex gap-4">
      <div class="relative hidden aspect-video w-36 shrink-0 overflow-hidden rounded-xl bg-navy-900 sm:block">
        <img v-if="thumb" :src="thumb" alt="" loading="lazy" class="size-full object-cover" referrerpolicy="no-referrer" />
        <span v-if="job.duration" class="absolute right-1.5 bottom-1.5 rounded bg-navy-950/85 px-1.5 py-0.5 text-[11px] font-medium text-white">{{ job.duration }}</span>
      </div>

      <div class="min-w-0 flex-1">
        <div class="flex items-start justify-between gap-3">
          <div class="min-w-0">
            <h3 class="truncate text-sm font-semibold text-navy-950 sm:text-base" :title="title">{{ title }}</h3>
            <p class="mt-0.5 truncate text-xs text-navy-400">{{ job.uploader || job.url }}</p>
          </div>
          <span :class="['shrink-0 rounded-full px-2.5 py-1 text-xs font-semibold', badge[1]]">{{ badge[0] }}</span>
        </div>

        <div class="mt-2 flex flex-wrap items-center gap-1.5 text-xs">
          <span v-if="job.live" class="flex items-center gap-1 rounded-md bg-red-600 px-2 py-0.5 font-semibold text-white"><span :class="['size-1.5 rounded-full bg-white', recording && 'animate-pulse']"></span>LIVE</span>
          <span class="rounded-md bg-navy-900 px-2 py-0.5 font-semibold text-white uppercase">{{ job.format }}</span>
          <span class="rounded-md bg-navy-50 px-2 py-0.5 font-medium text-navy-700">{{ qLabel }}</span>
          <span v-if="retrying" class="rounded-md bg-amber-100 px-2 py-0.5 font-semibold text-amber-800" :title="`Automatic retry ${job.retry} of ${job.max_retries}`">Retry {{ job.retry }}/{{ job.max_retries }}</span>
          <span v-if="live || held || paused || job.status === 'error'" class="text-navy-500">· {{ job.stage }}</span>
        </div>

        <div class="mt-3">
          <div class="relative h-2.5 overflow-hidden rounded-full bg-navy-100" role="progressbar"
               :aria-valuenow="Math.round(job.percent)" aria-valuemin="0" aria-valuemax="100">
            <div :class="['relative h-full rounded-full transition-[width] duration-500 ease-out', barColor, running && 'progress-stripes animate-stripes']"
                 :style="{ width: (streaming ? 100 : job.status === 'queued' || held ? 0 : job.status === 'fetching' ? 4 : job.percent) + '%' }">
              <span v-if="running" class="absolute inset-0 animate-shimmer bg-gradient-to-r from-transparent via-white/40 to-transparent"></span>
            </div>
          </div>
          <div class="mt-1.5 flex flex-wrap items-center justify-between gap-x-4 gap-y-1 text-xs text-navy-500">
            <span v-if="streaming" :class="['font-semibold tabular-nums', job.live ? 'text-red-600' : 'text-navy-800']">{{ job.live ? '● REC' : 'Streaming' }} {{ job.elapsed }}</span>
            <span v-else class="font-semibold text-navy-800 tabular-nums">{{ job.percent.toFixed(1) }}%</span>
            <span v-if="streaming" class="flex flex-wrap gap-x-4 tabular-nums">
              <span v-if="job.size">{{ job.size }}</span>
              <span v-if="job.speed" class="flex items-center gap-1"><Icon name="bolt" class="size-3.5" />{{ job.speed }}</span>
            </span>
            <span v-else-if="job.status === 'downloading'" class="flex flex-wrap gap-x-4 tabular-nums">
              <span v-if="job.size">{{ job.size }}</span>
              <span v-if="job.speed" class="flex items-center gap-1"><Icon name="bolt" class="size-3.5" />{{ job.speed }}</span>
              <span v-if="job.eta" class="flex items-center gap-1"><Icon name="clock" class="size-3.5" />{{ job.eta }}</span>
            </span>
            <span v-else-if="job.status === 'error'" class="min-w-0 truncate text-red-600" :title="job.error">{{ job.error }}</span>
          </div>
        </div>
      </div>
    </div>

    <div v-if="live || held || paused || ['error', 'cancelled'].includes(job.status)" class="mt-3 flex justify-end gap-2">
      <button v-if="canPause" type="button" @click="pause(job.id).catch(() => {})"
              class="inline-flex items-center gap-1.5 rounded-lg border border-navy-100 px-3 py-1.5 text-xs font-semibold text-navy-700 transition hover:border-amber-300 hover:bg-amber-50 hover:text-amber-800">
        <Icon name="pause" class="size-4" /> Pause
      </button>
      <button v-if="recording" type="button" @click="stop(job.id)"
              class="inline-flex items-center gap-1.5 rounded-lg bg-red-600 px-3 py-1.5 text-xs font-semibold text-white transition hover:bg-red-700">
        <Icon name="stop" class="size-4" /> Stop &amp; save
      </button>
      <button v-if="live" type="button" @click="cancel(job.id)"
              class="inline-flex items-center gap-1.5 rounded-lg border border-navy-100 px-3 py-1.5 text-xs font-semibold text-navy-700 transition hover:border-red-300 hover:bg-red-50 hover:text-red-700">
        <Icon name="x" class="size-4" /> Cancel
      </button>
      <template v-if="!live">
        <button type="button" @click="del"
                :class="['inline-flex items-center gap-1.5 rounded-lg border px-3 py-1.5 text-xs font-semibold transition', confirmDel ? 'border-red-600 bg-red-600 text-white' : 'border-navy-100 text-navy-700 hover:border-red-300 hover:bg-red-50 hover:text-red-700']"
                title="Remove this download and its partial files">
          <Icon name="trash" class="size-4" /> {{ confirmDel ? 'Confirm delete?' : 'Delete' }}
        </button>
        <button v-if="held || paused" type="button" @click="start(job.id)"
                class="inline-flex items-center gap-1.5 rounded-lg bg-navy-800 px-3 py-1.5 text-xs font-semibold text-white transition hover:bg-navy-700">
          <Icon name="play" class="size-4" /> {{ paused ? 'Resume' : 'Start' }}
        </button>
        <button v-else type="button" @click="retry(job.id)"
                class="inline-flex items-center gap-1.5 rounded-lg bg-navy-800 px-3 py-1.5 text-xs font-semibold text-white transition hover:bg-navy-700">
          <Icon name="retry" class="size-4" /> Resume
        </button>
      </template>
    </div>
  </article>
</template>

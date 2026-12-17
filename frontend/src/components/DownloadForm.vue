<script setup>
import { computed, ref, watch } from 'vue'
import { useStore, toast, loadPrefs, savePrefs } from '../composables/useStore'
import { FORMATS, VIDEO_QUALITIES, AUDIO_QUALITIES, LIVE_INFO, cleanUrl, formatBytes, formatDuration } from '../utils'
import Icon from './Icon.vue'

const { preview, createJobs, jobs, files, info, loadInfo } = useStore()
const step = ref(1)              // 1 = add links, 2 = review & confirm
const urls = ref('')
const items = ref([])

// ---- remembered choices (localStorage) ----
const prefs = loadPrefs()
const format = ref(FORMATS.some((f) => f.value === prefs.format) ? prefs.format : 'mp4')
const audioFmt = ['mp3', 'm4a'].includes(format.value)
const quality = ref((audioFmt ? AUDIO_QUALITIES : VIDEO_QUALITIES).some((q) => q.value === prefs.quality) ? prefs.quality : 'best')
const embed = ref(prefs.embed !== false)                 // tags + chapters + cover art (default on)
const subsOn = ref(prefs.subsOn === true)
const subsLangs = ref(typeof prefs.subsLangs === 'string' && /^[A-Za-z0-9*.,_-]{1,60}$/.test(prefs.subsLangs) ? prefs.subsLangs : 'en.*,fr.*')
const loading = ref(false)
const busy = ref(false)

const isAudio = computed(() => ['mp3', 'm4a'].includes(format.value))
watch(isAudio, () => { quality.value = 'best'; savePrefs({ quality: 'best' }) })
// Quality is saved only when the user picks it (an automatic fallback for a low-res video must not overwrite it).
watch([format, embed, subsOn, subsLangs], () => {
  savePrefs({ format: format.value, embed: embed.value, subsOn: subsOn.value, subsLangs: subsLangs.value })
})

const QUALITY_HINT = {
  video: 'Best = the highest resolution available (then the highest frame rate). Expect the largest files.',
  audio: 'Best = the highest audio quality available (variable bitrate, about 245 kbps for MP3). YouTube audio is only ~128–160 kbps at the source, so 192 kbps is usually enough.',
}
const qualityHint = computed(() => (quality.value === 'best' ? (isAudio.value ? QUALITY_HINT.audio : QUALITY_HINT.video) : ''))
const subsValid = computed(() => /^[A-Za-z0-9*.,_-]{1,60}$/.test(subsLangs.value.trim()))

// ---- duplicate detection: same video already in the library or being downloaded ----
const ACTIVE = ['held', 'paused', 'queued', 'fetching', 'downloading', 'processing']
function duplicate(i) {
  if (!i.ok || !i.id) return ''
  const f = files.value.find((x) => x.video_id === i.id)
  if (f) return `Already in your library: ${f.name}`
  if (jobs.value.some((j) => j.video_id === i.id && ACTIVE.includes(j.status))) return 'Already in the download list'
  return ''
}

const cleaned = ref(0)   // how many links were shortened by the last paste
const list = computed(() => [...new Set(urls.value.split('\n').map((u) => cleanUrl(u)).filter(Boolean))])

// On paste: strip tracking/time parameters right away so the user sees the clean link.
function onPaste(e) {
  const text = e.clipboardData?.getData('text')
  if (!text) return
  e.preventDefault()
  const lines = text.split(/\r?\n/).map((l) => l.trim()).filter(Boolean)
  const out = lines.map(cleanUrl)
  cleaned.value = out.filter((u, i) => u !== lines[i]).length
  const ta = e.target
  ta.setRangeText(out.join('\n'), ta.selectionStart, ta.selectionEnd, 'end')
  urls.value = ta.value
}
const YT = /^https?:\/\/(www\.|m\.|music\.)?(youtube\.com|youtu\.be)\/\S+$/
const invalid = computed(() => list.value.filter((u) => !YT.test(u)))
const canFetch = computed(() => list.value.length && list.value.length <= 10 && !invalid.value.length && !loading.value)

const okItems = computed(() => items.value.filter((i) => i.ok))
const maxHeight = computed(() => Math.max(0, ...okItems.value.flatMap((i) => i.heights.map((h) => h.height))))
const qualities = computed(() => {
  if (isAudio.value) return AUDIO_QUALITIES
  return VIDEO_QUALITIES.filter((q) => q.value === 'best' || !maxHeight.value || Number(q.value) <= maxHeight.value)
})
watch(qualities, (q) => { if (!q.some((x) => x.value === quality.value)) quality.value = 'best' })

const maxMinutes = ref(String(prefs.maxMinutes ?? 60))   // live recordings stop by themselves; 0 = no limit
const startTime = ref('')   // optional, Paris time; empty = start now
const endTime = ref('')     // optional, Paris time; empty = use the duration below
const hasLive = computed(() => okItems.value.some((i) => liveMode(i)))
watch(maxMinutes, (v) => savePrefs({ maxMinutes: Number(v) }))

function liveMode(i) {
  if (i.live_status === 'is_live') return 'record'
  if (i.live_status === 'is_upcoming') return 'wait'
  return null
}

function estimate(i) {
  if (!i.ok || liveMode(i)) return 0
  if (isAudio.value) {
    const kbps = quality.value === 'best' ? 245 : Number(quality.value)
    return (i.duration * kbps * 1000) / 8
  }
  const limit = quality.value === 'best' ? Infinity : Number(quality.value)
  const h = i.heights.find((x) => x.height <= limit) || i.heights[i.heights.length - 1]
  if (!h) return 0
  // MP4 prefers H.264/AV1 + AAC, MKV takes the best codecs (usually AV1/VP9 + Opus): sizes differ.
  const mkv = format.value === 'mkv'
  const video = (mkv ? h.size_mkv : h.size_mp4) || h.size
  const audio = (mkv ? i.audio_size_mkv : i.audio_size_mp4) || i.audio_size
  return video + audio
}
const total = computed(() => okItems.value.reduce((n, i) => n + estimate(i), 0))
const diskWarning = computed(() => {
  const free = info.value?.free_bytes
  if (!free || !total.value) return ''
  // Video downloads need the streams plus the merged result; keep the same 2 GiB floor as the server.
  const need = total.value * (isAudio.value ? 1 : 2) + 2 * 1024 ** 3
  return need > free
    ? `Estimated ${formatBytes(need)} of temporary disk space is needed, but only ${formatBytes(free)} is free. The server will refuse or stop the download if space runs out.`
    : ''
})

async function fetchInfo() {
  if (!canFetch.value) return
  loading.value = true
  try {
    const [previews] = await Promise.all([preview(list.value), loadInfo()])
    items.value = previews
    step.value = 2
  } catch (e) {
    toast(e.message, 'error')
  } finally {
    loading.value = false
  }
}

function remove(url) { items.value = items.value.filter((i) => i.url !== url) }
function back() { step.value = 1 }

async function confirm(hold = false) {
  if (!okItems.value.length || busy.value) return
  busy.value = true
  try {
    await createJobs(okItems.value.map((i) => ({
      url: i.url, live_mode: liveMode(i), title: i.title, uploader: i.uploader, duration: i.duration_string || '',
    })), format.value, quality.value, hold, {
      embed: embed.value,
      maxMinutes: hasLive.value ? Number(maxMinutes.value) : 0,
      startTime: hasLive.value ? startTime.value : '',
      endTime: hasLive.value ? endTime.value : '',
      subs: subsOn.value && !isAudio.value && subsValid.value ? subsLangs.value.trim() : '',
    })
    urls.value = ''; items.value = []; step.value = 1
  } catch (e) {
    toast(e.message, 'error')
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <div class="animate-float-in rounded-2xl bg-white shadow-xl shadow-navy-900/5 ring-1 ring-navy-900/5">
    <!-- stepper -->
    <ol class="flex items-center gap-3 border-b border-navy-50 px-5 py-4 text-sm sm:px-7" aria-label="Steps">
      <li v-for="(label, n) in ['Add links', 'Review & confirm']" :key="label" class="flex items-center gap-2">
        <span :class="['grid size-6 place-items-center rounded-full text-xs font-bold transition-colors', step > n ? 'bg-emerald-500 text-white' : step === n + 1 ? 'bg-navy-800 text-white' : 'bg-navy-100 text-navy-400']">
          <Icon v-if="step > n + 1" name="check" class="size-3.5" /><template v-else>{{ n + 1 }}</template>
        </span>
        <span :class="step === n + 1 ? 'font-semibold text-navy-900' : 'text-navy-400'">{{ label }}</span>
        <span v-if="n === 0" class="mx-1 h-px w-8 bg-navy-100 sm:w-14"></span>
      </li>
    </ol>

    <Transition name="fade" mode="out-in">
      <!-- STEP 1 -->
      <form v-if="step === 1" key="s1" class="p-5 sm:p-7" @submit.prevent="fetchInfo">
        <label for="urls" class="mb-2 flex items-center gap-2 text-sm font-semibold text-navy-900">
          <Icon name="link" class="size-4 text-navy-500" /> YouTube links
          <span class="font-normal text-navy-400">— one per line (max 10) · <kbd class="rounded border border-navy-200 bg-navy-50 px-1 text-[11px]">Ctrl/⌘ + Enter</kbd> to fetch</span>
        </label>
        <textarea id="urls" v-model="urls" rows="3" spellcheck="false" @paste="onPaste" @input="cleaned = 0"
                  @keydown.ctrl.enter.prevent="fetchInfo" @keydown.meta.enter.prevent="fetchInfo"
                  placeholder="https://www.youtube.com/watch?v=…   (videos, live streams and live replays)"
                  :aria-invalid="invalid.length > 0"
                  class="w-full resize-y rounded-xl border border-navy-100 bg-navy-50/50 px-4 py-3 text-sm text-navy-950 placeholder:text-navy-300 transition focus:border-navy-500 focus:bg-white focus:ring-4 focus:ring-navy-500/15 focus:outline-none aria-invalid:border-red-400 aria-invalid:ring-red-400/15"></textarea>
        <p v-if="invalid.length" class="mt-1.5 text-xs text-red-600">Not a valid YouTube URL: {{ invalid[0] }}</p>
        <p v-else-if="cleaned" class="mt-1.5 flex items-center gap-1.5 text-xs text-emerald-700" role="status">
          <Icon name="check" class="size-3.5" /> Cleaned {{ cleaned }} link{{ cleaned > 1 ? 's' : '' }}: tracking and time parameters removed.
        </p>
        <div class="mt-5 flex justify-end">
          <button type="submit" :disabled="!canFetch"
                  class="inline-flex items-center justify-center gap-2 rounded-xl bg-navy-800 px-6 py-3 text-sm font-semibold text-white shadow-lg shadow-navy-900/25 transition hover:-translate-y-0.5 hover:bg-navy-700 disabled:translate-y-0 disabled:cursor-not-allowed disabled:bg-navy-200 disabled:shadow-none">
            <span v-if="loading" class="size-4 animate-spin rounded-full border-2 border-white/40 border-t-white"></span>
            <Icon v-else name="link" class="size-5" />
            {{ loading ? 'Fetching info…' : 'Fetch info' }}
          </button>
        </div>
        <div v-if="loading" class="mt-5 space-y-3" aria-hidden="true">
          <div v-for="n in Math.min(list.length, 3)" :key="n" class="flex animate-pulse gap-4">
            <div class="aspect-video w-40 rounded-xl bg-navy-100"></div>
            <div class="flex-1 space-y-2 py-2"><div class="h-4 w-3/4 rounded bg-navy-100"></div><div class="h-3 w-1/3 rounded bg-navy-50"></div></div>
          </div>
        </div>
      </form>

      <!-- STEP 2 -->
      <div v-else key="s2" class="p-5 sm:p-7">
        <ul class="space-y-3">
          <TransitionGroup name="list">
            <li v-for="i in items" :key="i.url"
                :class="['flex gap-4 rounded-xl p-3 ring-1', i.ok ? 'bg-navy-50/50 ring-navy-100' : 'bg-red-50 ring-red-200']">
              <div class="relative aspect-video w-28 shrink-0 overflow-hidden rounded-lg bg-navy-900 sm:w-44">
                <img v-if="i.ok" :src="`https://i.ytimg.com/vi/${i.id}/mqdefault.jpg`" alt="" class="size-full object-cover" referrerpolicy="no-referrer" />
                <Icon v-else name="alert" class="absolute inset-0 m-auto size-8 text-red-300" />
                <span v-if="i.ok && i.duration" class="absolute right-1 bottom-1 rounded bg-navy-950/85 px-1.5 py-0.5 text-[11px] font-medium text-white">{{ i.duration_string || formatDuration(i.duration) }}</span>
                <span v-if="i.live_status === 'is_live'" class="absolute top-1 left-1 flex items-center gap-1 rounded bg-red-600 px-1.5 py-0.5 text-[10px] font-bold text-white"><span class="size-1.5 animate-pulse rounded-full bg-white"></span>LIVE</span>
              </div>
              <div class="min-w-0 flex-1">
                <template v-if="i.ok">
                  <h3 class="line-clamp-2 text-sm font-semibold text-navy-950 sm:text-base">{{ i.title }}</h3>
                  <p class="mt-0.5 truncate text-xs text-navy-500">{{ i.uploader }}<template v-if="i.view_count"> · {{ i.view_count.toLocaleString() }} views</template></p>
                  <div class="mt-2 flex flex-wrap items-center gap-2 text-xs">
                    <span v-if="LIVE_INFO[i.live_status]" :class="['rounded-full px-2 py-0.5 font-semibold', LIVE_INFO[i.live_status].cls]">{{ LIVE_INFO[i.live_status].label }}</span>
                    <span v-if="i.heights.length" class="rounded-full bg-navy-100 px-2 py-0.5 font-medium text-navy-700">up to {{ i.heights[0].height }}p</span>
                    <span v-if="estimate(i)" class="font-medium text-navy-700">≈ {{ formatBytes(estimate(i)) }}</span>
                  </div>
                  <p v-if="LIVE_INFO[i.live_status]" class="mt-1.5 text-xs text-navy-500">{{ LIVE_INFO[i.live_status].hint }}</p>
                  <p v-if="duplicate(i)" class="mt-1.5 flex items-start gap-1.5 text-xs font-medium text-amber-700" role="status">
                    <Icon name="alert" class="mt-px size-3.5 shrink-0" /><span class="break-all">{{ duplicate(i) }}. You can still download it again.</span>
                  </p>
                </template>
                <template v-else>
                  <h3 class="text-sm font-semibold text-red-700">Can’t download this link</h3>
                  <p class="mt-0.5 text-xs break-all text-red-600">{{ i.error }}</p>
                  <p class="mt-1 truncate text-xs text-navy-400">{{ i.url }}</p>
                </template>
              </div>
              <button type="button" class="grid size-8 shrink-0 place-items-center rounded-lg text-navy-400 transition hover:bg-white hover:text-red-600" :aria-label="`Remove ${i.title || i.url}`" @click="remove(i.url)">
                <Icon name="x" class="size-4" />
              </button>
            </li>
          </TransitionGroup>
        </ul>

        <template v-if="okItems.length">
          <fieldset class="mt-6">
            <legend class="mb-2 text-sm font-semibold text-navy-900">Output format</legend>
            <div class="grid grid-cols-2 gap-3 sm:grid-cols-4">
              <label v-for="f in FORMATS" :key="f.value" class="cursor-pointer">
                <input v-model="format" type="radio" name="format" :value="f.value" class="peer sr-only" />
                <div class="flex items-center gap-3 rounded-xl border border-navy-100 bg-white p-3 transition hover:border-navy-300 hover:shadow-md peer-checked:border-navy-600 peer-checked:bg-navy-900 peer-checked:text-white peer-checked:shadow-lg peer-checked:shadow-navy-900/25 peer-focus-visible:ring-4 peer-focus-visible:ring-navy-500/30">
                  <Icon :name="f.kind" class="size-6 shrink-0 opacity-80" />
                  <div class="leading-tight"><div class="text-sm font-semibold">{{ f.label }}</div><div class="text-xs opacity-60">{{ f.sub }}</div></div>
                </div>
              </label>
            </div>
          </fieldset>

          <fieldset class="mt-6">
            <legend class="mb-2 text-sm font-semibold text-navy-900">{{ isAudio ? 'Audio bitrate' : 'Video quality' }}</legend>
            <div class="flex flex-wrap gap-2">
              <label v-for="q in qualities" :key="q.value" class="cursor-pointer">
                <input v-model="quality" type="radio" name="quality" :value="q.value" class="peer sr-only" @change="savePrefs({ quality: q.value })" />
                <span :title="q.value === 'best' ? (isAudio ? QUALITY_HINT.audio : QUALITY_HINT.video) : ''" class="inline-block rounded-full border border-navy-100 px-4 py-1.5 text-sm font-medium text-navy-700 transition hover:border-navy-400 hover:bg-navy-50 peer-checked:border-navy-700 peer-checked:bg-navy-700 peer-checked:text-white peer-focus-visible:ring-4 peer-focus-visible:ring-navy-500/30">{{ q.label }}</span>
              </label>
            </div>
            <p v-if="qualityHint" class="mt-2 text-xs text-navy-500">{{ qualityHint }}</p>
          </fieldset>

          <fieldset class="mt-6">
            <legend class="mb-2 text-sm font-semibold text-navy-900">Options</legend>
            <div v-if="hasLive" class="mb-4 rounded-xl bg-navy-50/60 p-3">
              <p class="text-sm font-medium text-navy-800">Live: record only this window <span class="font-normal text-navy-400">(Paris time, CET/CEST)</span></p>
              <div class="mt-2 flex flex-wrap items-end gap-4">
                <div>
                  <label for="live-start" class="text-xs font-medium text-navy-600">Start</label>
                  <input id="live-start" v-model="startTime" type="time"
                         class="mt-1 block rounded-lg border border-navy-100 px-3 py-1.5 text-sm focus:border-navy-500 focus:ring-4 focus:ring-navy-500/15 focus:outline-none" />
                </div>
                <div>
                  <label for="live-end" class="text-xs font-medium text-navy-600">End</label>
                  <input id="live-end" v-model="endTime" type="time"
                         class="mt-1 block rounded-lg border border-navy-100 px-3 py-1.5 text-sm focus:border-navy-500 focus:ring-4 focus:ring-navy-500/15 focus:outline-none" />
                </div>
                <div v-if="!endTime">
                  <label for="max-minutes" class="text-xs font-medium text-navy-600">or stop after</label>
                  <select id="max-minutes" v-model="maxMinutes"
                          class="mt-1 block rounded-lg border border-navy-100 px-3 py-1.5 text-sm focus:border-navy-500 focus:ring-4 focus:ring-navy-500/15 focus:outline-none">
                    <option value="15">15 minutes</option>
                    <option value="30">30 minutes</option>
                    <option value="60">1 hour</option>
                    <option value="120">2 hours</option>
                    <option value="240">4 hours</option>
                    <option value="0">No limit</option>
                  </select>
                </div>
              </div>
              <p class="mt-2 text-xs text-navy-400">Leave Start empty to record from now. A later Start waits, then records; a Start already passed means now (past parts of a live cannot be fetched). An End earlier than the start is the next day. Saved automatically.</p>
            </div>
            <label class="flex cursor-pointer items-start gap-2.5 text-sm text-navy-800">
              <input v-model="embed" type="checkbox" class="mt-0.5 size-4 accent-navy-700" />
              <span>Embed metadata, thumbnail and chapters
                <span class="block text-xs text-navy-400">Title, artist and cover art are written into the file. Adds one extra ffmpeg pass (a few minutes for very large files).</span>
              </span>
            </label>
            <div v-if="!isAudio" class="mt-3">
              <label class="flex cursor-pointer items-start gap-2.5 text-sm text-navy-800">
                <input v-model="subsOn" type="checkbox" class="mt-0.5 size-4 accent-navy-700" />
                <span>Embed subtitles
                  <span class="block text-xs text-navy-400">Only subtitles that exist for the video are added (none is not an error).</span>
                </span>
              </label>
              <div v-if="subsOn" class="mt-2 ml-6">
                <label for="subs-langs" class="text-xs font-medium text-navy-600">Languages (comma separated, <code>*</code> allowed)</label>
                <input id="subs-langs" v-model="subsLangs" type="text" spellcheck="false" maxlength="60" :aria-invalid="!subsValid"
                       class="mt-1 block w-full max-w-xs rounded-lg border border-navy-100 px-3 py-1.5 font-mono text-sm focus:border-navy-500 focus:ring-4 focus:ring-navy-500/15 focus:outline-none aria-invalid:border-red-400" />
                <p v-if="!subsValid" class="mt-1 text-xs text-red-600">Use letters, digits and , . * - _ only (example: en.*,fr.*).</p>
              </div>
            </div>
            <p v-if="hasLive" class="mt-3 text-xs text-navy-400">Live recordings are saved as captured; metadata and subtitle embedding applies only to regular videos in the batch.</p>
          </fieldset>
        </template>

        <p v-if="diskWarning" class="mt-5 flex items-start gap-2 rounded-xl bg-amber-50 px-4 py-3 text-xs font-medium text-amber-800" role="alert">
          <Icon name="alert" class="mt-px size-4 shrink-0" />{{ diskWarning }}
        </p>

        <div class="mt-7 flex flex-col-reverse items-stretch justify-between gap-3 sm:flex-row sm:items-center">
          <button type="button" class="inline-flex items-center justify-center gap-1.5 rounded-xl px-4 py-3 text-sm font-semibold text-navy-600 transition hover:bg-navy-50" @click="back">
            <Icon name="back" class="size-4" /> Edit links
          </button>
          <div class="flex flex-col items-stretch gap-3 sm:flex-row sm:items-center">
            <p v-if="total" class="text-sm text-navy-500">
              Estimated total <strong class="text-navy-900">≈ {{ formatBytes(total) }}</strong>
              <span v-if="info?.free_bytes" class="block text-xs text-navy-400">{{ formatBytes(info.free_bytes) }} free on disk</span>
            </p>
            <button type="button" :disabled="!okItems.length || busy" @click="confirm(true)"
                    title="Add to the In progress list without starting the download"
                    class="inline-flex items-center justify-center gap-2 rounded-xl border border-navy-200 bg-white px-6 py-3 text-sm font-semibold text-navy-800 transition hover:border-navy-400 hover:bg-navy-50 disabled:cursor-not-allowed disabled:border-navy-100 disabled:text-navy-300 disabled:hover:bg-white">
              <Icon name="clock" class="size-5" />
              {{ okItems.length > 1 ? `Add ${okItems.length} to queue` : 'Add to queue' }}
            </button>
            <button type="button" :disabled="!okItems.length || busy" @click="confirm(false)"
                    class="group inline-flex items-center justify-center gap-2 rounded-xl bg-navy-800 px-6 py-3 text-sm font-semibold text-white shadow-lg shadow-navy-900/25 transition hover:-translate-y-0.5 hover:bg-navy-700 disabled:translate-y-0 disabled:cursor-not-allowed disabled:bg-navy-200 disabled:shadow-none">
              <Icon name="download" class="size-5 transition group-hover:translate-y-0.5" />
              {{ busy ? 'Queuing…' : okItems.length > 1 ? `Confirm & download ${okItems.length} videos` : 'Confirm & download' }}
            </button>
          </div>
        </div>
      </div>
    </Transition>
  </div>
</template>

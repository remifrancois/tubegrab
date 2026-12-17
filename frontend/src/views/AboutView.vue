<script setup>
import { onMounted } from 'vue'
import Icon from '../components/Icon.vue'
import { useStore } from '../composables/useStore'
import { formatBytes } from '../utils'

const { info, loadInfo } = useStore()
onMounted(loadInfo)

const formats = [
  { name: 'MP4', icon: 'video', kind: 'Video + audio', size: '1080p: ~1.5–3 GB', text: 'Most compatible container. Plays on Mac, iPhone, TVs, browsers and video editors.' },
  { name: 'MKV', icon: 'video', kind: 'Video + audio', size: '1080p: ~1–2.2 GB', text: 'Flexible container that keeps the best available codecs. Includes audio, like MP4.' },
  { name: 'MP3', icon: 'audio', kind: 'Audio only', size: '192 kbps: ~86 MB', text: 'Universal audio format, plays on virtually any device.' },
  { name: 'M4A', icon: 'audio', kind: 'Audio only', size: '192 kbps: ~86 MB', text: 'AAC audio in an MP4 container. Good quality at small sizes, native on Apple devices.' },
]

// Rough estimates for 1 hour of video (video + audio), 30 fps.
const videoSizes = [
  ['4K · 2160p', '~6–12 GB', '~5–10 GB'],
  ['1440p', '~3–6 GB', '~2.5–5 GB'],
  ['1080p', '~1.5–3 GB', '~1–2.2 GB'],
  ['720p', '~0.9–1.5 GB', '~0.6–1.1 GB'],
  ['480p', '~0.5–0.8 GB', '~0.3–0.6 GB'],
  ['360p', '~0.3–0.5 GB', '~0.2–0.4 GB'],
]

// Audio bitrate -> size for 1 hour (kbps × 3600 s ÷ 8).
const audioSizes = [
  ['Best', '~110 MB (VBR, ≈245 kbps)', '~60–130 MB'],
  ['320 kbps', '~144 MB', '~144 MB'],
  ['192 kbps', '~86 MB', '~86 MB'],
  ['128 kbps', '~58 MB', '~58 MB'],
]

const rows = [
  ['Audio', 'Yes', 'Yes'],
  ['Compatibility', 'Almost everywhere: phones, TVs, browsers, QuickTime, iMovie, Final Cut', 'VLC, IINA and most modern players. Not native in QuickTime, iOS, some TVs and editors'],
  ['Codecs', 'Limited (typically H.264 + AAC)', 'Almost any (e.g. VP9 / AV1 + Opus)'],
  ['Quality', 'May be capped or re-encoded', 'Original stream quality, often higher resolution and better compression'],
  ['Extras', 'Fewer supported', 'Multiple audio tracks, multiple subtitles, chapters, attachments'],
]
</script>

<template>
  <main class="mx-auto max-w-6xl px-4 py-8 sm:px-6">
    <div class="mb-6">
      <h1 class="text-2xl font-bold tracking-tight text-navy-900">About</h1>
      <p class="text-sm text-navy-400">Which output format should you pick?</p>
    </div>

    <section class="mb-8 rounded-2xl bg-white p-5 shadow-sm ring-1 ring-navy-100" aria-label="System information">
      <h2 class="mb-3 text-lg font-semibold text-navy-900">System</h2>
      <dl class="grid gap-3 text-sm sm:grid-cols-3">
        <div>
          <dt class="text-xs font-medium text-navy-400">yt-dlp</dt>
          <dd class="font-mono text-navy-800">{{ info?.ytdlp ? (info.ytdlp_version || 'version unavailable') : 'Not installed' }}</dd>
        </div>
        <div>
          <dt class="text-xs font-medium text-navy-400">Free disk space</dt>
          <dd class="text-navy-800">{{ info?.free_bytes ? formatBytes(info.free_bytes) : '—' }}</dd>
        </div>
        <div>
          <dt class="text-xs font-medium text-navy-400">Downloads folder</dt>
          <dd class="break-all text-navy-800">{{ info?.dir || '—' }}</dd>
        </div>
      </dl>
    </section>

    <section class="mb-8 grid gap-4 sm:grid-cols-2 lg:grid-cols-4" aria-label="Output formats">
      <article v-for="f in formats" :key="f.name" class="rounded-2xl bg-white p-5 shadow-sm ring-1 ring-navy-100">
        <div class="mb-3 flex items-center gap-3">
          <span class="grid size-10 place-items-center rounded-xl bg-navy-50 text-navy-700">
            <Icon :name="f.icon" class="size-5" />
          </span>
          <div>
            <h2 class="font-semibold text-navy-900">{{ f.name }}</h2>
            <p class="text-xs text-navy-400">{{ f.kind }}</p>
          </div>
        </div>
        <p class="text-sm text-navy-700">{{ f.text }}</p>
        <p class="mt-3 text-xs font-medium text-navy-500">1 h ≈ {{ f.size }}</p>
      </article>
    </section>

    <section class="mb-8 rounded-2xl bg-white p-5 shadow-sm ring-1 ring-navy-100">
      <h2 class="mb-1 text-lg font-semibold text-navy-900">Does MKV have audio?</h2>
      <p class="text-sm text-navy-700">
        Yes. MP4 and MKV are both containers that hold video and audio together. The “Best codecs” label on MKV
        means the original streams are kept without re-encoding; audio is included.
      </p>
    </section>

    <section class="overflow-x-auto rounded-2xl bg-white shadow-sm ring-1 ring-navy-100" aria-label="MP4 vs MKV">
      <table class="w-full text-left text-sm">
        <caption class="px-5 pt-5 pb-2 text-left text-lg font-semibold text-navy-900">MP4 vs MKV</caption>
        <thead>
          <tr class="border-b border-navy-100 text-navy-400">
            <th scope="col" class="px-5 py-3 font-medium"></th>
            <th scope="col" class="px-5 py-3 font-medium">MP4</th>
            <th scope="col" class="px-5 py-3 font-medium">MKV</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="r in rows" :key="r[0]" class="border-b border-navy-100 last:border-0 align-top">
            <th scope="row" class="px-5 py-3 font-semibold text-navy-900">{{ r[0] }}</th>
            <td class="px-5 py-3 text-navy-700">{{ r[1] }}</td>
            <td class="px-5 py-3 text-navy-700">{{ r[2] }}</td>
          </tr>
        </tbody>
      </table>
    </section>

    <section class="mt-8 overflow-x-auto rounded-2xl bg-white shadow-sm ring-1 ring-navy-100" aria-label="Estimated video size per hour">
      <table class="w-full text-left text-sm">
        <caption class="px-5 pt-5 pb-2 text-left text-lg font-semibold text-navy-900">Estimated size of 1 hour of video</caption>
        <thead>
          <tr class="border-b border-navy-100 text-navy-400">
            <th scope="col" class="px-5 py-3 font-medium">Quality</th>
            <th scope="col" class="px-5 py-3 font-medium">MP4</th>
            <th scope="col" class="px-5 py-3 font-medium">MKV</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="r in videoSizes" :key="r[0]" class="border-b border-navy-100 last:border-0">
            <th scope="row" class="px-5 py-3 font-semibold text-navy-900">{{ r[0] }}</th>
            <td class="px-5 py-3 text-navy-700">{{ r[1] }}</td>
            <td class="px-5 py-3 text-navy-700">{{ r[2] }}</td>
          </tr>
        </tbody>
      </table>
    </section>

    <section class="mt-8 overflow-x-auto rounded-2xl bg-white shadow-sm ring-1 ring-navy-100" aria-label="Estimated audio size per hour">
      <table class="w-full text-left text-sm">
        <caption class="px-5 pt-5 pb-2 text-left text-lg font-semibold text-navy-900">Estimated size of 1 hour of audio</caption>
        <thead>
          <tr class="border-b border-navy-100 text-navy-400">
            <th scope="col" class="px-5 py-3 font-medium">Quality</th>
            <th scope="col" class="px-5 py-3 font-medium">MP3</th>
            <th scope="col" class="px-5 py-3 font-medium">M4A</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="r in audioSizes" :key="r[0]" class="border-b border-navy-100 last:border-0">
            <th scope="row" class="px-5 py-3 font-semibold text-navy-900">{{ r[0] }}</th>
            <td class="px-5 py-3 text-navy-700">{{ r[1] }}</td>
            <td class="px-5 py-3 text-navy-700">{{ r[2] }}</td>
          </tr>
        </tbody>
      </table>
    </section>

    <p class="mt-3 text-xs text-navy-400">
      Sizes are rough estimates. Actual size depends on the video (motion, detail), frame rate (60 fps adds roughly 50%),
      and which codec YouTube offers (H.264, VP9 or AV1). Check the size shown in the review step before downloading.
    </p>

    <section class="mt-8 rounded-2xl bg-navy-50 p-5 ring-1 ring-navy-100">
      <h2 class="mb-2 text-lg font-semibold text-navy-900">Which one should I choose?</h2>
      <ul class="list-disc space-y-1 pl-5 text-sm text-navy-700">
        <li><strong>MP4</strong> if you want to play the file on Mac, iPhone, TV or in an editor without trouble.</li>
        <li><strong>MKV</strong> if you want the best quality and will watch it in VLC or IINA.</li>
      </ul>
    </section>
  </main>
</template>

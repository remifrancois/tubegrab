<script setup>
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import Icon from './Icon.vue'

const props = defineProps({ file: { type: Object, required: true } })
const emit = defineEmits(['close'])
const failed = ref(false)
const ext = computed(() => props.file.name.split('.').pop().toLowerCase())
const audio = computed(() => ['mp3', 'm4a', 'opus', 'ogg', 'wav'].includes(ext.value))
const src = computed(() => `/media/${encodeURIComponent(props.file.name)}`)
const el = ref(null)

function onKey(e) { if (e.key === 'Escape') emit('close') }
onMounted(() => { window.addEventListener('keydown', onKey); document.body.style.overflow = 'hidden'; el.value?.focus() })
onBeforeUnmount(() => { window.removeEventListener('keydown', onKey); document.body.style.overflow = '' })
</script>

<template>
  <div class="fixed inset-0 z-50 grid place-items-center bg-navy-950/80 p-4 backdrop-blur-sm" role="dialog" aria-modal="true" :aria-label="`Player: ${file.name}`" @click.self="emit('close')">
    <div class="animate-float-in w-full max-w-4xl overflow-hidden rounded-2xl bg-navy-900 shadow-2xl ring-1 ring-white/10">
      <div class="flex items-center gap-3 px-4 py-3 text-white">
        <Icon :name="audio ? 'audio' : 'video'" class="size-5 shrink-0 text-navy-300" />
        <p class="min-w-0 flex-1 truncate text-sm font-medium" :title="file.name">{{ file.name }}</p>
        <a :href="`/videos/${encodeURIComponent(file.name)}`" download class="grid size-8 place-items-center rounded-lg text-navy-200 transition hover:bg-white/10" aria-label="Download"><Icon name="download" class="size-5" /></a>
        <button ref="el" type="button" class="grid size-8 place-items-center rounded-lg text-navy-200 transition hover:bg-white/10" aria-label="Close player" @click="emit('close')"><Icon name="x" class="size-5" /></button>
      </div>
      <div class="bg-black">
        <audio v-if="audio" :src="src" controls autoplay class="w-full p-6" @error="failed = true"></audio>
        <video v-else :src="src" controls autoplay playsinline class="max-h-[75vh] w-full" @error="failed = true"></video>
      </div>
      <p v-if="failed" class="bg-amber-100 px-4 py-2 text-sm text-amber-900">
        Your browser can’t play this codec/container (e.g. VP9/AV1 or MKV in Safari). Use the download button and open it in VLC or IINA, or re-download as MP4.
      </p>
    </div>
  </div>
</template>

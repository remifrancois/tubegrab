<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref } from 'vue'
import Icon from '../components/Icon.vue'

const lines = ref([])
const follow = ref(true)
const filter = ref('')
const connected = ref(false)
const box = ref(null)
let es = null

const shown = computed(() => {
  const q = filter.value.trim().toLowerCase()
  return q ? lines.value.filter((l) => l.toLowerCase().includes(q)) : lines.value
})

function tone(l) {
  if (/ERROR|FAILED|EXCEPTION/.test(l)) return 'text-red-400'
  if (/FINISHED|DELETED/.test(l)) return 'text-emerald-400'
  if (/QUEUED|START|CANCELLED/.test(l)) return 'text-sky-300'
  return 'text-navy-100'
}

async function scroll() {
  if (!follow.value) return
  await nextTick()
  if (box.value) box.value.scrollTop = box.value.scrollHeight
}

onMounted(() => {
  es = new EventSource('/api/log/stream')
  es.onopen = () => { connected.value = true }
  es.onerror = () => { connected.value = false }
  es.onmessage = (e) => {
    const d = JSON.parse(e.data)
    lines.value = d.reset ? d.lines : [...lines.value, ...d.lines].slice(-3000)
    scroll()
  }
})
onBeforeUnmount(() => es && es.close())
</script>

<template>
  <main class="mx-auto max-w-6xl px-4 py-8 sm:px-6">
    <div class="mb-4 flex flex-wrap items-end justify-between gap-3">
      <div>
        <h1 class="text-2xl font-bold tracking-tight text-navy-900">Logs</h1>
        <p class="flex items-center gap-2 text-sm text-navy-400">
          <span :class="['size-2 rounded-full', connected ? 'animate-pulse-ring bg-emerald-400' : 'bg-amber-400']"></span>
          {{ connected ? 'Streaming live' : 'Reconnecting…' }} · {{ shown.length }} lines · entries are auto-deleted after 48 h
        </p>
      </div>
      <div class="flex flex-wrap items-center gap-3">
        <input v-model="filter" type="search" placeholder="Filter…" aria-label="Filter logs"
               class="w-40 rounded-lg border border-navy-100 bg-white px-3 py-2 text-sm focus:border-navy-500 focus:ring-4 focus:ring-navy-500/15 focus:outline-none sm:w-56" />
        <label class="flex cursor-pointer items-center gap-2 text-sm text-navy-700">
          <input v-model="follow" type="checkbox" class="size-4 accent-navy-700" @change="scroll" /> Auto-scroll
        </label>
        <a href="/api/log/download" download class="inline-flex items-center gap-1.5 rounded-lg bg-navy-800 px-3 py-2 text-sm font-semibold text-white transition hover:bg-navy-700">
          <Icon name="download" class="size-4" /> Export
        </a>
      </div>
    </div>

    <div ref="box" class="h-[calc(100vh-15rem)] min-h-80 overflow-auto rounded-2xl bg-navy-950 p-4 font-mono text-xs leading-relaxed shadow-xl shadow-navy-900/20 ring-1 ring-white/10">
      <p v-if="!shown.length" class="text-navy-300">No log entries yet.</p>
      <div v-for="(l, i) in shown" :key="i" :class="['break-all whitespace-pre-wrap', tone(l)]">{{ l }}</div>
    </div>
  </main>
</template>

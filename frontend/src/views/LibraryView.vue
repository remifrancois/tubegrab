<script setup>
import { computed, ref } from 'vue'
import { useStore, toast } from '../composables/useStore'
import { formatBytes, timeAgo } from '../utils'
import Icon from '../components/Icon.vue'
import PlayerModal from '../components/PlayerModal.vue'
import DeleteModal from '../components/DeleteModal.vue'

const { files, deleteFile } = useStore()
const query = ref('')
const playing = ref(null)
const deleting = ref(null)

const ext = (n) => n.split('.').pop().toLowerCase()
const isAudio = (n) => ['mp3', 'm4a', 'opus', 'ogg', 'wav'].includes(ext(n))
const shown = computed(() => {
  const q = query.value.trim().toLowerCase()
  return q ? files.value.filter((f) => f.name.toLowerCase().includes(q)) : files.value
})
const totalSize = computed(() => files.value.reduce((n, f) => n + f.size, 0))

async function doDelete() {
  const f = deleting.value
  deleting.value = null
  try { await deleteFile(f.name) } catch (e) { toast(e.message, 'error') }
}
</script>

<template>
  <main class="mx-auto max-w-6xl px-4 py-8 sm:px-6">
    <div class="mb-5 flex flex-wrap items-end justify-between gap-3">
      <div>
        <h1 class="text-2xl font-bold tracking-tight text-navy-900">Library</h1>
        <p class="text-sm text-navy-400">{{ files.length }} file{{ files.length === 1 ? '' : 's' }} · {{ formatBytes(totalSize) }} in <code class="rounded bg-white px-1.5 text-navy-600">/videos</code></p>
      </div>
      <input v-model="query" type="search" placeholder="Search files…" aria-label="Search files"
             class="w-full rounded-lg border border-navy-100 bg-white px-3 py-2 text-sm focus:border-navy-500 focus:ring-4 focus:ring-navy-500/15 focus:outline-none sm:w-64" />
    </div>

    <p v-if="!shown.length" class="rounded-2xl border-2 border-dashed border-navy-200 bg-white/60 py-16 text-center text-sm text-navy-400">
      <Icon name="library" class="mx-auto mb-2 size-10 text-navy-300" />{{ files.length ? 'No file matches your search.' : 'Nothing here yet. Completed downloads will appear in your library.' }}
    </p>
    <ul v-else class="divide-y divide-navy-50 overflow-hidden rounded-2xl bg-white shadow-md shadow-navy-900/5 ring-1 ring-navy-900/5">
      <TransitionGroup name="list">
        <li v-for="f in shown" :key="f.name" class="group flex items-center gap-3 px-4 py-3 transition hover:bg-navy-50/60 sm:px-5">
          <button type="button" class="relative grid size-12 shrink-0 place-items-center rounded-xl bg-navy-900 text-white transition hover:bg-navy-700" :aria-label="`Play ${f.name}`" @click="playing = f">
            <Icon :name="isAudio(f.name) ? 'audio' : 'video'" class="size-5 transition group-hover:opacity-0" />
            <Icon name="play" class="absolute size-5 opacity-0 transition group-hover:opacity-100" />
          </button>
          <button type="button" class="min-w-0 flex-1 text-left" @click="playing = f">
            <p class="truncate text-sm font-medium text-navy-950" :title="f.name">{{ f.name }}</p>
            <p class="text-xs text-navy-400"><span class="uppercase">{{ ext(f.name) }}</span> · {{ formatBytes(f.size) }} · {{ timeAgo(f.mtime) }}</p>
          </button>
          <button type="button" class="hidden items-center gap-1.5 rounded-lg bg-navy-50 px-3 py-2 text-xs font-semibold text-navy-700 transition hover:bg-navy-100 sm:inline-flex" @click="playing = f"><Icon name="play" class="size-4" /> Play</button>
          <a :href="`/videos/${encodeURIComponent(f.name)}`" download class="grid size-9 place-items-center rounded-lg text-navy-600 transition hover:bg-navy-100" :aria-label="`Download ${f.name}`"><Icon name="download" class="size-5" /></a>
          <button type="button" class="grid size-9 place-items-center rounded-lg text-navy-400 transition hover:bg-red-50 hover:text-red-600" :aria-label="`Delete ${f.name}`" @click="deleting = f"><Icon name="trash" class="size-5" /></button>
        </li>
      </TransitionGroup>
    </ul>

    <Transition name="fade"><PlayerModal v-if="playing" :file="playing" @close="playing = null" /></Transition>
    <Transition name="fade"><DeleteModal v-if="deleting" :file="deleting" @close="deleting = null" @confirm="doDelete" /></Transition>
  </main>
</template>

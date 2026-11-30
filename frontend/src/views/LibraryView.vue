<script setup>
import { computed, ref } from 'vue'
import { useStore, toast, loadPrefs, savePrefs } from '../composables/useStore'
import { formatBytes, timeAgo } from '../utils'
import Icon from '../components/Icon.vue'
import PlayerModal from '../components/PlayerModal.vue'
import DeleteModal from '../components/DeleteModal.vue'
import RenameModal from '../components/RenameModal.vue'

const { files, deleteFiles, renameFile, openFolder } = useStore()
const query = ref('')
const playing = ref(null)
const deleting = ref(null)          // array of file objects to delete
const renaming = ref(null)
const renameError = ref('')
const renameBusy = ref(false)
const selected = ref(new Set())

const prefs = loadPrefs()
const sortKey = ref(['date', 'size', 'name'].includes(prefs.sortKey) ? prefs.sortKey : 'date')
const sortDir = ref(prefs.sortDir === 'asc' ? 'asc' : 'desc')
const kind = ref(['all', 'video', 'audio'].includes(prefs.libKind) ? prefs.libKind : 'all')
function setKind(k) { kind.value = k; savePrefs({ libKind: k }) }
function setSort() { savePrefs({ sortKey: sortKey.value, sortDir: sortDir.value }) }
function toggleDir() { sortDir.value = sortDir.value === 'asc' ? 'desc' : 'asc'; setSort() }
async function revealFolder() {
  try { await openFolder() } catch (e) { toast(e.message, 'error') }
}

const ext = (n) => n.split('.').pop().toLowerCase()
const isAudio = (n) => ['mp3', 'm4a', 'opus', 'ogg', 'wav'].includes(ext(n))
const kindOf = (f) => (isAudio(f.name) ? 'audio' : 'video')
const counts = computed(() => ({
  all: files.value.length,
  video: files.value.filter((f) => kindOf(f) === 'video').length,
  audio: files.value.filter((f) => kindOf(f) === 'audio').length,
}))
const shown = computed(() => {
  const q = query.value.trim().toLowerCase()
  const list = files.value.filter((f) => (kind.value === 'all' || kindOf(f) === kind.value)
    && (!q || f.name.toLowerCase().includes(q)))
  const dir = sortDir.value === 'asc' ? 1 : -1
  const by = {
    date: (a, b) => a.mtime - b.mtime,
    size: (a, b) => a.size - b.size,
    name: (a, b) => a.name.localeCompare(b.name, undefined, { numeric: true, sensitivity: 'base' }),
  }[sortKey.value]
  return list.sort((a, b) => dir * by(a, b))
})
const totalSize = computed(() => files.value.reduce((n, f) => n + f.size, 0))
const selectedFiles = computed(() => files.value.filter((f) => selected.value.has(f.name)))
const selectedSize = computed(() => selectedFiles.value.reduce((n, f) => n + f.size, 0))
const allShownSelected = computed(() => shown.value.length > 0 && shown.value.every((f) => selected.value.has(f.name)))

function toggle(name) {
  const s = new Set(selected.value)
  s.has(name) ? s.delete(name) : s.add(name)
  selected.value = s
}
function toggleAll() {
  selected.value = allShownSelected.value ? new Set() : new Set(shown.value.map((f) => f.name))
}

async function doDelete() {
  const list = deleting.value
  deleting.value = null
  try {
    await deleteFiles(list.map((f) => f.name))
    selected.value = new Set()
  } catch (e) { toast(e.message, 'error') }
}

function startRename(f) { renameError.value = ''; renaming.value = f }
async function doRename(newName) {
  renameBusy.value = true
  renameError.value = ''
  try {
    await renameFile(renaming.value.name, newName)
    selected.value = new Set()
    renaming.value = null
  } catch (e) {
    renameError.value = e.message
  } finally {
    renameBusy.value = false
  }
}
</script>

<template>
  <main class="mx-auto max-w-6xl px-4 py-8 sm:px-6">
    <div class="mb-5 flex flex-wrap items-end justify-between gap-3">
      <div>
        <h1 class="text-2xl font-bold tracking-tight text-navy-900">Library</h1>
        <p class="text-sm text-navy-400">
          {{ files.length }} file{{ files.length === 1 ? '' : 's' }} · <strong class="font-semibold text-navy-700">{{ formatBytes(totalSize) }}</strong> in <code class="rounded bg-white px-1.5 text-navy-600">/videos</code>
          <template v-if="selectedFiles.length"> · {{ selectedFiles.length }} selected ({{ formatBytes(selectedSize) }})</template>
        </p>
      </div>
      <div class="flex w-full flex-wrap items-center gap-2 sm:w-auto">
        <label class="sr-only" for="sort-key">Sort by</label>
        <select id="sort-key" v-model="sortKey" class="rounded-lg border border-navy-100 bg-white px-3 py-2 text-sm text-navy-800 focus:border-navy-500 focus:ring-4 focus:ring-navy-500/15 focus:outline-none" @change="setSort">
          <option value="date">Sort: date</option>
          <option value="size">Sort: size</option>
          <option value="name">Sort: name</option>
        </select>
        <button type="button" class="rounded-lg border border-navy-100 bg-white px-3 py-2 text-sm font-medium text-navy-700 transition hover:bg-navy-50"
                :aria-label="sortDir === 'asc' ? 'Ascending, click for descending' : 'Descending, click for ascending'" @click="toggleDir">
          {{ sortDir === 'asc' ? '↑ Asc' : '↓ Desc' }}
        </button>
        <button type="button" class="inline-flex items-center gap-1.5 rounded-lg border border-navy-100 bg-white px-3 py-2 text-sm font-medium text-navy-700 transition hover:bg-navy-50"
                title="Open the downloads folder in Finder" aria-label="Open downloads folder in Finder" @click="revealFolder">
          <Icon name="folder" class="size-4" /> Finder
        </button>
        <input v-model="query" type="search" placeholder="Search files…" aria-label="Search files"
               class="min-w-0 flex-1 rounded-lg border border-navy-100 bg-white px-3 py-2 text-sm focus:border-navy-500 focus:ring-4 focus:ring-navy-500/15 focus:outline-none sm:w-56 sm:flex-none" />
      </div>
    </div>

    <div class="mb-3 inline-flex rounded-lg bg-white p-1 ring-1 ring-navy-100" role="group" aria-label="Filter by type">
      <button v-for="k in [['all', 'All'], ['video', 'Videos'], ['audio', 'Audio only']]" :key="k[0]" type="button"
              :aria-pressed="kind === k[0]"
              :class="['rounded-md px-3 py-1.5 text-sm font-medium transition', kind === k[0] ? 'bg-navy-700 text-white' : 'text-navy-600 hover:bg-navy-50']"
              @click="setKind(k[0])">{{ k[1] }} <span class="opacity-70">{{ counts[k[0]] }}</span></button>
    </div>

    <div v-if="shown.length" class="mb-2 flex items-center justify-between gap-3 px-1 text-sm">
      <label class="flex cursor-pointer items-center gap-2 text-navy-700">
        <input type="checkbox" class="size-4 accent-navy-700" :checked="allShownSelected" @change="toggleAll" />
        Select all{{ query ? ' shown' : '' }}
      </label>
      <button v-if="selectedFiles.length" type="button"
              class="inline-flex items-center gap-1.5 rounded-lg bg-red-600 px-3 py-1.5 text-xs font-semibold text-white transition hover:bg-red-700"
              @click="deleting = selectedFiles">
        <Icon name="trash" class="size-4" /> Delete {{ selectedFiles.length }} selected
      </button>
    </div>

    <p v-if="!shown.length" class="rounded-2xl border-2 border-dashed border-navy-200 bg-white/60 py-16 text-center text-sm text-navy-400">
      <Icon name="library" class="mx-auto mb-2 size-10 text-navy-300" />{{ files.length ? 'No file matches your filter or search.' : 'Nothing here yet. Completed downloads will appear in your library.' }}
    </p>
    <ul v-else class="divide-y divide-navy-50 overflow-hidden rounded-2xl bg-white shadow-md shadow-navy-900/5 ring-1 ring-navy-900/5">
      <TransitionGroup name="list">
        <li v-for="f in shown" :key="f.name" :class="['group flex items-center gap-3 px-4 py-3 transition hover:bg-navy-50/60 sm:px-5', selected.has(f.name) && 'bg-navy-50']">
          <input type="checkbox" class="size-4 shrink-0 accent-navy-700" :checked="selected.has(f.name)" :aria-label="`Select ${f.name}`" @change="toggle(f.name)" />
          <button type="button" class="relative grid size-12 shrink-0 place-items-center rounded-xl bg-navy-900 text-white transition hover:bg-navy-700" :aria-label="`Play ${f.name}`" @click="playing = f">
            <Icon :name="isAudio(f.name) ? 'audio' : 'video'" class="size-5 transition group-hover:opacity-0" />
            <Icon name="play" class="absolute size-5 opacity-0 transition group-hover:opacity-100" />
          </button>
          <button type="button" class="min-w-0 flex-1 text-left" @click="playing = f">
            <p class="truncate text-sm font-medium text-navy-950" :title="f.name">{{ f.name }}</p>
            <p class="text-xs text-navy-400"><span class="uppercase">{{ ext(f.name) }}</span> · {{ formatBytes(f.size) }} · {{ timeAgo(f.mtime) }}</p>
          </button>
          <button type="button" class="hidden items-center gap-1.5 rounded-lg bg-navy-50 px-3 py-2 text-xs font-semibold text-navy-700 transition hover:bg-navy-100 sm:inline-flex" @click="playing = f"><Icon name="play" class="size-4" /> Play</button>
          <button type="button" class="grid size-9 place-items-center rounded-lg text-navy-600 transition hover:bg-navy-100" :aria-label="`Rename ${f.name}`" title="Rename" @click="startRename(f)"><Icon name="edit" class="size-5" /></button>
          <a :href="`/videos/${encodeURIComponent(f.name)}`" download class="grid size-9 place-items-center rounded-lg text-navy-600 transition hover:bg-navy-100" :aria-label="`Download ${f.name}`"><Icon name="download" class="size-5" /></a>
          <button type="button" class="grid size-9 place-items-center rounded-lg text-navy-400 transition hover:bg-red-50 hover:text-red-600" :aria-label="`Delete ${f.name}`" @click="deleting = [f]"><Icon name="trash" class="size-5" /></button>
        </li>
      </TransitionGroup>
    </ul>

    <Transition name="fade"><PlayerModal v-if="playing" :file="playing" @close="playing = null" /></Transition>
    <Transition name="fade"><DeleteModal v-if="deleting" :files="deleting" @close="deleting = null" @confirm="doDelete" /></Transition>
    <Transition name="fade">
      <RenameModal v-if="renaming" :file="renaming" :error="renameError" :busy="renameBusy" @close="renaming = null" @confirm="doRename" />
    </Transition>
  </main>
</template>

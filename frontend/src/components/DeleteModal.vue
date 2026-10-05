<script setup>
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import Icon from './Icon.vue'
import { formatBytes } from '../utils'

const props = defineProps({ files: { type: Array, required: true } })
const emit = defineEmits(['close', 'confirm'])
const typed = ref('')
const input = ref(null)
const ok = computed(() => typed.value.trim().toLowerCase() === 'delete')
const many = computed(() => props.files.length > 1)
const total = computed(() => props.files.reduce((n, f) => n + f.size, 0))

function submit() { if (ok.value) emit('confirm') }
function onKey(e) { if (e.key === 'Escape') emit('close') }
onMounted(() => { window.addEventListener('keydown', onKey); input.value?.focus() })
onBeforeUnmount(() => window.removeEventListener('keydown', onKey))
</script>

<template>
  <div class="fixed inset-0 z-50 grid place-items-center bg-navy-950/70 p-4 backdrop-blur-sm" role="alertdialog" aria-modal="true" aria-labelledby="del-title" @click.self="emit('close')">
    <form class="animate-float-in w-full max-w-md rounded-2xl bg-white p-6 shadow-2xl" @submit.prevent="submit">
      <div class="flex items-start gap-3">
        <span class="grid size-10 shrink-0 place-items-center rounded-full bg-red-100 text-red-600"><Icon name="trash" class="size-5" /></span>
        <div class="min-w-0">
          <h2 id="del-title" class="text-lg font-semibold text-navy-950">{{ many ? `Delete ${files.length} files?` : 'Delete this file?' }}</h2>
          <p v-if="many" class="mt-1 text-sm text-navy-500">{{ files.length }} files ({{ formatBytes(total) }}) will be permanently removed from <code class="rounded bg-navy-50 px-1">/videos</code>. This cannot be undone.</p>
          <p v-else class="mt-1 text-sm break-words text-navy-500">“{{ files[0].name }}” will be permanently removed from <code class="rounded bg-navy-50 px-1">/videos</code>. This cannot be undone.</p>
        </div>
      </div>
      <label for="confirm-delete" class="mt-5 block text-sm font-medium text-navy-800">Type <strong class="font-mono text-red-600">delete</strong> to confirm</label>
      <input id="confirm-delete" ref="input" v-model="typed" type="text" autocomplete="off" autocapitalize="off" spellcheck="false" placeholder="delete"
             class="mt-1.5 w-full rounded-xl border border-navy-100 px-4 py-2.5 font-mono text-sm focus:border-red-400 focus:ring-4 focus:ring-red-400/15 focus:outline-none" />
      <div class="mt-6 flex justify-end gap-2">
        <button type="button" class="rounded-xl px-4 py-2.5 text-sm font-semibold text-navy-600 transition hover:bg-navy-50" @click="emit('close')">Cancel</button>
        <button type="submit" :disabled="!ok" class="rounded-xl bg-red-600 px-5 py-2.5 text-sm font-semibold text-white transition hover:bg-red-700 disabled:cursor-not-allowed disabled:bg-red-200">{{ many ? 'Delete files' : 'Delete file' }}</button>
      </div>
    </form>
  </div>
</template>

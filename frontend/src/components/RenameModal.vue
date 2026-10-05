<script setup>
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import Icon from './Icon.vue'

const props = defineProps({ file: { type: Object, required: true }, error: { type: String, default: '' }, busy: Boolean })
const emit = defineEmits(['close', 'confirm'])

const dot = props.file.name.lastIndexOf('.')
const ext = dot > 0 ? props.file.name.slice(dot) : ''
const value = ref(dot > 0 ? props.file.name.slice(0, dot) : props.file.name)
const input = ref(null)
const changed = computed(() => value.value.trim() && value.value.trim() !== props.file.name.slice(0, dot > 0 ? dot : undefined))

function submit() { if (changed.value && !props.busy) emit('confirm', value.value.trim()) }
function onKey(e) { if (e.key === 'Escape') emit('close') }
onMounted(() => { window.addEventListener('keydown', onKey); input.value?.focus(); input.value?.select() })
onBeforeUnmount(() => window.removeEventListener('keydown', onKey))
</script>

<template>
  <div class="fixed inset-0 z-50 grid place-items-center bg-navy-950/70 p-4 backdrop-blur-sm" role="dialog" aria-modal="true" aria-labelledby="ren-title" @click.self="emit('close')">
    <form class="animate-float-in w-full max-w-lg rounded-2xl bg-white p-6 shadow-2xl" @submit.prevent="submit">
      <div class="flex items-start gap-3">
        <span class="grid size-10 shrink-0 place-items-center rounded-full bg-navy-100 text-navy-700"><Icon name="edit" class="size-5" /></span>
        <div class="min-w-0">
          <h2 id="ren-title" class="text-lg font-semibold text-navy-950">Rename file</h2>
          <p class="mt-1 text-sm break-words text-navy-500">The extension <code class="rounded bg-navy-50 px-1">{{ ext }}</code> is kept.</p>
        </div>
      </div>
      <label for="rename-input" class="mt-5 block text-sm font-medium text-navy-800">New name</label>
      <div class="mt-1.5 flex items-center gap-2">
        <input id="rename-input" ref="input" v-model="value" type="text" autocomplete="off" spellcheck="false" maxlength="180"
               :aria-invalid="!!error"
               class="w-full rounded-xl border border-navy-100 px-4 py-2.5 text-sm focus:border-navy-500 focus:ring-4 focus:ring-navy-500/15 focus:outline-none aria-invalid:border-red-400" />
        <span class="shrink-0 font-mono text-sm text-navy-400">{{ ext }}</span>
      </div>
      <p v-if="error" class="mt-1.5 text-xs text-red-600" role="alert">{{ error }}</p>
      <div class="mt-6 flex justify-end gap-2">
        <button type="button" class="rounded-xl px-4 py-2.5 text-sm font-semibold text-navy-600 transition hover:bg-navy-50" @click="emit('close')">Cancel</button>
        <button type="submit" :disabled="!changed || busy" class="rounded-xl bg-navy-800 px-5 py-2.5 text-sm font-semibold text-white transition hover:bg-navy-700 disabled:cursor-not-allowed disabled:bg-navy-200">{{ busy ? 'Renaming…' : 'Rename' }}</button>
      </div>
    </form>
  </div>
</template>

<script setup>
import { useStore } from '../composables/useStore'
import Icon from './Icon.vue'
const { toasts } = useStore()
const styles = {
  success: 'bg-emerald-600', error: 'bg-red-600', info: 'bg-navy-800',
}
</script>

<template>
  <div class="pointer-events-none fixed inset-x-0 bottom-4 z-50 flex flex-col items-center gap-2 px-4 sm:items-end sm:px-6"
       aria-live="polite">
    <TransitionGroup name="list">
      <div v-for="t in toasts" :key="t.id"
           :class="['pointer-events-auto flex max-w-sm items-start gap-2 rounded-xl px-4 py-3 text-sm text-white shadow-xl shadow-navy-950/20', styles[t.type]]">
        <Icon :name="t.type === 'error' ? 'alert' : 'check'" class="mt-0.5 size-4 shrink-0" />
        <span class="break-words">{{ t.message }}</span>
      </div>
    </TransitionGroup>
  </div>
</template>

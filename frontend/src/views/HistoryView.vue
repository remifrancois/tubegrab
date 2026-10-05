<script setup>
import { computed } from 'vue'
import { useStore } from '../composables/useStore'
import JobCard from '../components/JobCard.vue'
import Icon from '../components/Icon.vue'

const { jobs, clearFinished } = useStore()
const ACTIVE = ['held', 'paused', 'queued', 'fetching', 'downloading', 'processing']
const finished = computed(() => jobs.value.filter((j) => !ACTIVE.includes(j.status)))
</script>

<template>
  <main class="mx-auto max-w-6xl px-4 py-8 sm:px-6">
    <div class="mb-5 flex items-end justify-between">
      <div>
        <h1 class="text-2xl font-bold tracking-tight text-navy-900">History</h1>
        <p class="text-sm text-navy-400">Completed, failed and cancelled downloads. Failed ones can be resumed or deleted.</p>
      </div>
      <button v-if="finished.length" type="button" class="rounded-lg px-3 py-2 text-sm font-medium text-navy-500 transition hover:bg-white hover:text-navy-900" @click="clearFinished">Clear completed</button>
    </div>
    <TransitionGroup v-if="finished.length" name="list" tag="div" class="space-y-3"><JobCard v-for="j in finished" :key="j.id" :job="j" /></TransitionGroup>
    <p v-else class="rounded-2xl border-2 border-dashed border-navy-200 bg-white/60 py-16 text-center text-sm text-navy-400">
      <Icon name="history" class="mx-auto mb-2 size-10 text-navy-300" />Nothing yet.
    </p>
  </main>
</template>
